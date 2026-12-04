#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
组合出场回测：入场 = 五指标合力 + Vegas 连续牛势>=15日 + 乖离<=3%

四种出场横向对比（同一入场）：
    - MA20      : 收盘价首次跌破20日均线 → 次日收盘卖出
    - AMA       : 收盘价首次跌破 AMA → 次日收盘卖出
    - ATR×3     : 收盘跌破「最高价 - 3×ATR」移动止损线 → 当日收盘卖出（让利润奔跑）
    - 组合(AMA+ATR) : 止损位取「AMA」与「最高价-3×ATR」中较高者，收盘跌破即当日卖出
                      —— 强势时 ATR 追踪最高价让利润奔跑，震荡时 AMA 兜底止损

使用方法：
    python backtest_combo_exit.py
"""

import math

from backtest_five_indicator import (
    load_ohlc, compute_signals, run_streak, run_ama, run_atr,
    ATR_MULT,
)

N_MIN = 15
BIAS_MAX = 0.03


def bias_ok(info):
    """乖离(close/MA20-1) <= 3% 的入场质量过滤。"""
    return (info['closes'] / info['ma20'] - 1.0) <= BIAS_MAX


def apply_entry(info):
    """把「连续牛势>=15日 + 乖离<=3%」写回 all5，返回新 info。"""
    masked = dict(info)
    masked['all5'] = info['all5'] & bias_ok(info)
    return masked


def run_combo(info, n_min, atr_mult=ATR_MULT):
    """组合出场：止损位 = max(AMA, 最高价 - atr_mult×ATR)，收盘跌破当日卖出。"""
    closes = info['closes']
    highs = info['highs']
    atr = info['atr']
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
            highest = highs[entry]
            exit_idx = None
            for j in range(entry + 1, n):
                if not math.isnan(highs[j]) and highs[j] > highest:
                    highest = highs[j]
                a = atr[j]
                if math.isnan(a):
                    continue
                stop = highest - atr_mult * a
                am = ama[j]
                if not math.isnan(am) and am > stop:
                    stop = am
                if closes[j] < stop:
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


def main():
    date_min, date_max, groups = load_ohlc()

    exits = [
        ('MA20', run_streak),
        ('AMA', run_ama),
        ('ATR×3', run_atr),
        ('组合(AMA+ATR)', run_combo),
    ]
    agg = {name: [] for name, _ in exits}

    for code, g in groups.items():
        info = compute_signals(g)
        if info is None:
            continue
        finfo = apply_entry(info)
        for name, fn in exits:
            rets, _ = fn(finfo, N_MIN)
            agg[name].extend(rets)

    print('=' * 92)
    print('组合出场回测（入场：五指标合力 + 连续牛势>=15日 + 乖离<=3%）')
    print('=' * 92)
    print(f"股票数量(60开头): {len(groups)}   数据日期范围: {date_min} ~ {date_max}")
    print()
    print(f"{'出场方式':<16}{'交易笔数':>10}{'胜率':>9}{'平均收益':>11}{'中位收益':>11}")
    print('-' * 92)
    for name, _ in exits:
        rets = agg[name]
        n = len(rets)
        if n == 0:
            print(f"{name:<16}{0:>10}{'--':>9}{'--':>11}{'--':>11}")
            continue
        win = sum(1 for r in rets if r > 0) / n * 100
        avg = sum(rets) / n * 100
        srt = sorted(rets)
        med = srt[n // 2] * 100 if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2 * 100
        print(f"{name:<16}{n:>10}{win:>8.1f}%{avg:>+10.1f}%{med:>+10.1f}%")
    print('-' * 92)
    print('注：AMA=Kaufman(10/2/30)；ATR=ATR(14)')
    print('=' * 92)


if __name__ == '__main__':
    main()