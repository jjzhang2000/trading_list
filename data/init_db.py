#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据库初始化工具
如果股票数据库存在，则清除其中的所有历史数据；如果数据库不存在，则新建这个数据库

使用方法:
    python data/init_db.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DB_PATH
from data.db import connect_db


def init_database():
    """初始化数据库"""
    print("=" * 70)
    print("数据库初始化工具")
    print("=" * 70)
    print(f"数据库路径: {DB_PATH}")
    print("=" * 70)
    
    # 确保data目录存在
    data_dir = os.path.dirname(DB_PATH)
    if not os.path.exists(data_dir):
        os.makedirs(data_dir)
        print(f"创建目录: {data_dir}")
    
    # 检查数据库是否存在
    db_exists = os.path.exists(DB_PATH)
    
    if db_exists:
        print("数据库已存在，正在清除历史数据...")
    else:
        print("数据库不存在，正在创建新数据库...")
    
    # 连接数据库
    conn = connect_db(DB_PATH)
    cursor = conn.cursor()
    
    # 删除现有表（如果存在）
    cursor.execute('DROP TABLE IF EXISTS stock_daily')
    cursor.execute('DROP TABLE IF EXISTS stock_info')
    cursor.execute('DROP TABLE IF EXISTS stock_indicators')
    cursor.execute('DROP TABLE IF EXISTS stock_atr')
    
    # 创建股票日线数据表（前复权价格）
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stock_daily (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stock_code TEXT NOT NULL,
            date TEXT NOT NULL,
            open REAL,      -- 前复权开盘价
            high REAL,      -- 前复权最高价
            low REAL,       -- 前复权最低价
            close REAL,     -- 前复权收盘价
            volume INTEGER, -- 成交量
            UNIQUE(stock_code, date)
        )
    ''')
    
    # 创建股票信息表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stock_info (
            stock_code TEXT PRIMARY KEY,
            stock_name TEXT,
            total_records INTEGER,
            start_date TEXT,
            end_date TEXT
        )
    ''')
    
    # 创建指标缓存表（存储每只股票每天的归一化指标值，均为-100~100的整数）
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stock_indicators (
            stock_code TEXT NOT NULL,
            date TEXT NOT NULL,
            supertrend INTEGER,
            vegas INTEGER,
            bollingerbands INTEGER,
            openclosecross INTEGER,
            volumeprofile INTEGER,
            UNIQUE(stock_code, date)
        )
    ''')
    
    # 创建 ATR14 缓存表（全历史口径，供止损/回测/每日策略统一取值）
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stock_atr (
            stock_code TEXT NOT NULL,
            date TEXT NOT NULL,
            atr REAL NOT NULL,
            PRIMARY KEY (stock_code, date)
        )
    ''')
    
    # 创建索引
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_stock_daily_code_date ON stock_daily(stock_code, date)')
    # 供「最新交易日」查询使用，避免全表扫描
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_stock_daily_date ON stock_daily(date)')
    
    # 创建交易流水表（来自外部Excel，初始化时不清空）
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS trade_records (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            account        TEXT NOT NULL,
            trade_date     DATE NOT NULL,
            business_name  TEXT,
            stock_code     TEXT,
            trade_price    REAL,
            trade_quantity INTEGER,
            amount         REAL
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_trade_records_account_date ON trade_records(account, trade_date)')
    
    conn.commit()
    conn.close()
    
    if db_exists:
        print("历史数据清除完成！")
    else:
        print("数据库创建完成！")
    
    print("=" * 70)
    print("数据库初始化完成!")
    print(f"数据库文件: {DB_PATH}")
    print("=" * 70)


def main():
    """主函数"""
    init_database()


if __name__ == '__main__':
    main()
