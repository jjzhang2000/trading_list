# -*- coding: utf-8 -*-
"""短接口路由：查询、K线、止损、总分历史、交易流水。"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from services import kline, query, screening, trades
from utils.errors import StockNotFound, TradeError
from web.schemas import TradeBuyRequest, TradeSellRequest

router = APIRouter(prefix='/api', tags=['trading'])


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
