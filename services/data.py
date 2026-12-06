# -*- coding: utf-8 -*-
"""数据提取长任务服务。"""

import functools
import os
import sys
from datetime import datetime, timedelta
from typing import Callable, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data import extract_data
from utils.errors import TaskCancelled

try:
    import fcntl
except ImportError:  # Windows 本地开发环境没有 fcntl
    fcntl = None

LogCallback = Optional[Callable[[str], None]]
ProgressCallback = Optional[Callable[[int, int, str], None]]
CancelCheck = Optional[Callable[[], bool]]

UPDATE_LOCK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'data',
    '.data_update.lock',
)


class DataUpdateBusy(RuntimeError):
    """已有数据更新任务持有文件锁。"""


def _with_data_update_lock(func):
    """用 fcntl.flock 串行化定时任务与 Web 手动任务，避免并发写库。"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if fcntl is None:
            return func(*args, **kwargs)

        os.makedirs(os.path.dirname(UPDATE_LOCK_PATH), exist_ok=True)
        lock_file = open(UPDATE_LOCK_PATH, 'a+')
        try:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise DataUpdateBusy(
                    '已有数据更新任务正在运行（定时任务或 Web 手动任务）'
                ) from exc
            return func(*args, **kwargs)
        finally:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            finally:
                lock_file.close()

    return wrapper


@_with_data_update_lock
def run_data_update(start_date: Optional[str] = None,
                    end_date: Optional[str] = None,
                    max_workers: int = 3,
                    log: LogCallback = None,
                    progress: ProgressCallback = None,
                    is_cancelled: CancelCheck = None) -> dict:
    """
    执行股票数据提取（全量或增量）。

    Args:
        start_date: 全量下载起始日期，默认 5 年前
        end_date: 结束日期，默认今天
        max_workers: 网络并发线程数
        log: 日志回调
        progress: 进度回调 (done, total, message)
        is_cancelled: 取消检查回调

    Returns:
        统计结果字典

    Raises:
        TaskCancelled: 任务被取消
        DataUpdateBusy: 已有另一个数据更新任务在运行
        RuntimeError: 股票列表为空
    """
    log = log or (lambda _message: None)
    end = end_date or datetime.now().strftime('%Y-%m-%d')
    start = start_date or (
        datetime.now() - timedelta(days=extract_data.YEARS * 365)
    ).strftime('%Y-%m-%d')

    if is_cancelled and is_cancelled():
        raise TaskCancelled()

    log('开始提取股票数据...')
    extract_data.create_database(extract_data.DB_PATH)

    stock_list = extract_data.get_all_symbols()
    total = len(stock_list)
    if total == 0:
        raise RuntimeError('获取股票列表失败')
    log(f'获取到 {total} 只股票')

    def on_progress(done: int, total_cnt: int, success: int, fail: int,
                    message: str) -> None:
        if progress:
            progress(done, total_cnt, message)
        if done % 50 == 0 or done == total_cnt:
            log(message)

    success_count, fail_count, source_stats = extract_data.update_all_stock_data(
        stock_list, start, end,
        proxy=None, max_workers=max_workers,
        progress_cb=on_progress, cancel_cb=is_cancelled,
    )

    if is_cancelled and is_cancelled():
        raise TaskCancelled()

    log(f'提取完成！成功 {success_count} 只股票, 失败 {fail_count} 只')
    return {
        'start_date': start,
        'end_date': end,
        'total': total,
        'success': success_count,
        'fail': fail_count,
        'source_stats': source_stats,
    }
