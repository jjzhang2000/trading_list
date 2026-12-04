#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
历史交易流水得失分析程序（追涨归因）

目的：
    分析历史证券买卖流水，量化「买入是否过于追涨、是否追在涨幅尾段」，
    以及由此带来的盈亏得失，作为对当前选股系统「追涨」倾向的复盘参考。

分析思路：
    1. 用 FIFO（先进先出）将同一账户下每只股票的「证券买入」与「证券卖出」
       配对成一次「轮次（lot）」，得到每笔买入的实际成交价、卖出价、持有交易日、
       已实现盈亏与持有收益率。红股入账按零成本并入持仓参与配对。
    2. 对每笔买入，结合 stock_daily（前复权日线）计算「追涨程度」：
         - pre_ret_20 / pre_ret_60：买入前 20 / 60 个交易日的累计涨幅
         - buy_position_pct：买入价在近 120 日收盘价中的分位（越高越接近近期高点）
    3. 对每笔买入，在持有区间内计算「是否追在尾段」：
         - peak_gain_pct：买入后最高收盘价相对买入日收盘的涨幅
         - peak_to_sell_dd：从买入后的最高点回落到卖出日收盘的幅度（负值 = 见顶回落）
         - peak_lag_days：买入后几个交易日见顶（越小越接近「买入即顶」）
    4. 汇总：按追涨程度分档对比各档胜率 / 平均收益 / 平均见顶回落；
       计算追涨程度与持有收益的相关系数；列出追尾亏损的典型几笔。

口径说明：
    - 盈亏与收益率：用真实成交价（trade_price）计算，反映真实得失。
    - 追涨/回落等形态指标：用前复权日线相对口径，衡量「涨幅 / 回落」的相对形态，
      不受个股间绝对价差影响。

使用方法：
    python analyze_trades.py

输出：
    - 控制台打印分析报告
    - 每笔轮次明细写入 logs/trade_analysis_YYYYMMDD_HHMMSS.csv
"""

import bisect
import os
import sqlite3
from collections import defaultdict, deque
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# 数据库路径（相对本文件所在目录）
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'stock_data.db')
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')

# 追涨分档边界（买入前 20 日累计涨幅，单位 %）
PRE_RET_BINS = [-float('inf'), 0, 10, 20, 40, float('inf')]
PRE_RET_LABELS = ['< 0%', '0~10%', '10~20%', '20~40%', '>= 40%']

# 买入价分位边界（%）
POSITION_BINS = [-float('inf'), 50, 70, 85, 95, float('inf')]
POSITION_LABELS = ['< 50%', '50~70%', '70~85%', '85~95%', '>= 95%']


# --------------------------------------------------------------------------- #
# 数据加载
# --------------------------------------------------------------------------- #
def load_trade_events(db_path: str = DB_PATH) -> List[Tuple]:
    """读取股票交易事件（证券买入/证券卖出/红股入账），按账户、代码、日期、id 排序。

    Returns:
        [(account, stock_code, trade_date, business_name, trade_price, trade_quantity, amount), ...]
        其中 trade_quantity 保持原始符号（买入为正、卖出为负、红股为正）。
    """
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT account, stock_code, trade_date, business_name,
                   trade_price, trade_quantity, amount
            FROM trade_records
            WHERE business_name IN ('证券买入', '证券卖出', '红股入账')
              AND stock_code IS NOT NULL
            ORDER BY account, stock_code, trade_date, id
            """
        ).fetchall()
    finally:
        conn.close()

    events = []
    for account, code, date, business, price, qty, amount in rows:
        if qty is None or qty == 0:
            continue
        events.append((account, code, date, business, float(price or 0.0), int(qty), float(amount or 0.0)))
    return events


def load_name_map(db_path: str = DB_PATH) -> Dict[str, str]:
    """读取 stock_info 代码 -> 名称 映射。"""
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT stock_code, stock_name FROM stock_info").fetchall()
    finally:
        conn.close()
    return {code: (name or code) for code, name in rows}


def load_price_series(db_path: str, codes: List[str]) -> Dict[str, Dict]:
    """读取指定代码的前复权日线（date, close）序列。

    Returns:
        {stock_code: {'dates': [YYYY-MM-DD, ...], 'closes': [float, ...]}}，按日期升序。
    """
    if not codes:
        return {}
    conn = sqlite3.connect(db_path)
    try:
        placeholders = ','.join('?' * len(codes))
        rows = conn.execute(
            f"SELECT stock_code, date, close FROM stock_daily "
            f"WHERE stock_code IN ({placeholders}) ORDER BY stock_code, date",
            codes,
        ).fetchall()
    finally:
        conn.close()

    tmp = defaultdict(list)
    for code, date, close in rows:
        tmp[code].append((date, float(close)))

    series = {}
    for code, lst in tmp.items():
        dates, closes = zip(*lst)
        series[code] = {'dates': list(dates), 'closes': list(closes)}
    return series


# --------------------------------------------------------------------------- #
# 轮次配对（FIFO）
# --------------------------------------------------------------------------- #
def match_round_trips(events: List[Tuple]) -> List[dict]:
    """将买入与卖出按 FIFO 配对成轮次（lot），返回每笔已了结的轮次明细。"""
    lots: Dict[Tuple, deque] = defaultdict(deque)
    trips = []
    over_sell = 0

    for account, code, date, business, price, qty, _amount in events:
        key = (account, code)
        if business == '证券买入':
            lots[key].append([date, price, qty, False])
        elif business == '红股入账':
            # 红股按零成本并入持仓参与配对，仅在配对时区分
            lots[key].append([date, 0.0, qty, True])
        elif business == '证券卖出':
            sell_qty = -qty  # 卖出数量取正
            sell_price = price
            dq = lots[key]
            while sell_qty > 0 and dq:
                buy_date, buy_price, lot_qty, is_bonus = dq[0]
                if lot_qty <= sell_qty:
                    matched = lot_qty
                    dq.popleft()
                else:
                    matched = sell_qty
                    dq[0][2] -= matched
                trips.append(_make_trip(
                    account, code, buy_date, buy_price, matched, date, sell_price, is_bonus))
                sell_qty -= matched
            if sell_qty > 0:
                over_sell += sell_qty

    return trips, over_sell


def _make_trip(account, code, buy_date, buy_price, qty, sell_date, sell_price, is_bonus) -> dict:
    """由一次配对生成一条轮次记录。"""
    if is_bonus or buy_price <= 0:
        ret_pct = None
        pnl = sell_price * qty
    else:
        ret_pct = (sell_price / buy_price - 1) * 100
        pnl = (sell_price - buy_price) * qty
    return {
        'account': account,
        'code': code,
        'buy_date': buy_date,
        'buy_price': buy_price,
        'sell_date': sell_date,
        'sell_price': sell_price,
        'qty': qty,
        'is_bonus': is_bonus,
        'pnl': pnl,
        'ret_pct': ret_pct,
    }


# --------------------------------------------------------------------------- #
# 追涨 / 回落形态指标
# --------------------------------------------------------------------------- #
def _find_idx(dates: List[str], target: str) -> int:
    """返回 dates 中最后一个 <= target 的下标（异常时返回 -1）。"""
    return bisect.bisect_right(dates, target) - 1


def enrich_trip(trip: dict, series: Optional[Dict]) -> dict:
    """为一条轮次补充追涨/回落形态指标（缺数据时置 None）。"""
    metrics = {
        'holding_days': None, 'pre_ret_20': None, 'pre_ret_60': None,
        'buy_position_pct': None, 'peak_gain_pct': None,
        'peak_to_sell_dd': None, 'peak_lag_days': None,
    }
    if not series:
        trip.update(metrics)
        return trip

    dates = series['dates']
    closes = series['closes']

    t = _find_idx(dates, trip['buy_date'])
    s = _find_idx(dates, trip['sell_date'])
    if t < 0 or s < 0 or s < t:
        trip.update(metrics)
        return trip

    entry_close = closes[t]
    if entry_close <= 0:
        trip.update(metrics)
        return trip

    # 追涨程度
    if t - 20 >= 0 and closes[t - 20] > 0:
        metrics['pre_ret_20'] = (entry_close / closes[t - 20] - 1) * 100
    if t - 60 >= 0 and closes[t - 60] > 0:
        metrics['pre_ret_60'] = (entry_close / closes[t - 60] - 1) * 100

    win_start = max(0, t - 119)
    window = closes[win_start:t + 1]
    rank = sum(1 for c in window if c <= entry_close)
    metrics['buy_position_pct'] = rank / len(window) * 100

    # 见顶 / 回落（持有区间 [t, s]）
    hold_closes = closes[t:s + 1]
    peak_close = max(hold_closes)
    peak_idx_rel = hold_closes.index(peak_close)
    metrics['peak_gain_pct'] = (peak_close / entry_close - 1) * 100
    metrics['peak_to_sell_dd'] = (closes[s] / peak_close - 1) * 100
    metrics['peak_lag_days'] = peak_idx_rel
    metrics['holding_days'] = s - t

    trip.update(metrics)
    return trip


# --------------------------------------------------------------------------- #
# 统计与报表
# --------------------------------------------------------------------------- #
def _fmt(v, suffix='', ndigits=1) -> str:
    if v is None:
        return '--'
    return f"{v:,.{ndigits}f}{suffix}"


def _bucket_table(df: pd.DataFrame, col: str, bins, labels, name: str):
    """按某指标分档，打印各档的得失对比表。"""
    sub = df[df[col].notna() & df['ret_pct'].notna()].copy()
    sub['bucket'] = pd.cut(sub[col], bins=bins, labels=labels)
    print(f"\n【按{name}分档的得失对比】")
    header = f"{'分档':<10}{'笔数':>6}{'胜率':>8}{'平均收益':>10}{'中位收益':>10}{'平均见顶回落':>12}{'平均再涨':>10}{'合计盈亏':>12}"
    print(header)
    print('-' * len(header))
    for label in labels:
        group = sub[sub['bucket'] == label]
        if group.empty:
            print(f"{str(label):<10}{0:>6}{'--':>8}{'--':>10}{'--':>10}{'--':>12}{'--':>10}{'--':>12}")
            continue
        n = len(group)
        win = (group['ret_pct'] > 0).mean() * 100
        avg_ret = group['ret_pct'].mean()
        med_ret = group['ret_pct'].median()
        avg_dd = group['peak_to_sell_dd'].mean()
        avg_gain = group['peak_gain_pct'].mean()
        total_pnl = group['pnl'].sum()
        print(f"{str(label):<10}{n:>6}{win:>7.1f}%{_fmt(avg_ret, '%'):>10}"
              f"{_fmt(med_ret, '%'):>10}{_fmt(avg_dd, '%'):>12}{_fmt(avg_gain, '%'):>10}"
              f"{_fmt(total_pnl):>12}")


def _correlation(x, y) -> Optional[float]:
    """计算 Pearson 相关系数（有效样本不足时返回 None）。"""
    mask = x.notna() & y.notna()
    if mask.sum() < 3:
        return None
    return float(np.corrcoef(x[mask], y[mask])[0, 1])


def print_report(trips: List[dict], name_map: Dict[str, str], over_sell: int):
    """打印整体分析报告。"""
    df = pd.DataFrame(trips)

    # 名称
    df['name'] = df['code'].map(name_map).fillna(df['code'])

    real = df[~df['is_bonus']].copy()          # 排除红股（无法计算收益率）
    bonus = df[df['is_bonus']].copy()           # 红股配送轮次（零成本）
    closed = real[real['ret_pct'].notna()].copy()  # 完整可计算的平仓轮次

    total_pnl = real['pnl'].sum()
    bonus_pnl = bonus['pnl'].sum()
    win_rate = (closed['ret_pct'] > 0).mean() * 100 if not closed.empty else 0.0
    avg_ret = closed['ret_pct'].mean() if not closed.empty else 0.0
    med_hold = closed['holding_days'].median() if not closed.empty else 0.0

    print('=' * 70)
    print('历史交易流水得失分析报告')
    print('=' * 70)
    print(f"账户: {', '.join(sorted(real['account'].unique()))}")
    print(f"买入->卖出 平仓轮次: {len(real)} 笔   "
          f"红股配送轮次: {len(bonus)} 笔 ({_fmt(bonus_pnl)} 元)")
    if over_sell:
        print(f"⚠ 存在无法配对的卖出数量: {over_sell} 股（可能为缺流水或红股以外的股份变动）")
    print(f"已实现总盈亏: {_fmt(total_pnl)} 元")
    print(f"整体胜率: {_fmt(win_rate, '%')}   平均收益: {_fmt(avg_ret, '%')}   持有交易日中位数: {med_hold:.0f} 天")

    # 追涨分档
    _bucket_table(closed, 'pre_ret_20', PRE_RET_BINS, PRE_RET_LABELS, '买入前20日涨幅')
    _bucket_table(closed, 'buy_position_pct', POSITION_BINS, POSITION_LABELS, '买入价近120日分位')

    # 相关系数
    print("\n【追涨程度与持有收益的相关性】")
    corr20 = _correlation(closed['pre_ret_20'], closed['ret_pct'])
    corr60 = _correlation(closed['pre_ret_60'], closed['ret_pct'])
    corr_pos = _correlation(closed['buy_position_pct'], closed['ret_pct'])
    print(f"  买入前20日涨幅 vs 持有收益:   {_fmt(corr20, '', 3)}")
    print(f"  买入前60日涨幅 vs 持有收益:   {_fmt(corr60, '', 3)}")
    print(f"  买入价分位 vs 持有收益:       {_fmt(corr_pos, '', 3)}")
    print("  (相关系数为负表示「越追涨，后续收益越差」)")

    # 典型追尾亏损案例
    print("\n【追尾亏损典型案例】(买入前已大涨、买入后迅速见顶、最终亏损)")
    cases = closed[
        closed['pre_ret_20'].notna() & closed['ret_pct'].notna()
    ].copy()
    if not cases.empty:
        cases = cases[
            (cases['pre_ret_20'] >= 15)          # 买入前已大涨 15%+
            & (cases['ret_pct'] < 0)             # 最终亏损
        ].sort_values('peak_lag_days', ascending=True).head(12)
        if cases.empty:
            print("  （暂无满足「买入前涨15%以上且亏损」的案例）")
        else:
            print(f"  {'代码':<8}{'名称':<10}{'买入日期':<12}{'卖-买收益':>10}"
                  f"{'前20日涨':>10}{'见顶日':>7}{'见顶回落':>10}{'持有天数':>8}")
            for _, r in cases.iterrows():
                print(f"  {r['code']:<8}{r['name']:<10}{r['buy_date']:<12}"
                      f"{_fmt(r['ret_pct'], '%'):>10}{_fmt(r['pre_ret_20'], '%'):>10}"
                      f"{int(r['peak_lag_days']):>7}{_fmt(r['peak_to_sell_dd'], '%'):>10}"
                      f"{int(r['holding_days']):>8}")

    print('=' * 70)


def write_detail_csv(trips: List[dict], name_map: Dict[str, str]) -> str:
    """将逐笔轮次明细写入 csv，返回文件路径。"""
    os.makedirs(LOG_DIR, exist_ok=True)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    path = os.path.join(LOG_DIR, f'trade_analysis_{ts}.csv')

    df = pd.DataFrame(trips)
    df['name'] = df['code'].map(name_map).fillna(df['code'])
    columns = [
        'account', 'code', 'name', 'buy_date', 'buy_price', 'sell_date', 'sell_price',
        'qty', 'is_bonus', 'ret_pct', 'pnl', 'holding_days', 'pre_ret_20', 'pre_ret_60',
        'buy_position_pct', 'peak_gain_pct', 'peak_to_sell_dd', 'peak_lag_days',
    ]
    df = df.reindex(columns=columns)
    df = df.sort_values(['account', 'buy_date', 'code'])
    df.to_csv(path, index=False, encoding='utf-8-sig')
    return path


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    """主函数：加载数据、配对轮次、计算指标并输出报告。"""
    events = load_trade_events()
    if not events:
        print("未找到证券买卖流水，请先迁移交易流水。")
        return

    name_map = load_name_map()
    codes = sorted({ev[1] for ev in events})
    series = load_price_series(DB_PATH, codes)

    trips, over_sell = match_round_trips(events)

    # 为每条轮次补充形态指标（跳过红股轮次，无法计算前日涨幅等）
    for trip in trips:
        if trip['is_bonus']:
            continue
        enrich_trip(trip, series.get(trip['code']))

    print_report(trips, name_map, over_sell)
    csv_path = write_detail_csv(trips, name_map)
    print(f"逐笔轮次明细已写入: {csv_path}")


if __name__ == '__main__':
    main()