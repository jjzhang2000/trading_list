#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
买入时点归因：距 Vegas 转牛日第几个交易日

分析每笔平仓买入发生在「Vegas 通道转入牛势（多头排列成立）之后的第几个交易日」，
并分别统计盈利组与亏损组的平均转牛后天数，判断是否「转牛越久越晚买、越吃亏」。

方法：
    - 复用 analyze_trades 的 FIFO 配对，得到每笔平仓轮次的买入日与持有收益（ret_pct）。
    - 对每只股票，用 tech.vegas.calculate_vegas 计算逐日 trend_direction
      （1=多头，-1=空头，0=震荡，多头排列定义同筛选逻辑）。
    - 对每笔「买入当日处于多头」的买入，向前回溯当前多头连续段的起点，
      该起点即「转牛日」，转牛后天数 = 买入日 - 转牛日（交易日）。
    - 买入当日非多头（转牛前或转牛已结束）的买入单列，不计入转牛天数，仅报告笔数与胜率。

口径：
    - 「转牛」= 多头排列（close > EMA12 > EMA144，数据充足时再加 EMA576）成立的首个交易日，
      即当前多头连续段的第一天。
    - 天数按交易日计。

使用方法：
    python vegas_timing.py
"""

import bisect

import pandas as pd

from analyze_trades import (
    DB_PATH,
    load_trade_events,
    load_name_map,
    load_price_series,
    match_round_trips,
)
from tech.vegas import calculate_vegas


# --------------------------------------------------------------------------- #
# 数据准备
# --------------------------------------------------------------------------- #
def _idx_le(dates, target: str) -> int:
    """返回 dates 中最后一个 <= target 的下标（异常时返回 -1）。"""
    return bisect.bisect_right(dates, target) - 1


def build_vegas_series(price_series: dict) -> dict:
    """为每只股票计算逐日 trend_direction，返回 {code: {'dates':..., 'trend':[...]}}。"""
    cache = {}
    for code, s in price_series.items():
        dates = s['dates']
        closes = s['closes']
        df = pd.DataFrame({'date': dates, 'close': closes})
        vegas = calculate_vegas(df)
        if vegas.empty:
            cache[code] = None
        else:
            cache[code] = {'dates': dates, 'trend': vegas['trend_direction'].tolist()}
    return cache


# --------------------------------------------------------------------------- #
# 转牛天数计算
# --------------------------------------------------------------------------- #
def compute_timing(df: pd.DataFrame, vegas_cache: dict):
    """为每笔平仓轮次计算「转牛后第几天」，返回记录列表与统计信息。"""
    records = []
    not_in_bull = 0
    insuff = 0

    for _, r in df.iterrows():
        if r['is_bonus'] or r['ret_pct'] is None:
            continue
        info = vegas_cache.get(r['code'])
        if info is None:
            insuff += 1
            continue
        dates = info['dates']
        trend = info['trend']
        buy_idx = _idx_le(dates, r['buy_date'])
        if buy_idx < 0 or buy_idx >= len(trend):
            insuff += 1
            continue

        is_bull = trend[buy_idx] == 1
        if not is_bull:
            not_in_bull += 1
            records.append({
                'code': r['code'], 'name': r['name'], 'buy_date': r['buy_date'],
                'ret_pct': r['ret_pct'], 'in_bull': False, 'days_since': None,
            })
            continue

        # 回溯当前多头连续段起点（即「转牛日」）
        start = buy_idx
        while start - 1 >= 0 and trend[start - 1] == 1:
            start -= 1
        days_since = buy_idx - start

        records.append({
            'code': r['code'], 'name': r['name'], 'buy_date': r['buy_date'],
            'ret_pct': r['ret_pct'], 'in_bull': True, 'days_since': days_since,
            'streak_start_at_0': start == 0,
        })

    return records, not_in_bull, insuff


# --------------------------------------------------------------------------- #
# 报表
# --------------------------------------------------------------------------- #
def _avg(series) -> str:
    if series.empty:
        return '--'
    return f"{series.mean():.1f}"


def print_report(records, not_in_bull, insuff):
    df = pd.DataFrame(records)
    in_bull = df[df['in_bull']].copy()
    win = in_bull[in_bull['ret_pct'] > 0]
    loss = in_bull[in_bull['ret_pct'] <= 0]

    print('=' * 72)
    print('买入时点归因：距 Vegas 转牛日第几个交易日')
    print('=' * 72)
    print(f"可比平仓轮次: {len(df)} 笔")
    print(f"  其中「买入当日已处于多头」: {len(in_bull)} 笔")
    print(f"  其中「买入当日非多头(转牛前/已结束)」: {not_in_bull} 笔")
    print(f"  数据不足无法计算: {insuff} 笔")
    print()
    print(f"{'':<22}{'样本':>6}{'平均转牛后天数':>14}{'中位数':>8}")
    print('-' * 72)
    print(f"{'买入日处多头(全体)':<22}{len(in_bull):>6}{_avg(in_bull['days_since']):>14}"
          f"{in_bull['days_since'].median():>8.1f}")
    print(f"{'  其中 盈利':<22}{len(win):>6}{_avg(win['days_since']):>14}"
          f"{win['days_since'].median():>8.1f}")
    print(f"{'  其中 亏损':<22}{len(loss):>6}{_avg(loss['days_since']):>14}"
          f"{loss['days_since'].median():>8.1f}")
    print('=' * 72)

    # 非多头买入的胜率，作为对照
    nb = df[~df['in_bull']]
    if not nb.empty:
        nb_win = (nb['ret_pct'] > 0).mean() * 100
        print(f"\n「买入当日非多头」的买入 {len(nb)} 笔，胜率 {nb_win:.1f}%（作为对照）")

    # 转牛后天数分档
    print("\n【转牛后天数分档 · 仅多头买入】")
    bins = [-1, 0, 5, 10, 15, 20, 25, 30, 35, 40, float('inf')]
    labels = ['第0天(转牛当日)', '1~5天', '6~10天', '11~15天', '16~20天',
              '21~25天', '26~30天', '31~35天', '36~40天', '40天以上']
    in_bull['bucket'] = pd.cut(in_bull['days_since'], bins=bins, labels=labels)
    print(f"{'转牛后':<16}{'笔数':>6}{'胜率':>9}{'平均持有收益':>12}")
    print('-' * 72)
    for label in labels:
        g = in_bull[in_bull['bucket'] == label]
        if g.empty:
            print(f"{label:<16}{0:>6}{'--':>9}{'--':>12}")
            continue
        win_rate = (g['ret_pct'] > 0).mean() * 100
        avg_ret = g['ret_pct'].mean()
        print(f"{label:<16}{len(g):>6}{win_rate:>8.1f}%{avg_ret:>+11.1f}%")
    print('=' * 72)


def main():
    events = load_trade_events()
    name_map = load_name_map()
    codes = sorted({ev[1] for ev in events})
    price_series = load_price_series(DB_PATH, codes)

    trips, _over_sell = match_round_trips(events)
    df = pd.DataFrame(trips)
    df['name'] = df['code'].map(name_map).fillna(df['code'])

    vegas_cache = build_vegas_series(price_series)
    records, not_in_bull, insuff = compute_timing(df, vegas_cache)
    if not records:
        print("没有可分析的平仓轮次。")
        return
    print_report(records, not_in_bull, insuff)


if __name__ == '__main__':
    main()