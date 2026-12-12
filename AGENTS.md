# AGENTS.md - 股票筛选系统开发规范

## 项目概述

基于技术指标的上证A股筛选系统，通过多维度技术指标筛选多头趋势股票，并按趋势强度排序。GUI界面将股票（60开头，扣除持仓）和ETF（5开头，扣除持仓）分别筛选，持仓与已平仓股票直接计算指标，结果分五个tab展示：股票、ETF、持仓、历史、查询（手动输入代码查看指标值）。

## 项目结构

```
trading_list/
├── trading_list.py       # CLI筛选程序
├── list_gui.py           # GUI筛选程序（tkinter）
├── kline_window.py       # K线图窗口模块（pywebview）
├── kline_standalone.py   # K线图独立窗口脚本
├── tech/                 # 技术指标模块
│   ├── supertrend.py     # SuperTrend指标
│   ├── vegas.py          # Vegas通道
│   ├── bollingerband.py  # 布林带
│   ├── occross.py        # OCC指标
│   ├── vp_slope.py       # VP斜率
│   └── trend_score.py    # 趋势评分（加权总分，SCORE_WEIGHTS 单一来源）
├── data/                 # 数据模块
│   ├── extract_data.py   # 新浪API数据获取
│   ├── init_db.py        # 数据库初始化
│   ├── read_data.py      # 数据库读取
│   ├── batch_fetch.py    # 批量数据更新
│   └── migrate_trades.py # 交易流水迁移/清洗
└── utils/
    ├── logger.py         # 日志模块
    └── window_state.py   # 窗口位置/尺寸持久化
```

## 运行命令

```bash
# GUI（推荐）
python list_gui.py

# CLI
python trading_list.py

# 指定日期（默认使用数据库最新交易日）
python trading_list.py -d 2025-03-07

# 更新数据
python trading_list.py --update
```

## 数据库操作

```bash
# 初始化数据库
python -c "from data.init_db import init_database; init_database()"

# 提取数据
python -c "from data.extract_data import main; main()"

# 查看数据
sqlite3 data/stock_data.db ".tables"
sqlite3 data/stock_data.db "SELECT * FROM stock_daily LIMIT 10"
```

## 代码规范

### 通用规范

- Python 3.8+
- 文件头：`# -*- coding: utf-8 -*-`
- 模块、函数使用docstring
- 中文注释用于业务逻辑

### 导入顺序

标准库 → 第三方库（pandas, numpy, pandas_ta, matplotlib）→ 本地模块

使用 `sys.path.insert(0, ...)` 处理跨模块导入。

### 命名规范

| 类型 | 规范 | 示例 |
| --- | --- | --- |
| 函数 | snake_case | `calculate_supertrend` |
| 变量 | snake_case | `stock_code` |
| 常量 | UPPER_CASE | `DB_PATH` |
| 类 | PascalCase | `StockFilterGUI` |
| 私有方法 | `_前缀` | `_init_session` |

### 类型注解

函数参数和返回值使用类型注解。

```python
def get_stock_supertrend(stock_code: str, end_date: str, days: int = 50) -> Optional[pd.DataFrame]:
```

### 异常处理

外部API和文件操作用 `try/except`，日志用 `logger.warning()`，失败返回 `None` 或空DataFrame。

### 日志

模块级logger：`logger = get_logger(__name__)`
- `info` 记录进度
- `warning` 记录可恢复问题
- `error` 记录失败

### DataFrame操作

- 总是 `df = df.copy()`
- 使用pandas-ta计算技术指标

## 配置文件

无外部配置文件，使用模块级常量：
- 数据库路径：`data/stock_data.db`
- CSV输出：`logs/` 目录

## 依赖

- `pandas` - 数据处理
- `numpy` - 数值计算（pandas/pandas-ta/matplotlib 的底层依赖）
- `pandas-ta` - 技术指标
- `matplotlib` - GUI图表绘制（总分趋势图）
- `requests` - HTTP请求（新浪财经数据获取）
- `pywebview` - K线图窗口

## 重要说明

1. **数据源**：新浪财经API（上证A股60开头）
2. **数据库**：SQLite，5年历史数据
3. **提取性能**：数据提取使用并发下载（默认3线程），日常增量更新只拉取最近50条数据判断后增量写入
4. **右键临时买卖**：持仓tab右键卖出、股票/ETF/历史tab右键买入，按最新收盘价写入业务名带"(临时)"的流水；迁移正式交易流水时自动删除全部临时记录
5. **筛选日期**：筛选/查询默认取数据库最新交易日（`get_latest_trading_date()`，即 `stock_daily` 最大日期），而非「今天」
6. **交易流水清洗**：`migrate_trades.py` 的 `_normalize_row` 无条件清理 `business_name` 中嵌入的股票名（`证券买入(股票名)`/`证券卖出(股票名)` → 删除括号与股票名）；`证券代码` 为空时反查代码补全；插入前去重避免重复导入
7. **无单元测试**：依赖手动测试

### Vegas通道筛选

基于3条EMA（12/144/576）的多头排列：

- **多头排列**：`close > EMA12 > EMA144 > EMA576`
- **连续多头**：需持续 `>= 5` 个交易日
- **数据量边界**：
  - `< 144` 条：直接跳过，不计算Vegas（EMA144无法收敛）
  - `144 ~ 575` 条：退化为两线判断 `close > EMA12 > EMA144`（不判断EMA576）
  - `>= 576` 条：三线完整判断
- **注意**：`ta.ema` 在数据不足周期时返回 `None` 而非 NaN，直接比较会报 `'float' > 'NoneType'`，需按上述边界条件判断后再计算对应EMA线

### 指标取值约定（cache-first）

每个技术指标模块（supertrend/vegas/bollingerband/occross/vp_slope）是「指标派生值 + 缓存」的单一来源（single source of truth），对外暴露 cache-first 的取值接口：优先读 `stock_indicators` 缓存，未命中则计算指标、派生值并写缓存。

- 派生值统一由 `save_indicator` 落库，值 clamp 到 [-100, 100]
- filter 筛选、GUI 展示、总分计算三处复用同一 getter，不得重复实现派生或缓存逻辑
- 各模块列名用 `*_COLUMN` 常量定义，与 getter 对应关系：

| 模块 | 列名常量 | 取值接口 |
| --- | --- | --- |
| supertrend.py | `ST_COLUMN='supertrend'` | `_get_st_signal(stock_code, date)` |
| vegas.py | `VEGAS_COLUMN='vegas'` | `get_vegas_value(stock_code, date)` |
| bollingerband.py | `BB_COLUMN='bollingerbands'` | `get_bb_value(stock_code, date)` |
| occross.py | `OCC_COLUMN='openclosecross'` | `get_occ_value(stock_code, date)` |
| vp_slope.py | `VP_COLUMN='volumeprofile'` | `get_vp_value(stock_code, date)` |

### 综合评分（加权总分）

评分公式：`strength_score = 3×supertrend + vegas + openclosecross + volumeprofile`（布林带权重 0，不计入总分）

- 权重唯一定义在 `tech/trend_score.py` 的 `SCORE_WEIGHTS`，所有总分计算都必须调用 `trend_score.weighted_total(values)`
- 5 个指标值均从 `stock_indicators` 表读取，已被 clamp 到 [-100, 100]
- 缺失值按 0 计入
- 按 `strength_score` 降序排名
- 总分不落库：筛选排序、持仓/历史缓存展示、查询、总分曲线、CLI 均在读取时实时计算

### VP Slope筛选阈值

`slope_long > 0`（长期线性回归斜率向上）
