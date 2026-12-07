# -*- coding: utf-8 -*-
"""长任务路由：筛选、数据更新、每日策略。"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from services.tasks import (
    run_daily_strategy_task,
    run_data_update_task,
    run_screening_task,
)
from web.jobs import JobBusyError, job_manager
from web.schemas import (
    FILTER_NAMES,
    DailyStrategyJobRequest,
    DataUpdateJobRequest,
    ScreenJobRequest,
)

router = APIRouter(prefix='/api/jobs', tags=['jobs'])

_BUSY_DETAIL = '已有长任务在运行，请等待完成或先取消'


def _submit(job_type: str, target, params: dict) -> dict:
    try:
        return job_manager.submit(job_type, target, params)
    except JobBusyError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                'message': _BUSY_DETAIL,
                'active_job_id': exc.active_job_id,
            },
        )


@router.post('/screen')
def start_screen_job(req: ScreenJobRequest):
    """启动股票/ETF/持仓/历史完整筛选任务；未指定筛选器时默认全部启用。"""
    filters = req.filters or list(FILTER_NAMES)
    return _submit(
        'screen',
        lambda ctx: run_screening_task(filters, req.date, ctx),
        {'filters': filters, 'date': req.date},
    )


@router.post('/data-update')
def start_data_update_job(req: DataUpdateJobRequest):
    """启动股票数据提取任务。"""
    return _submit(
        'data-update',
        lambda ctx: run_data_update_task(
            req.start_date, req.end_date, req.max_workers, ctx),
        req.model_dump(),
    )


@router.post('/daily-strategy')
def start_daily_strategy_job(req: DailyStrategyJobRequest):
    """启动每日策略任务。"""
    return _submit(
        'daily-strategy',
        lambda ctx: run_daily_strategy_task(req.date, ctx),
        req.model_dump(),
    )


@router.get('')
def list_jobs(limit: int = Query(default=20, ge=1, le=100)):
    """列出最近的任务摘要（不含日志和结果）。"""
    return {'jobs': job_manager.list_jobs(limit)}


@router.get('/{job_id}')
def get_job(job_id: str,
            include_result: bool = Query(default=False),
            include_logs: bool = Query(default=True)):
    """获取任务状态、进度与日志；include_result=true 时附带结果。"""
    job = job_manager.get(job_id, include_result=include_result,
                          include_logs=include_logs)
    if job is None:
        raise HTTPException(status_code=404, detail='任务不存在')
    return job


@router.get('/{job_id}/result')
def get_job_result(job_id: str):
    """获取已成功任务的结果。"""
    job = job_manager.get(job_id, include_result=True, include_logs=False)
    if job is None:
        raise HTTPException(status_code=404, detail='任务不存在')
    if job['status'] != 'succeeded':
        raise HTTPException(
            status_code=409,
            detail={
                'message': '任务尚未成功完成',
                'status': job['status'],
                'error': job['error'],
            },
        )
    return {
        'job_id': job['job_id'],
        'type': job['type'],
        'status': job['status'],
        'finished_at': job['finished_at'],
        'result': job['result'],
    }


@router.post('/{job_id}/cancel')
def cancel_job(job_id: str):
    """请求取消任务；运行中的任务为协作式取消。"""
    job = job_manager.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail='任务不存在')
    return job
