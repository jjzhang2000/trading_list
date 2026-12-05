# -*- coding: utf-8 -*-
"""跨层共用的异常类型。"""


class TaskCancelled(Exception):
    """长任务被取消。"""


class StockNotFound(Exception):
    """股票代码不存在。"""


class TradeError(Exception):
    """交易记录操作失败（无可卖持仓、无收盘价等）。"""
