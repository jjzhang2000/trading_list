# -*- coding: utf-8 -*-
"""K 线与持仓止损接口服务。"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kline_window import KLineAPI

_api = KLineAPI()


def get_kline_data(stock_code: str, days: int = 2000) -> list:
    """获取指定股票最近 days 个自然日的 K 线数据。"""
    return _api.get_kline_data(stock_code, days)


def get_atr_stop_info(stock_code: str) -> dict:
    """获取当前持仓股的 ATR(14)×3 止损信息，与持仓加粗共用同一计算。"""
    return _api.get_atr_stop_info(stock_code)
