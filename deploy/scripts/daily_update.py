#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""systemd timer 入口：工作日 16:10 执行一次股票数据增量更新。

与 Web 手动更新共用 services.data.run_data_update 的跨进程文件锁；
如果锁已被占用，本次定时任务安全跳过并返回 0。
"""

import json
import os
import sys
import traceback
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)

from services.data import DataUpdateBusy, run_data_update  # noqa: E402


def main() -> int:
    """运行增量更新，返回进程退出码。"""
    def log(message: str) -> None:
        print(message, flush=True)

    print(f'开始定时数据更新 {datetime.now():%Y-%m-%d %H:%M:%S}', flush=True)

    try:
        result = run_data_update(log=log)
    except DataUpdateBusy as exc:
        print(f'跳过本次定时更新：{exc}', flush=True)
        return 0
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1

    print('RESULT ' + json.dumps(result, ensure_ascii=False, default=str), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
