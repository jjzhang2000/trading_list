#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
策略分市场状态（牛/熊）稳定性检验

策略：
    入场 = 五指标合力 + Vegas 连续牛势 >= 15 日 + 乖离 <= 3%
    出场 = ATR(14)×3 移动止损（收盘跌破「最高价 - 3×ATR」当日卖出）

市场状态定义：
    用基准指数（000300 沪深300指数）的 200 日收盘均线划分：
    - 牛市：基准收盘 >= 其 200 日均线
    - 熊市：基准收盘 <  其 200 日均线
    每笔交易按其「入场日」归入对应状态，分别统计胜率与盈亏。

使用方法：
    python backtest_regime.py
"""

import math

import pandas as pd

from analyze_trades import DB_PATH
from data.db import connect_db
from backtest_five_indicator import load_ohlc, compute_signals
from backtest_combo_exit import apply_entry

BENCH_CODE = '000300'
N_MIN = 15
ATR_MULT = 3.0


def load_benchmark(code):
    conn = connect_db(DB_PATH)
    df = pd.read_sql_query(
        "SELECT date, close FROM stock_daily WHERE stock_code=? ORDER BY date",
        conn, params=(code,),
    )
    conn.close()
    return df


def build_regime(df):
    """按基准 200 日均线划分牛熊，返回 {date: 'bull'|'bear'}。"""
    ma200 = df['close'].rolling(200).mean()
    reg = {}
    for d, c, m in zip(df['date'], df['close'], ma200):
        if pd.notna(m):
            reg[d] = 'bull' if c >= m else 'bear'
    return reg


def run_atr_dated(info, dates, n_min, mult):
    """返回 [(入场日期, 收益), ...]，用于按日期归入牛/熊。"""
    closes = info['closes']
    highs = info['highs']
    atr = info['atr']
    all5 = info['all5']
    streak = info['streak']
    n = len(closes)

    trades = []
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
                break
            trades.append((dates[entry], closes[exit_idx] / closes[entry] - 1.0))
            i = exit_idx + 1
        else:
            i += 1
    return trades


def run_ama_dated(info, dates, n_min):
    """AMA 出场：收盘首次跌破 AMA 后次日收盘卖出，返回 [(入场日期, 收益), ...]。"""
    closes = info['closes']
    ama = info['ama']
    all5 = info['all5']
    streak = info['streak']
    n = len(closes)

    trades = []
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
                break
            trades.append((dates[entry], closes[exit_idx] / closes[entry] - 1.0))
            i = exit_idx + 1
        else:
            i += 1
    return trades


def stats(rets):
    n = len(rets)
    if n == 0:
        return None
    win = sum(1 for r in rets if r > 0) / n * 100
    avg = sum(rets) / n * 100
    srt = sorted(rets)
    med = srt[n // 2] * 100 if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2 * 100
    return n, win, avg, med


def main():
    bench = load_benchmark(BENCH_CODE)
    reg = build_regime(bench)
    bull_count = sum(1 for v in reg.values() if v == 'bull')
    bear_count = sum(1 for v in reg.values() if v == 'bear')

    date_min, date_max, groups = load_ohlc()

    exits = {
        'ATR×3': lambda info, dates: run_atr_dated(info, dates, N_MIN, ATR_MULT),
        'AMA': lambda info, dates: run_ama_dated(info, dates, N_MIN),
    }
    bucket = {name: {'bull': [], 'bear': [], 'unknown': []} for name in exits}

    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_entry(info)
        dates = g['date'].tolist()
        for name, fn in exits.items():
            for d, r in fn(finfo, dates):
                bucket[name][reg.get(d, 'unknown')].append(r)

    print('=' * 96)
    print('分市场状态：ATR×3 vs AMA 出场对比')
    print('=' * 96)
    print("入场：五指标合力 + 连续牛势>=15日 + 乖离<=3%")
    print(f"基准：{BENCH_CODE} 沪深300指数，牛/熊按 200 日均线划分")
    print(f"股票数量(60开头): {len(groups)}   数据范围: {date_min} ~ {date_max}")
    print(f"基准交易日: 牛市 {bull_count} 天 / 熊市 {bear_count} 天")
    print()

    print(f"{'出场':<8}{'市场状态':<10}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 96)
    for name in exits:
        sub = bucket[name]
        for state in ['bull', 'bear']:
            rets = sub[state]
            s = stats(rets)
            if s is None:
                continue
            n, win, avg, med = s
            label = '牛市' if state == 'bull' else '熊市'
            print(f"{name:<8}{label:<10}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")
        s = stats([r for v in sub.values() for r in v])
        if s:
            n, win, avg, med = s
            print(f"{name:<8}{'全部':<10}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")
    print('-' * 96)
    print('=' * 96)


if __name__ == '__main__':
    main()