#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ATR 移动止损乘数对比（入场：五指标合力 + 连续牛势>=15日 + 乖离<=3%）

出场：收盘跌破「最高价 - mult×ATR(14)」移动止损线 → 当日收盘卖出。
对比 mult = 2 / 2.5 / 3 / 4 的胜率、平均收益、中位收益与最差单笔。

使用方法：
    python backtest_atr_mult.py
"""

from backtest_five_indicator import load_ohlc, compute_signals, run_atr
from backtest_combo_exit import apply_entry

N_MIN = 15
MULTS = [2.0, 2.5, 3.0, 4.0]


def main():
    date_min, date_max, groups = load_ohlc()

    agg = {m: [] for m in MULTS}
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_entry(info)
        for m in MULTS:
            rets, _ = run_atr(finfo, N_MIN, m)
            agg[m].extend(rets)

    print('=' * 92)
    print('ATR 移动止损乘数对比（入场：五指标合力 + 连续牛势>=15日 + 乖离<=3%）')
    print('=' * 92)
    print(f"股票数量(60开头): {len(groups)}   数据日期范围: {date_min} ~ {date_max}")
    print()
    print(f"{'ATR乘数':<10}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}{'最差单笔':>11}")
    print('-' * 92)
    for m in MULTS:
        rets = agg[m]
        n = len(rets)
        if n == 0:
            print(f"{m:<10}{0:>10}{'--':>9}{'--':>11}{'--':>11}{'--':>11}")
            continue
        win = sum(1 for r in rets if r > 0) / n * 100
        avg = sum(rets) / n * 100
        srt = sorted(rets)
        med = srt[n // 2] * 100 if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2 * 100
        worst = srt[0] * 100
        print(f"×{m:<9}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%{worst:>+10.1f}%")
    print('-' * 92)
    print('注：最差单笔=该乘数下所有交易中最差的一笔收益')
    print('=' * 92)


if __name__ == '__main__':
    main()