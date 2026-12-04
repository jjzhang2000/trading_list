#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
熊市期间策略回测（仅统计熊市入场日的交易）

入场（仅熊市阶段才允许开仓）：
    五指标合力 + 乖离 <= 3%（close/MA20 - 1）+ Vegas 连续牛势 >= 5 日

出场：
    固定百分比止盈 / 止损：持有期间收盘价触及「入场价 × (1+TP)」止盈、
    或触及「入场价 × (1-SL)」止损，以对应阈值价成交（收益 +TP / -SL）。

市场状态定义：
    基准 000300（沪深300指数）收盘 < 其 200 日均线（SMA200）→ 熊市
    每笔交易按其「入场日」的市场状态归入熊市，只统计熊市样本。

使用方法：
    python backtest_bear_strategy.py
"""

from backtest_five_indicator import load_ohlc, compute_signals
from backtest_regime import load_benchmark, build_regime, stats

BENCH_CODE = '000300'
N_MIN = 5
BIAS_MAX = 0.03
TP = 0.20
SL = 0.10


def apply_bias(info, bias_max=BIAS_MAX):
    """把「乖离 <= bias_max」合并进入场信号（all5 &= 乖离通过），返回新 dict。"""
    finfo = dict(info)
    closes = info['closes']
    ma20 = info['ma20']
    bias = closes / ma20 - 1.0
    bias_ok = bias <= bias_max  # ma20 为 NaN 处自然为 False
    finfo['all5'] = info['all5'] & bias_ok
    return finfo


def run_tp_sl_dated(info, dates, n_min, tp=TP, sl=SL):
    """固定百分比止盈/止损出场，返回 [(入场日期, 收益), ...]。

    - 收盘价触及入场价×(1+tp) → 止盈，收益 +tp
    - 收盘价触及入场价×(1-sl) → 止损，收益 -sl
    - 数据末尾仍未平仓 → 不计收益（与前序口径一致）
    """
    closes = info['closes']
    all5 = info['all5']
    streak = info['streak']
    n = len(closes)

    trades = []
    i = info['warmup']
    while i < n:
        if all5[i] and streak[i] >= n_min:
            entry = i
            entry_price = closes[entry]
            upper = entry_price * (1 + tp)
            lower = entry_price * (1 - sl)
            exit_idx = None
            ret = 0.0
            for j in range(entry + 1, n):
                c = closes[j]
                if c <= lower:
                    exit_idx = j
                    ret = -sl
                    break
                if c >= upper:
                    exit_idx = j
                    ret = tp
                    break
            if exit_idx is None:
                break
            trades.append((dates[entry], ret))
            i = exit_idx + 1
        else:
            i += 1
    return trades


def main():
    bench = load_benchmark(BENCH_CODE)
    reg = build_regime(bench)
    bear_days = sum(1 for v in reg.values() if v == 'bear')
    bull_days = sum(1 for v in reg.values() if v == 'bull')

    date_min, date_max, groups = load_ohlc()

    rets = []
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_bias(info, BIAS_MAX)
        dates = g['date'].tolist()
        for d, r in run_tp_sl_dated(finfo, dates, N_MIN, TP, SL):
            if reg.get(d) == 'bear':
                rets.append(r)

    print('=' * 86)
    print('熊市期间回测（仅统计熊市入场日的交易）')
    print('=' * 86)
    print(f"入场：五指标合力 + 乖离<={BIAS_MAX * 100:g}% + Vegas 连续牛势>={N_MIN} 日")
    print(f"出场：止盈 +{TP * 100:g}% / 止损 -{SL * 100:g}%（收盘价触价成交）")
    print(f"基准：{BENCH_CODE} 沪深300指数，熊市 = 收盘 < 200日均线")
    print(f"股票数量(60开头): {len(groups)}   数据范围: {date_min} ~ {date_max}")
    print(f"基准交易日：熊市 {bear_days} 天 / 牛市 {bull_days} 天")
    print()
    print(f"{'出场方式':<20}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 86)

    name = f'止盈+{TP * 100:g}%/-{SL * 100:g}%'
    s = stats(rets)
    if s is None:
        print(f"{name:<20}{0:>10}{'--':>9}{'--':>11}{'--':>11}")
    else:
        n, win, avg, med = s
        print(f"{name:<20}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")

    print('-' * 86)
    print('=' * 86)


if __name__ == '__main__':
    main()