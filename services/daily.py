# -*- coding: utf-8 -*-
"""每日策略长任务服务。"""

import os
import sys
from typing import Callable, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.errors import TaskCancelled

LogCallback = Optional[Callable[[str], None]]
ProgressCallback = Optional[Callable[[int, int, str], None]]
CancelCheck = Optional[Callable[[], bool]]


def run_daily_strategy(target_date: Optional[str] = None,
                       log: LogCallback = None,
                       progress: ProgressCallback = None,
                       is_cancelled: CancelCheck = None) -> dict:
    """
    执行每日策略（沪深300择时 + 五指标合力 + 连续牛势 + 乖离过滤）。

    该函数内部为整段全市场扫描，取消检查只能发生在开始和结束。
    """
    log = log or (lambda _message: None)
    progress = progress or (lambda _c, _t, _m: None)

    if is_cancelled and is_cancelled():
        raise TaskCancelled()

    log('开始每日策略计算...')
    progress(0, 0, '计算每日策略...')

    import daily_strategy
    result = daily_strategy.run_daily_target(
        target_date,
        log=log,
        progress=progress,
        is_cancelled=is_cancelled,
    )

    if is_cancelled and is_cancelled():
        raise TaskCancelled()

    progress(1, 1, '每日策略计算完成')
    if result.get('error'):
        log(result['error'])
        raise RuntimeError(result['error'])
    regime = result.get('regime')
    log(f"每日策略完成！市场{'牛市' if regime == '牛' else '熊市'}, "
        f"候选 {len(result.get('candidates', []))} 只")
    return result
