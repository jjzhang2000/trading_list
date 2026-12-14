# -*- coding: utf-8 -*-
"""
SQLite 连接助手

统一数据库路径与连接参数：
    - busy_timeout=5000，降低并发写入时 "database is locked" 的概率
    - 首次写连接启用 WAL，读写可并发进行

两种取连接方式：
    - connect_db()   新建连接，调用方负责 close（一次性脚本 / 初始化用）
    - get_connection() 取当前线程复用的共享连接，调用方不要 close

为什么复用连接：
    SQLite 关闭最后一个连接时会删除 -wal/-shm 文件。筛选链路每个指标都
    开关一次连接，全市场扫描一轮上万次开关，等于上万次文件创建/删除，
    这些删除会被环境重定向进回收站，形成大量 stock_data.db-wal/-shm 堆积。
    复用连接后，进程存活期间 -wal/-shm 常驻，不再反复创建与删除。

为什么只读连接不用 immutable=1：
    immutable=1 会让 SQLite 完全忽略 -wal 文件（已实测：WAL 中未 checkpoint
    的数据读不到）。本库是 WAL 模式且写入后 WAL 中仍有数据，immutable 读会
    读到旧值甚至空表。因此只读连接使用 mode=ro：SQLite 保证不写库、不写
    WAL，配合连接常驻复用即可避免 -wal/-shm 的创建与删除抖动。
"""

import os
import sqlite3
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH

# 每个进程每个库只初始化一次 WAL，避免每次连接都申请写锁
_wal_initialized = set()
_wal_lock = threading.Lock()

# 线程内复用的连接：{ (abs_path, readonly): Connection }
_local = threading.local()


def _thread_connections() -> dict:
    """当前线程的连接缓存字典。"""
    conns = getattr(_local, 'connections', None)
    if conns is None:
        conns = {}
        _local.connections = conns
    return conns


def connect_db(db_path: str = None, readonly: bool = False) -> sqlite3.Connection:
    """
    新建数据库连接并应用统一 PRAGMA，调用方负责 close。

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
        with _wal_lock:
            if path not in _wal_initialized:
                conn.execute('PRAGMA journal_mode=WAL')
                conn.execute('PRAGMA synchronous=NORMAL')
                _wal_initialized.add(path)

    return conn


def get_connection(db_path: str = None, readonly: bool = False) -> sqlite3.Connection:
    """
    取当前线程复用的共享连接（不要 close）。

    同一线程内按 (绝对路径, 读写模式) 缓存连接，供筛选、查询、指标批量读取
    等高频路径复用，避免每个指标开关一次连接导致 -wal/-shm 反复创建删除。

    Args:
        db_path: 数据库路径，默认取 config.DB_PATH
        readonly: 是否只读连接（mode=ro，不写库、不写 WAL）

    Returns:
        sqlite3.Connection，生命周期与线程相同，调用方不得 close
    """
    path = os.path.abspath(db_path or DB_PATH)
    key = (path, bool(readonly))

    conns = _thread_connections()
    conn = conns.get(key)
    if conn is not None:
        return conn

    conn = connect_db(path, readonly=readonly)
    conns[key] = conn
    return conn
