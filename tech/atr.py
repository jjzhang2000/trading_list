# -*- coding: utf-8 -*-
"""
ATR(14) 计算与持久化缓存（全历史口径）

统一 ATR 来源：
    - 全历史 pandas_ta.atr(length=14)，与 TradingView ta.atr(14) 一致
    - 结果按 (stock_code, date) 持久化到 stock_atr 表，cache-first
    - 新增交易日按 Wilder 递推增量维护：ATR_t = (13 × ATR_{t-1} + TR_t) / 14
    - 同一实现同时供 atr_stop / 回测 / 每日策略 / 数据更新使用

注意：每只股票全历史前 13 个交易日没有有效 ATR（首个有效值位于第 14 个交易日），
因此缓存只写入有效值，查询时也不会为这些预热日反复触发回填。
"""

import os
import sys
from typing import Dict, List, Optional, Sequence

import pandas as pd
import pandas_ta as ta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH
from data.db import connect_db
from utils.logger import get_logger

logger = get_logger(__name__)

ATR_PERIOD = 14
# 0 基下标：第 14 个交易日（下标 13）出现首个有效 ATR
FIRST_VALID_POS = ATR_PERIOD - 1

_table_ready = set()


def ensure_table(db_path: Optional[str] = None):
    """确保 stock_atr 表存在（主键即唯一索引）。"""
    path = db_path or DB_PATH
    if path in _table_ready:
        return
    conn = connect_db(path)
    try:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS stock_atr (
                stock_code TEXT NOT NULL,
                date TEXT NOT NULL,
                atr REAL NOT NULL,
                PRIMARY KEY (stock_code, date)
            )
        ''')
        conn.commit()
    finally:
        conn.close()
    _table_ready.add(path)


def compute_atr_series(df: pd.DataFrame, atr_period: int = ATR_PERIOD) -> pd.Series:
    """
    用全历史数据计算 ATR 序列（与 TradingView ta.atr 口径一致）。

    Args:
        df: 含 high / low / close 的日线 DataFrame（按日期升序）
        atr_period: ATR 周期

    Returns:
        与 df 行对齐的 float Series；数据不足时为全 NaN
    """
    if df is None or df.empty:
        return pd.Series(dtype=float)
    if len(df) < atr_period:
        return pd.Series([float('nan')] * len(df), index=df.index, dtype=float)

    atr = ta.atr(df['high'], df['low'], df['close'], length=atr_period)
    if atr is None:
        return pd.Series([float('nan')] * len(df), index=df.index, dtype=float)
    return pd.Series(atr.to_numpy(dtype=float), index=df.index, name='atr')


def _load_ohlc(conn, stock_code: str) -> List[tuple]:
    """读取单只股票全历史 (date, high, low, close)，按日期升序。"""
    return conn.execute(
        "SELECT date, high, low, close FROM stock_daily "
        "WHERE stock_code = ? ORDER BY date",
        (stock_code,),
    ).fetchall()


def _compute_rows(stock_code: str, rows: Sequence[tuple]) -> List[tuple]:
    """由 OHLC 行计算全部有效 ATR 行（stock_code, date, atr）。"""
    if len(rows) < ATR_PERIOD:
        return []
    df = pd.DataFrame(rows, columns=['date', 'high', 'low', 'close'])
    atr = compute_atr_series(df)
    out = []
    for date, value in zip(df['date'], atr.to_numpy(dtype=float)):
        if pd.notna(value):
            out.append((stock_code, date, float(value)))
    return out


def _write_rows(conn, values: Sequence[tuple]):
    """写入 ATR 行（唯一键冲突时更新）。"""
    if not values:
        return
    conn.executemany(
        "INSERT INTO stock_atr (stock_code, date, atr) VALUES (?, ?, ?) "
        "ON CONFLICT(stock_code, date) DO UPDATE SET atr = excluded.atr",
        values,
    )


def rebuild_stock_atr(stock_code: str) -> int:
    """
    删除单只股票缓存后按全历史重算，返回写入行数。

    用于复权因子变动导致历史价格整体变化、或缓存不完整时的兜底重建。
    """
    ensure_table()
    conn = connect_db()
    try:
        rows = _load_ohlc(conn, stock_code)
        values = _compute_rows(stock_code, rows)
        conn.execute("DELETE FROM stock_atr WHERE stock_code = ?", (stock_code,))
        _write_rows(conn, values)
        conn.commit()
        return len(values)
    finally:
        conn.close()


def update_stock_atr(stock_code: str) -> int:
    """
    增量维护单只股票的 ATR14 缓存，返回新增/更新行数。

    - 无缓存：按全历史计算并写入
    - 有缓存且连续完整：从缓存最新日 ATR 开始逐日递推，只补新增交易日
    - 缓存缺失/不连续（如中途被删、行情回退）：自动全量重建
    """
    ensure_table()
    conn = connect_db()
    try:
        rows = _load_ohlc(conn, stock_code)
        if not rows:
            return 0

        cached: Dict[str, float] = dict(conn.execute(
            "SELECT date, atr FROM stock_atr WHERE stock_code = ? ORDER BY date",
            (stock_code,),
        ))

        dates = [r[0] for r in rows]
        date_index = {d: i for i, d in enumerate(dates)}

        if not cached:
            values = _compute_rows(stock_code, rows)
            _write_rows(conn, values)
            conn.commit()
            return len(values)

        max_cached = max(cached)
        idx = date_index.get(max_cached)
        # 缓存最新日不在行情中，或缓存行与全历史有效区间不一致 → 全量重建
        expected_dates = (set(dates[FIRST_VALID_POS:idx + 1])
                          if idx is not None and idx >= FIRST_VALID_POS else set())
        if idx is None or set(cached) != expected_dates:
            values = _compute_rows(stock_code, rows)
            conn.execute("DELETE FROM stock_atr WHERE stock_code = ?", (stock_code,))
            _write_rows(conn, values)
            conn.commit()
            return len(values)

        # Wilder 递推补齐新交易日
        prev_atr = float(cached[max_cached])
        prev_close = float(rows[idx][3])
        values = []
        for i in range(idx + 1, len(rows)):
            date, high, low, close = rows[i]
            tr = max(float(high) - float(low),
                     abs(float(high) - prev_close),
                     abs(float(low) - prev_close))
            prev_atr = (prev_atr * (ATR_PERIOD - 1) + tr) / ATR_PERIOD
            values.append((stock_code, date, prev_atr))
            prev_close = float(close)

        _write_rows(conn, values)
        conn.commit()
        return len(values)
    finally:
        conn.close()


def get_atr_series(stock_code: str, start_date: str, end_date: str) -> pd.Series:
    """
    cache-first 获取区间内每个交易日的 ATR14。

    Args:
        stock_code: 股票代码
        start_date: 起始日期 YYYY-MM-DD
        end_date: 结束日期 YYYY-MM-DD

    Returns:
        index 为日期字符串（YYYY-MM-DD）、值为 ATR 的 float Series；
        预热期无有效 ATR 的日期值为 NaN。无行情数据时返回空 Series。
    """
    ensure_table()
    conn = connect_db()
    try:
        dates = [r[0] for r in conn.execute(
            "SELECT date FROM stock_daily "
            "WHERE stock_code = ? AND date BETWEEN ? AND ? ORDER BY date",
            (stock_code, start_date, end_date),
        )]
        if not dates:
            return pd.Series(dtype=float)

        prior = conn.execute(
            "SELECT COUNT(*) FROM stock_daily WHERE stock_code = ? AND date < ?",
            (stock_code, start_date),
        ).fetchone()[0]
        cached = dict(conn.execute(
            "SELECT date, atr FROM stock_atr "
            "WHERE stock_code = ? AND date BETWEEN ? AND ?",
            (stock_code, start_date, end_date),
        ))
    finally:
        conn.close()

    # 只为「已过预热期且缓存缺失」的日期触发补齐，避免预热日反复回填
    missing = any(
        prior + i >= FIRST_VALID_POS and date not in cached
        for i, date in enumerate(dates)
    )
    if missing:
        update_stock_atr(stock_code)
        conn = connect_db()
        try:
            cached = dict(conn.execute(
                "SELECT date, atr FROM stock_atr "
                "WHERE stock_code = ? AND date BETWEEN ? AND ?",
                (stock_code, start_date, end_date),
            ))
        finally:
            conn.close()

    values = [cached.get(date) for date in dates]
    return pd.Series(values, index=dates, dtype=float, name='atr')


def get_atr(stock_code: str, date: str) -> Optional[float]:
    """cache-first 获取单日 ATR14，无有效值返回 None。"""
    ensure_table()
    conn = connect_db()
    try:
        row = conn.execute(
            "SELECT atr FROM stock_atr WHERE stock_code = ? AND date = ?",
            (stock_code, date),
        ).fetchone()
    finally:
        conn.close()
    if row is not None:
        return float(row[0])

    series = get_atr_series(stock_code, date, date)
    if series.empty:
        return None
    value = series.iloc[0]
    if pd.isna(value):
        return None
    return float(value)


def backfill(codes: Optional[Sequence[str]] = None, progress=None) -> int:
    """
    全量回填 ATR14 缓存（可重复执行，幂等）。

    Args:
        codes: 指定股票代码列表，None 表示 stock_daily 中全部代码
        progress: 进度回调 callback(done, total, code, rows)

    Returns:
        写入行数合计
    """
    ensure_table()
    if codes is None:
        conn = connect_db()
        try:
            codes = [r[0] for r in conn.execute(
                "SELECT DISTINCT stock_code FROM stock_daily ORDER BY stock_code"
            )]
        finally:
            conn.close()

    total = len(codes)
    total_rows = 0
    for idx, code in enumerate(codes, 1):
        rows = rebuild_stock_atr(code)
        total_rows += rows
        if progress:
            progress(idx, total, code, rows)
    return total_rows
