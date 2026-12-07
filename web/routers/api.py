# -*- coding: utf-8 -*-
"""短接口路由：查询、K线、止损、总分历史、交易流水。"""

import os
import shutil
import tempfile
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from data.migrate_trades import migrate_trade_records_detailed
from data.read_data import get_latest_trading_date
from services import kline, query, screening, trades
from utils.errors import StockNotFound, TradeError
from utils.logger import get_logger
from web.schemas import TradeBuyRequest, TradeSellRequest

router = APIRouter(prefix='/api', tags=['trading'])
logger = get_logger(__name__)

# 与 nginx 的 client_max_body_size（105m）对齐，服务端限制为 20MB
MAX_TRADE_UPLOAD_BYTES = 20 * 1024 * 1024


@router.get('/holdings-history')
def get_holdings_history():
    """从缓存加载持仓与历史（已平仓）股票指标，供页面启动时展示。"""
    holding, history = screening.load_startup_holdings_history()
    return {'holding': holding, 'history': history}


@router.get('/query/{code}')
def query_stock(code: str, date: Optional[str] = Query(default=None)):
    """查询单只股票指标与总分。"""
    try:
        return query.query_stock(code, date)
    except StockNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get('/kline/{code}')
def get_kline(code: str,
              days: int = Query(default=2000, ge=1, le=10000)):
    """获取 K 线数据（默认约 5 年）。"""
    return {
        'code': code,
        'days': days,
        'data': kline.get_kline_data(code, days),
    }


@router.get('/holdings/{code}/atr-stop')
def get_atr_stop(code: str):
    """获取当前持仓股的 ATR(14)×3 止损信息。"""
    return kline.get_atr_stop_info(code)


@router.get('/score-history/{code}')
def get_score_history(code: str,
                      days: int = Query(default=30, ge=1, le=250)):
    """获取最近 N 个交易日的总分序列。"""
    return {
        'code': code,
        'days': days,
        'points': screening.get_score_history(code, days),
    }


@router.get('/trades/stats')
def get_trade_stats():
    """各账户现金流水、已实现盈亏与持仓浮盈统计。"""
    return trades.get_trade_stats()


@router.get('/status/dates')
def get_status_dates():
    """左侧状态栏：最新股票历史日期与最新证券交易日期。"""
    return {
        'stock_date': get_latest_trading_date(),
        'trade_date': trades.get_latest_trade_date(),
    }


@router.post('/trades/import')
async def import_trade_records(request: Request,
                               filename: str = Query(default='trades.xlsx')):
    """上传 Excel 交易流水，保存到临时目录后执行迁移并返回统计结果。"""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        raise HTTPException(status_code=400, detail='仅支持 Excel 文件（.xlsx/.xls）')

    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail='上传文件为空')
    if len(body) > MAX_TRADE_UPLOAD_BYTES:
        raise HTTPException(status_code=413,
                            detail='文件超过 20MB 限制，请拆分后再上传')

    tmp_dir = tempfile.mkdtemp(prefix='trade_import_')
    tmp_path = os.path.join(tmp_dir, 'trades' + ext)
    try:
        with open(tmp_path, 'wb') as fh:
            fh.write(body)
        result = await run_in_threadpool(migrate_trade_records_detailed, tmp_path)
    except Exception as exc:
        logger.exception('交易流水导入失败')
        raise HTTPException(status_code=500, detail=f'交易流水处理失败：{exc}')
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    logger.info(
        '交易流水导入完成：新增 %s，删除临时 %s，重复 %s，无效 %s，失败 %s',
        result['inserted'], result['deleted_temp'], result['duplicates'],
        result['invalid'], result['failed'])
    return {'ok': not result['errors'], 'filename': filename, **result}


@router.post('/trades/buy')
def buy_stock(req: TradeBuyRequest):
    """按最新收盘价记录临时买入。"""
    try:
        return trades.buy_stock(req.code, req.date, req.account, req.quantity)
    except (ValueError, TradeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post('/trades/sell')
def sell_stock(req: TradeSellRequest):
    """按最新收盘价卖出指定股票的全部持仓。"""
    try:
        return trades.sell_stock(req.code, req.date)
    except (ValueError, TradeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
