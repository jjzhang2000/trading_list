# 股票筛选系统

[![Release](https://img.shields.io/github/v/release/jjzhang2000/trading_list?label=version)](https://github.com/jjzhang2000/trading_list/releases)

## 项目概述

本项目是一个基于技术指标的证券筛选系统，主要用于分析上证A股（60开头）和上证ETF（5开头），通过多维度技术指标筛选出具有多头趋势的证券，并根据趋势强度进行评分排序。桌面 GUI 与 Web 界面均将结果分五个 tab 展示：股票（60开头，扣除持仓）、ETF（5开头，扣除持仓）、持仓（直接计算指标，不筛选）、历史（已平仓股票，扣除持仓）、查询（手动输入代码查看指标值与总分）；两端另有「策略」tab（沪深300择时 + 五指标合力 + 连续牛势 + 乖离过滤），Web 端另有「交易」tab（各账户盈亏统计与交易流水上传）。

## 核心功能

- **多指标筛选**：SuperTrend、Vegas通道、布林带、OCC、VP Slope 五个技术指标
- **加权综合评分**：SuperTrend×3 + Vegas + OCC + VP Slope 加权求和作为综合强度评分（布林带仅展示，不计入总分）
- **趋势强度评分**：综合评分系统，量化多头趋势强弱
- **持仓股票管理**：从数据库交易流水自动获取持仓股票（净持仓>0）；界面中结果分五个 tab 展示（股票、ETF、持仓、历史、查询）
- **手动查询**：在筛选器组的查询框输入股票代码，实时计算并展示该股票的指标值与总分到「查询」tab，未找到时给出提示
- **总分升降着色**：各tab（股票/ETF/持仓/历史/查询）中的每只股票，按最近两个交易日总分升降设置字体颜色——总分上升为绿色、下降为红色、不变为黑色
- **K线图查看**：单击股票/ETF，在 K 线窗口中查看（桌面端为独立窗口，Web 端为右侧内嵌面板）；使用 lightweight-charts 展示 K 线和成交量，叠加 Vegas EMA 通道、Adaptive MA（AMA，即 KAMA）、布林带，持仓股另有 ATR(14)×3 止损线；行情与指标分两个浮层展示，随十字线跟随刷新（口径见「K 线浮层与指标口径」）
- **总分趋势图**：筛选结果下方内置图表框，选中任一 tab（股票/ETF/持仓/历史/查询）中的股票时，自动绘制该股票近 30 个交易日的指标总分变化曲线（桌面 GUI 按自然周划分，每周一显示日期和竖向网格线；Web 端为等距折线图）
- **窗口状态记忆**：桌面 GUI 与 K 线窗口关闭时自动保存位置与尺寸；K 线窗口额外记忆 Vegas/布林带/Adaptive MA 开关，以及窗口左边界日期 `visibleFrom` 和显示根数 `visibleBars`（缩放级别），切换股票时保留；Web 端保存到 localStorage 的 `kline_ui`，桌面端保存到项目根目录 `window_state.json`
- **ST股票过滤**：自动过滤名称含ST的股票（ETF自动跳过ST检查）
- **交易流水迁移**：从 Excel 文件迁移各账户的交易流水到数据库（含去重、证券代码补全，以及 `business_name` 内嵌股票名清洗）
- **交易盈亏统计**：桌面 GUI 与 Web 的交易组内统计各账户的银行转入/转出、净投入、已平仓盈亏（含股息、红利等资金类收支），以及当前持仓的估值与浮盈（按最近交易日收盘价）
- **右键临时买卖**：持仓tab右键"卖出"（按各账户持仓数）、股票/ETF/历史tab右键"买入"（固定100股），按数据库最新收盘价记录临时交易流水（业务名带"临时"标记）；迁移正式流水时自动删除全部临时记录
- **策略tab自动续跑**：筛选任务成功后自动接着跑策略任务，但**不切换 tab**，用户停留在当前页面；策略结果写入「策略」tab，完成后仅更新 tab 标签与表格
- **字体统一**：页面与图表统一使用 `"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", Roboto, sans-serif`（CSS 变量 `--font-ui`，K 线页同名变量），图表画布从 `body` 继承同一字体栈
- **三种运行方式**：命令行(CLI)、桌面图形界面(Tkinter GUI) 和 Web 界面(FastAPI)

## 项目结构

```
trading_list/
├── trading_list.py       # 股票筛选主程序（命令行）
├── list_gui.py           # 股票筛选主程序（桌面 GUI，tkinter）
├── kline_window.py       # K 线窗口宿主 + 数据 API（内嵌页由 web/static/kline.html 生成）
├── kline_standalone.py   # K 线图独立窗口进程脚本
├── daily_strategy.py     # 策略脚本（沪深300择时 + 五指标合力 + 连续牛势 + 乖离过滤）
├── config.py             # 数据库/日志路径等全局配置
├── requirements.txt      # 桌面端依赖
├── requirements-web.txt  # 服务端 Web 依赖
├── tech/                 # 技术指标模块目录
│   ├── __init__.py       # 模块初始化文件
│   ├── supertrend.py     # SuperTrend 指标计算模块
│   ├── vegas.py          # Vegas 通道指标计算模块
│   ├── bollingerband.py  # 布林带指标计算模块（含开口率阈值常量）
│   ├── occross.py        # Open/Close Cross 指标计算模块
│   ├── vp_slope.py       # VolumeProfile Slope 指标计算模块
│   ├── atr.py            # ATR 计算模块
│   ├── atr_stop.py       # ATR×3 移动止损线模块（唯一 ATR_MULT 来源）
│   └── trend_score.py    # 综合趋势强度评分模块
├── data/
│   ├── __init__.py       # 模块初始化文件
│   ├── db.py             # SQLite 连接
│   ├── extract_data.py   # 前复权价格数据获取脚本
│   ├── init_db.py        # 数据库初始化脚本
│   ├── read_data.py      # 数据库读取模块
│   ├── batch_fetch.py    # 批量数据获取模块
│   ├── migrate_trades.py # 交易流水迁移与盈亏统计模块
│   └── stock_data.db     # 股票数据库
├── services/             # 桌面/Web 共用业务服务
│   ├── screening.py      # 筛选主流程与五指标判定（filter_by_* 单一来源）
│   ├── daily.py          # 策略任务
│   ├── kline.py          # K 线接口
│   ├── query.py          # 查询接口
│   ├── trades.py         # 交易流水接口（含账户盈亏汇总）
│   ├── tasks.py          # 长任务封装
│   └── data.py           # 数据更新服务
├── web/                  # FastAPI Web 界面
│   ├── app.py            # 应用入口
│   ├── jobs.py           # 任务调度
│   ├── schemas.py        # 请求模型
│   ├── routers/          # API 路由
│   └── static/           # 前端页面与静态资源
│       ├── index.html    # 主页面
│       ├── app.js        # 主页面逻辑
│       ├── style.css     # 主页面样式
│       ├── kline.html    # K 线页唯一数据源（桌面端据此生成内嵌页）
│       └── vendor/       # 本地 third-party（lightweight-charts、echarts）
├── utils/
│   ├── __init__.py       # 模块初始化文件
│   ├── logger.py         # 日志模块
│   ├── errors.py         # 任务取消等异常
│   └── window_state.py   # 窗口位置/尺寸及 UI 状态持久化模块
├── deploy/               # systemd / nginx 部署配置
└── backtest_*.py 等      # 独立策略研究/分析脚本
```

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 运行图形界面（推荐）

```bash
python list_gui.py
```

### 3. 运行命令行版本

```bash
# 默认跳过数据更新，直接筛选
python trading_list.py

# 更新数据后筛选
python trading_list.py --update

# 指定日期筛选（默认取数据库最新交易日）
python trading_list.py -d 2025-03-07

# 完整参数
python trading_list.py -d 2025-03-07 -b 10.0 --update
```

### 4. 运行 Web 界面

```bash
pip install -r requirements-web.txt
python -m uvicorn web.app:app --host 127.0.0.1 --port 8001
```

浏览器访问 `http://127.0.0.1:8001/`。

## 筛选流程

```
全部股票
    ↓
按代码前缀分组：60开头 → 股票组，5开头 → ETF组
    ↓
=== 股票筛选（60开头，扣除持仓）===
    ↓
过滤ST股票（名称含ST）
    ↓
[1/5] SuperTrend筛选 → 多头趋势
    ↓
[2/5] Vegas通道筛选 → EMA多头排列且连续多头>=5天
    ↓
[3/5] 布林带筛选 → 开口率>阈值
    ↓
[4/5] OCC指标筛选 → 多头趋势
    ↓
[5/5] VP Slope筛选 → 长期斜率 slope_long > 0
    ↓
计算趋势强度评分（ST×3 + Vegas + OCC + VP）
    ↓
结果填入「股票」tab
    ↓
=== ETF筛选（5开头，扣除持仓）===
    ↓
ETF跳过ST检查
    ↓
[1/5] SuperTrend筛选 → 多头趋势
    ↓
[2/5] Vegas通道筛选 → EMA多头排列且连续多头>=5天
    ↓
[3/5] 布林带筛选 → 开口率>阈值
    ↓
[4/5] OCC指标筛选 → 多头趋势
    ↓
[5/5] VP Slope筛选 → 长期斜率 slope_long > 0
    ↓
计算趋势强度评分（ST×3 + Vegas + OCC + VP）
    ↓
结果填入「ETF」tab
    ↓
=== 持仓计算（不筛选，直接计算指标）===
    ↓
从数据库交易流水读取持仓列表（净持仓>0，仅统计证券买入/卖出/红股入账）
    ↓
对持仓股票直接计算所有指标（SuperTrend、Vegas、布林带、OCC、VP Slope）
    ↓
计算趋势强度评分
    ↓
结果填入「持仓」tab
    ↓
=== 历史（已平仓）计算（不筛选，直接计算指标）===
    ↓
从数据库交易流水读取已平仓列表（净持仓=0，扣除持仓）
    ↓
对已平仓股票直接计算所有指标
    ↓
计算趋势强度评分
    ↓
结果填入「历史」tab
    ↓
=== 策略（沪深300择时 + 五指标合力 + 连续牛势 + 乖离过滤）===
    ↓
沪深300 收盘 >= SMA60 → 牛市允许开仓；否则空仓不扫描
    ↓
扫描 60 开头股票：五指标同时看多 → 连续牛势>=10日 → 乖离率<=3%
    ↓
建议止损位 = 当日最高 − 3×ATR(14)（ATR 取自 stock_atr 缓存）
    ↓
结果填入「策略」tab（筛选完成后自动续跑，但不自动切 tab）
```

## 技术指标详解

### 1. SuperTrend

趋势跟踪指标，基于ATR计算支撑/阻力位。

| 参数    | 默认值 |
| ----- | --- |
| ATR周期 | 10  |
| ATR乘数 | 3.0 |

**判断规则**：

- trend_direction = 1: 多头
- trend_direction = -1: 空头

### 2. Vegas通道

由3条EMA组成的多头排列通道系统。

| 通道类型 | EMA周期 |
| ---- | ----- |
| 短期   | 12   |
| 中期   | 144  |
| 长期   | 576  |

**多头排列条件**：

```
close > EMA12 > EMA144 > EMA576
```

**筛选要求**：多头排列需**持续 >= 5 个交易日**，而不是只看当日多头。

**数据量边界**：

- 少于 144 条：EMA144 无法收敛，直接跳过该股票
- 144 ~ 575 条：EMA576 无法计算，退化为仅判断 `close > EMA12 > EMA144`
- 576 条及以上：按三线完整判断 `close > EMA12 > EMA144 > EMA576`

### 3. 布林带

波动率指标，由中轨和上下轨组成。

| 参数    | 默认值 |
| ----- | --- |
| 周期（中轨 EMA） | 20  |
| 标准差倍数 | 2.0 |

**筛选条件**：

- 开口率 > 阈值（默认 10%）
- 只按开口率过滤，不要求收盘价高于中轨

**计算方式**：

- 中轨 = EMA(20)
- 上轨 = 中轨 + 2.0 × 标准差
- 下轨 = 中轨 - 2.0 × 标准差
- 开口率 = (上轨 - 下轨) / 中轨 × 100%

### 4. OCC (Open/Close Cross)

通过开盘价和收盘价的移动平均交叉判断趋势。

| 参数   | 默认值         |
| ---- | ----------- |
| 周期   | 8           |
| MA类型 | TMA（三角移动平均） |

**支持的 MA 类型**：SMA、EMA、WMA、DEMA、TEMA、TMA（三角移动平均）；其他取值回退为 EMA。

**判断规则**：

- occ_close > occ_open: 多头
- occ_close < occ_open: 空头

### 5. VP Slope

通过线性回归计算价格趋势斜率。

| 参数   | 默认值 |
| ---- | --- |
| 长期周期 | 100 |
| 短期周期 | 10  |

**判断规则**：

- slope_long > 0: 上升趋势
- slope_long <= 0: 下降/走平

## K 线浮层与指标口径

K 线页只有一份实现：`web/static/kline.html`。桌面端 `kline_window.py` 读取同一文件生成 pywebview 内嵌页，仅替换两处——图表库改为内联的 `web/static/vendor` 同版本文件、数据接口与 UI 状态存取改走 pywebview；CSS/JS/判定逻辑完全共用，不再维护第二份 HTML。

页面上有两个半透明浮层：

### 行情浮层（左上）

- 日期、开盘/最高/最低/收盘、涨跌（元 + 百分比，与昨收比较）、成交量（折算为百万股 `M`）
- 颜色：上涨绿 `#6ccb5f`、下跌红 `#f76363`、持平或首根无昨收为默认灰；开高低收分别与昨收比较上色
- 涨跌为「当日收盘 − 前一交易日收盘」，首根 K 线无昨收时显示 `—`

### 指标浮层（右上）

| 行 | 显示 | 判定/取色口径 | 来源 |
| --- | --- | --- | --- |
| Vegas | ↗ / → / ↘ | 收盘 > EMA12 > EMA144（≥576 根数据时再要求 > EMA576）为多头（绿）；完全反向为空头（红）；其余走平（灰） | `tech/vegas.py` `calculate_vegas` |
| Bollinger Bands | 开口率 % | > 10.0% 绿、< 5.0% 红、其余橙；10.0 即筛选阈值 `DEFAULT_BANDWIDTH_THRESHOLD`，5.0 只是展示分档 | `tech/bollingerband.py` |
| Adaptive MA | AMA 值 | 与当日收盘比较：收盘 > AMA 绿、< AMA 红 | KAMA(10, 2, 30)，仅展示，不参与筛选 |
| ATRx3止损线 | 止损价 | 仅持仓股可用（其他股票置灰不可选）；止损价 > 收盘绿、< 收盘红 | `tech/atr_stop.get_holding_stop_info`（与持仓tab加粗同口径） |
| VP Slope | 长期 / 短期 | 两段各自按符号上色（>0 绿、<0 红）；长期斜率符号与筛选条件 `slope_long > 0` 一致 | `tech/vp_slope.py` |

补充说明：

- 十字线落在指标数据不足的日期时，整个指标浮层回落到最后交易日，保证标题日期与各项数值一致
- 可视区间只保存「左边界日期 `visibleFrom` + 可视根数 `visibleBars`」，且仅在用户拖动/滚轮/触摸后写回；切股、resize、程序化套用不写回
- 浮层底板半透明（`rgba(37, 37, 38, 0.6)` + 2px 背景模糊），文字块另加暗底，保证压在红/绿柱上仍可读

## 综合评分（加权）

### 评分方式

从 `stock_indicators` 表读取 5 个指标值（每个值均已被 clamp 到 [-100, 100]），按权重加权求和即为综合评分（权重唯一定义见 `tech/trend_score.py` 的 `SCORE_WEIGHTS`）：

```
strength_score = 3×supertrend + vegas + openclosecross + volumeprofile
```

| 指标            | 含义                          | 取值范围    | 权重 |
| --------------- | ----------------------------- | ---------- | --- |
| supertrend      | 收盘价高于SuperTrend线的幅度(%) | -100 ~ 100 | 3  |
| vegas           | 收盘价高于EMA144的幅度(%)       | -100 ~ 100 | 1  |
| bollingerbands  | 布林带开口率(%)                | -100 ~ 100 | 0（仅展示，不计入总分） |
| openclosecross  | OCC偏离度(×1000)              | -100 ~ 100 | 1  |
| volumeprofile   | 短期斜率 / 收盘价 (×1000)      | -100 ~ 100 | 1  |

缺失的指标按 0 计入，总分范围约 -600 ~ 600，按总分降序排名。总分不落库，每次筛选/展示时按当前权重实时计算。

## 输出结果

### CSV文件

文件名格式：`listing-YYYY-MM-DD_HHMMSS.csv`

输出列：

| 列名              | 说明                          |
| --------------- | ----------------------------- |
| rank            | 排名                          |
| stock_code      | 股票代码                      |
| stock_name      | 股票名称（持仓股名前加 `*`）    |
| strength_score  | 综合强度评分（3×ST + Vegas + OCC + VP） |
| supertrend      | SuperTrend偏离度              |
| vegas           | 收盘价高于EMA144的幅度(%)       |
| bollingerbands  | 布林带开口率(%)                |
| openclosecross  | OCC偏离度(×1000)              |
| volumeprofile   | 短期斜率 / 收盘价 (×1000)      |

### 示例输出

```csv
rank,stock_code,stock_name,strength_score,supertrend,vegas,bollingerbands,openclosecross,volumeprofile
1,605376,博迁新材,255,34,55,28,45,53
2,603256,宏和科技,241,41,32,19,38,48
```

## 命令行参数

| 参数                | 说明       | 默认值  |
| ----------------- | -------- | ---- |
| `-d, --date`      | 筛选日期     | 数据库最新交易日 |
| `-b, --bandwidth` | 布林带开口率阈值 | 10.0 |
| `-p, --proxy`     | 代理服务器地址  | 无    |
| `--update`        | 更新股票数据   | 跳过   |

## 数据来源

- **股票列表**：新浪财经API（上证A股60开头股票 + 上证ETF 5开头）
- **历史K线数据**：新浪财经API
- **复权因子**：新浪财经API
- **前复权价格计算**：前复权价格 = 原始价格 / 后复权因子

## 注意事项

1. **数据完整性**：确保网络连接正常，以便获取最新的股票数据
2. **API限制**：数据提取采用并发下载（默认 3 线程，兼顾速度与接口频率限制），日常增量更新只拉取最近 50 条数据，避免全量重复下载
3. **复权因子更新**：系统会自动检测复权因子变动并重新下载数据
4. **EMA收敛**：Vegas 通道的 EMA576 需要足够历史数据才能收敛；数据少于 144 条时跳过该股票，144~575 条时自动退化为仅判断 `close > EMA12 > EMA144` 的两线多头排列
5. **评分口径**：strength_score = 3×SuperTrend + Vegas + OCC + VP（布林带权重 0，不计入总分；各指标值取自 `stock_indicators` 缓存，缺失按 0 计）；总分不落库，实时计算；指标按「筛选日期」写入，同一股票不同日期的指标值相互独立
6. **交易盈亏统计的已知限制**：交易流水中的「股份转出」「配股权证」等拆股/转股类业务会改变持仓股数，但发生金额为 0。当前盈亏统计（`data/migrate_trades.py` 的 `get_trade_pnl_stats`）尚未处理这类股数变化，它们暂不影响盈亏数值。等未来出现这类业务实际影响盈亏（例如拆股后卖出）时，再补充相应的股数增减逻辑。
7. **tab 行为**：筛选成功后自动续跑策略任务，但只有「策略」tab 的内容被更新，不会自动切换到该 tab；切换 tab 仍由用户点击触发
8. **K 线页单一来源**：K 线页仅维护 `web/static/kline.html`，桌面端由 `kline_window.py` 从同一文件生成；若页面里的图表库标签或 `KLINE_PLATFORM_HOOK` 锚点被改动，桌面端会直接报错提示同步

## 扩展方向

- 添加更多技术指标
- 实现更复杂的评分算法
- 添加数据可视化功能
- 实现自动交易策略
- 添加回测功能
- 添加风险管理模块

## 许可证

本项目仅供学习和研究使用，不得用于商业用途。
