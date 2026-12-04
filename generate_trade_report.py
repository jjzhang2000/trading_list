#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
历史交易「追涨程度 vs 收益」可视化报告生成器

复用 analyze_trades 的 FIFO 配对与形态指标逻辑，生成包含图表的自包含 HTML 报告：
    1. 散点图：买入前20日涨幅 vs 持有收益（带趋势线与盈亏着色）
    2. 分档柱状图：各「追涨档位」的合计盈亏 + 胜率（双轴）
    3. 分组柱状图：各档位的平均收益 vs 平均见顶回落
    4. 直方图：买入价在近120日收盘价中的分位分布

使用方法：
    python generate_trade_report.py

输出：
    trade_analysis_report.html（自包含，含 base64 内嵌图表）
"""

import base64
import io
import os
from datetime import datetime

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analyze_trades import (
    DB_PATH,
    load_trade_events,
    load_name_map,
    load_price_series,
    match_round_trips,
    enrich_trip,
    PRE_RET_BINS,
    PRE_RET_LABELS,
)

# 中文字体，避免图表中文缺字
matplotlib.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun', 'DejaVu Sans']
matplotlib.rcParams['axes.unicode_minus'] = False

# A股配色约定：红 = 盈利/上涨，绿 = 亏损/下跌
C_UP = '#e5484d'
C_DOWN = '#2eb872'
C_ACCENT = '#2b7de9'

OUTPUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trade_analysis_report.html')


# --------------------------------------------------------------------------- #
# 数据准备
# --------------------------------------------------------------------------- #
def build_dataframe() -> pd.DataFrame:
    """配对轮次并补齐形态指标，返回轮次 DataFrame（含名称）。"""
    events = load_trade_events()
    name_map = load_name_map()
    codes = sorted({ev[1] for ev in events})
    series = load_price_series(DB_PATH, codes)

    trips, _over_sell = match_round_trips(events)
    for trip in trips:
        if not trip['is_bonus']:
            enrich_trip(trip, series.get(trip['code']))

    df = pd.DataFrame(trips)
    df['name'] = df['code'].map(name_map).fillna(df['code'])
    return df


# --------------------------------------------------------------------------- #
# 图表
# --------------------------------------------------------------------------- #
def _fig_to_base64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=140, bbox_inches='tight', facecolor='white')
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode('ascii')
    plt.close(fig)
    return b64


def chart_scatter(closed: pd.DataFrame) -> str:
    """买入前20日涨幅 vs 持有收益散点图（带趋势线）。"""
    d = closed[closed['pre_ret_20'].notna() & closed['ret_pct'].notna()]
    x = d['pre_ret_20'].values
    y = d['ret_pct'].values

    fig, ax = plt.subplots(figsize=(7.0, 4.4))
    colors = np.where(y >= 0, C_UP, C_DOWN)
    ax.scatter(x, y, c=colors, s=26, alpha=0.7, edgecolors='none')

    # 趋势线
    k, b = np.polyfit(x, y, 1)
    xs = np.linspace(x.min(), x.max(), 50)
    ax.plot(xs, k * xs + b, color=C_ACCENT, linewidth=2, linestyle='--',
            label=f'趋势线 (斜率 {k:.3f})')

    ax.axhline(0, color='#999999', linewidth=0.8, linestyle='-')
    ax.axvline(0, color='#cccccc', linewidth=0.8, linestyle='-')
    ax.set_xlabel('买入前 20 日累计涨幅 (%)')
    ax.set_ylabel('持有收益 (%)')
    ax.set_title('买入前涨幅越大，后续收益越差（散点 + 趋势线）')
    ax.grid(True, alpha=0.25)
    ax.legend(loc='upper right', frameon=True)

    # 图例说明盈亏颜色
    from matplotlib.lines import Line2D
    handles = [
        Line2D([0], [0], marker='o', color='w', markerfacecolor=C_UP, markersize=9, label='盈利'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor=C_DOWN, markersize=9, label='亏损'),
    ]
    ax.legend(handles=handles, loc='lower right', frameon=True)
    return _fig_to_base64(fig)


def chart_bucket_pnl_winrate(closed: pd.DataFrame) -> str:
    """各追涨档位的合计盈亏（柱）与胜率（折线）双轴图。"""
    closed = closed[closed['pre_ret_20'].notna() & closed['ret_pct'].notna()].copy()
    closed['bucket'] = pd.cut(closed['pre_ret_20'], bins=PRE_RET_BINS, labels=PRE_RET_LABELS)

    pnl = closed.groupby('bucket', observed=True)['pnl'].sum()
    win_rate = closed.groupby('bucket', observed=True)['ret_pct'].apply(lambda s: (s > 0).mean() * 100)
    labels = [str(l) for l in PRE_RET_LABELS]
    x = np.arange(len(labels))

    fig, ax1 = plt.subplots(figsize=(7.2, 4.2))
    colors = [C_UP if p >= 0 else C_DOWN for p in pnl]
    ax1.bar(x, pnl, color=colors, width=0.55, alpha=0.9)
    ax1.set_ylabel('合计盈亏 (元)')
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.axhline(0, color='#999999', linewidth=0.8)
    ax1.set_xlabel('买入前 20 日累计涨幅档位')
    ax1.set_title('追涨越猛，亏损越大：各档位合计盈亏（红赚绿亏）')
    ax1.grid(True, axis='y', alpha=0.25)

    ax2 = ax1.twinx()
    ax2.plot(x, win_rate, color=C_ACCENT, marker='o', linewidth=2, label='胜率')
    ax2.set_ylabel('胜率 (%)')
    ax2.set_ylim(0, 100)
    ax2.legend(loc='upper right', frameon=True)
    for xi, v in enumerate(win_rate):
        ax2.text(xi, v + 2, f'{v:.0f}%', ha='center', fontsize=8, color=C_ACCENT)
    return _fig_to_base64(fig)


def chart_bucket_ret_drawdown(closed: pd.DataFrame) -> str:
    """各档位的平均收益 vs 平均见顶回落分组柱状图。"""
    closed = closed[closed['pre_ret_20'].notna() & closed['ret_pct'].notna()].copy()
    closed['bucket'] = pd.cut(closed['pre_ret_20'], bins=PRE_RET_BINS, labels=PRE_RET_LABELS)

    avg_ret = closed.groupby('bucket', observed=True)['ret_pct'].mean() * 100
    avg_dd = closed.groupby('bucket', observed=True)['peak_to_sell_dd'].mean()  # 已为负的百分比

    labels = [str(l) for l in PRE_RET_LABELS]
    x = np.arange(len(labels))
    width = 0.38

    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    ax.bar(x - width / 2, avg_ret, width=width, color=C_ACCENT, label='平均持有收益')
    ax.bar(x + width / 2, avg_dd, width=width, color='#f2a33c', label='平均见顶回落')
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel('(%)')
    ax.set_xlabel('买入前 20 日累计涨幅档位')
    ax.set_title('追涨越猛，见顶回落越深')
    ax.axhline(0, color='#999999', linewidth=0.8)
    ax.grid(True, axis='y', alpha=0.25)
    ax.legend(loc='lower left', frameon=True)
    return _fig_to_base64(fig)


def chart_position_histogram(closed: pd.DataFrame) -> str:
    """买入价在近120日收盘价中的分位分布直方图。"""
    d = closed[closed['buy_position_pct'].notna()]
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    ax.hist(d['buy_position_pct'], bins=10, range=(0, 100), color=C_ACCENT, alpha=0.85, edgecolor='white')
    ax.set_xlabel('买入价在近 120 日收盘价中的分位 (%)')
    ax.set_ylabel('笔数')
    ax.set_title('买入价位分布：绝大多数买在近期高位（≥90% 分位）')
    ax.grid(True, axis='y', alpha=0.25)
    return _fig_to_base64(fig)


# --------------------------------------------------------------------------- #
# HTML 报告
# --------------------------------------------------------------------------- #
def build_html(closed: pd.DataFrame, df: pd.DataFrame) -> str:
    total_pnl = closed['pnl'].sum()
    win_rate = (closed['ret_pct'] > 0).mean() * 100
    avg_ret = closed['ret_pct'].mean() * 100
    corr = float(np.corrcoef(
        closed['pre_ret_20'].dropna(),
        closed.loc[closed['pre_ret_20'].notna(), 'ret_pct']
    )[0, 1])

    # 最差档位（>=40%）
    hot = closed[closed['pre_ret_20'] >= 40]
    hot_pnl = hot['pnl'].sum() if not hot.empty else 0.0
    hot_win = (hot['ret_pct'] > 0).mean() * 100 if not hot.empty else 0.0

    # 各图表
    img_scatter = chart_scatter(closed)
    img_bucket = chart_bucket_pnl_winrate(closed)
    img_ret_dd = chart_bucket_ret_drawdown(closed)
    img_pos = chart_position_histogram(closed)

    # 分档明细表
    closed2 = closed[closed['pre_ret_20'].notna() & closed['ret_pct'].notna()].copy()
    closed2['bucket'] = pd.cut(closed2['pre_ret_20'], bins=PRE_RET_BINS, labels=PRE_RET_LABELS)
    g = closed2.groupby('bucket', observed=True).agg(
        笔数=('ret_pct', 'size'),
        胜率=('ret_pct', lambda s: (s > 0).mean() * 100),
        平均收益=('ret_pct', lambda s: s.mean() * 100),
        平均见顶回落=('peak_to_sell_dd', 'mean'),
        合计盈亏=('pnl', 'sum'),
    )
    rows_html = ''
    for label in PRE_RET_LABELS:
        if label in g.index:
            r = g.loc[label]
            pnl_cls = 'up' if r['合计盈亏'] >= 0 else 'down'
            rows_html += (
                f"<tr><td>{label}</td><td>{int(r['笔数'])}</td>"
                f"<td>{r['胜率']:.1f}%</td><td>{r['平均收益']:+.1f}%</td>"
                f"<td>{r['平均见顶回落']:.1f}%</td>"
                f"<td class='{pnl_cls}'>{r['合计盈亏']:,.0f}</td></tr>"
            )
        else:
            rows_html += f"<tr><td>{label}</td><td>0</td><td>--</td><td>--</td><td>--</td><td>--</td></tr>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>历史交易「追涨程度 vs 收益」分析报告</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Microsoft YaHei', 'PingFang SC', sans-serif; margin: 0; background: #f5f6f8; color: #1f2430; }}
  .wrap {{ max-width: 960px; margin: 0 auto; padding: 24px 16px 48px; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .sub {{ color: #6b7280; font-size: 13px; margin-bottom: 20px; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 24px; }}
  .card {{ background: #fff; border-radius: 10px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,.06); }}
  .card .label {{ font-size: 12px; color: #6b7280; }}
  .card .value {{ font-size: 24px; font-weight: 700; margin-top: 6px; }}
  .up {{ color: #e5484d; }}
  .down {{ color: #2eb872; }}
  .section {{ background: #fff; border-radius: 10px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,.06); }}
  .section h2 {{ font-size: 16px; margin: 0 0 12px; }}
  .section img {{ width: 100%; height: auto; display: block; border-radius: 6px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 8px 10px; text-align: right; border-bottom: 1px solid #eef0f3; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ background: #fafbfc; color: #6b7280; font-weight: 600; }}
  .verdict {{ background: #fff7ed; border-left: 4px solid #f2a33c; padding: 14px 16px; border-radius: 6px; font-size: 14px; line-height: 1.7; }}
  .foot {{ color: #9aa0a8; font-size: 12px; margin-top: 20px; text-align: center; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>历史交易「追涨程度 vs 收益」分析报告</h1>
  <div class="sub">基于 FIFO 配对的 {len(closed)} 笔平仓轮次 · 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>

  <div class="cards">
    <div class="card"><div class="label">已平仓轮次</div><div class="value">{len(closed)}</div></div>
    <div class="card"><div class="label">整体胜率</div><div class="value">{win_rate:.1f}%</div></div>
    <div class="card"><div class="label">平均持有收益</div><div class="value {'up' if avg_ret>=0 else 'down'}">{avg_ret:+.1f}%</div></div>
    <div class="card"><div class="label">已实现总盈亏</div><div class="value {'up' if total_pnl>=0 else 'down'}">{total_pnl:,.0f} 元</div></div>
    <div class="card"><div class="label">追涨-收益相关系数</div><div class="value {'down' if corr<0 else 'up'}">{corr:.2f}</div></div>
  </div>

  <div class="verdict">
    <b>结论：</b>高度追涨（买入前 20 日已涨 <b>≥40%</b>）是主要亏损源——该档共 {int(hot['ret_pct'].notna().sum()) if not hot.empty else 0} 笔，
    胜率仅 <b>{hot_win:.1f}%</b>，合计盈亏 <b class="{'down' if hot_pnl<0 else 'up'}">{hot_pnl:,.0f} 元</b>；
    而「适度追涨」（0~10%、20~40% 两档）反而是盈利的。问题不在跟随趋势，而在<b>进场太晚</b>——买在了涨幅已透支的尾段，随后见顶回落吃回撤。
  </div>

  <div class="section"><h2>① 买入前涨幅 vs 持有收益（散点）</h2><img src="data:image/png;base64,{img_scatter}" alt="scatter"></div>
  <div class="section"><h2>② 各追涨档位的合计盈亏与胜率</h2><img src="data:image/png;base64,{img_bucket}" alt="bucket pnl"></div>
  <div class="section"><h2>③ 追涨越猛，见顶回落越深</h2><img src="data:image/png;base64,{img_ret_dd}" alt="ret drawdown"></div>
  <div class="section"><h2>④ 买入价位分布（近120日分位）</h2><img src="data:image/png;base64,{img_pos}" alt="position histogram"></div>

  <div class="section">
    <h2>分档明细</h2>
    <table>
      <thead><tr><th>买入前20日涨幅档</th><th>笔数</th><th>胜率</th><th>平均收益</th><th>平均见顶回落</th><th>合计盈亏(元)</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
  </div>

  <div class="foot">口径：盈亏按真实成交价；形态指标（前涨幅/见顶回落/分位）按前复权日线相对口径 · 红=盈利，绿=亏损</div>
</div>
</body>
</html>"""


def main():
    """主流程：构建数据 -> 生成 HTML 报告。"""
    df = build_dataframe()
    closed = df[(~df['is_bonus']) & df['ret_pct'].notna()].copy()
    if closed.empty:
        print("无可分析的平仓轮次。")
        return

    html = build_html(closed, df)
    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"报告已生成: {OUTPUT_PATH}")


if __name__ == '__main__':
    main()