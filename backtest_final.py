#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最终回测对比：SMA200 牛市过滤下，Vegas 连续牛势 5/10/15 日入场效果

策略：
    市场过滤 : 沪深300收盘 >= 200 日均线（SMA200）才允许入场（熊市空仓）
    入场     : 五指标合力 + 乖离 <= 3% + Vegas 连续牛势 >= N 日（N = 5/10/15）
    出场     : ATR(14)×3 移动止损（收盘跌破「最高价 - 3×ATR」当日卖出）

使用方法：
    python backtest_final.py
"""

from backtest_five_indicator import load_ohlc, compute_signals
from backtest_combo_exit import apply_entry
from backtest_regime import run_atr_dated, load_benchmark, build_regime, stats

BENCH_CODE = '000300'
ATR_MULT = 3.0
STREAKS = [5, 10, 15]


def main():
    bench = load_benchmark(BENCH_CODE)
    reg = build_regime(bench)
    date_min, date_max, groups = load_ohlc()

    agg = {n: [] for n in STREAKS}
    skipped_bear = 0
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_entry(info)  # 已叠加乖离<=3%
        dates = g['date'].tolist()
        for n in STREAKS:
            for d, r in run_atr_dated(finfo, dates, n, ATR_MULT):
                if reg.get(d) == 'bull':
                    agg[n].append(r)
                else:
                    skipped_bear += 1

    print('=' * 88)
    print('最终回测：SMA200 牛市过滤下，Vegas 连续牛势 5/10/15 日入场对比')
    print('=' * 88)
    print("策略：五指标合力 + 乖离<=3% + 连续牛势>=N日 → ATR(14)×3 移动止损")
    print(f"市场过滤：{BENCH_CODE} 沪深300 >= 200日均线才入场（熊市空仓）")
    print(f"数据范围: {date_min} ~ {date_max}   股票数量(60开头): {len(groups)}")
    print()

    print(f"{'连续牛势':<10}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 88)
    for n in STREAKS:
        rets = agg[n]
        s = stats(rets)
        if s is None:
            print(f">={n}日{'':<6}{0:>10}{'--':>9}{'--':>11}{'--':>11}")
            continue
        cnt, win, avg, med = s
        print(f">={n}日{'':<6}{cnt:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")
    print('-' * 88)
    print(f"注：因熊市被滤除而跳过的信号共 {skipped_bear} 次（3 个 N 累加、含重复计数）")
    print('=' * 88)


if __name__ == '__main__':
    main()