#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
入场质量压缩实验

基线：五指标合力 + Vegas 连续牛势 >= 15 日，出场 = 跌破 MA20 次日卖出。
在基线上叠加不同「入场质量过滤」，观察：信号压缩比例、胜率、平均收益、中位收益，
判断哪些过滤能「减少信号量的同时提升质量」。

可选过滤：
    - 乖离<=5% / 3% / 0%：买入时收盘价相对 MA20 的乖离率不超过阈值（反追涨）
    - 创20日新高：收盘价突破近20个交易日最高收盘（追强/突破型，作对照）
    - 带宽>20%：布林带开口率 > 20%（更强放量的突破）

使用方法：
    python backtest_entry_filters.py
"""

import pandas as pd

from backtest_five_indicator import load_ohlc, compute_signals, run_streak

N_MIN = 15


def bias_mask(closes, ma20, threshold):
    """乖离率 <= threshold（距20日线偏离不超过阈值），NaN 视为 False。"""
    return (closes / ma20 - 1.0) <= threshold


def breakout_mask(closes):
    """收盘价创近20日新高（突破型买点）。"""
    prev_max = pd.Series(closes).rolling(20).max().shift(1).to_numpy()
    return closes > prev_max


def run_filter(info, fn):
    """把过滤 fn(info) 生成的布尔掩码叠加到 all5 上，复用 run_streak 走完出场。"""
    if fn is None:
        return run_streak(info, N_MIN)
    filtered = dict(info)
    filtered['all5'] = info['all5'] & fn(info)
    return run_streak(filtered, N_MIN)


def main():
    date_min, date_max, groups = load_ohlc()

    filters = [
        ('基线(无过滤)', None),
        ('乖离<=5%', lambda i: bias_mask(i['closes'], i['ma20'], 0.05)),
        ('乖离<=3%', lambda i: bias_mask(i['closes'], i['ma20'], 0.03)),
        ('乖离<=0%(回踩均线)', lambda i: bias_mask(i['closes'], i['ma20'], 0.0)),
        ('创20日新高(追强)', lambda i: breakout_mask(i['closes'])),
        ('带宽>20%', lambda i: i['bandwidth'] > 20.0),
    ]

    agg = {name: [] for name, _ in filters}
    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        for name, fn in filters:
            rets, _ = run_filter(info, fn)
            agg[name].extend(rets)

    base_n = len(agg['基线(无过滤)'])

    def stats(rets):
        n = len(rets)
        if n == 0:
            return '--', '--', '--', '--'
        win = sum(1 for r in rets if r > 0) / n * 100
        avg = sum(rets) / n * 100
        srt = sorted(rets)
        med = srt[n // 2] * 100 if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2 * 100
        return n, win, avg, med

    print('=' * 100)
    print('入场质量压缩实验（基线：五指标合力 + 连续牛势>=15日，出场=跌破MA20次日卖）')
    print('=' * 100)
    print(f"股票数量(60开头): {len(groups)}   数据日期范围: {date_min} ~ {date_max}")
    print()
    print(f"{'过滤条件':<22}{'交易笔数':>10}{'占基线':>8}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 100)
    for name, _ in filters:
        rets = agg[name]
        n, win, avg, med = stats(rets)
        share = f"{n / base_n * 100:.1f}%" if isinstance(n, int) else '--'
        n_s = str(n) if isinstance(n, int) else '--'
        win_s = f"{win:.1f}%" if isinstance(win, float) else '--'
        avg_s = f"{avg:+.1f}%" if isinstance(avg, float) else '--'
        med_s = f"{med:+.1f}%" if isinstance(med, float) else '--'
        print(f"{name:<22}{n_s:>10}{share:>8}{win_s:>9}{avg_s:>11}{med_s:>11}")
    print('-' * 100)
    print("注：占基线=过滤后交易笔数/基线笔数，越小表示信号压缩越狠")
    print('=' * 100)


if __name__ == '__main__':
    main()