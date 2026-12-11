# -*- coding: utf-8 -*-
"""
K线图独立窗口脚本

在独立进程中运行 pywebview 窗口，通过命令队列接收「切换股票 / 关闭窗口」指令，
避免 pywebview 的事件循环阻塞主 GUI 线程。
"""

import sys
import threading
import time
import traceback

from utils.window_state import load_window_state, save_window_state


def run_kline_window(cmd_queue):
    """
    K线图窗口主函数（供 multiprocessing.Process 调用）

    Args:
        cmd_queue: 命令队列，用于接收切换股票/关闭窗口的命令
    """
    try:
        import webview
        from kline_window import KLineAPI, get_kline_html

        api = KLineAPI()
        html = get_kline_html()

        # 恢复上次保存的窗口位置和尺寸
        saved = load_window_state('kline') or {}

        window = webview.create_window(
            title='K线图',
            html=html,
            width=saved.get('width', 1000),
            height=saved.get('height', 700),
            x=saved.get('x'),
            y=saved.get('y'),
            js_api=api,
            resizable=True
        )

        # 窗口加载完成标志：首条切换命令可能早于页面就绪，需等待
        window_loaded = False

        def on_loaded():
            nonlocal window_loaded
            window_loaded = True
            # 等待 JavaScript 完全初始化
            time.sleep(0.3)

        window.events.loaded += on_loaded

        # 关闭前保存窗口位置和尺寸
        def on_closing():
            try:
                save_window_state('kline', {
                    'x': window.x,
                    'y': window.y,
                    'width': window.width,
                    'height': window.height,
                })
            except Exception as e:
                print(f"[ERROR] 保存窗口状态失败: {e}")
                sys.stdout.flush()
            return True

        window.events.closing += on_closing

        def listen_commands():
            while True:
                try:
                    try:
                        cmd = cmd_queue.get(timeout=0.5)
                    except Exception:
                        continue

                    if cmd is None:
                        break

                    action = cmd.get('action')

                    if action == 'close':
                        window.destroy()
                        break

                    elif action == 'show_stock':
                        stock_code = cmd.get('stock_code')
                        stock_name = cmd.get('stock_name')

                        # 等待窗口加载完成
                        if not window_loaded:
                            for _ in range(10):
                                time.sleep(0.1)
                                if window_loaded:
                                    break

                        # 调用 JavaScript 函数显示股票
                        try:
                            window.evaluate_js(f'showStock("{stock_code}", "{stock_name}")')
                        except Exception as e:
                            print(f"[ERROR] 调用 showStock 失败: {e}")
                            sys.stdout.flush()

                except Exception as e:
                    print(f"[ERROR] 命令监听异常: {e}")
                    traceback.print_exc()
                    sys.stdout.flush()

        cmd_thread = threading.Thread(target=listen_commands, daemon=True)
        cmd_thread.start()

        # 启动 webview 事件循环（阻塞，直到窗口关闭）
        webview.start()

    except Exception as e:
        print(f"[ERROR] 发生异常: {e}")
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
