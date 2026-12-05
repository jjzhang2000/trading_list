# -*- coding: utf-8 -*-
"""查询接口服务：单只股票的指标、ER、总分与趋势。"""

import os
import sys
from datetime import datetime
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data import read_data
from data.read_data import get_latest_trading_date
from services import screening
from utils.errors import StockNotFound


def _validate_date(date: Optional[str]) -> Optional[str]:
    if not date:
        return None
    datetime.strptime(date, '%Y-%m-%d')
    return date


def query_stock(stock_code: str, date: Optional[str] = None) -> dict:
    """
    查询单只股票在指定日期的指标值。

    Args:
        stock_code: 股票代码
        date: 日期（YYYY-MM-DD），不传则用数据库最新交易日

    Returns:
        包含 code/name/5指标/er/total/trend/date 的字典

    Raises:
        ValueError: 代码为空或日期格式错误
        StockNotFound: 股票不存在
    """
    code = (stock_code or '').strip()
    if not code:
        raise ValueError('股票代码不能为空')

    date = _validate_date(date)
    name = read_data.get_stock_name(code)
    if not name:
        raise StockNotFound(f'未找到股票 {code}')

    query_date = date or get_latest_trading_date() or datetime.now().strftime('%Y-%m-%d')
    item = screening.build_query_item(code, query_date, name)
    item['date'] = query_date
    return item
