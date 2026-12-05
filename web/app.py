# -*- coding: utf-8 -*-
"""
最小 FastAPI 应用

当前提供：
    GET /          占位首页
    GET /healthz  数据库可读性 + 最新交易日检查
    /api/*        短接口（查询、K线、止损、总分历史、交易流水）
    /api/jobs/*   长任务（筛选、数据更新、每日策略）

Nginx 以 /trading/ 前缀反代并剥离前缀，因此应用内部仍使用根路径。
"""

import os
import sys

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH
from data.db import connect_db
from web.routers.api import router as api_router
from web.routers.jobs import router as jobs_router

app = FastAPI(
    title='Trading List',
    version='0.1.0',
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.include_router(api_router)
app.include_router(jobs_router)

INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Trading List</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
               background: #1e1e1e; color: #d4d4d4; margin: 0; padding: 40px; }
        .card { max-width: 720px; margin: 0 auto; background: #252526;
                border: 1px solid #3c3c3c; border-radius: 8px; padding: 32px; }
        h1 { margin-top: 0; font-size: 22px; }
        a { color: #4daafc; }
        code { background: #1e1e1e; padding: 2px 6px; border-radius: 4px; }
        .muted { color: #9d9d9d; font-size: 14px; }
    </style>
</head>
<body>
    <div class="card">
        <h1>股票筛选系统 · 部署地基</h1>
        <p>Web 服务已启动，当前阶段尚未迁移界面。</p>
        <p>健康检查：<a href="healthz">/trading/healthz</a></p>
        <p class="muted">单 worker · SQLite WAL · 监听 127.0.0.1:8001</p>
    </div>
</body>
</html>"""


@app.get('/', response_class=HTMLResponse)
def index():
    """占位首页"""
    return INDEX_HTML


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
