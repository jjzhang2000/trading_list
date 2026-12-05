# -*- coding: utf-8 -*-
"""长任务入口：把 JobManager 上下文与具体 service 串起来。"""

import os
import sys
from datetime import datetime
from typing import List, Optional, Protocol

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data import read_data
from data.read_data import get_latest_trading_date
from services import daily, data, screening


class TaskContext(Protocol):
    """JobManager 提供给任务的最小上下文。"""

    def log(self, message: str) -> None:
        ...

    def progress(self, current: int, total: int, message: Optional[str] = None) -> None:
        ...

    def is_cancelled(self) -> bool:
        ...


def run_screening_task(active_filters: List[str], date: Optional[str] = None,
                       ctx: Optional[TaskContext] = None) -> dict:
    """执行股票/ETF/持仓/历史完整筛选。"""
    stock_list = read_data.get_all_stock_codes_with_names()
    if not stock_list:
        raise ValueError('数据库中没有股票数据，请先提取股票数据')

    screening_date = date or get_latest_trading_date() or datetime.now().strftime('%Y-%m-%d')

    if ctx:
        ctx.log(f"开始筛选，启用筛选器: {', '.join(active_filters)}")

    result = screening.run_screening(
        stock_list, active_filters, screening_date,
        progress_cb=ctx.log if ctx else None,
        stage_cb=ctx.progress if ctx else None,
        is_cancelled=ctx.is_cancelled if ctx else None,
    )

    counts = {key: len(value) for key, value in result.items()}
    if ctx:
        ctx.log(
            f"筛选完成！股票 {counts['stock']} 只, ETF {counts['etf']} 只, "
            f"持仓 {counts['holding']} 只, 历史 {counts['history']} 只"
        )

    return {
        'date': screening_date,
        'counts': counts,
        **result,
    }


def run_data_update_task(start_date: Optional[str] = None,
                         end_date: Optional[str] = None,
                         max_workers: int = 3,
                         ctx: Optional[TaskContext] = None) -> dict:
    """执行股票数据更新。"""
    return data.run_data_update(
        start_date=start_date,
        end_date=end_date,
        max_workers=max_workers,
        log=ctx.log if ctx else None,
        progress=ctx.progress if ctx else None,
        is_cancelled=ctx.is_cancelled if ctx else None,
    )


def run_daily_strategy_task(date: Optional[str] = None,
                            ctx: Optional[TaskContext] = None) -> dict:
    """执行每日策略。"""
    return daily.run_daily_strategy(
        target_date=date,
        log=ctx.log if ctx else None,
        progress=ctx.progress if ctx else None,
        is_cancelled=ctx.is_cancelled if ctx else None,
    )
