#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
多指标加权评分模块

总分 = 3×supertrend + vegas + openclosecross + volumeprofile
（布林带权重为 0，不计入总分；权重唯一定义见 SCORE_WEIGHTS）
指标值均从 stock_indicators 表读取（-100 ~ 100 的整数），按权重加权求和即为总分。
"""

import pandas as pd
from typing import Optional, List, Dict, Mapping
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from data.read_data import get_stock_name, get_indicator, INDICATOR_COLUMNS
from utils.errors import TaskCancelled
from utils.logger import get_logger

logger = get_logger(__name__)

# 总分权重（唯一来源）：SuperTrend×3 + Vegas + OCC + VP，布林带不计入
SCORE_WEIGHTS = {
    'supertrend': 3,
    'vegas': 1,
    'bollingerbands': 0,
    'openclosecross': 1,
    'volumeprofile': 1,
}


def weighted_total(values: Mapping[str, Optional[int]]) -> int:
    """按 SCORE_WEIGHTS 计算加权总分，缺失指标按 0 计入。

    筛选排序、持仓/历史缓存展示、查询、总分曲线、CLI 均调用本函数，
    保证各处总分口径一致。

    Args:
        values: {指标列名: 指标值}，列名见 SCORE_WEIGHTS

    Returns:
        加权总分（int）
    """
    return sum(int(values.get(col) or 0) * weight
               for col, weight in SCORE_WEIGHTS.items())


def get_stock_score(stock_code: str, date: str) -> Optional[Dict]:
    """
    从 stock_indicators 读取5个指标值并按权重计算总分

    Args:
        stock_code: 股票代码
        date: 日期（YYYY-MM-DD格式）

    Returns:
        字典，包含 stock_code, stock_name, 5个指标值, strength_score（加权总分）
        如果股票名称不存在则返回None
    """
    name = get_stock_name(stock_code)
    if not name:
        return None

    values = {}
    for col in INDICATOR_COLUMNS:
        v = get_indicator(stock_code, date, col)
        values[col] = v if v is not None else 0

    return {
        'stock_code': stock_code,
        'stock_name': name,
        **values,
        'strength_score': weighted_total(values),
    }


def rank_stocks_by_strength(stock_codes: List[str], date: str,
                            holding_codes: List[str] = None,
                            cancel_cb=None) -> pd.DataFrame:
    """
    按加权总分降序排列

    Args:
        stock_codes: 股票代码列表
        date: 日期（YYYY-MM-DD格式）
        holding_codes: 持仓股票代码列表（会在股票名称前加*标记）
        cancel_cb: 取消检查回调，返回 True 时抛出 TaskCancelled

    Returns:
        DataFrame，按 strength_score 降序排列
    """
    if holding_codes is None:
        holding_codes = []
    holding_set = set(holding_codes)

    logger.info(f"开始计算 {len(stock_codes)} 只股票的指标加权评分...")

    results = []
    for i, code in enumerate(stock_codes):
        if cancel_cb and cancel_cb():
            raise TaskCancelled()
        if (i + 1) % 100 == 0:
            logger.info(f"  处理进度: {i + 1}/{len(stock_codes)}")

        score = get_stock_score(code, date)
        if score is not None:
            results.append(score)

    if not results:
        logger.info("无有效数据")
        return pd.DataFrame()

    df = pd.DataFrame(results)

    # 持仓股票名称前加*标记
    if holding_set:
        df['stock_name'] = df.apply(
            lambda row: '*' + row['stock_name'] if row['stock_code'] in holding_set else row['stock_name'],
            axis=1
        )

    df = df.sort_values('strength_score', ascending=False).reset_index(drop=True)
    df['rank'] = range(1, len(df) + 1)

    cols = ['rank', 'stock_code', 'stock_name', 'strength_score',
            'supertrend', 'vegas', 'bollingerbands', 'openclosecross', 'volumeprofile']
    df = df[cols]

    logger.info(f"加权评分完成，共 {len(df)} 只股票")

    return df


def main():
    """测试函数"""
    logger.info("=" * 70)
    logger.info("测试多指标加权评分模块")
    logger.info("=" * 70)

    test_codes = ['600010', '600026', '600036']
    date = '2026-03-15'

    df = rank_stocks_by_strength(test_codes, date)

    if not df.empty:
        logger.info("\n排序结果:")
        for _, row in df.iterrows():
            logger.info(f"  {row['rank']}. {row['stock_code']} {row['stock_name']}: "
                        f"{row['strength_score']}分 "
                        f"(ST={row['supertrend']} VG={row['vegas']} "
                        f"BB={row['bollingerbands']} OC={row['openclosecross']} VP={row['volumeprofile']})")

    logger.info("=" * 70)
    logger.info("测试完成")
    logger.info("=" * 70)


if __name__ == '__main__':
    main()
