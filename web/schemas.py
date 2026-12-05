# -*- coding: utf-8 -*-
"""接口请求模型。"""

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

FILTER_NAMES = ['supertrend', 'vegas', 'bollingerband', 'occross', 'vp_slope']


class ScreenJobRequest(BaseModel):
    filters: List[Literal[
        'supertrend', 'vegas', 'bollingerband', 'occross', 'vp_slope'
    ]] = Field(default_factory=lambda: list(FILTER_NAMES))
    date: Optional[str] = None


class DataUpdateJobRequest(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    max_workers: int = Field(default=3, ge=1, le=5)


class DailyStrategyJobRequest(BaseModel):
    date: Optional[str] = None


class TradeBuyRequest(BaseModel):
    code: str
    date: Optional[str] = None
    account: str = '40'
    quantity: int = Field(default=100, gt=0)


class TradeSellRequest(BaseModel):
    code: str
    date: Optional[str] = None
