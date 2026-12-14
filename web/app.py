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
import threading
import time

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH, VERSION
from data.db import get_connection
from utils.logger import get_logger
from web.routers.api import router as api_router
from web.routers.jobs import router as jobs_router

logger = get_logger(__name__)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')

app = FastAPI(
    title='Trading List',
    version=VERSION,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.include_router(api_router)
app.include_router(jobs_router)


@app.get('/api/version')
def get_version():
    """返回项目版本号，唯一来源为 config.VERSION。"""
    return {'version': VERSION}


@app.get('/healthz')
def healthz():
    """检查数据库可读并返回最新交易日。"""
    try:
        conn = get_connection(readonly=True)
        row = conn.execute('SELECT MAX(date) FROM stock_daily').fetchone()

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


def _warmup_indicators() -> None:
    """在后台触发 pandas_ta/numba 首次编译，避免用户首次点击时长时间等待。"""
    started = time.time()
    try:
        import pandas as pd
        import pandas_ta as ta

        n = 220
        close = pd.Series([10 + i * 0.01 for i in range(n)])
        df = pd.DataFrame({
            'open': close - 0.02,
            'high': close + 0.05,
            'low': close - 0.05,
            'close': close,
            'volume': [100000] * n,
        })

        ta.supertrend(df['high'], df['low'], df['close'], length=10, multiplier=3)
        ta.bbands(df['close'], length=20, std=2, mamode='ema')
        for func in (ta.ema, ta.sma, ta.wma, ta.dema, ta.tema):
            func(df['open'], length=12)
            func(df['close'], length=12)
        ta.atr(df['high'], df['low'], df['close'], length=14)
        ta.linreg(df['close'], length=100, angle=False, intercept=False)
        logger.info('指标计算预热完成，耗时 %.2fs', time.time() - started)
    except Exception as exc:  # noqa: BLE001
        logger.warning('指标计算预热失败: %s', exc)


# 常驻只读连接：进程存活期间持有 WAL 索引，避免 -wal/-shm 反复创建与删除
_keepalive_conn = None


@app.on_event('startup')
def _startup_warmup() -> None:
    """启动后异步预热，不阻塞服务就绪；同时保持一个常驻只读连接。"""
    global _keepalive_conn
    _keepalive_conn = get_connection(readonly=True)
    threading.Thread(
        target=_warmup_indicators,
        daemon=True,
        name='indicator-warmup',
    ).start()


# 静态前端挂在最后，避免覆盖上面的接口路由
app.mount('/', StaticFiles(directory=STATIC_DIR, html=True), name='static')
