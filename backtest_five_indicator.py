#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
五指标合力 + Vegas 连续牛势 回测（上证A股，全收盘价口径）

入场：
    某交易日同时满足以下「五指标合力」且 Vegas 已连续多头 >= N 个交易日时，
    于当日收盘价买入：
        SuperTrend   : trend_direction == 1（close 在 SuperTrend 多头线之上）
        Vegas        : trend_direction == 1（多头排列 close>EMA12>EMA144[>EMA576]）
        BollingerBand: bandwidth（开口率）> 10%
        OCC          : occ_close > occ_open（TMA(8)）
        VP Slope     : slope_long > 0（100 日线性回归斜率向上）
    N 依次取 5 / 10 / 15 / 20（即 Vegas 连续多头天数下限）。

出场：
    持有期间，收盘价首次跌破 20 日均线（MA20）后的第二个交易日收盘价卖出。

口径：
    - 直接复用 tech 模块的 calculate_* 函数，与实盘筛选口径一致。
    - 每只股票按时间顺序遍历，持有时不重复开仓；数据末尾仍未平仓的记为「未平仓」不计收益。
    - EMA 预热期：三线(>=576)自第576日、两线(144~575)自第144日起统计信号，忽略更早噪声。

使用方法：
    python backtest_five_indicator.py
"""

import argparse
import math

import numpy as np
import pandas as pd
import pandas_ta as ta

from analyze_trades import DB_PATH
from data.db import connect_db
from tech.supertrend import calculate_supertrend
from tech.vegas import calculate_vegas
from tech.bollingerband import calculate_bollinger_band
from tech.occross import calculate_occ
from tech.vp_slope import calculate_slope
from tech.atr import compute_atr_series

BB_THRESHOLD = 10.0
STREAKS = [5, 10, 15, 20]
ATR_PERIOD = 14
ATR_MULT = 3.0
AMA_LENGTH = 10
AMA_FAST = 2
AMA_SLOW = 30


def load_ohlc():
    """读取所有 60 开头股票的 OHLC 日线，返回按 code 分组的 dict。"""
    conn = connect_db(DB_PATH)
    df = pd.read_sql_query(
        "SELECT stock_code, date, open, high, low, close FROM stock_daily "
        "WHERE stock_code LIKE '60%' ORDER BY stock_code, date",
        conn,
    )
    conn.close()
    groups = {code: g.reset_index(drop=True) for code, g in df.groupby('stock_code')}
    return df['date'].min(), df['date'].max(), groups


def compute_signals(g: pd.DataFrame):
    """计算单只股票的五指标合力、Vegas 连续多头天数、MA20 与预热起点。"""
    n = len(g)
    closes = g['close'].to_numpy(dtype=float)
    highs = g['high'].to_numpy(dtype=float)

    vg = calculate_vegas(g[['date', 'close']])
    if vg.empty or len(vg) < 144:
        return None
    vegas_bull = vg['trend_direction'].to_numpy() == 1

    st = calculate_supertrend(g[['date', 'open', 'high', 'low', 'close']])
    if st.empty:
        return None
    st_bull = st['trend_direction'].to_numpy() == 1

    bb = calculate_bollinger_band(g[['date', 'close']])
    if bb.empty:
        return None
    bandwidth = bb['bandwidth'].to_numpy(dtype=float)
    bb_bull = bandwidth > BB_THRESHOLD

    occ = calculate_occ(g[['date', 'open', 'close']])
    if occ.empty:
        return None
    occ_bull = occ['trend_direction'].to_numpy() == 1

    sl = calculate_slope(g[['date', 'close']])
    if sl.empty:
        return None
    vp_bull = sl['slope_long'].to_numpy() > 0.0

    all5 = st_bull & vegas_bull & bb_bull & occ_bull & vp_bull

    # Vegas 连续多头天数
    streak = np.zeros(n, dtype=int)
    run = 0
    for i in range(n):
        run = run + 1 if vegas_bull[i] else 0
        streak[i] = run

    ma20 = pd.Series(closes).rolling(20).mean().to_numpy()
    atr = compute_atr_series(g).to_numpy(dtype=float)
    ama = ta.kama(g['close'], length=AMA_LENGTH, fast=AMA_FAST, slow=AMA_SLOW).to_numpy(dtype=float)
    warmup = 575 if n >= 576 else 143

    return {'closes': closes, 'highs': highs, 'all5': all5, 'streak': streak,
            'ma20': ma20, 'atr': atr, 'ama': ama, 'bandwidth': bandwidth,
            'warmup': warmup}


def run_streak(info: dict, n_min: int):
    """按「连续多头 >= n_min」入场，跌破 MA20 次日卖出。"""
    closes = info['closes']
    all5 = info['all5']
    streak = info['streak']
    ma20 = info['ma20']
    n = len(closes)

    rets = []
    open_count = 0
    i = info['warmup']
    while i < n:
        if all5[i] and streak[i] >= n_min:
            entry = i
            exit_idx = None
            for j in range(entry + 1, n):
                m = ma20[j]
                if not math.isnan(m) and closes[j] < m:
                    exit_idx = j + 1
                    break
            if exit_idx is None or exit_idx >= n:
                open_count += 1
                break
            rets.append(closes[exit_idx] / closes[entry] - 1)
            i = exit_idx + 1
        else:
            i += 1
    return rets, open_count


def run_atr(info: dict, n_min: int, mult: float = ATR_MULT):
    """按「连续多头 >= n_min」入场，收盘跌破 ATR 移动止损线当日收盘卖出。"""
    closes = info['closes']
    highs = info['highs']
    atr = info['atr']
    all5 = info['all5']
    streak = info['streak']
    n = len(closes)

    rets = []
    open_count = 0
    i = info['warmup']
    while i < n:
        if all5[i] and streak[i] >= n_min:
            entry = i
            highest = highs[entry]
            exit_idx = None
            for j in range(entry + 1, n):
                if not math.isnan(highs[j]) and highs[j] > highest:
                    highest = highs[j]
                a = atr[j]
                if math.isnan(a):
                    continue
                if closes[j] < highest - mult * a:
                    exit_idx = j
                    break
            if exit_idx is None:
                open_count += 1
                break
            rets.append(closes[exit_idx] / closes[entry] - 1)
            i = exit_idx + 1
        else:
            i += 1
    return rets, open_count


def run_ama(info: dict, n_min: int):
    """按「连续多头 >= n_min」入场，收盘首次跌破 AMA 后次日收盘卖出。"""
    closes = info['closes']
    ama = info['ama']
    all5 = info['all5']
    streak = info['streak']
    n = len(closes)

    rets = []
    open_count = 0
    i = info['warmup']
    while i < n:
        if all5[i] and streak[i] >= n_min:
            entry = i
            exit_idx = None
            for j in range(entry + 1, n):
                a = ama[j]
                if not math.isnan(a) and closes[j] < a:
                    exit_idx = j + 1
                    break
            if exit_idx is None or exit_idx >= n:
                open_count += 1
                break
            rets.append(closes[exit_idx] / closes[entry] - 1)
            i = exit_idx + 1
        else:
            i += 1
    return rets, open_count


def summarize(n_min, rets, open_count):
    if not rets:
        return f"{n_min:>6}日" + f"{0:>12}" + f"{'--':>10}" + f"{'--':>12}" + f"{'--':>14}"
    n = len(rets)
    win = sum(1 for r in rets if r > 0) / n * 100
    avg = sum(rets) / n * 100
    srt = sorted(rets)
    med = srt[n // 2] * 100 if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2 * 100
    return (f"{n_min:>6}日" + f"{n:>12}" + f"{win:>9.1f}%" +
            f"{avg:>+11.1f}%" + f"{med:>+13.1f}%" + f"  ({open_count} 未平仓)")


def main():
    parser = argparse.ArgumentParser(description='五指标合力 + Vegas 连续牛势 回测')
    parser.add_argument('--exit', choices=['ma20', 'atr', 'ama'], default='ma20',
                        help='出场方式：ma20=跌破20日线次日卖(默认)；atr=ATR移动止损；ama=自适应均线')
    parser.add_argument('--streaks', type=int, nargs='*', default=STREAKS,
                        help='Vegas 连续多头天数（默认 5 10 15 20）')
    args = parser.parse_args()

    date_min, date_max, groups = load_ohlc()
    exit_funcs = {'ma20': run_streak, 'atr': run_atr, 'ama': run_ama}
    exit_descs = {
        'ma20': "收盘价首次跌破20日均线 → 次日收盘卖出",
        'atr': f"收盘跌破 ATR({ATR_PERIOD})×{ATR_MULT:g} 移动止损线 → 当日收盘卖出",
        'ama': f"收盘价首次跌破 AMA(Kaufman {AMA_LENGTH}/{AMA_FAST}/{AMA_SLOW}) → 次日收盘卖出",
    }
    run_exit = exit_funcs[args.exit]
    exit_desc = exit_descs[args.exit]

    agg = {s: [[], 0] for s in args.streaks}
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        for s in args.streaks:
            rets, op = run_exit(info, s)
            agg[s][0].extend(rets)
            agg[s][1] += op

    print('=' * 86)
    print('五指标合力 + Vegas 连续牛势 回测（上证A股，全收盘价口径）')
    print('=' * 86)
    print(f"股票数量(60开头): {len(groups)}")
    print(f"数据日期范围: {date_min} ~ {date_max}")
    print(f"出场规则：{exit_desc}")
    print(f"{'转牛连续':<8}{'交易笔数':>12}{'胜率':>10}{'平均收益':>12}{'中位收益':>14}")
    print('-' * 86)
    for s in args.streaks:
        rets, op = agg[s]
        print(summarize(s, rets, op))
    print('-' * 86)
    print("注：括号内为持仓到数据末尾仍未平仓、未计入收益的笔数")
    print('=' * 86)


if __name__ == '__main__':
    main()