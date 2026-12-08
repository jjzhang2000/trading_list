#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全量回填 stock_atr 表（ATR14 缓存）

可重复执行：每次按全历史重算并覆盖写入，结果幂等。

使用方法:
    python backfill_atr.py                  # 回填 stock_daily 中全部股票
    python backfill_atr.py 603466 600887    # 仅回填指定股票
"""

import argparse
import time

from data.db import connect_db
from tech.atr import backfill, ensure_table


def main():
    parser = argparse.ArgumentParser(description='全量回填 ATR14 缓存')
    parser.add_argument('codes', nargs='*', help='指定股票代码（默认全部）')
    args = parser.parse_args()

    ensure_table()
    codes = args.codes or None

    if codes is None:
        conn = connect_db()
        try:
            codes = [r[0] for r in conn.execute(
                "SELECT DISTINCT stock_code FROM stock_daily ORDER BY stock_code"
            )]
        finally:
            conn.close()

    total = len(codes)
    print(f"待回填股票数: {total}")
    start = time.time()
    state = {'rows': 0}

    def progress(done, count, code, rows):
        state['rows'] += rows
        if done % 100 == 0 or done == count:
            elapsed = time.time() - start
            print(f"进度 {done}/{count} ({done / count * 100:.1f}%) "
                  f"已写 {state['rows']} 行 用时 {elapsed:.1f}s")

    backfill(codes, progress=progress)
    elapsed = time.time() - start

    conn = connect_db()
    try:
        total_rows, date_min, date_max = conn.execute(
            "SELECT COUNT(*), MIN(date), MAX(date) FROM stock_atr"
        ).fetchone()
    finally:
        conn.close()

    print(f"完成: {total} 只股票, 本次写入 {state['rows']} 行, 用时 {elapsed:.1f}s")
    print(f"stock_atr 总行数: {total_rows}, 日期范围: {date_min} ~ {date_max}")


if __name__ == '__main__':
    main()
