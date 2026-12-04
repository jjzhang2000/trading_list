#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
What-if 回测分析（基于历史交易流水）

对同一批历史买卖轮次，改变「买入时点」，重算整体胜率与盈亏，
回答诸如「如果提前 N 个交易日买入会怎样」的问题。

核心方法：
    - 复用 analyze_trades 的 FIFO 配对，得到每笔平仓轮次（买入日/价、卖出日/价、数量）。
    - 保持卖出日与卖出价不变，仅将「买入成交价」替换为目标交易日的收盘价，
      重算持有收益与盈亏，从而分离出「买入时点」这一单一变量。
    - 偏移为负表示提前买入（-1 = 提前 1 个交易日），正表示延后买入。

口径说明：
    - 实际口径：真实成交价（trade_price）。
    - 回测口径：以「买入日偏移 days 个交易日」当天的前复权收盘价作为买入价。
    - 仅对能找到对应收盘价、且新买入日不晚于卖出日的轮次做可比比较。

使用方法：
    python backtest_trades.py [-d DAYS] [--sweep]

输出：
    - 控制台打印指定偏移的对比报告（默认 -1，即提前 1 天）
    - 可选 --sweep 扫描 -5 ~ +5 交易日的最优买入时点
"""

import argparse
import os
import bisect

import pandas as pd

from analyze_trades import (
    DB_PATH,
    load_trade_events,
    load_name_map,
    load_price_series,
    match_round_trips,
    enrich_trip,
)

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')


# --------------------------------------------------------------------------- #
# 数据准备
# --------------------------------------------------------------------------- #
def _idx_le(dates, target: str) -> int:
    """返回 dates 中最后一个 <= target 的下标（异常时返回 -1）。"""
    return bisect.bisect_right(dates, target) - 1


def build_lots() -> pd.DataFrame:
    """配对轮次并补齐指标，返回轮次 DataFrame（含名称）。"""
    events = load_trade_events()
    name_map = load_name_map()
    codes = sorted({ev[1] for ev in events})
    series = load_price_series(DB_PATH, codes)

    trips, _over_sell = match_round_trips(events)
    for trip in trips:
        if not trip['is_bonus']:
            enrich_trip(trip, series.get(trip['code']))

    df = pd.DataFrame(trips)
    df['name'] = df['code'].map(name_map).fillna(df['code'])
    return df, series


# --------------------------------------------------------------------------- #
# 偏移回测
# --------------------------------------------------------------------------- #
def shift_entry(df: pd.DataFrame, series: dict, days: int) -> pd.DataFrame:
    """对每笔平仓轮次，用「买入日偏移 days 个交易日的收盘价」重算收益/盈亏。

    Returns:
        仅含可比轮次的 DataFrame，字段：
        actual_ret / actual_pnl（实际成交价口径）
        alt_ret / alt_pnl（偏移后收盘价口径）
        code, name, buy_date, sell_date
    """
    rows = []
    for _, r in df.iterrows():
        if r['is_bonus'] or r['ret_pct'] is None:
            continue
        s = series.get(r['code'])
        if not s:
            continue
        dates, closes = s['dates'], s['closes']
        buy_idx = _idx_le(dates, r['buy_date'])
        sell_idx = _idx_le(dates, r['sell_date'])
        if buy_idx < 0 or sell_idx < 0:
            continue

        alt_idx = buy_idx + days
        if alt_idx < 0 or alt_idx >= len(closes):
            continue
        if alt_idx > sell_idx:  # 新买入日不得晚于卖出日
            continue

        entry = float(closes[alt_idx])
        if entry <= 0:
            continue

        sell_price = float(r['sell_price'])
        qty = int(r['qty'])
        rows.append({
            'code': r['code'],
            'name': r['name'],
            'buy_date': r['buy_date'],
            'sell_date': r['sell_date'],
            'actual_ret': float(r['ret_pct']),
            'actual_pnl': float(r['pnl']),
            'alt_ret': (sell_price / entry - 1) * 100,
            'alt_pnl': (sell_price - entry) * qty,
        })
    return pd.DataFrame(rows)


def summarize(comp: pd.DataFrame):
    """汇总一组可比轮次的胜率 / 总盈亏 / 平均收益，返回 dict。"""
    if comp.empty:
        return {'n': 0, 'win': 0.0, 'pnl': 0.0, 'avg_ret': 0.0, 'med_ret': 0.0}
    return {
        'n': len(comp),
        'win': (comp['actual_ret'] > 0).mean() * 100,
        'pnl': comp['actual_pnl'].sum(),
        'avg_ret': comp['actual_ret'].mean(),
        'med_ret': comp['actual_ret'].median(),
    }


def _money(v) -> str:
    return f"{v:+,.0f}"


def print_shift_report(df: pd.DataFrame, series: dict, days: int):
    """打印「偏移 days 个交易日买入」的对比报告。"""
    comp = shift_entry(df, series, days)
    if comp.empty:
        print("无可比轮次（样本为空）。")
        return

    base = summarize(comp)
    alt_win = (comp['alt_ret'] > 0).mean() * 100
    alt_pnl = comp['alt_pnl'].sum()
    alt_avg = comp['alt_ret'].mean()
    alt_med = comp['alt_ret'].median()

    improved = int((comp['alt_pnl'] > comp['actual_pnl']).sum())
    worsened = int((comp['alt_pnl'] < comp['actual_pnl']).sum())
    same = int((comp['alt_pnl'] == comp['actual_pnl']).sum())

    label = f"提前 {abs(days)} 个交易日买入" if days < 0 else \
            (f"延后 {days} 个交易日买入" if days > 0 else "同交易日收盘买入")

    print('=' * 74)
    print(f"What-if 回测：{label}")
    print('=' * 74)
    print(f"口径：卖出日/价不变，买入价替换为目标交易日收盘价；可比轮次 {base['n']} 笔")
    print()
    print(f"{'':<16}{'胜率':>10}{'总盈亏(元)':>16}{'平均收益':>12}{'中位收益':>12}")
    print('-' * 74)
    print(f"{'实际成交价':<16}{base['win']:>9.1f}%{_money(base['pnl']):>16}{base['avg_ret']:>+11.1f}%{base['med_ret']:>+11.1f}%")
    print(f"{'回测(偏移后)':<16}{alt_win:>9.1f}%{_money(alt_pnl):>16}{alt_avg:>+11.1f}%{alt_med:>+11.1f}%")
    print('-' * 74)
    d_win = alt_win - base['win']
    d_pnl = alt_pnl - base['pnl']
    d_avg = alt_avg - base['avg_ret']
    print(f"{'变化':<16}{d_win:>+9.1f}pp{_money(d_pnl):>16}{d_avg:>+11.1f}pp")
    print()
    print(f"盈亏改善 / 恶化 / 不变 的轮次：{improved} / {worsened} / {same} 笔")
    print('=' * 74)


def sweep(df: pd.DataFrame, series: dict, lo: int = -5, hi: int = 5):
    """扫描不同交易日偏移下的胜率与总盈亏，寻找最优买入时点。"""
    print('=' * 74)
    print("买入时点扫描（相对实际买入日的交易日偏移，负=提前）")
    print('=' * 74)
    print(f"{'偏移(天)':<10}{'样本':>8}{'胜率':>10}{'总盈亏(元)':>16}")
    print('-' * 74)
    for days in range(lo, hi + 1):
        comp = shift_entry(df, series, days)
        if comp.empty:
            print(f"{days:>+8}{'-':>8}{'-':>10}{'-':>16}")
            continue
        win = (comp['alt_ret'] > 0).mean() * 100
        pnl = comp['alt_pnl'].sum()
        print(f"{days:>+8}{len(comp):>8}{win:>9.1f}%{_money(pnl):>16}")
    print('=' * 74)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    parser = argparse.ArgumentParser(description='What-if 回测分析')
    parser.add_argument('-d', '--days', type=int, default=-1,
                        help='交易日偏移（负=提前买入，默认 -1）')
    parser.add_argument('--sweep', action='store_true',
                        help='扫描 -5 ~ +5 交易日的最优买入时点')
    args = parser.parse_args()

    df, series = build_lots()
    print_shift_report(df, series, args.days)
    if args.sweep:
        sweep(df, series)


if __name__ == '__main__':
    main()