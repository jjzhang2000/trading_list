#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
「均线之间」区间回测：沪深300 收盘介于 SMA60 与 SMA200 之间时的策略胜率与盈亏

入场（不变）：
    五指标合力 + 乖离 <= 3% + Vegas 连续牛势 >= 10 日

出场（不变）：
    ATR(14) × 3 移动止损（收盘跌破「最高价 - 3×ATR」当日卖出）

市场区间定义（每条交易按入场日归入）：
    沪深300(000300) 收盘 c 相对其 60 日 / 200 日均线：
        c 介于 SMA60 与 SMA200 之间（lower < c < upper）  → 「中间」（本脚本统计对象）
        c >= upper                                       → 「上方」（近牛市）
        c <= lower                                       → 「下方」（近熊市）

使用方法：
    python backtest_sma_between.py
"""

from collections import Counter

import pandas as pd

from backtest_five_indicator import load_ohlc, compute_signals
from backtest_regime import load_benchmark, run_atr_dated, stats

BENCH_CODE = '000300'
N_MIN = 10
BIAS_MAX = 0.03
ATR_MULT = 3.0


def apply_bias(info, bias_max=BIAS_MAX):
    """把「乖离 <= bias_max」合并进入场信号（all5 &= 乖离通过）。"""
    finfo = dict(info)
    closes = info['closes']
    ma20 = info['ma20']
    bias = closes / ma20 - 1.0
    finfo['all5'] = info['all5'] & (bias <= bias_max)
    return finfo


def build_between_regime(bench):
    """按 SMA60 / SMA200 把每个交易日划分为 'above' / 'between' / 'below'。"""
    sma60 = bench['close'].rolling(60).mean()
    sma200 = bench['close'].rolling(200).mean()
    reg = {}
    for d, c, m60, m200 in zip(bench['date'], bench['close'], sma60, sma200):
        if pd.isna(m60) or pd.isna(m200):
            continue
        lower, upper = (m60, m200) if m60 <= m200 else (m200, m60)
        if lower < c < upper:
            reg[d] = 'between'
        elif c >= upper:
            reg[d] = 'above'
        else:
            reg[d] = 'below'
    return reg


def main():
    bench = load_benchmark(BENCH_CODE)
    reg = build_between_regime(bench)
    day_cnt = Counter(reg.values())
    between_days = day_cnt.get('between', 0)

    date_min, date_max, groups = load_ohlc()

    rets = []
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_bias(info, BIAS_MAX)
        dates = g['date'].tolist()
        for d, r in run_atr_dated(finfo, dates, N_MIN, ATR_MULT):
            if reg.get(d) == 'between':
                rets.append(r)

    print('=' * 86)
    print('「均线之间」区间回测（沪深300 收盘介于 SMA60 与 SMA200 之间）')
    print('=' * 86)
    print(f"入场：五指标合力 + 乖离<={BIAS_MAX * 100:g}% + Vegas 连续牛势>={N_MIN} 日")
    print(f"出场：ATR(14)×{ATR_MULT:g} 移动止损")
    print(f"基准：{BENCH_CODE} 沪深300ETF")
    print(f"股票数量(60开头): {len(groups)}   数据范围: {date_min} ~ {date_max}")
    print(f"基准交易日分区：中间 {between_days} 天 / 上方 {day_cnt.get('above', 0)} 天 / "
          f"下方 {day_cnt.get('below', 0)} 天")
    print()

    s = stats(rets)
    print(f"{'市场区间':<12}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 86)
    if s is None:
        print(f"{'SMA60~200间':<12}{0:>10}{'--':>9}{'--':>11}{'--':>11}")
    else:
        n, win, avg, med = s
        print(f"{'SMA60~200间':<12}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")
    print('-' * 86)
    print('=' * 86)


if __name__ == '__main__':
    main()