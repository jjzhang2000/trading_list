#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vegas 转牛策略回测（基于 stock_daily 上证A股历史数据）

策略：
    - 入场：Vegas 转牛（trend_direction 由非 1 翻转为 1）后第 N 个交易日收盘价买入，
      N 分别取 5 / 10 / 15 / 20。
    - 出场：持有期间，收盘价首次跌破 20 日均线（MA20）后的第二个交易日收盘价卖出
      （即「跌破日的次日」卖出）。
    - 所有价格均取收盘价。

口径：
    - 每只股票按时间顺序遍历所有转牛信号作为潜在买入点；
      同一只股票持有时不重复开仓（一笔未平仓前跳过其后重叠的转牛信号）。
    - 因 EMA 需要预热期，仅统计已收敛的转牛信号：三线(>=576条)自第576日起、
      两线(144~575条)自第144日起，忽略更早的预热期噪声。
    - 数据到末尾仍未触发卖出的持仓计为「未平仓」，不计入收益。

输出：
    - 上证A股(60开头)股票数量、数据日期范围
    - 每个 N 的：交易笔数、胜率、平均/中位收益、等权合计收益、按每笔10万投入的合计盈亏

使用方法：
    python backtest_vegas_system.py
"""

import math

import pandas as pd

from analyze_trades import DB_PATH, load_price_series
from data.read_data import get_all_stock_codes
from tech.vegas import calculate_vegas

ENTRY_DELAYS = [5, 10, 15, 20]
CAPITAL_PER_TRADE = 100_000  # 用于折算「合计盈亏(元)」，每笔等额投入


def _compute_ma20(closes):
    """20 日简单移动平均，前 19 个元素为 NaN。"""
    return pd.Series(closes).rolling(20).mean().tolist()


def backtest_stock(dates, closes, trend, delays):
    """对单只股票执行各入场延迟的回测，返回 {delay: (ret_list, open_count)}。"""
    n = len(closes)
    ma20 = _compute_ma20(closes)

    # 预热期：三线用 576，两线用 144（matched calculate_vegas 分支）
    warmup = 575 if n >= 576 else 143
    turns = [i for i in range(1, n) if trend[i] == 1 and trend[i - 1] != 1 and i >= warmup]

    out = {d: ([], 0) for d in delays}
    for d in delays:
        rets = []
        open_count = 0
        last_exit = -1  # 上一笔退出日的下标，其后才允许再次开仓
        for t in turns:
            entry = t + d
            if entry >= n:
                continue
            if entry <= last_exit:
                continue

            # 找首次收盘价跌破 MA20 的交易日，次日卖出
            exit_idx = None
            for j in range(entry + 1, n):
                m = ma20[j]
                if not math.isnan(m) and closes[j] < m:
                    exit_idx = j + 1
                    break
            if exit_idx is None or exit_idx >= n:
                open_count += 1
                break  # 持仓到数据末尾仍未平仓，之后信号不再处理
            rets.append(closes[exit_idx] / closes[entry] - 1)
            last_exit = exit_idx
        out[d] = (rets, open_count)
    return out


def summarize(delay, rets, open_count):
    if not rets:
        return f"{delay:>6}天" + f"{0:>10}" + f"{'--':>10}" + f"{'--':>12}" + \
               f"{'--':>14}" + f"{'--':>16}" + f"{'--':>14}"

    n = len(rets)
    win = sum(1 for r in rets if r > 0) / n * 100
    avg = sum(rets) / n * 100
    med = sorted(rets)[n // 2] * 100 if n % 2 else \
        (sorted(rets)[n // 2 - 1] + sorted(rets)[n // 2]) / 2 * 100
    total_ret = sum(rets) * 100  # 等权合计收益(%)
    pnl = sum(rets) * CAPITAL_PER_TRADE  # 每笔10万投入的合计盈亏(元)

    return (f"{delay:>6}天" + f"{n:>10}" + f"{win:>9.1f}%" + f"{avg:>+11.1f}%" +
            f"{med:>+13.1f}%" + f"{total_ret:>+15.1f}%" +
            f"({open_count} 未平仓)" + f"{pnl:>+15,.0f}")


def main():
    codes = [c for c in get_all_stock_codes() if str(c).startswith('60')]
    series = load_price_series(DB_PATH, codes)

    all_dates = [d for s in series.values() for d in s['dates']]
    date_min, date_max = (min(all_dates), max(all_dates)) if all_dates else ('-', '-')

    agg = {d: [[], 0] for d in ENTRY_DELAYS}
    for code, s in series.items():
        closes = s['closes']
        if len(closes) < 144:
            continue
        vegas = calculate_vegas(pd.DataFrame({'date': s['dates'], 'close': closes}))
        if vegas.empty:
            continue
        trend = vegas['trend_direction'].tolist()
        per = backtest_stock(s['dates'], closes, trend, ENTRY_DELAYS)
        for d in ENTRY_DELAYS:
            rets, op = per[d]
            agg[d][0].extend(rets)
            agg[d][1] += op

    print('=' * 96)
    print('Vegas 转牛策略回测（上证A股，全收盘价口径）')
    print('=' * 96)
    print(f"股票数量(60开头): {len(codes)}")
    print(f"数据日期范围: {date_min} ~ {date_max}")
    print()
    print("出场规则：收盘价首次跌破20日均线 → 次日收盘卖出")
    print(f"{'入场(转牛后)':<10}{'交易笔数':>10}{'胜率':>10}{'平均收益':>12}"
          f"{'中位收益':>14}{'等权合计收益':>16}{'每笔10万合计盈亏(元)':>18}")
    print('-' * 96)
    for d in ENTRY_DELAYS:
        rets, op = agg[d]
        print(summarize(d, rets, op))
    print('-' * 96)
    print("注：括号内为该入场延迟下持仓到数据末尾仍未平仓、未计入收益的笔数")
    print('=' * 96)


if __name__ == '__main__':
    main()