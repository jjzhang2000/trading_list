# -*- coding: utf-8 -*-
"""
ATR(14)×3 移动止损计算

供「持仓 tab 止损加粗」与「K线图 ATRx3止损线」共用，保证两处口径完全一致。

口径（与 backtest_atr_mult.run_atr / daily_strategy 一致）：
    止损线 = 持仓区间最高价 - mult × ATR(atr_period)
    - 最高价只上移不下移
    - 止损线只上移不下移（取历史最大值）
    - ATR 使用 pandas_ta.atr（RMA 平滑）
"""

from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
import pandas_ta as ta

from data import read_data, migrate_trades

ATR_PERIOD = 14
ATR_MULT = 3.0


def compute_atr_stop_series(stock_code: str, entry_date: str,
                            entry_price: Optional[float] = None,
                            atr_period: int = ATR_PERIOD,
                            mult: float = ATR_MULT) -> Optional[dict]:
    """
    计算持仓区间内每个交易日的 ATR 移动止损线。

    Args:
        stock_code: 股票代码
        entry_date: 入场（当前持仓区间首笔买入）日期 YYYY-MM-DD
        entry_price: 入场买入价，用于兜底抬高区间最高价
        atr_period: ATR 周期，默认 14
        mult: ATR 乘数，默认 3

    Returns:
        dict，包含：
            dates: 从入场日到最新交易日的日期列表（YYYY-MM-DD）
            stops: 与 dates 对齐的止损线（ATR 无效为 None）
            latest_stop: 最新止损价（无效为 None）
            latest_close: 最新收盘价
            broken: 最新收盘是否跌破止损线
        数据不足或无法计算时返回 None
    """
    latest_dates = read_data.get_latest_trading_dates(stock_code, 1)
    if not latest_dates:
        return None
    latest_date = latest_dates[0]

    try:
        start_date = (datetime.strptime(entry_date, '%Y-%m-%d')
                      - timedelta(days=60)).strftime('%Y-%m-%d')
    except (TypeError, ValueError):
        return None

    # 多取入场前 60 天用于 ATR 预热
    df = read_data.get_stock_price_in_range(stock_code, start_date, latest_date)
    if df is None or df.empty or len(df) < atr_period:
        return None

    mask = df['date'] >= pd.Timestamp(entry_date)
    if not mask.any():
        return None
    entry_idx = df.index[mask][0]

    atr = ta.atr(df['high'], df['low'], df['close'], length=atr_period)
    if atr is None or atr.empty:
        return None
    atr_values = atr.to_list()

    dates = []
    stops = []
    highest = float(entry_price) if entry_price is not None else None
    prev_stop = None

    for i in range(entry_idx, len(df)):
        high = float(df['high'].iloc[i])
        highest = high if highest is None else max(highest, high)
        dates.append(df['date'].iloc[i].strftime('%Y-%m-%d'))

        a = atr_values[i]
        if a is None or pd.isna(a):
            stops.append(None)
            continue

        stop = highest - mult * float(a)
        # 止损线只上移不下移
        if prev_stop is not None and stop < prev_stop:
            stop = prev_stop
        prev_stop = stop
        stops.append(stop)

    if not dates:
        return None

    latest_stop = None
    for s in reversed(stops):
        if s is not None:
            latest_stop = s
            break
    if latest_stop is None:
        return None

    latest_close = float(df['close'].iloc[-1])
    return {
        'dates': dates,
        'stops': stops,
        'latest_stop': latest_stop,
        'latest_close': latest_close,
        'broken': latest_close < latest_stop,
    }


def is_below_atr_stop(stock_code: str, entry_date: str,
                      entry_price: Optional[float] = None,
                      atr_period: int = ATR_PERIOD,
                      mult: float = ATR_MULT) -> bool:
    """
    判断最新交易日收盘价是否跌破 ATR 移动止损线。

    Returns:
        True=已跌破；False=未跌破或数据不足无法计算
    """
    try:
        info = compute_atr_stop_series(stock_code, entry_date, entry_price,
                                       atr_period, mult)
    except Exception:
        return False
    return bool(info and info['broken'])


def get_holding_stop_info(stock_code: str) -> dict:
    """
    获取当前持仓股的 ATR 止损信息（供 K线图 API 使用）。

    Returns:
        dict，含 available 及入场信息、止损线序列、最新止损价与是否跌破；
        无买入记录或数据不足时返回 {'available': False}
    """
    entry = migrate_trades.get_current_holding_entry(stock_code)
    if not entry:
        return {'available': False}

    entry_date, entry_price = entry
    info = compute_atr_stop_series(stock_code, entry_date, entry_price)
    if info is None:
        return {'available': False}

    return {
        'available': True,
        'entry_date': entry_date,
        'entry_price': entry_price,
        'dates': info['dates'],
        'stops': info['stops'],
        'latest_stop': info['latest_stop'],
        'latest_close': info['latest_close'],
        'broken': info['broken'],
    }
