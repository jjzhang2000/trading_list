#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日选股脚本（趋势筛选 + 择时 + 反追涨入场）

策略（由整条回测链路收敛而来）：
    市场过滤 : 沪深300(000300) 收盘 >= 其 60 日均线（SMA60）→ 牛市允许开仓；否则空仓
    入场条件 : 同时满足以下全部条件，于最新交易日收盘价买入
        1. 五指标合力：SuperTrend / Vegas / BollingerBand / OCC / VP Slope 全部看多
        2. Vegas 连续牛势（多头排列）>= 10 个交易日
        3. 乖离率 close/MA20 - 1 <= 3%（反追涨入场过滤）
    出场规则 : ATR(14)×3 移动止损（收盘跌破「持仓期最高价 - 3×ATR」当日卖出）

输出：
    - 牛市：打印最新交易日满足入场条件的股票列表（代码、名称、收盘、乖离、连续牛势天数、ATR14、建议止损位）
    - 熊市：打印空仓提示

使用方法：
    python daily_strategy.py
    python daily_strategy.py --date 2025-03-07    # 指定基准日期（默认数据库最新交易日）
"""

import argparse

import pandas as pd

from analyze_trades import DB_PATH, load_name_map
from backtest_five_indicator import compute_signals
from backtest_regime import load_benchmark
from data.db import connect_db
from tech.atr import get_atr
from utils.errors import TaskCancelled

BENCH_CODE = '000300'
N_MIN = 10
ATR_MULT = 3.0
BIAS_MAX = 0.03


def market_regime(bench, target_date):
    """按沪深300收盘 vs SMA60 判断牛熊，返回 (状态字, 收盘, SMA60)。"""
    b = bench.set_index('date')
    ma60 = b['close'].rolling(60).mean()

    if target_date not in b.index:
        # 指定日期无基准数据时，回退到基准的最后交易日（并给出提示）
        target_date = b.index[-1]
        print(f"[提示] {target_date} 无基准(000300)数据，改用基准最新交易日 {target_date}")

    close_val = float(b.loc[target_date, 'close'])
    ma_val = float(ma60.loc[target_date])
    is_bull = close_val >= ma_val
    return ('牛' if is_bull else '熊'), close_val, ma_val


def _iter_stock_frames(conn):
    """逐只读取 60 开头股票的日线，避免一次性把全市场数据读入内存。"""
    codes = [row[0] for row in conn.execute(
        "SELECT DISTINCT stock_code FROM stock_daily "
        "WHERE stock_code LIKE '60%' ORDER BY stock_code"
    )]
    for code in codes:
        df = pd.read_sql_query(
            "SELECT stock_code, date, open, high, low, close FROM stock_daily "
            "WHERE stock_code = ? ORDER BY date",
            conn, params=(code,),
        )
        yield code, df.reset_index(drop=True)


def scan_candidates(target, frames, name_map, total=0,
                    progress=None, is_cancelled=None):
    """逐只扫描目标交易日满足入场条件的股票，返回候选列表（按乖离率升序）。"""
    rows = []
    total_valid = 0
    five_ok = 0
    streak_ok = 0

    for idx, (code, g) in enumerate(frames, 1):
        if is_cancelled and is_cancelled():
            raise TaskCancelled()
        if progress and total and (idx % 20 == 0 or idx == total):
            progress(idx, total, f'扫描个股 {idx}/{total}')

        # 定位 target 在个股日线中的位置；停牌/未上市（当日无数据）跳过
        date_list = g['date'].tolist()
        if target not in date_list:
            continue
        pos = date_list.index(target)

        info = compute_signals(g)
        if info is None:
            continue
        total_valid += 1

        all5 = bool(info['all5'][pos])
        if not all5:
            continue
        five_ok += 1

        streak = int(info['streak'][pos])
        if streak < N_MIN:
            continue
        streak_ok += 1

        close = float(info['closes'][pos])
        ma20 = float(info['ma20'][pos])
        bias = close / ma20 - 1.0
        if bias > BIAS_MAX:
            continue

        # ATR 统一走 stock_atr 缓存（全历史口径，与持仓止损一致）
        atr = get_atr(code, target)
        if atr is None:
            continue
        high = float(info['highs'][pos])
        stop = high - ATR_MULT * atr

        rows.append({
            'code': code,
            'name': name_map.get(code, code),
            'close': close,
            'bias': bias,
            'streak': streak,
            'atr': atr,
            'stop': stop,
        })

    rows.sort(key=lambda r: r['bias'])  # 低乖离（不追涨）优先
    return rows, total_valid, five_ok, streak_ok


def run_daily_target(target_date=None, log=None, progress=None,
                     is_cancelled=None):
    """执行每日策略，返回结构化结果 dict（供 CLI 打印与 GUI/Web 展示复用）。

    Args:
        target_date: 基准日期（YYYY-MM-DD），None 表示数据库最新交易日。
        log: 可选的日志回调。
        progress: 可选的进度回调 (current, total, message)。
        is_cancelled: 可选的取消检查回调。

    Returns:
        dict，含 benchmark 择时、各阶段计数与候选列表：
            target / date_min / date_max / regime / bench_close / bench_ma /
            total_stocks / total_valid / five_ok / streak_ok / candidates
    """
    log = log or (lambda _message: None)
    progress = progress or (lambda _current, _total, _message: None)

    name_map = load_name_map()
    bench = load_benchmark(BENCH_CODE)

    conn = connect_db(DB_PATH)
    try:
        date_min, date_max = conn.execute(
            "SELECT MIN(date), MAX(date) FROM stock_daily "
            "WHERE stock_code LIKE '60%'"
        ).fetchone()
        total_stocks = conn.execute(
            "SELECT COUNT(DISTINCT stock_code) FROM stock_daily "
            "WHERE stock_code LIKE '60%'"
        ).fetchone()[0] or 0
        target = target_date or date_max

        if not date_max:
            return {
                'target': target,
                'date_min': None,
                'date_max': None,
                'regime': '?',
                'bench_close': None,
                'bench_ma': None,
                'error': '数据库中没有 60 开头的股票日线数据，请先运行「提取股票数据」',
                'total_stocks': 0,
                'total_valid': 0,
                'five_ok': 0,
                'streak_ok': 0,
                'candidates': [],
            }

        # 基准指数（000300）尚未入库时给出明确提示，避免后续对空 DataFrame 取 [-1] 崩溃
        if bench is None or bench.empty:
            return {
                'target': target,
                'date_min': date_min,
                'date_max': date_max,
                'regime': '?',
                'bench_close': None,
                'bench_ma': None,
                'error': '数据库无 000300（沪深300指数）数据，请先运行「提取股票数据」',
                'total_stocks': total_stocks,
                'total_valid': 0,
                'five_ok': 0,
                'streak_ok': 0,
                'candidates': [],
            }

        regime, bench_close, bench_ma = market_regime(bench, target)

        rows = []
        total_valid = five_ok = streak_ok = 0
        # 熊市直接空仓，不扫描个股，避免无谓的全量指标重算
        if regime == '牛':
            log(f'开始扫描 {total_stocks} 只个股...')
            rows, total_valid, five_ok, streak_ok = scan_candidates(
                target, _iter_stock_frames(conn), name_map,
                total=total_stocks, progress=progress,
                is_cancelled=is_cancelled,
            )
    finally:
        conn.close()

    return {
        'target': target,
        'date_min': date_min,
        'date_max': date_max,
        'regime': regime,
        'bench_close': bench_close,
        'bench_ma': bench_ma,
        'total_stocks': total_stocks,
        'total_valid': total_valid,
        'five_ok': five_ok,
        'streak_ok': streak_ok,
        'candidates': rows,
    }


def main():
    parser = argparse.ArgumentParser(description='每日选股：沪深300>SMA60牛市 + 五指标合力 + 连续牛势>=10日 + 乖离<=3%')
    parser.add_argument('--date', type=str, default=None, help='基准日期（YYYY-MM-DD，默认数据库最新交易日）')
    args = parser.parse_args()

    r = run_daily_target(args.date)
    if r.get('error'):
        print('=' * 96)
        print('每日选股（沪深300>SMA60牛市 + 五指标合力 + 连续牛势>=10日 + 乖离<=3%）')
        print('=' * 96)
        print(f"错误：{r['error']}")
        print('=' * 96)
        return

    regime = r['regime']

    print('=' * 96)
    print('每日选股（沪深300>SMA60牛市 + 五指标合力 + 连续牛势>=10日 + 乖离<=3%）')
    print('=' * 96)
    print(f"基准日期   : {r['target']}   股票数据范围: {r['date_min']} ~ {r['date_max']}")
    print(f"沪深300    : 收盘 {r['bench_close']:.2f} / SMA60 {r['bench_ma']:.2f} → {regime}市")
    print(f"股票总数   : 60开头 {r['total_stocks']} 只")

    if regime != '牛':
        print('-' * 96)
        print('市场状态为熊市（沪深300收盘 < 60日均线），本策略空仓，不开新仓。')
        print('=' * 96)
        return

    rows = r['candidates']
    print(f"可计算指标 : {r['total_valid']} 只   五指标合力: {r['five_ok']} 只   "
          f"连续牛势>=10日: {r['streak_ok']} 只   最终入选: {len(rows)} 只")

    print('-' * 96)
    if not rows:
        print('当日无满足入场条件的股票。')
    else:
        header = (f"{'代码':<8}{'名称':<12}{'收盘':>9}{'乖离率':>9}"
                  f"{'连续牛势':>9}{'ATR14':>9}{'建议止损位':>12}")
        print(header)
        print('-' * 96)
        for row in rows:
            print(f"{row['code']:<8}{row['name']:<12}{row['close']:>9.2f}{row['bias'] * 100:>8.2f}%"
                  f"{row['streak']:>9}{row['atr']:>9.2f}{row['stop']:>12.2f}")
    print('-' * 96)
    print(f"注：出场规则为 ATR(14)×3 移动止损；建议止损位 = 今日最高 − 3×ATR14（入场日初始止损）。")
    print('=' * 96)


if __name__ == '__main__':
    main()