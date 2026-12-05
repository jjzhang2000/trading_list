# -*- coding: utf-8 -*-
"""
SQLite 连接助手

统一数据库路径与连接参数：
    - busy_timeout=5000，降低并发写入时 "database is locked" 的概率
    - 首次写连接启用 WAL，读写可并发进行
"""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH

# 每个进程每个库只初始化一次 WAL，避免每次连接都申请写锁
_wal_initialized = set()


def connect_db(db_path: str = None, readonly: bool = False) -> sqlite3.Connection:
    """
    打开数据库连接并应用统一 PRAGMA。

    Args:
        db_path: 数据库路径，默认取 config.DB_PATH
        readonly: 是否只读打开（只读连接不设置 WAL）

    Returns:
        sqlite3.Connection
    """
    path = db_path or DB_PATH

    if readonly:
        conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=10)
        conn.execute('PRAGMA busy_timeout=5000')
        return conn

    conn = sqlite3.connect(path, timeout=10)
    conn.execute('PRAGMA busy_timeout=5000')

    if path not in _wal_initialized:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA synchronous=NORMAL')
        _wal_initialized.add(path)

    return conn
