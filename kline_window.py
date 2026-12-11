# -*- coding: utf-8 -*-
"""
K线图窗口模块（桌面端 pywebview 宿主）

页面单一数据源：`web/static/kline.html`。
桌面端与 Web 端的差异只有「数据/状态存取」与「图表库来源」两处，
全部收敛在本模块的 _DESKTOP_PLATFORM_SCRIPT：
    - 数据接口：Web 用 fetch，桌面端用 pywebview 的 js_api（KLineAPI）
    - UI 状态：Web 用 localStorage，桌面端用 window_state.json
    - 图表库：Web 用 web/static/vendor 下的本地文件，桌面端内联同一份文件（无静态资源目录、免 CDN）
改动 kline.html 时无需再同步第二份 HTML；若页面结构变化导致取不到标记，本模块会显式报错。
"""

import multiprocessing
import os
import time
from datetime import datetime, timedelta
from typing import Dict, List

from data import read_data
from utils.logger import get_logger
from utils.window_state import load_window_state, save_window_state

logger = get_logger(__name__)

WEB_STATIC_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'web', 'static')
KLINE_HTML_PATH = os.path.join(WEB_STATIC_DIR, 'kline.html')
VENDOR_JS_PATH = os.path.join(
    WEB_STATIC_DIR, 'vendor', 'lightweight-charts.standalone.production.js')

# kline.html 中必须存在的两个替换锚点，缺失即说明页面结构已变，需同步本模块
_VENDOR_TAG = '<script src="vendor/lightweight-charts.standalone.production.js"></script>'
_PLATFORM_HOOK_KEY = 'KLINE_PLATFORM_HOOK'

# 桌面端平台适配层：实现 kline.html 中 webPlatform 的同名方法
_DESKTOP_PLATFORM_SCRIPT = '''    <script>
        window.__KLINE_PLATFORM__ = {
            // pywebview 的 api 在页面加载后才注入，需轮询等待
            prepare: () => new Promise((resolve) => {
                if (window.pywebview && window.pywebview.api) {
                    resolve();
                    return;
                }
                const check = () => {
                    if (window.pywebview && window.pywebview.api) {
                        resolve();
                    } else {
                        setTimeout(check, 100);
                    }
                };
                check();
            }),
            getKlineData: (stockCode, days) => window.pywebview.api.get_kline_data(stockCode, days),
            getAtrStopInfo: (stockCode) => window.pywebview.api.get_atr_stop_info(stockCode),
            loadUiState: () => window.pywebview.api.get_ui_state(),
            saveUiState: (state) => {
                if (window.pywebview && window.pywebview.api && window.pywebview.api.save_ui_state) {
                    window.pywebview.api.save_ui_state(state);
                }
            },
            // 桌面端窗口标题固定为「K线图」，不随股票切换
            updateDocumentTitle: () => {},
            idleTitle: 'K线图',
        };
    </script>'''


def _read_text(path: str) -> str:
    """读取 UTF-8 文本文件。"""
    with open(path, 'r', encoding='utf-8') as fh:
        return fh.read()


def get_kline_html() -> str:
    """
    由 web/static/kline.html 生成桌面端（pywebview）页面。

    替换两处：内联图表库、注入桌面端平台适配层；其余 HTML/CSS/JS 与 Web 端完全一致。

    Raises:
        RuntimeError: kline.html 缺少锚点（页面结构变更后需同步本模块）
    """
    html = _read_text(KLINE_HTML_PATH)

    if _VENDOR_TAG not in html:
        raise RuntimeError('kline.html 未找到图表库 script 标签，无法生成桌面端页面')
    vendor_js = _read_text(VENDOR_JS_PATH)
    html = html.replace(_VENDOR_TAG, f'<script>\n{vendor_js}\n</script>')

    lines = html.split('\n')
    for index, line in enumerate(lines):
        if _PLATFORM_HOOK_KEY in line:
            lines[index] = _DESKTOP_PLATFORM_SCRIPT
            break
    else:
        raise RuntimeError('kline.html 缺少 KLINE_PLATFORM_HOOK 标记，无法生成桌面端页面')

    return '\n'.join(lines)


class KLineAPI:
    """K线图数据API（供JavaScript调用）"""

    def get_ui_state(self) -> Dict:
        """
        获取K线窗口UI状态（复选框选中状态与可视范围）

        Returns:
            包含 vegas、bollinger、ama 复选框状态及 visibleFrom、visibleBars 的字典
        """
        state = load_window_state('kline_ui') or {}
        return {
            'vegas': bool(state.get('vegas', False)),
            'bollinger': bool(state.get('bollinger', False)),
            'ama': bool(state.get('ama', False)),
            'atrStop': state.get('atrStop'),
            'visibleFrom': state.get('visibleFrom'),
            'visibleBars': state.get('visibleBars'),
        }

    def save_ui_state(self, state: Dict) -> None:
        """
        保存K线窗口UI状态

        Args:
            state: 包含 vegas、bollinger、ama、atrStop、visibleFrom、visibleBars 的字典
        """
        save_window_state('kline_ui', {
            'vegas': bool(state.get('vegas', False)),
            'bollinger': bool(state.get('bollinger', False)),
            'ama': bool(state.get('ama', False)),
            'atrStop': state.get('atrStop'),
            'visibleFrom': state.get('visibleFrom'),
            'visibleBars': state.get('visibleBars'),
        })

    def get_kline_data(self, stock_code: str, days: int = 120) -> List[Dict]:
        """
        获取K线数据

        Args:
            stock_code: 股票代码
            days: 获取天数

        Returns:
            K线数据列表
        """
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')

        df = read_data.get_stock_price_in_range(stock_code, start_date, end_date)

        if df.empty:
            return []

        result = []
        for _, row in df.iterrows():
            result.append({
                'date': row['date'].strftime('%Y-%m-%d'),
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': int(row['volume']),
            })

        return result

    def get_atr_stop_info(self, stock_code: str) -> Dict:
        """
        获取当前持仓股的 ATR(14)×3 移动止损信息。

        与持仓 tab 止损加粗共用 tech.atr_stop，保证口径完全一致。

        Args:
            stock_code: 股票代码

        Returns:
            可用时包含 available=True 及止损线序列、最新止损价、是否跌破；
            非持仓股、无买入记录或数据不足时返回 {'available': False}
        """
        try:
            from tech import atr_stop
            return atr_stop.get_holding_stop_info(stock_code)
        except Exception as e:
            logger.warning(f"获取 {stock_code} ATR止损信息失败: {e}")
            return {'available': False}


class KLineWindow:
    """K线图窗口类 - 单窗口，只显示最新双击的股票"""

    def __init__(self):
        """初始化K线图窗口"""
        self._process = None
        self._cmd_queue = None

    def show(self, stock_code: str, stock_name: str):
        """
        显示K线图（只显示最新双击的股票）

        Args:
            stock_code: 股票代码
            stock_name: 股票名称
        """
        try:
            # 如果进程不存在，启动新进程
            if self._process is None or not self._process.is_alive():
                logger.info(f"启动K线图进程: {stock_code} - {stock_name}")

                # 创建命令队列
                self._cmd_queue = multiprocessing.Queue()

                # 导入并启动子进程
                from kline_standalone import run_kline_window
                self._process = multiprocessing.Process(
                    target=run_kline_window,
                    args=(self._cmd_queue,)
                )
                self._process.daemon = True
                self._process.start()

                logger.info(f"K线图进程已启动，PID: {self._process.pid}")

                # 等待窗口初始化
                time.sleep(1)

            # 发送显示股票命令（只显示最新双击的股票）
            if self._cmd_queue is not None:
                self._cmd_queue.put({
                    'action': 'show_stock',
                    'stock_code': stock_code,
                    'stock_name': stock_name
                })
                logger.info(f"发送显示股票命令: {stock_code} - {stock_name}")

        except Exception as e:
            logger.error(f"显示K线图失败: {e}", exc_info=True)

    def close(self):
        """关闭K线图窗口"""
        if self._process and self._process.is_alive():
            try:
                # 发送关闭命令
                if self._cmd_queue is not None:
                    self._cmd_queue.put({'action': 'close'})

                # 等待进程退出
                self._process.join(timeout=2)

                # 如果进程仍在运行，强制终止
                if self._process.is_alive():
                    self._process.terminate()
                    self._process.join(timeout=1)
            except Exception as e:
                logger.error(f"关闭K线图窗口失败: {e}", exc_info=True)

        # 清理队列
        if self._cmd_queue is not None:
            try:
                self._cmd_queue.close()
                self._cmd_queue.join_thread()
            except Exception:
                logger.warning("清理K线图命令队列失败", exc_info=True)

        self._process = None
        self._cmd_queue = None
        logger.info("K线图窗口已关闭")
