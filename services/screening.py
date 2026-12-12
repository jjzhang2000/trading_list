# -*- coding: utf-8 -*-
"""
筛选编排服务

从 list_gui.py 抽出的与界面无关的逻辑：
    - 筛选管线（五指标依次过滤）
    - 指标补算、总分计算、总分升降趋势
    - ER 计算
    - 筛选结果构建与排序
    - 持仓 ATR 止损标记
    - 启动时从缓存加载持仓/历史数据
    - 股票/ETF/持仓/历史完整筛选编排

所有进度信息通过 progress_cb(message) 回调输出，不依赖 tkinter。
"""

import os
import sys
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data import migrate_trades, read_data
from data.read_data import get_latest_indicators, get_latest_trading_dates
from tech import (
    atr_stop,
    bollingerband,
    occross,
    supertrend,
    trend_score,
    vegas,
    vp_slope,
)
from utils.errors import TaskCancelled
from utils.logger import get_logger

logger = get_logger(__name__)

ProgressCallback = Optional[Callable[[str], None]]
StageCallback = Optional[Callable[[int, int, str], None]]
CancelCheck = Optional[Callable[[], bool]]


def _emit(progress_cb: ProgressCallback, message: str) -> None:
    """输出进度信息；未提供回调时静默。"""
    if progress_cb:
        progress_cb(message)


def _check_cancel(is_cancelled: CancelCheck) -> None:
    """取消检查；已请求取消时抛出 TaskCancelled。"""
    if is_cancelled and is_cancelled():
        raise TaskCancelled()


def _stage(stage_cb: StageCallback, current: int, total: int, message: str) -> None:
    """更新阶段进度。"""
    if stage_cb:
        stage_cb(current, total, message)


def get_holding_codes() -> List[str]:
    """从数据库交易流水读取持仓股票代码（净持仓数量>0）"""
    codes = migrate_trades.get_holding_position_codes()
    logger.info(f"读取到 {len(codes)} 只持仓股票")
    return codes


def compute_er(stock_code: str, date: str, period: int = 10) -> Optional[float]:
    """计算效率系数 ER（Efficiency Ratio），仅用于展示，不参与筛选、不计入总分。

    Args:
        stock_code: 股票代码
        date: 截止日期（YYYY-MM-DD格式）
        period: ER 窗口，默认10个交易日

    Returns:
        有方向 ER 值（-1~1，正值表示上涨、负值表示下跌），数据不足返回 None
    """
    df = read_data.get_stock_price_before_date(stock_code, date, limit=period + 1)
    if df is None or len(df) < period + 1:
        return None
    closes = df['close'].astype(float).tolist()
    # 带方向的净位移：不取绝对值，符号即涨跌方向
    net_change = closes[-1] - closes[-(period + 1)]
    volatility = sum(abs(closes[i] - closes[i - 1]) for i in range(len(closes) - period, len(closes)))
    if volatility == 0:
        return 0.0
    return net_change / volatility


def _read_indicator_values(stock_code: str, date: str) -> Dict[str, int]:
    """按 cache-first 口径读取 5 个指标值，缺失按 0 计。

    各指标 getter 在缓存未命中时会自行计算并写入 stock_indicators，
    筛选、查询、补算三处共用本函数，保证取值口径一致。
    """
    return {
        'supertrend': round(supertrend._get_st_signal(stock_code, date) or 0),
        'vegas': vegas.get_vegas_value(stock_code, date) or 0,
        'bollingerbands': bollingerband.get_bb_value(stock_code, date) or 0,
        'openclosecross': occross.get_occ_value(stock_code, date) or 0,
        'volumeprofile': vp_slope.get_vp_value(stock_code, date) or 0,
    }


def compute_total_for_date(stock_code: str, date: str) -> int:
    """计算某股票在指定日期的加权总分（优先读缓存，未命中则计算并缓存）"""
    return trend_score.weighted_total(_read_indicator_values(stock_code, date))


# 总分连涨/连跌的判定天数（前端据此加粗，后端按同一口径算连续天数）
TREND_STREAK_DAYS = 3


def _recent_totals(stock_code: str, current_total: int, count: int) -> List[int]:
    """取最近 count 个交易日的总分序列（升序，末位固定为 current_total）。

    与 get_score_history 同源（cache-first 读指标后加权求和），趋势判定与
    连续涨跌天数判定共用本函数，保证两处口径一致；数据不足两个交易日返回空列表。
    """
    points = get_score_history(stock_code, count)
    if len(points) < 2:
        return []
    return [p['total'] for p in points[:-1]] + [current_total]


def get_total_trend(stock_code: str, current_total: int) -> str:
    """根据最近两个交易日总分升降返回 'up' / 'down' / 'flat'"""
    totals = _recent_totals(stock_code, current_total, 2)
    if len(totals) < 2:
        return 'flat'
    if totals[-1] > totals[-2]:
        return 'up'
    if totals[-1] < totals[-2]:
        return 'down'
    return 'flat'


def get_total_streak(stock_code: str, current_total: int,
                     days: int = TREND_STREAK_DAYS) -> int:
    """统计总分连续同向涨跌天数：正数=连涨天数，负数=连跌天数，0=最新一天持平或无数据。

    口径与 get_total_trend 一致：同一批交易日、同样的总分取值，逐日比较相邻两天，
    从最新一天往前累计同向天数；不足两个交易日时返回 0。
    """
    totals = _recent_totals(stock_code, current_total, days + 1)
    if len(totals) < 2:
        return 0

    deltas = [totals[i] - totals[i - 1] for i in range(1, len(totals))]
    direction = (deltas[-1] > 0) - (deltas[-1] < 0)
    if direction == 0:
        return 0

    streak = 0
    for delta in reversed(deltas):
        if (delta > 0) - (delta < 0) != direction:
            break
        streak += 1
    return direction * streak


def get_score_history(stock_code: str, days: int = 30) -> List[dict]:
    """获取最近 days 个交易日的总分序列（按日期升序）。

    先批量读取指标缓存，完整命中的日期直接求和，避免逐日 5 次查询；
    只有缺值的日期才走原来的 cache-first 计算。
    """
    dates = get_latest_trading_dates(stock_code, days)[::-1]
    cached = read_data.get_indicators_range(stock_code, dates)
    result = []
    for date in dates:
        values = cached.get(date)
        if values and all(v is not None for v in values.values()):
            total = trend_score.weighted_total(values)
        else:
            total = compute_total_for_date(stock_code, date)
        result.append({'date': date, 'total': total})
    return result


def _codes_of(df) -> List[str]:
    """取筛选结果 DataFrame 中的股票代码列；空结果返回空列表。"""
    return df['stock_code'].tolist() if not df.empty else []


def filter_by_supertrend(date: str, codes: List[str]) -> List[str]:
    """按 SuperTrend 多头（收盘价高于 SuperTrend 线）过滤。"""
    return _codes_of(supertrend.filter_bullish_stocks(date, stock_codes=codes))


def filter_by_vegas(date: str, codes: List[str]) -> List[str]:
    """按 Vegas 多头排列且连续多头天数达标过滤。"""
    return _codes_of(vegas.filter_bullish_stocks(date, codes))


def filter_by_bollingerband(date: str, codes: List[str],
                            threshold: float = bollingerband.DEFAULT_BANDWIDTH_THRESHOLD) -> List[str]:
    """按布林带开口率阈值过滤。"""
    return _codes_of(bollingerband.filter_stocks_by_bandwidth(date, codes, threshold=threshold))


def filter_by_occross(date: str, codes: List[str]) -> List[str]:
    """按 OCC 多头过滤。"""
    return _codes_of(occross.filter_bullish_stocks(date, codes))


def filter_by_vp_slope(date: str, codes: List[str]) -> List[str]:
    """按 VP 长期斜率 slope_long > 0 过滤。"""
    return _codes_of(vp_slope.filter_stocks_by_slope(date, codes))


def run_filter_pipeline(codes: list, active_filters: list, date: str,
                        label: str, progress_cb: ProgressCallback = None,
                        is_cancelled: CancelCheck = None) -> list:
    """
    对一组代码依次执行所有启用的筛选器，返回通过筛选的代码列表。

    每步的判定实现都来自 filter_by_* 单一来源，CLI 也复用同一批函数。

    Args:
        codes: 待筛选的代码列表
        active_filters: 启用的筛选器名称列表
        date: 筛选日期
        label: 日志标签（如"股票"或"ETF"）
        progress_cb: 进度回调
    Returns:
        通过所有筛选器的代码列表
    """
    steps = [
        ('supertrend', 'SuperTrend筛选', filter_by_supertrend),
        ('vegas', 'Vegas通道筛选', filter_by_vegas),
        ('bollingerband', '布林带筛选', filter_by_bollingerband),
        ('occross', 'OCC指标筛选', filter_by_occross),
        ('vp_slope', 'VP Slope筛选', filter_by_vp_slope),
    ]

    for name, title, func in steps:
        if name not in active_filters or not codes:
            continue
        _check_cancel(is_cancelled)
        _emit(progress_cb, f"[{label}] {title} - 输入: {len(codes)}")
        codes = func(date, codes)
        _emit(progress_cb, f"[{label}] {title} - 输出: {len(codes)}")
        if not codes:
            return []

    return codes


def score_and_build_items(codes: list, date: str, code_to_name: dict,
                          progress_cb: ProgressCallback = None,
                          is_cancelled: CancelCheck = None) -> list:
    """
    对筛选通过的代码计算趋势强度评分，构建展示用的item列表。

    Args:
        codes: 筛选通过的代码列表
        date: 筛选日期
        code_to_name: 代码→名称映射
        progress_cb: 进度回调
    Returns:
        包含指标值的dict列表
    """
    if not codes:
        return []

    _check_cancel(is_cancelled)
    _emit(progress_cb, "计算趋势强度评分...")
    strength_df = trend_score.rank_stocks_by_strength(
        codes, date, cancel_cb=is_cancelled)

    if not strength_df.empty:
        items = []
        for _, row in strength_df.iterrows():
            _check_cancel(is_cancelled)
            items.append({
                'code': row['stock_code'],
                'name': row['stock_name'],
                'supertrend': int(row.get('supertrend', 0) or 0),
                'vegas': int(row.get('vegas', 0) or 0),
                'bollingerbands': int(row.get('bollingerbands', 0) or 0),
                'occross': int(row.get('openclosecross', 0) or 0),
                'volumeprofile': int(row.get('volumeprofile', 0) or 0),
                'er': compute_er(row['stock_code'], date),
                'total': int(row['strength_score']),
            })
        for item in items:
            _check_cancel(is_cancelled)
            # 一次取连续涨跌天数，正负号即趋势方向，避免重复查库
            streak = get_total_streak(item['code'], item['total'])
            item['trend_streak'] = streak
            item['trend'] = 'up' if streak > 0 else 'down' if streak < 0 else 'flat'
        return items
    else:
        return [{'code': c, 'name': code_to_name.get(c, ''), 'er': compute_er(c, date),
                 'total': 0, 'trend': 'flat'}
                for c in sorted(codes)]


def compute_indicators(codes: list, date: str, progress_cb: ProgressCallback = None,
                       is_cancelled: CancelCheck = None) -> None:
    """为指定代码列表补算所有指标（未经过筛选循环，DB中无缓存）"""
    if not codes:
        return
    _emit(progress_cb, f"补算 {len(codes)} 只股票指标...")
    for hcode in codes:
        _check_cancel(is_cancelled)
        _read_indicator_values(hcode, date)


def build_items_from_saved(codes: List[str], code_to_name: dict) -> List[dict]:
    """从 stock_indicators 表最新保存的指标数据构建展示项，按总分降序，不重新计算指标"""
    items = []
    for code in codes:
        row = get_latest_indicators(code)
        if row is None:
            continue
        st = row.get('supertrend') or 0
        vg = row.get('vegas') or 0
        bb = row.get('bollingerbands') or 0
        oc = row.get('openclosecross') or 0
        vp = row.get('volumeprofile') or 0
        items.append({
            'code': code,
            'name': code_to_name.get(code, code),
            'supertrend': st,
            'vegas': vg,
            'bollingerbands': bb,
            'occross': oc,
            'volumeprofile': vp,
            'er': None,
            'total': trend_score.weighted_total({
                'supertrend': st, 'vegas': vg, 'bollingerbands': bb,
                'openclosecross': oc, 'volumeprofile': vp,
            }),
        })
    items.sort(key=lambda x: x['total'], reverse=True)
    return items


def mark_stop_loss(items: List[dict]) -> None:
    """为持仓items标记是否跌破 ATR(14)×3 移动止损线（供表格整行加粗）。

    缺少买入记录或历史数据不足时跳过，标记为 False，不报错。
    """
    for item in items:
        item['stop_loss'] = False
        code = item.get('code')
        if not code:
            continue
        entry = migrate_trades.get_current_holding_entry(code)
        if not entry:
            continue
        entry_date, entry_price = entry
        try:
            item['stop_loss'] = atr_stop.is_below_atr_stop(code, entry_date, entry_price)
        except Exception as e:
            logger.warning(f"计算 {code} ATR止损线失败: {e}")
            item['stop_loss'] = False


def load_startup_holdings_history() -> Tuple[List[dict], List[dict]]:
    """程序启动时从缓存加载持仓/历史两个tab的最新保存指标数据。

    Returns:
        (持仓items, 历史items)；读取失败时返回 ([], [])
    """
    try:
        holding_codes = set(get_holding_codes())
        closed_codes = set(migrate_trades.get_closed_position_codes())
        code_to_name = {}
        for code, name in read_data.get_all_stock_codes_with_names():
            code_to_name[code] = name or code
    except Exception as e:
        logger.warning(f"启动加载持仓/历史失败: {e}")
        return [], []

    holding_items = build_items_from_saved([c for c in sorted(holding_codes)], code_to_name)
    mark_stop_loss(holding_items)
    history_codes = [c for c in sorted(closed_codes) if c not in holding_codes]
    history_items = build_items_from_saved(history_codes, code_to_name)
    return holding_items, history_items


def build_query_item(stock_code: str, date: str, name: str) -> dict:
    """计算单只股票当前日期的指标值、ER、总分与趋势，供查询tab展示。"""
    values = _read_indicator_values(stock_code, date)
    er_val = compute_er(stock_code, date)

    total = trend_score.weighted_total(values)

    return {
        'code': stock_code,
        'name': name,
        'supertrend': values['supertrend'],
        'vegas': values['vegas'],
        'bollingerbands': values['bollingerbands'],
        'occross': values['openclosecross'],
        'volumeprofile': values['volumeprofile'],
        'er': er_val,
        'total': total,
        'trend': get_total_trend(stock_code, total),
    }


def run_screening(stock_list: list, active_filters: list, date: str,
                  progress_cb: ProgressCallback = None,
                  stage_cb: StageCallback = None,
                  is_cancelled: CancelCheck = None) -> Dict[str, List[dict]]:
    """
    执行完整筛选编排：股票、ETF、持仓、历史四组。

    Args:
        stock_list: [(代码, 名称), ...]
        active_filters: 启用的筛选器名称列表
        date: 筛选日期
        progress_cb: 日志回调
        stage_cb: 阶段进度回调 (current, total, message)
        is_cancelled: 取消检查回调
    Returns:
        {'stock': [...], 'etf': [...], 'holding': [...], 'history': [...]}
    """
    total_stages = 8
    _check_cancel(is_cancelled)
    _stage(stage_cb, 0, total_stages, '准备筛选')

    all_codes = [code for code, name in stock_list]
    code_to_name = {code: name for code, name in stock_list}

    # 读取持仓
    holding_codes = set(get_holding_codes())

    # 按前缀分组（扣除持仓）
    stock_codes = [c for c in all_codes if c.startswith('60') and c not in holding_codes]
    etf_codes = [c for c in all_codes if c.startswith('5') and c not in holding_codes]
    holding_list = [c for c in all_codes if c in holding_codes]

    _emit(progress_cb,
          f"分组: 股票 {len(stock_codes)} 只, ETF {len(etf_codes)} 只, 持仓 {len(holding_list)} 只")

    # === 股票筛选（60开头，扣除持仓）===
    _emit(progress_cb, "=== 股票筛选开始 ===")
    stock_filtered = run_filter_pipeline(
        stock_codes, active_filters, date, '股票', progress_cb, is_cancelled)
    _stage(stage_cb, 1, total_stages, '股票筛选完成')
    stock_items = score_and_build_items(
        stock_filtered, date, code_to_name, progress_cb, is_cancelled)
    _stage(stage_cb, 2, total_stages, '股票评分完成')

    # === ETF筛选（5开头，扣除持仓）===
    _emit(progress_cb, "=== ETF筛选开始 ===")
    etf_filtered = run_filter_pipeline(
        etf_codes, active_filters, date, 'ETF', progress_cb, is_cancelled)
    _stage(stage_cb, 3, total_stages, 'ETF筛选完成')
    etf_items = score_and_build_items(
        etf_filtered, date, code_to_name, progress_cb, is_cancelled)
    _stage(stage_cb, 4, total_stages, 'ETF评分完成')

    # === 持仓股票计算（不筛选，直接计算指标）===
    _emit(progress_cb, "=== 持仓计算开始 ===")
    if holding_list:
        compute_indicators(holding_list, date, progress_cb, is_cancelled)
        _stage(stage_cb, 5, total_stages, '持仓指标补算完成')
        holding_items = score_and_build_items(
            holding_list, date, code_to_name, progress_cb, is_cancelled)
        mark_stop_loss(holding_items)
    else:
        holding_items = []
    _stage(stage_cb, 6, total_stages, '持仓计算完成')

    # === 历史（已平仓）股票计算（扣除持仓）===
    _emit(progress_cb, "=== 历史(已平仓)计算开始 ===")
    closed_codes = migrate_trades.get_closed_position_codes()
    history_codes = [c for c in closed_codes
                     if c not in holding_codes and c in code_to_name]
    if history_codes:
        compute_indicators(history_codes, date, progress_cb, is_cancelled)
    _stage(stage_cb, 7, total_stages, '历史指标补算完成')
    if history_codes:
        history_items = score_and_build_items(
            history_codes, date, code_to_name, progress_cb, is_cancelled)
    else:
        history_items = []
    _stage(stage_cb, 8, total_stages, '筛选完成')

    return {
        'stock': stock_items,
        'etf': etf_items,
        'holding': holding_items,
        'history': history_items,
    }
