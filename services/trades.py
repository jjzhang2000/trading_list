# -*- coding: utf-8 -*-
"""交易流水接口服务。"""

import os
import sys
from datetime import datetime
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data import migrate_trades
from utils.errors import TradeError


def _trade_date(date: Optional[str]) -> str:
    if not date:
        return datetime.now().strftime('%Y-%m-%d')
    datetime.strptime(date, '%Y-%m-%d')
    return date


def get_trade_stats() -> dict:
    """汇总各账户的现金流水、已实现盈亏与当前持仓浮盈。"""
    cash_stats = migrate_trades.get_bank_cash_stats()
    pnl_stats = migrate_trades.get_trade_pnl_stats()
    valuation_stats = migrate_trades.get_holding_valuation_stats()

    accounts = []
    for row in cash_stats:
        account = row['account']
        valuation = valuation_stats.get(account, {})
        accounts.append({
            'account': account,
            'transfer_in': row['transfer_in'],
            'transfer_out': row['transfer_out'],
            'net_invest': row['net_invest'],
            'realized_pnl': round(pnl_stats.get(account, 0.0), 2),
            'market_value': valuation.get('market_value', 0.0),
            'floating_pnl': valuation.get('floating_pnl', 0.0),
        })

    return {'count': len(accounts), 'accounts': accounts}


def get_latest_trade_date() -> Optional[str]:
    """最新证券交易日期；银行转入转出按现有统计口径不计入。"""
    return migrate_trades.get_latest_trade_date()


def buy_stock(stock_code: str, date: Optional[str] = None,
              account: str = '40', quantity: int = 100) -> dict:
    """按最新收盘价记录临时买入交易。"""
    code = (stock_code or '').strip()
    if not code:
        raise ValueError('股票代码不能为空')
    if not account:
        raise ValueError('账户不能为空')
    if int(quantity) <= 0:
        raise ValueError('买入数量必须大于 0')

    trade_date = _trade_date(date)
    count, price = migrate_trades.buy_holding(
        code, trade_date, account=account, quantity=int(quantity))
    if count == 0:
        raise TradeError(f'{code} 无法获取收盘价，未记录买入')

    return {
        'action': 'buy',
        'code': code,
        'date': trade_date,
        'account': account,
        'quantity': int(quantity),
        'count': count,
        'price': price,
    }


def sell_stock(stock_code: str, date: Optional[str] = None) -> dict:
    """按最新收盘价卖出指定股票的全部账户持仓，记录临时卖出交易。"""
    code = (stock_code or '').strip()
    if not code:
        raise ValueError('股票代码不能为空')

    trade_date = _trade_date(date)
    count, price = migrate_trades.sell_holding(code, trade_date)
    if count == 0:
        raise TradeError(f'{code} 无持仓或无法获取收盘价，未记录卖出')

    return {
        'action': 'sell',
        'code': code,
        'date': trade_date,
        'count': count,
        'price': price,
    }
