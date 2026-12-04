#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
牛熊标准对比：SMA200 vs EMA144 对策略效果的影响

策略：
    入场 = 五指标合力 + Vegas 连续牛势 >= 15 日 + 乖离 <= 3%
    出场 = ATR(14)×3 移动止损
基准 = 000300 沪深300指数。

牛熊标准（两种）：
    - SMA200 : 基准收盘 >= 其 200 日简单均线 视为牛市
    - EMA144 : 基准收盘 >= 其 144 日指数均线 视为牛市

对同一批策略交易，分别按两种标准划分牛/熊，对比「只做牛市」的策略表现差异。

使用方法：
    python backtest_regime_compare.py
"""

import pandas as pd

from backtest_five_indicator import load_ohlc, compute_signals
from backtest_combo_exit import apply_entry
from backtest_regime import run_atr_dated, load_benchmark, stats

BENCH_CODE = '000300'
N_MIN = 15
ATR_MULT = 3.0


def regime_map(bench, kind):
    """按 SMA200 或 EMA144 划分牛熊，返回 {date: 'bull'|'bear'}。"""
    c = bench['close']
    line = c.rolling(200).mean() if kind == 'SMA200' else c.ewm(span=144, adjust=False).mean()
    reg = {}
    for d, cl, ln in zip(bench['date'], c, line):
        if pd.notna(ln):
            reg[d] = 'bull' if cl >= ln else 'bear'
    return reg


def main():
    bench = load_benchmark(BENCH_CODE)
    date_min, date_max, groups = load_ohlc()

    # 策略全部交易（无条件），(入场日期, 收益)
    all_trades = []
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_entry(info)
        all_trades.extend(run_atr_dated(finfo, g['date'].tolist(), N_MIN, ATR_MULT))

    kinds = ['SMA200', 'EMA144']
    regs = {k: regime_map(bench, k) for k in kinds}

    print('=' * 96)
    print('牛熊标准对比：SMA200 vs EMA144（策略：五指标+连续牛势15日+乖离<=3% → ATR×3）')
    print('=' * 96)
    print(f"基准：{BENCH_CODE} 沪深300指数   数据范围: {date_min} ~ {date_max}")
    print()

    print('【牛市交易日占比】')
    print(f"{'标准':<10}{'牛市天数':>10}{'总交易日':>10}{'牛势占比':>10}")
    for k in kinds:
        reg = regs[k]
        bulls = sum(1 for v in reg.values() if v == 'bull')
        total = len(reg)
        print(f"{k:<10}{bulls:>10}{total:>10}{bulls / total * 100:>9.1f}%")
    print()

    print('【策略表现按牛熊分拆】')
    print(f"{'标准':<10}{'市场状态':<10}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 96)

    # 无择时基线
    s = stats([r for _, r in all_trades])
    if s:
        n, win, avg, med = s
        print(f"{'无择时':<10}{'全部':<10}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")

    for k in kinds:
        reg = regs[k]
        for state in ['bull', 'bear']:
            rets = [r for d, r in all_trades if reg.get(d, 'unknown') == state]
            s = stats(rets)
            if s is None:
                continue
            n, win, avg, med = s
            label = '牛市' if state == 'bull' else '熊市'
            print(f"{k:<10}{label:<10}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")
    print('-' * 96)
    print('=' * 96)


if __name__ == '__main__':
    main()