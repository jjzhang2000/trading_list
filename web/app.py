# -*- coding: utf-8 -*-
"""
FastAPI 应用

提供：
    GET /healthz  数据库可读性 + 最新交易日检查
    /api/*        短接口（查询、K线、止损、总分历史、交易流水）
    /api/jobs/*   长任务（筛选、数据更新、每日策略）
    /             静态前端（web/static，含 index.html / kline.html）

Nginx 以 /trading/ 前缀反代并剥离前缀，因此应用内部仍使用根路径。
"""

import os
import sys

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH
from data.db import connect_db
from web.routers.api import router as api_router
from web.routers.jobs import router as jobs_router

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')

app = FastAPI(
    title='Trading List',
    version='0.1.0',
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.include_router(api_router)
app.include_router(jobs_router)


@app.get('/healthz')
def healthz():
    """检查数据库可读并返回最新交易日。"""
    try:
        conn = connect_db(DB_PATH)
        try:
            row = conn.execute('SELECT MAX(date) FROM stock_daily').fetchone()
        finally:
            conn.close()

        latest = row[0] if row else None
        if not latest:
            return JSONResponse(
                status_code=503,
                content={
                    'status': 'error',
                    'db': 'empty',
                    'db_path': DB_PATH,
                    'latest_trading_date': None,
                },
            )

        return {
            'status': 'ok',
            'db': 'ok',
            'db_path': DB_PATH,
            'latest_trading_date': latest,
        }
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={
                'status': 'error',
                'db': 'error',
                'db_path': DB_PATH,
                'detail': str(exc),
            },
        )


# 静态前端挂在最后，避免覆盖上面的接口路由
app.mount('/', StaticFiles(directory=STATIC_DIR, html=True), name='static')
