# -*- coding: utf-8 -*-
"""
统一配置模块

所有路径默认基于项目根目录，避免依赖进程工作目录（CWD）。
可通过环境变量覆盖，便于本地开发与服务器部署使用同一份代码：

    TRADING_DATA_DIR    数据目录，默认 <项目根>/data
    TRADING_DB_PATH     SQLite 数据库路径，默认 <TRADING_DATA_DIR>/stock_data.db
    TRADING_LOG_DIR     日志目录，默认 <项目根>/logs
    TRADING_EXCEL_PATH  交易流水 Excel 路径

服务器部署示例：
    TRADING_DB_PATH=/srv/trading_list/data/stock_data.db
"""

import os

# 项目版本号唯一来源：桌面 GUI 标题、Web 应用与接口、README 徽章均以此为准
VERSION = '0.1.0'

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.environ.get('TRADING_DATA_DIR') or os.path.join(PROJECT_ROOT, 'data')
DB_PATH = os.environ.get('TRADING_DB_PATH') or os.path.join(DATA_DIR, 'stock_data.db')
LOG_DIR = os.environ.get('TRADING_LOG_DIR') or os.path.join(PROJECT_ROOT, 'logs')

# 本地默认仍兼容原来的 OneDrive 路径；不存在时回退到项目根目录
_LEGACY_EXCEL_PATH = r'D:\OneDrive\文档\个人财务\交易流水.xlsx'
EXCEL_PATH = (
    os.environ.get('TRADING_EXCEL_PATH')
    or (_LEGACY_EXCEL_PATH if os.path.exists(_LEGACY_EXCEL_PATH)
        else os.path.join(PROJECT_ROOT, '交易流水.xlsx'))
)
