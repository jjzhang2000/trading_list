# -*- coding: utf-8 -*-
"""进程内长任务管理：单任务互斥、状态/进度/日志/结果/取消。"""

import threading
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from utils.errors import TaskCancelled

BUSY_STATUSES = ('queued', 'running', 'cancelling')


class JobBusyError(Exception):
    """已有长任务在运行。"""

    def __init__(self, active_job_id: str):
        super().__init__('已有长任务在运行')
        self.active_job_id = active_job_id


def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


class JobContext:
    """传给任务函数的最小上下文。"""

    def __init__(self, manager: 'JobManager', job_id: str,
                 cancel_event: threading.Event):
        self._manager = manager
        self._job_id = job_id
        self._cancel_event = cancel_event

    def log(self, message: str) -> None:
        self._manager._append_log(self._job_id, message)

    def progress(self, current: int, total: int,
                 message: Optional[str] = None) -> None:
        self._manager._update_progress(self._job_id, current, total, message)

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def check_cancelled(self) -> None:
        if self.is_cancelled():
            raise TaskCancelled()


class JobManager:
    """单进程单 worker 的任务管理器。"""

    def __init__(self, max_jobs: int = 20, max_logs: int = 2000):
        self._lock = threading.RLock()
        self._jobs: Dict[str, dict] = {}
        self._order: List[str] = []
        self._active_id: Optional[str] = None
        self._cancel_events: Dict[str, threading.Event] = {}
        self._max_jobs = max_jobs
        self._max_logs = max_logs

    def submit(self, job_type: str, target: Callable[[JobContext], Any],
               params: Optional[dict] = None) -> dict:
        """提交任务；已有任务运行时抛出 JobBusyError。"""
        with self._lock:
            active = self._jobs.get(self._active_id) if self._active_id else None
            if active and active['status'] in BUSY_STATUSES:
                raise JobBusyError(self._active_id)

            job_id = uuid.uuid4().hex
            job = {
                'job_id': job_id,
                'type': job_type,
                'status': 'queued',
                'params': params or {},
                'created_at': _now(),
                'started_at': None,
                'finished_at': None,
                'progress': {
                    'current': 0,
                    'total': 0,
                    'percent': 0.0,
                    'message': '排队中',
                },
                'logs': [],
                'result': None,
                'error': None,
            }
            self._jobs[job_id] = job
            self._order.append(job_id)
            self._active_id = job_id
            self._cancel_events[job_id] = threading.Event()
            self._cleanup_locked()

            thread = threading.Thread(
                target=self._run,
                args=(job_id, target),
                daemon=True,
                name=f'trading-job-{job_type}',
            )
            thread.start()
            return self._snapshot_locked(job_id)

    def get(self, job_id: str, include_result: bool = False,
            include_logs: bool = True) -> Optional[dict]:
        with self._lock:
            if job_id not in self._jobs:
                return None
            return self._snapshot_locked(job_id, include_result, include_logs)

    def list_jobs(self, limit: int = 20) -> List[dict]:
        with self._lock:
            ids = list(reversed(self._order))[:limit]
            return [self._snapshot_locked(job_id, include_result=False,
                                          include_logs=False)
                    for job_id in ids]

    def cancel(self, job_id: str) -> Optional[dict]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None

            event = self._cancel_events.get(job_id)

            if job['status'] in BUSY_STATUSES:
                if event:
                    event.set()
                if job['status'] == 'queued':
                    job['status'] = 'cancelled'
                    job['finished_at'] = _now()
                    job['progress']['message'] = '已取消'
                    if self._active_id == job_id:
                        self._active_id = None
                else:
                    job['status'] = 'cancelling'
                    job['progress']['message'] = '正在取消...'
                self._append_log_locked(job_id, '收到取消请求')

            return self._snapshot_locked(job_id)

    def _run(self, job_id: str, target: Callable[[JobContext], Any]) -> None:
        with self._lock:
            job = self._jobs[job_id]
            if job['status'] == 'cancelled':
                return
            job['status'] = 'running'
            job['started_at'] = _now()
            job['progress']['message'] = '运行中'

        ctx = JobContext(self, job_id, self._cancel_events[job_id])

        try:
            result = target(ctx)
            ctx.check_cancelled()
            with self._lock:
                job = self._jobs[job_id]
                job['result'] = result
                job['status'] = 'succeeded'
                job['progress'].update(
                    current=job['progress']['total'],
                    percent=100.0,
                    message='任务完成',
                )
                self._append_log_locked(job_id, '任务完成')
        except TaskCancelled:
            with self._lock:
                job = self._jobs[job_id]
                job['status'] = 'cancelled'
                job['progress']['message'] = '已取消'
                self._append_log_locked(job_id, '任务已取消')
        except Exception as exc:
            with self._lock:
                job = self._jobs[job_id]
                job['status'] = 'failed'
                job['error'] = str(exc)
                job['progress']['message'] = '任务失败'
                self._append_log_locked(job_id, f'任务失败: {exc}')
        finally:
            with self._lock:
                self._jobs[job_id]['finished_at'] = _now()
                if self._active_id == job_id:
                    self._active_id = None

    def _append_log(self, job_id: str, message: str) -> None:
        with self._lock:
            self._append_log_locked(job_id, message)

    def _append_log_locked(self, job_id: str, message: str) -> None:
        job = self._jobs.get(job_id)
        if job is None:
            return
        job['logs'].append({'time': _now(), 'message': str(message)})
        if len(job['logs']) > self._max_logs:
            del job['logs'][:len(job['logs']) - self._max_logs]

    def _update_progress(self, job_id: str, current: int, total: int,
                         message: Optional[str] = None) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            total = max(int(total), 0)
            current = min(max(int(current), 0), total) if total else max(int(current), 0)
            percent = round(current / total * 100, 1) if total else 0.0
            job['progress'] = {
                'current': current,
                'total': total,
                'percent': percent,
                'message': message if message is not None else job['progress']['message'],
            }

    def _cleanup_locked(self) -> None:
        while len(self._order) > self._max_jobs:
            job_id = self._order[0]
            if job_id == self._active_id:
                break
            self._order.pop(0)
            self._jobs.pop(job_id, None)
            self._cancel_events.pop(job_id, None)

    def _snapshot_locked(self, job_id: str, include_result: bool = False,
                         include_logs: bool = True) -> dict:
        job = self._jobs[job_id]
        event = self._cancel_events.get(job_id)
        snapshot = {
            'job_id': job['job_id'],
            'type': job['type'],
            'status': job['status'],
            'cancel_requested': bool(event and event.is_set()),
            'params': dict(job['params']),
            'created_at': job['created_at'],
            'started_at': job['started_at'],
            'finished_at': job['finished_at'],
            'progress': dict(job['progress']),
            'logs': list(job['logs']) if include_logs else [],
            'error': job['error'],
            'result_available': job['result'] is not None,
        }
        if include_result:
            snapshot['result'] = job['result']
        return snapshot


job_manager = JobManager()
