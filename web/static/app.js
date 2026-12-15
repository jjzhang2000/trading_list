'use strict';

/* 股票筛选系统 Web 前端（版面对齐 list_gui.py） */

const API_BASE = new URL('.', location.href).pathname;

/* 与 CSS 变量 --font-ui 同源：ECharts 画布文字需显式传入字体栈 */
const UI_FONT = getComputedStyle(document.body).fontFamily;

/* ECharts 画在 canvas 上，无法继承 CSS 变量；取值与 style.css 的深色主题保持一致，改色需同步两处 */
const CHART_COLORS = {
    accent: '#9cdcfe',
    text: '#d4d4d4',
    muted: '#a0a0a0',
    faint: '#8a8a8a',
    panel: '#252526',
    border: '#3c3c3c',
    split: '#2d2d2d',
    axisPointer: '#555555',
    markLine: '#666666',
    loadingMask: 'rgba(30, 30, 30, 0.75)',
};

const STANDARD_COLUMNS = [
    { key: 'code', label: '代码', align: 'center', width: '12%' },
    { key: 'name', label: '股票', align: 'left', width: '18%' },
    { key: 'supertrend', label: 'ST', align: 'center', width: '10%',
        tip: 'SuperTrend：收盘价相对趋势线的偏离(%)\n'
            + '>0 多头，越大越强' },
    { key: 'vegas', label: 'Vegas', align: 'center', width: '10%',
        tip: 'Vegas：收盘价相对 EMA144 的偏离(%)\n'
            + '>0 在长期均线上方，越大越强' },
    { key: 'bollingerbands', label: 'BB', align: 'center', width: '10%',
        tip: '布林带开口率：(上轨-下轨)/中轨(%)\n'
            + '越大越开口，≥10 视为趋势启动' },
    { key: 'occross', label: 'OCC', align: 'center', width: '10%',
        tip: 'OCC：开盘/收盘均线的交叉偏离(千分比)\n'
            + '>0 收盘均线在上，越大越强' },
    { key: 'volumeprofile', label: 'VP', align: 'center', width: '10%',
        tip: 'VP：10日回归斜率占股价的千分比\n'
            + '>0 向上，越大越陡' },
    { key: 'er', label: 'ER', align: 'center', width: '10%',
        tip: 'ER系数：+涨-跌\n'
            + '0-20 震荡\n'
            + '20-30 混合\n'
            + '30-60 趋势\n'
            + '60-100 强趋势' },
    { key: 'total', label: '总分', align: 'center', width: '10%' },
];

const DAILY_COLUMNS = [
    { key: 'code', label: '代码', align: 'center', width: '12%' },
    { key: 'name', label: '名称', align: 'left', width: '18%' },
    { key: 'close', label: '收盘', align: 'right', width: '13%' },
    { key: 'bias', label: '乖离率', align: 'right', width: '13%' },
    { key: 'streak', label: '连续牛势', align: 'center', width: '14%' },
    { key: 'atr', label: 'ATR14', align: 'right', width: '14%' },
    { key: 'stop', label: '建议止损位', align: 'right', width: '16%' },
];

const TABS = [
    { key: 'stock', label: '股票' },
    { key: 'etf', label: 'ETF' },
    { key: 'holding', label: '持仓' },
    { key: 'history', label: '历史' },
    { key: 'query', label: '查询' },
    { key: 'daily', label: '策略' },
    { key: 'trade', label: '交易' },
];

const STATUS_TEXT = {
    queued: '排队中',
    running: '运行中',
    cancelling: '正在取消',
    succeeded: '已完成',
    failed: '失败',
    cancelled: '已取消',
};

const JOB_LABEL = {
    screen: '筛选任务',
    'data-update': '数据更新',
    'daily-strategy': '策略',
};

const state = {
    items: { stock: [], etf: [], holding: [], history: [], query: [] },
    daily: null,
    tradeAccounts: 0,
    activeTab: 'stock',
    selected: null,
    job: { id: null, active: false, timer: null, failures: 0, title: '', percent: 0 },
    scoreChart: null,
    scoreToken: 0,
    scoreAbort: null,
    klineReady: false,
    klinePending: null,
    tradeUploadBusy: false,
    uploadNote: '',
    // 股票 tab 总分筛选：默认四项全选，勾选状态存 localStorage，仅前端生效
    totalFilter: loadTotalFilter(),
    totalFilterOpen: false,
    totalFilterWatchTimer: null,
    totalFilterOutsideMs: null,
};

function $(selector, root = document) {
    return root.querySelector(selector);
}

function $all(selector, root = document) {
    return Array.from(root.querySelectorAll(selector));
}

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    }[ch]));
}

function fmtInt(value) {
    return (value === null || value === undefined || value === '') ? '--' : String(value);
}

function truncateName(name) {
    // 名称列约 6 个汉字宽：全角按 2、半角按 1，超过 12 个单位直接截断
    let width = 0;
    let result = '';
    for (const ch of String(name || '')) {
        const unit = ch.charCodeAt(0) <= 0xff ? 1 : 2;
        if (width + unit > 12) break;
        result += ch;
        width += unit;
    }
    return result;
}

function fmtEr(value) {
    return (typeof value === 'number' && isFinite(value)) ? (value * 100).toFixed(1) : '--';
}

function fmtNum(value, digits = 2) {
    return (typeof value === 'number' && isFinite(value)) ? value.toFixed(digits) : '--';
}

function fmtAmount(value) {
    const num = Number(value);
    if (!isFinite(num)) return '--';
    return num.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function pad2(value) {
    return String(value).padStart(2, '0');
}

function nowTime() {
    const d = new Date();
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

/* ---------- 运行日志 ---------- */

function appendLog(message) {
    console.info(`[${nowTime()}] ${message}`);
}

async function apiFetch(path, options = {}) {
    const opts = { ...options };
    opts.headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };

    const res = await fetch(API_BASE + path, opts);
    const text = await res.text();
    let data = null;
    if (text) {
        try {
            data = JSON.parse(text);
        } catch (e) {
            data = text;
        }
    }

    if (!res.ok) {
        let message = `请求失败 (${res.status})`;
        const detail = data && data.detail;
        if (typeof detail === 'string') {
            message = detail;
        } else if (detail && typeof detail === 'object') {
            message = detail.message || JSON.stringify(detail);
        } else if (typeof data === 'string' && data) {
            message = data;
        }
        const err = new Error(message);
        err.status = res.status;
        err.data = data;
        throw err;
    }
    return data;
}

/* ---------- 表格 ---------- */

function makeTable(columns, options = {}) {
    const table = document.createElement('table');
    table.className = 'data-table';

    const thead = document.createElement('thead');
    const tr = document.createElement('tr');
    columns.forEach((col) => {
        const th = document.createElement('th');
        if (col.width) th.style.width = col.width;
        if (col.tip) th.dataset.tip = col.tip;
        if (options.filterColumn === col.key) {
            // 表头内嵌筛选入口：文字 + 漏斗图标，点击整个表头展开菜单
            th.classList.add('th-filter');
            th.title = '筛选总分涨跌';
            th.appendChild(document.createTextNode(col.label));
            th.appendChild(makeTotalFilterIcon());
            th.addEventListener('click', (event) => {
                // 阻止冒泡，避免触发 document 的收起菜单逻辑
                event.preventDefault();
                event.stopPropagation();
                toggleTotalFilterMenu(th);
            });
        } else {
            th.textContent = col.label;
        }
        tr.appendChild(th);
    });
    thead.appendChild(tr);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    table.appendChild(tbody);
    return table;
}

/* ---------- 总分表头筛选（连涨/涨/跌/连跌） ---------- */

/* 与 kline.html 的 kline_ui 同口径：Web 端 UI 状态存 localStorage（JSON），读写失败回退默认值 */
function loadTotalFilter() {
    const defaults = { streakUp: true, up: true, down: true, streakDown: true };
    try {
        const saved = JSON.parse(localStorage.getItem('total_filter') || '{}') || {};
        Object.keys(defaults).forEach((key) => {
            if (typeof saved[key] === 'boolean') defaults[key] = saved[key];
        });
    } catch (e) {
        /* 本地存储不可用时保持默认全选 */
    }
    return defaults;
}

function saveTotalFilter() {
    try {
        localStorage.setItem('total_filter', JSON.stringify(state.totalFilter));
    } catch (e) {
        console.error('保存总分筛选状态失败:', e);
    }
}

const TOTAL_FILTER_OPTIONS = [
    { key: 'streakUp', label: '连涨', match: (streak) => streak >= TREND_STREAK_BOLD },
    { key: 'up', label: '涨', match: (streak) => streak > 0 && streak < TREND_STREAK_BOLD },
    { key: 'down', label: '跌', match: (streak) => streak < 0 && streak > -TREND_STREAK_BOLD },
    { key: 'streakDown', label: '连跌', match: (streak) => streak <= -TREND_STREAK_BOLD },
];

function passesTotalFilter(item) {
    const streak = Number(item.trend_streak) || 0;
    // 总分持平（trend_streak=0）不属于四类，任何勾选组合下都显示
    if (!streak) return true;
    const option = TOTAL_FILTER_OPTIONS.find((opt) => opt.match(streak));
    return option ? state.totalFilter[option.key] !== false : true;
}

function isTotalFilterAllOn() {
    return TOTAL_FILTER_OPTIONS.every((opt) => state.totalFilter[opt.key] !== false);
}

function makeTotalFilterIcon() {
    const icon = document.createElement('span');
    icon.className = 'th-filter-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.innerHTML = '<svg viewBox="0 0 12 12">'
        + '<path fill="currentColor" d="M1 2h10L7.4 6.3v4.3L4.6 9.2V6.3L1 2z"/></svg>';
    return icon;
}

function ensureTotalFilterMenu() {
    let menu = $('#total-filter-menu');
    if (menu) return menu;

    menu = document.createElement('div');
    menu.id = 'total-filter-menu';
    menu.className = 'context-menu total-filter-menu';
    menu.hidden = true;
    menu.setAttribute('role', 'menu');
    menu.innerHTML = TOTAL_FILTER_OPTIONS.map((opt) => `
        <button type="button" role="menuitemcheckbox" data-filter="${opt.key}">
            <span class="filter-check">✓</span>${opt.label}
        </button>`).join('');
    document.body.appendChild(menu);

    menu.addEventListener('click', (event) => {
        const btn = event.target.closest('button[data-filter]');
        if (!btn) return;
        event.stopPropagation();
        toggleTotalFilter(btn.dataset.filter);
    });
    return menu;
}

function syncTotalFilterMenu() {
    const menu = ensureTotalFilterMenu();
    $all('button[data-filter]', menu).forEach((btn) => {
        const on = state.totalFilter[btn.dataset.filter] !== false;
        btn.classList.toggle('checked', on);
        btn.setAttribute('aria-checked', on ? 'true' : 'false');
    });
    // 任一选项未勾选时高亮表头，提示筛选已生效
    $all('th.th-filter').forEach((th) => {
        th.classList.toggle('active', !isTotalFilterAllOn());
    });
}

function positionTotalFilterMenu(menu, anchor) {
    const gap = 4;
    const edge = 4;
    const rect = anchor.getBoundingClientRect();
    menu.hidden = false;
    menu.style.left = `${rect.left}px`;
    menu.style.top = `${rect.bottom + gap}px`;

    // 右/下越界时收进窗口或翻到表头上方
    const box = menu.getBoundingClientRect();
    let left = rect.left;
    let top = rect.bottom + gap;
    if (left + box.width > window.innerWidth - edge) left = window.innerWidth - box.width - edge;
    if (left < edge) left = edge;
    if (top + box.height > window.innerHeight - edge) top = rect.top - box.height - gap;
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
}

/* 鼠标离开菜单与总分表头约 1 秒后自动收起，避免遮挡数据。
   用 :hover 轮询而非 mousemove：指针进入右侧 K 线 iframe 时父文档收不到鼠标事件，
   但:hover 状态仍能正确反映指针是否在这两个区域内。 */
const TOTAL_FILTER_AUTO_HIDE_MS = 1000;
const TOTAL_FILTER_HOVER_POLL_MS = 200;

function inTotalFilterArea(target) {
    if (!target || !target.closest) return false;
    return Boolean(target.closest('#total-filter-menu') || target.closest('th.th-filter'));
}

function isPointerInTotalFilterArea() {
    const menu = $('#total-filter-menu');
    if (menu && !menu.hidden && menu.matches(':hover')) return true;
    return $all('th.th-filter').some((th) => th.matches(':hover'));
}

function stopTotalFilterHoverWatch() {
    if (state.totalFilterWatchTimer) {
        clearInterval(state.totalFilterWatchTimer);
        state.totalFilterWatchTimer = null;
    }
    state.totalFilterOutsideMs = null;
}

function startTotalFilterHoverWatch() {
    stopTotalFilterHoverWatch();
    state.totalFilterWatchTimer = setInterval(() => {
        if (isPointerInTotalFilterArea()) {
            // 回到菜单或表头区域，重新计时
            state.totalFilterOutsideMs = null;
            return;
        }
        if (state.totalFilterOutsideMs === null) {
            state.totalFilterOutsideMs = Date.now();
            return;
        }
        if (Date.now() - state.totalFilterOutsideMs >= TOTAL_FILTER_AUTO_HIDE_MS) {
            hideTotalFilterMenu();
        }
    }, TOTAL_FILTER_HOVER_POLL_MS);
}

function toggleTotalFilterMenu(anchor) {
    const menu = ensureTotalFilterMenu();
    if (!menu.hidden) {
        hideTotalFilterMenu();
        return;
    }
    syncTotalFilterMenu();
    positionTotalFilterMenu(menu, anchor);
    state.totalFilterOpen = true;
    startTotalFilterHoverWatch();
}

function hideTotalFilterMenu() {
    stopTotalFilterHoverWatch();
    const menu = $('#total-filter-menu');
    if (menu) menu.hidden = true;
    state.totalFilterOpen = false;
}

function toggleTotalFilter(key) {
    state.totalFilter[key] = !state.totalFilter[key];
    saveTotalFilter();
    syncTotalFilterMenu();
    // 只重绘行，菜单保持展开便于连续勾选
    renderStandardTab('stock');
}

/* ---------- 表头提示框 ---------- */

let tableTipEl = null;

function ensureTableTip() {
    if (!tableTipEl) {
        tableTipEl = document.createElement('div');
        tableTipEl.className = 'table-tip';
        tableTipEl.hidden = true;
        document.body.appendChild(tableTipEl);
    }
    return tableTipEl;
}

function showTableTip(th) {
    const tip = ensureTableTip();
    tip.textContent = th.dataset.tip;
    tip.hidden = false;

    // 默认贴着表头下方显示；右/下越界时收进窗口或翻到表头上方
    const rect = th.getBoundingClientRect();
    const gap = 6;
    const edge = 4;
    let left = rect.left;
    let top = rect.bottom + gap;
    if (left + tip.offsetWidth > window.innerWidth - edge) {
        left = window.innerWidth - tip.offsetWidth - edge;
    }
    if (left < edge) left = edge;
    if (top + tip.offsetHeight > window.innerHeight - edge) {
        top = rect.top - tip.offsetHeight - gap;
    }
    tip.style.left = `${left}px`;
    tip.style.top = `${top}px`;
}

function hideTableTip() {
    if (tableTipEl) tableTipEl.hidden = true;
}

document.addEventListener('mouseover', (event) => {
    const th = event.target.closest && event.target.closest('th[data-tip]');
    if (th) showTableTip(th);
});

document.addEventListener('mouseout', (event) => {
    if (event.target.closest && event.target.closest('th[data-tip]')) hideTableTip();
});

// 滚动/缩放后提示框位置会漂移，直接收起
window.addEventListener('scroll', hideTableTip, true);
window.addEventListener('resize', hideTableTip);

function buildTables() {
    TABS.forEach((def) => {
        if (def.key === 'trade') return;
        const page = $(`#tab-${def.key}`);
        if (def.key === 'daily') {
            page.appendChild(makeTable(DAILY_COLUMNS));
            return;
        }
        // 仅股票 tab 的总分表头带涨跌筛选入口
        page.appendChild(makeTable(
            STANDARD_COLUMNS,
            def.key === 'stock' ? { filterColumn: 'total' } : {}
        ));
    });
}

function updateTabLabels() {
    const counts = {
        stock: state.items.stock.length,
        etf: state.items.etf.length,
        holding: state.items.holding.length,
        history: state.items.history.length,
        query: state.items.query.length,
        trade: state.tradeAccounts,
    };
    TABS.forEach((def) => {
        const btn = $(`#tabs button[data-tab="${def.key}"]`);
        if (!btn) return;
        let label = def.label;
        if (def.key === 'daily') {
            const regime = state.daily && !state.daily.error ? state.daily.regime : null;
            if (regime === '牛') label += '(牛市)';
            else if (regime === '熊') label += '(熊市)';
        } else {
            label += `(${counts[def.key]})`;
        }
        if (btn.textContent !== label) btn.textContent = label;
    });
}

const QUERY_INPUT_ROW = `<tr class="query-input-row">
    <td class="center"><input class="query-code-input" type="text" maxlength="6"
        inputmode="numeric" autocomplete="off" placeholder="6位代码"></td>
    <td class="name"></td>
    <td class="center"></td>
    <td class="center"></td>
    <td class="center"></td>
    <td class="center"></td>
    <td class="center"></td>
    <td class="center"></td>
    <td class="center total"></td>
</tr>`;

const TREND_STREAK_BOLD = 3;  // 总分连续同向涨跌达到该天数时加粗（与后端 TREND_STREAK_DAYS 一致）
const HIGHLIGHT_TOTAL_MIN = 20;  // 总分重点区间下限（含）
const HIGHLIGHT_TOTAL_MAX = 80;  // 总分重点区间上限（含）

function renderStandardTab(tabKey) {
    const tbody = $(`#tab-${tabKey} tbody`);
    const items = state.items[tabKey] || [];

    const rows = items.map((item, index) => {
        // 总分筛选只作用于股票 tab；未勾选的类别整行不渲染（data-index 仍指向原数组）
        if (tabKey === 'stock' && !passesTotalFilter(item)) return '';
        const trend = item.trend || 'flat';
        const classes = [`trend-${trend}`];
        const streak = Number(item.trend_streak) || 0;
        const total = item.total;
        if (tabKey === 'stock') {
            if (Math.abs(streak) >= TREND_STREAK_BOLD) classes.push('trend-streak');
            if (typeof total === 'number' && total >= HIGHLIGHT_TOTAL_MIN
                && total <= HIGHLIGHT_TOTAL_MAX) {
                classes.push('row-highlight');
            }
        }
        if (item.stop_loss) classes.push('row-stop-loss');
        if (state.selected && state.selected.tab === tabKey && state.selected.index === index) {
            classes.push('selected');
        }
        return `<tr data-tab="${tabKey}" data-index="${index}" class="${classes.join(' ')}">
            <td class="center">${escapeHtml(item.code)}</td>
            <td class="name">${escapeHtml(truncateName(item.name))}</td>
            <td class="center">${fmtInt(item.supertrend)}</td>
            <td class="center">${fmtInt(item.vegas)}</td>
            <td class="center">${fmtInt(item.bollingerbands)}</td>
            <td class="center">${fmtInt(item.occross)}</td>
            <td class="center">${fmtInt(item.volumeprofile)}</td>
            <td class="center">${fmtEr(item.er)}</td>
            <td class="center total">${fmtInt(item.total)}</td>
        </tr>`;
    }).join('');

    // 查询 tab 第一行固定为输入行，结果行紧随其后
    tbody.innerHTML = tabKey === 'query' ? QUERY_INPUT_ROW + rows : rows;
    updateTabLabels();
}

function renderAllStandardTabs() {
    ['stock', 'etf', 'holding', 'history', 'query'].forEach(renderStandardTab);
}

function renderDaily() {
    updateTabLabels();
    const statusEl = $('#daily-status');
    const tbody = $('#tab-daily tbody');
    const result = state.daily;

    if (!result) {
        statusEl.className = 'daily-status';
        statusEl.textContent = '尚未运行策略';
        tbody.innerHTML = '';
        return;
    }

    if (result.error) {
        statusEl.className = 'daily-status error';
        statusEl.textContent = result.error;
        tbody.innerHTML = '';
        return;
    }

    const isBull = result.regime === '牛';
    let text = `基准日期 ${result.target}  |  沪深300 收盘 ${fmtNum(result.bench_close)} / SMA60 ${fmtNum(result.bench_ma)}  →  ${isBull ? '牛市' : '熊市'}`;
    const candidates = result.candidates || [];
    if (isBull) {
        text += `  |  候选 ${candidates.length} 只（可计算指标 ${fmtInt(result.total_valid)} / 五指标合力 ${fmtInt(result.five_ok)} / 连续牛势≥10日 ${fmtInt(result.streak_ok)}）`;
    } else {
        text += '  |  空仓，不开新仓';
    }
    statusEl.className = 'daily-status';
    statusEl.textContent = text;

    if (!candidates.length) {
        tbody.innerHTML = '';
        return;
    }

    tbody.innerHTML = candidates.map((row) => `<tr>
        <td class="center">${escapeHtml(row.code)}</td>
        <td class="name">${escapeHtml(truncateName(row.name))}</td>
        <td class="right">${fmtNum(row.close)}</td>
        <td class="right">${fmtNum(row.bias * 100)}%</td>
        <td class="center">${fmtInt(row.streak)}</td>
        <td class="right">${fmtNum(row.atr)}</td>
        <td class="right">${fmtNum(row.stop)}</td>
    </tr>`).join('');
}

/* ---------- 标签页 ---------- */

function switchTab(tabKey) {
    state.activeTab = tabKey;
    hideTotalFilterMenu();
    $all('#tabs button').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.tab === tabKey);
    });
    $all('.tab-page').forEach((page) => {
        page.classList.toggle('active', page.id === `tab-${tabKey}`);
    });
    if (tabKey === 'trade') refreshTradeStats();
}

function setupTabs() {
    $all('#tabs button').forEach((btn) => {
        btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });
}

/* ---------- 总分趋势图 ---------- */

function fitScoreChart() {
    const chart = state.scoreChart;
    const dom = $('#score-chart');
    if (!chart || !dom || !dom.clientWidth || !dom.clientHeight) return;
    if (Math.abs(chart.getWidth() - dom.clientWidth) > 1 ||
        Math.abs(chart.getHeight() - dom.clientHeight) > 1) {
        chart.resize();
    }
}

function initScoreChart() {
    const dom = $('#score-chart');
    state.scoreChart = echarts.init(dom);
    state.scoreChart.clear();

    const resize = () => fitScoreChart();
    // 容器尺寸变化（交易统计异步加载、窗口缩放等）时让图表跟随
    if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(resize).observe(dom);
    }
    window.addEventListener('resize', resize);
}

function renderEmptyChart(text) {
    const chart = state.scoreChart;
    if (!chart) return;
    fitScoreChart();
    chart.clear();
    chart.setOption({
        textStyle: { fontFamily: UI_FONT },
        title: {
            text,
            left: 'center',
            top: 'middle',
            textStyle: { color: CHART_COLORS.faint, fontSize: 12, fontWeight: 'normal', fontFamily: UI_FONT },
        },
    });
}

function setScoreChartTitle(item) {
    const title = $('#score-chart-title');
    if (!title) return;
    if (!item || !item.code) {
        title.textContent = '';
        return;
    }
    title.textContent = item.name ? `${item.code} / ${item.name}` : item.code;
}

function showScoreHistory(item) {
    const chart = state.scoreChart;
    setScoreChartTitle(item);
    if (!chart) return;

    // 新选择取消旧请求，并用 token 防止旧响应覆盖新图
    if (state.scoreAbort) state.scoreAbort.abort();
    const controller = new AbortController();
    state.scoreAbort = controller;
    const token = ++state.scoreToken;

    const loading = {
        text: '加载中...',
        color: CHART_COLORS.accent,
        textColor: CHART_COLORS.text,
        maskColor: CHART_COLORS.loadingMask,
        fontFamily: UI_FONT,
    };
    chart.showLoading(loading);

    const slowTimer = setTimeout(() => {
        if (token === state.scoreToken) {
            chart.showLoading({ ...loading, text: '首次计算较慢，请稍候…' });
        }
    }, 5000);
    const timeoutTimer = setTimeout(() => controller.abort(), 30000);

    apiFetch(`api/score-history/${encodeURIComponent(item.code)}?days=30`,
        { signal: controller.signal })
        .then((data) => {
            if (token !== state.scoreToken) return;
            const points = data.points || [];
            if (!points.length) {
                renderEmptyChart('暂无历史数据');
                return;
            }
            chart.clear();
            fitScoreChart();
            chart.setOption({
                animation: false,
                textStyle: { fontFamily: UI_FONT },
                grid: { left: 8, right: 16, top: 26, bottom: 8, containLabel: true },
                tooltip: {
                    trigger: 'axis',
                    backgroundColor: CHART_COLORS.panel,
                    borderColor: CHART_COLORS.border,
                    textStyle: { color: CHART_COLORS.text, fontSize: 12, fontFamily: UI_FONT },
                    axisPointer: { lineStyle: { color: CHART_COLORS.axisPointer } },
                },
                xAxis: {
                    type: 'category',
                    data: points.map((p) => p.date.slice(5)),
                    axisLabel: {
                        color: CHART_COLORS.muted,
                        fontSize: 10,
                        rotate: 30,
                        margin: 8,
                        hideOverlap: true,
                    },
                    axisLine: { lineStyle: { color: CHART_COLORS.border } },
                    axisTick: { lineStyle: { color: CHART_COLORS.border } },
                },
                yAxis: {
                    type: 'value',
                    axisLabel: { color: CHART_COLORS.muted, fontSize: 11 },
                    axisLine: { show: true, lineStyle: { color: CHART_COLORS.border } },
                    axisTick: { show: true, lineStyle: { color: CHART_COLORS.border } },
                    splitLine: { lineStyle: { color: CHART_COLORS.split } },
                },
                series: [{
                    type: 'line',
                    data: points.map((p) => p.total),
                    showSymbol: true,
                    symbolSize: 3,
                    lineStyle: { width: 1.5, color: CHART_COLORS.accent },
                    itemStyle: { color: CHART_COLORS.accent },
                    markLine: {
                        silent: true,
                        symbol: 'none',
                        label: { show: false },
                        data: [{ yAxis: 0, lineStyle: { color: CHART_COLORS.markLine, type: 'dashed' } }],
                    },
                }],
            });
        })
        .catch((err) => {
            if (token !== state.scoreToken) return;
            if (err.name === 'AbortError') {
                renderEmptyChart('加载超时，请重试');
                showFloat({
                    key: 'chart',
                    title: '图表',
                    status: '失败',
                    tone: 'failed',
                    message: '总分历史加载超时，请重试',
                    duration: 6000,
                    closable: true,
                });
                appendLog(`计算 ${item.code} 指标总分历史超时`);
                return;
            }
            renderEmptyChart('暂无数据');
            appendLog(`计算 ${item.code} 指标总分历史失败: ${err.message}`);
        })
        .finally(() => {
            clearTimeout(slowTimer);
            clearTimeout(timeoutTimer);
            if (state.scoreAbort === controller) state.scoreAbort = null;
            if (token === state.scoreToken) chart.hideLoading();
        });
}

/* ---------- 行选择 / K线 ---------- */

const NAV_TABS = ['stock', 'etf', 'holding', 'history', 'query'];

function isTypingTarget(el) {
    if (!el) return false;
    if (el.isContentEditable) return true;
    return ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName);
}

/* 键盘上下键选中相邻行时，保证该行在 tab-body 内可见（sticky 表头不遮挡） */
function scrollRowIntoView(tr) {
    const body = $('.tab-body');
    if (!body || !tr) return;
    const head = body.querySelector('.tab-page.active thead');
    const headHeight = head ? head.getBoundingClientRect().height : 0;
    const bodyRect = body.getBoundingClientRect();
    const rowRect = tr.getBoundingClientRect();
    if (rowRect.top < bodyRect.top + headHeight) {
        body.scrollTop -= (bodyRect.top + headHeight) - rowRect.top;
    } else if (rowRect.bottom > bodyRect.bottom) {
        body.scrollTop += rowRect.bottom - bodyRect.bottom;
    }
}

function navigateRow(step) {
    const tabKey = state.activeTab;
    // 已被筛选隐藏的行不参与上下键导航
    const order = $all(`#tab-${tabKey} tbody tr[data-index]`)
        .map((tr) => Number(tr.dataset.index));
    if (!order.length) return;

    // 未选中时向下从首行开始、向上从末行开始；到达首/末行则保持不动
    const selected = state.selected && state.selected.tab === tabKey;
    const current = selected ? order.indexOf(state.selected.index) : -1;
    const next = step > 0
        ? (current < 0 ? 0 : Math.min(current + 1, order.length - 1))
        : (current < 0 ? order.length - 1 : Math.max(current - 1, 0));
    if (next === current) return;

    const index = order[next];
    selectRow(tabKey, index, true);
    const row = $(`#tab-${tabKey} tbody tr[data-index="${index}"]`);
    if (row) scrollRowIntoView(row);
}

function selectRow(tabKey, index, openKline) {
    const item = state.items[tabKey] && state.items[tabKey][index];
    if (!item) return;

    state.selected = { tab: tabKey, index, item };

    $all('.data-table tbody tr.selected').forEach((tr) => tr.classList.remove('selected'));
    const row = $(`#tab-${tabKey} tbody tr[data-index="${index}"]`);
    if (row) row.classList.add('selected');

    showScoreHistory(item);
    if (openKline) openKlineWindow(item);
}

function openKlineWindow(item) {
    const frame = $('#kline-frame');
    if (!frame) return;

    const payload = {
        type: 'loadStock',
        code: String(item.code),
        name: item.name || '',
    };
    state.klinePending = payload;

    if (state.klineReady && frame.contentWindow) {
        frame.contentWindow.postMessage(payload, window.location.origin);
        state.klinePending = null;
    }

    const placeholder = $('#kline-placeholder');
    if (placeholder) placeholder.hidden = true;
}

function setupKlineFrame() {
    const frame = $('#kline-frame');
    if (!frame) return;

    const onLoad = () => {
        state.klineReady = true;
        if (state.klinePending && frame.contentWindow) {
            frame.contentWindow.postMessage(state.klinePending, window.location.origin);
            state.klinePending = null;
        }
    };

    frame.addEventListener('load', onLoad);
    // iframe 可能在脚本绑定前就加载完成
    if (frame.contentDocument && frame.contentDocument.readyState === 'complete') {
        onLoad();
    }
}

function setupRowEvents() {
    const body = $('.tab-body');

    body.addEventListener('click', (event) => {
        const tr = event.target.closest('tr[data-tab]');
        if (!tr) return;
        selectRow(tr.dataset.tab, Number(tr.dataset.index), true);
    });

    body.addEventListener('contextmenu', (event) => {
        const tr = event.target.closest('tr[data-tab]');
        if (!tr) return;
        const tabKey = tr.dataset.tab;
        if (!['stock', 'etf', 'holding', 'history'].includes(tabKey)) return;

        event.preventDefault();
        const index = Number(tr.dataset.index);
        selectRow(tabKey, index, false);

        const item = state.items[tabKey][index];
        if (!item) return;
        showContextMenu(event.clientX, event.clientY, tabKey === 'holding' ? 'sell' : 'buy', item);
    });

    const queryBody = $('#tab-query tbody');
    if (queryBody) {
        queryBody.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' &&
                event.target.classList.contains('query-code-input')) {
                event.preventDefault();
                submitQueryRow(event.target);
            }
        });
    }

    document.addEventListener('click', hideContextMenu);
    // 点击筛选菜单与总分表头之外的位置时收起筛选菜单
    document.addEventListener('click', (event) => {
        if (!state.totalFilterOpen || inTotalFilterArea(event.target)) return;
        hideTotalFilterMenu();
    });
    document.addEventListener('scroll', hideContextMenu, true);
    window.addEventListener('resize', hideTotalFilterMenu);
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            hideContextMenu();
            hideTotalFilterMenu();
        }
    });

    // 上下方向键选中相邻行，效果等同鼠标点击（含 K 线联动）
    document.addEventListener('keydown', (event) => {
        if (event.defaultPrevented || event.ctrlKey || event.altKey
            || event.metaKey || event.shiftKey) return;
        const step = event.key === 'ArrowDown' ? 1 : (event.key === 'ArrowUp' ? -1 : 0);
        if (!step) return;
        if (isTypingTarget(event.target)) return;
        if (!NAV_TABS.includes(state.activeTab)) return;
        if (!(state.items[state.activeTab] || []).length) return;

        // 方向键已由表格接管，阻止 tab-body 滚动
        event.preventDefault();
        hideContextMenu();
        navigateRow(step);
    });
}

function showContextMenu(x, y, action, item) {
    const menu = $('#context-menu');
    const label = action === 'sell' ? '卖出' : '买入';
    menu.innerHTML = `<button data-action="${action}">${label}</button>`;
    menu.hidden = false;
    menu.style.left = `${x}px`;
    menu.style.top = `${y}px`;

    const rect = menu.getBoundingClientRect();
    if (x + rect.width > window.innerWidth - 4) menu.style.left = `${x - rect.width}px`;
    if (y + rect.height > window.innerHeight - 4) menu.style.top = `${y - rect.height}px`;

    menu.onclick = (event) => {
        const btn = event.target.closest('button');
        if (!btn) return;
        event.stopPropagation();
        hideContextMenu();
        if (btn.dataset.action === 'buy') buyStock(item);
        else sellStock(item);
    };
}

function hideContextMenu() {
    const menu = $('#context-menu');
    if (menu) menu.hidden = true;
}

async function buyStock(item) {
    const ok = confirm(
        `确认按最新收盘价买入 ${item.code} ${item.name}？\n数量: 100，将记录到 40 账户。`
    );
    if (!ok) return;
    try {
        const res = await apiFetch('api/trades/buy', {
            method: 'POST',
            body: JSON.stringify({ code: item.code, account: '40', quantity: 100 }),
        });
        const msg = `已记录临时买入 ${item.code} ${item.name}：${res.count} 条，买入价格 ${res.price}`;
        appendLog(msg);
        showFloat({
            key: 'trade',
            title: '买卖记录',
            status: '成功',
            tone: 'succeeded',
            message: msg,
            duration: 6000,
            closable: true,
        });
    } catch (err) {
        appendLog(`记录买入失败: ${err.message}`);
        showFloat({
            key: 'trade',
            title: '买卖记录',
            status: '失败',
            tone: 'failed',
            message: `记录买入失败：${err.message}`,
            duration: 6000,
            closable: true,
        });
    }
}

async function sellStock(item) {
    const ok = confirm(
        `确认按最新收盘价卖出 ${item.code} ${item.name}？\n将在交易流水中记录临时卖出交易。`
    );
    if (!ok) return;
    try {
        const res = await apiFetch('api/trades/sell', {
            method: 'POST',
            body: JSON.stringify({ code: item.code }),
        });
        const msg = `已记录临时卖出 ${item.code} ${item.name}：${res.count} 条，卖出价格 ${res.price}`;
        appendLog(msg);
        showFloat({
            key: 'trade',
            title: '买卖记录',
            status: '成功',
            tone: 'succeeded',
            message: msg,
            duration: 6000,
            closable: true,
        });
    } catch (err) {
        appendLog(`记录卖出失败: ${err.message}`);
        showFloat({
            key: 'trade',
            title: '买卖记录',
            status: '失败',
            tone: 'failed',
            message: `记录卖出失败：${err.message}`,
            duration: 6000,
            closable: true,
        });
    }
}

/* ---------- 小浮层 ---------- */

const FLOAT_KEYS = ['job', 'upload', 'query', 'trade', 'task', 'chart', 'stats'];
const floatPool = new Map();

function ensureFloat(key) {
    let entry = floatPool.get(key);
    if (entry) return entry;

    const el = document.createElement('div');
    el.className = 'float';
    el.dataset.float = key;
    el.hidden = true;
    el.innerHTML = `
        <div class="float-head">
            <span class="float-title"></span>
            <span class="float-status"></span>
        </div>
        <div class="float-progress">
            <div class="float-progress-bar"></div>
        </div>
        <div class="float-message"></div>
        <div class="float-foot">
            <span class="float-note"></span>
            <button type="button" class="small float-action" hidden></button>
            <button type="button" class="small float-close" hidden>关闭</button>
        </div>`;
    document.body.appendChild(el);

    entry = { el, timer: null, onClose: null };
    el.querySelector('.float-close').addEventListener('click', () => hideFloat(key));
    floatPool.set(key, entry);
    return entry;
}

function layoutFloats() {
    const bar = $('#status-bar');
    const barTop = bar ? bar.getBoundingClientRect().top : null;
    // 浮层始终显示在底部状态栏上方，避免遮挡日期
    let bottom = barTop === null ? 16 : Math.max(16, window.innerHeight - barTop + 8);
    FLOAT_KEYS.forEach((key) => {
        const entry = floatPool.get(key);
        if (!entry || entry.el.hidden) return;
        entry.el.style.bottom = `${bottom}px`;
        bottom += entry.el.offsetHeight + 8;
    });
}

window.addEventListener('resize', layoutFloats);

function hideFloat(key) {
    const entry = floatPool.get(key);
    if (!entry) return;
    if (entry.timer) {
        clearTimeout(entry.timer);
        entry.timer = null;
    }
    entry.el.hidden = true;
    const onClose = entry.onClose;
    entry.onClose = null;
    layoutFloats();
    if (onClose) onClose();
}

function showFloat({
    key,
    title = '',
    status = '',
    tone = '',
    message = '',
    note = '',
    lines = null,
    warn = '',
    errors = null,
    progress = null,
    duration = 0,
    closable = false,
    action = null,
    onClose = null,
}) {
    const entry = ensureFloat(key);
    const el = entry.el;

    if (entry.timer) {
        clearTimeout(entry.timer);
        entry.timer = null;
    }
    entry.onClose = onClose;

    el.querySelector('.float-title').textContent = title;
    const statusEl = el.querySelector('.float-status');
    statusEl.textContent = status;
    statusEl.className = `float-status${tone ? ` ${tone}` : ''}`;

    const progressEl = el.querySelector('.float-progress');
    if (progress === null || progress === undefined) {
        progressEl.hidden = true;
    } else {
        const percent = Math.min(Math.max(Number(progress) || 0, 0), 100);
        progressEl.hidden = false;
        progressEl.querySelector('.float-progress-bar').style.width = `${percent}%`;
    }

    const messageEl = el.querySelector('.float-message');
    messageEl.innerHTML = '';
    if (lines && lines.length) {
        lines.forEach((line) => {
            const div = document.createElement('div');
            div.className = 'float-line';
            div.textContent = line;
            messageEl.appendChild(div);
        });
        if (warn) {
            const div = document.createElement('div');
            div.className = 'float-warn';
            div.textContent = warn;
            messageEl.appendChild(div);
        }
    }
    if (errors && errors.length) {
        const box = document.createElement('div');
        box.className = 'float-errors';
        if (lines && lines.length) {
            const head = document.createElement('div');
            head.textContent = '原因：';
            box.appendChild(head);
        }
        errors.forEach((text) => {
            const div = document.createElement('div');
            div.textContent = text;
            box.appendChild(div);
        });
        messageEl.appendChild(box);
    }
    if (!(lines && lines.length) && !(errors && errors.length)) {
        messageEl.textContent = message;
    }

    el.querySelector('.float-note').textContent = note;

    const actionEl = el.querySelector('.float-action');
    if (action) {
        actionEl.hidden = false;
        actionEl.textContent = action.label;
        actionEl.onclick = action.onClick;
    } else {
        actionEl.hidden = true;
        actionEl.onclick = null;
    }

    el.querySelector('.float-close').hidden = !closable;

    el.hidden = false;
    layoutFloats();

    if (duration > 0) {
        entry.timer = setTimeout(() => hideFloat(key), duration);
    }
}

/* ---------- 查询失败浮层 ---------- */

function showQueryError(message) {
    showFloat({
        key: 'query',
        title: '查询失败',
        status: '失败',
        tone: 'failed',
        message: message || '查询失败',
        duration: 10000,
        closable: true,
    });
}

/* ---------- 查询 ---------- */

async function submitQueryRow(input) {
    const code = input.value.trim();

    if (!/^\d{6}$/.test(code)) {
        showQueryError('请输入 6 位数字股票代码');
        input.value = '';
        input.focus();
        return;
    }

    try {
        const item = await apiFetch(`api/query/${encodeURIComponent(code)}`);
        // 已查询过的代码更新后置顶，结果紧接输入行显示
        state.items.query = state.items.query.filter((row) => row.code !== item.code);
        state.items.query.unshift(item);

        renderStandardTab('query');
        switchTab('query');
        appendLog(`查询 ${item.code} ${item.name}：总分 ${item.total}`);

        const nextInput = $('.query-code-input');
        if (nextInput) nextInput.focus();
    } catch (err) {
        appendLog(`查询失败: ${err.message}`);
        showQueryError(err.message);
        const current = $('.query-code-input');
        if (current) {
            current.value = '';
            current.focus();
        }
    }
}

/* ---------- 长任务 ---------- */

function renderJob(job) {
    const title = `${JOB_LABEL[job.type] || job.type} · ${job.job_id.slice(0, 8)}`;
    state.job.title = title;

    const busy = ['queued', 'running', 'cancelling'].includes(job.status);
    const progress = job.progress || {};
    const percent = Number(progress.percent) || 0;
    state.job.percent = percent;

    let progressText = STATUS_TEXT[job.status] || '';
    if (progress.total) {
        progressText = `${progress.current}/${progress.total} (${percent}%)`;
    }

    const logs = job.logs || [];
    const lastLog = logs.length ? logs[logs.length - 1].message : '';

    showFloat({
        key: 'job',
        title,
        status: STATUS_TEXT[job.status] || job.status,
        tone: job.status,
        message: progress.message || lastLog || '',
        note: progressText,
        progress: percent,
        duration: busy ? 0 : 6000,
        closable: false,
        action: busy ? { label: '取消任务', onClick: cancelJob } : null,
    });
}

function beginTracking(jobId, kind = '') {
    state.job.id = jobId;
    state.job.active = true;
    state.job.failures = 0;
    state.job.percent = 0;
    state.job.title = `${JOB_LABEL[kind] || '任务'} · ${jobId.slice(0, 8)}`;
    if (state.job.timer) {
        clearTimeout(state.job.timer);
        state.job.timer = null;
    }
    showFloat({
        key: 'job',
        title: state.job.title,
        status: STATUS_TEXT.queued,
        tone: 'queued',
        message: '',
        note: '',
        progress: 0,
        duration: 0,
        closable: false,
        action: { label: '取消任务', onClick: cancelJob },
    });
    pollJob();
}

function failJobTracking(message) {
    // 任务状态无法获取（服务重启/网络异常）时停止轮询，明确提示并关闭浮层
    state.job.id = null;
    state.job.active = false;
    state.job.failures = 0;
    if (state.job.timer) {
        clearTimeout(state.job.timer);
        state.job.timer = null;
    }
    showFloat({
        key: 'job',
        title: state.job.title || '任务',
        status: '状态获取失败',
        tone: 'failed',
        message,
        progress: state.job.percent,
        duration: 6000,
        closable: false,
    });
}

async function pollJob() {
    if (!state.job.id) return;
    const controller = new AbortController();
    const abortTimer = setTimeout(() => controller.abort(), 10000);
    try {
        const job = await apiFetch(
            `api/jobs/${state.job.id}?include_result=true&include_logs=true`,
            { signal: controller.signal }
        );
        clearTimeout(abortTimer);
        state.job.failures = 0;
        renderJob(job);

        if (['queued', 'running', 'cancelling'].includes(job.status)) {
            state.job.timer = setTimeout(pollJob, 1000);
        } else {
            state.job.active = false;
            state.job.timer = null;
            handleJobFinished(job);
        }
    } catch (err) {
        clearTimeout(abortTimer);
        if (err.status === 404) {
            failJobTracking('任务不存在，可能服务已重启，请重新发起');
            return;
        }
        state.job.failures += 1;
        if (state.job.failures >= 5) {
            failJobTracking(`无法获取任务状态：${err.message}`);
            return;
        }
        state.job.timer = setTimeout(pollJob, 3000);
    }
}

function handleJobFinished(job) {
    if (job.status === 'succeeded') {
        if (job.type === 'screen' && job.result) {
            applyScreenResult(job.result);
            // 与桌面端一致：筛选结束后自动执行策略任务；不切换 tab，保持用户当前所在页面
            startJob('daily-strategy');
        } else if (job.type === 'daily-strategy' && job.result) {
            state.daily = job.result;
            renderDaily();
        } else if (job.type === 'data-update' && job.result) {
            showFloat({
                key: 'job',
                title: state.job.title || '数据更新',
                status: STATUS_TEXT.succeeded,
                tone: 'succeeded',
                message: `数据更新完成：成功 ${job.result.success} 只，失败 ${job.result.fail} 只`,
                duration: 6000,
                closable: false,
            });
        }
    } else if (job.status === 'failed') {
        appendLog(`任务失败：${job.error || '未知错误'}`);
    } else if (job.status === 'cancelled') {
        appendLog('任务已取消');
    }
    loadDates();
}

async function startJob(kind) {
    if (state.job.active) {
        return;
    }

    try {
        const job = await apiFetch(`api/jobs/${kind}`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
        beginTracking(job.job_id, kind);
    } catch (err) {
        const detail = err.data && err.data.detail;
        if (err.status === 409 && detail && detail.active_job_id) {
            // 已有任务在跑：接管跟踪，不重复排队
            if (!state.job.active) beginTracking(detail.active_job_id);
            return;
        }
        showFloat({
            key: 'task',
            title: '任务',
            status: '失败',
            tone: 'failed',
            message: err.message,
            duration: 6000,
            closable: true,
        });
    }
}

async function cancelJob() {
    if (!state.job.id) return;
    try {
        const job = await apiFetch(`api/jobs/${state.job.id}/cancel`, { method: 'POST' });
        renderJob(job);
    } catch (err) {
        showFloat({
            key: 'task',
            title: '任务',
            status: '失败',
            tone: 'failed',
            message: err.message,
            duration: 6000,
            closable: true,
        });
    }
}

function applyScreenResult(result) {
    if (!result) return;
    state.items.stock = result.stock || [];
    state.items.etf = result.etf || [];
    state.items.holding = result.holding || [];
    state.items.history = result.history || [];
    ['stock', 'etf', 'holding', 'history'].forEach(renderStandardTab);
}

async function loadStartupHoldings() {
    try {
        const data = await apiFetch('api/holdings-history');
        if (state.items.holding.length || state.items.history.length) return;
        state.items.holding = data.holding || [];
        state.items.history = data.history || [];
        renderStandardTab('holding');
        renderStandardTab('history');
    } catch (e) {
        /* 缓存数据不可用时保持空表 */
    }
}

async function restoreLastJobs() {
    try {
        const data = await apiFetch('api/jobs?limit=20');
        const jobs = data.jobs || [];

        const active = jobs.find((job) =>
            ['queued', 'running', 'cancelling'].includes(job.status));
        if (active) beginTracking(active.job_id, active.type);

        const screenJob = jobs.find((job) => job.type === 'screen' && job.status === 'succeeded');
        if (screenJob && screenJob.result_available) {
            try {
                const res = await apiFetch(`api/jobs/${screenJob.job_id}/result`);
                applyScreenResult(res.result);
            } catch (e) {
                /* 历史结果不可用时忽略 */
            }
        }

        const dailyJob = jobs.find((job) =>
            job.type === 'daily-strategy' && job.status === 'succeeded');
        if (dailyJob && dailyJob.result_available) {
            try {
                const res = await apiFetch(`api/jobs/${dailyJob.job_id}/result`);
                state.daily = res.result;
                renderDaily();
            } catch (e) {
                /* 历史结果不可用时忽略 */
            }
        }
    } catch (e) {
        /* 首次部署或服务重启后无任务时静默 */
    }
}

/* ---------- 交易统计 ---------- */

async function refreshTradeStats() {
    try {
        const data = await apiFetch('api/trades/stats');
        const accounts = data.accounts || [];
        const tbody = $('#trade-stats-body');
        const fields = ['transfer_in', 'transfer_out', 'net_invest',
                        'realized_pnl', 'market_value', 'floating_pnl'];
        const totals = fields.reduce((acc, key) => {
            acc[key] = accounts.reduce(
                (sum, row) => sum + (Number(row[key]) || 0), 0);
            return acc;
        }, {});

        const rows = accounts.map((row) => `<tr>
            <td class="center">${escapeHtml(row.account)}</td>
            <td class="right">${fmtAmount(row.transfer_in)}</td>
            <td class="right">${fmtAmount(row.transfer_out)}</td>
            <td class="right">${fmtAmount(row.net_invest)}</td>
            <td class="right${row.realized_pnl < 0 ? ' negative' : ''}">${fmtAmount(row.realized_pnl)}</td>
            <td class="right">${fmtAmount(row.market_value)}</td>
            <td class="right${row.floating_pnl < 0 ? ' negative' : ''}">${fmtAmount(row.floating_pnl)}</td>
        </tr>`);

        if (accounts.length) {
            rows.push(`<tr class="trade-total">
                <td class="center">合计</td>
                <td class="right">${fmtAmount(totals.transfer_in)}</td>
                <td class="right">${fmtAmount(totals.transfer_out)}</td>
                <td class="right">${fmtAmount(totals.net_invest)}</td>
                <td class="right${totals.realized_pnl < 0 ? ' negative' : ''}">${fmtAmount(totals.realized_pnl)}</td>
                <td class="right">${fmtAmount(totals.market_value)}</td>
                <td class="right${totals.floating_pnl < 0 ? ' negative' : ''}">${fmtAmount(totals.floating_pnl)}</td>
            </tr>`);
        }

        tbody.innerHTML = rows.join('');
        state.tradeAccounts = accounts.length;
        updateTabLabels();
        appendLog(`交易盈亏统计完成，共 ${accounts.length} 个账户`);
    } catch (err) {
        appendLog(`交易盈亏统计失败: ${err.message}`);
        showFloat({
            key: 'stats',
            title: '交易统计',
            status: '失败',
            tone: 'failed',
            message: `交易盈亏统计失败：${err.message}`,
            duration: 6000,
            closable: true,
        });
    }
}

/* ---------- 交易流水上传 ---------- */

function setTradeUploadBusy(busy) {
    state.tradeUploadBusy = busy;
    const btn = $('#btn-migrate');
    if (!btn) return;
    btn.disabled = busy;
    btn.textContent = busy ? '上传处理中…' : '上传交易流水';
}

function chooseTradeFile() {
    if (state.tradeUploadBusy) return;
    const input = $('#trade-file');
    input.value = '';
    input.click();
}

const UPLOAD_AUTO_HIDE_MS = 10000;

function showUploadProgress(filename) {
    state.uploadNote = filename || '';
    showFloat({
        key: 'upload',
        title: '上传交易流水',
        status: '上传处理中…',
        tone: 'running',
        message: '正在解析并写入交易流水…',
        note: state.uploadNote,
        progress: 30,
        duration: 0,
        closable: false,
    });
}

function showUploadResult(data) {
    const options = {
        key: 'upload',
        title: '上传交易流水',
        note: (data && data.filename) || state.uploadNote,
        progress: 100,
        duration: UPLOAD_AUTO_HIDE_MS,
        closable: true,
        onClose: refreshCurrentTab,
    };

    if (!data || data.error) {
        showFloat({
            ...options,
            status: '失败',
            tone: 'failed',
            errors: [(data && data.error) || '上传处理失败'],
        });
        return;
    }

    showFloat({
        ...options,
        status: '已完成',
        tone: 'succeeded',
        lines: [
            `新增 ${data.inserted || 0} 条 · 删除临时 ${data.deleted_temp || 0} 条`,
            `跳过重复 ${data.duplicates || 0} 条 · 无效 ${data.invalid || 0} 条 · 失败 ${data.failed || 0} 条`,
        ],
        warn: data.temp_deleted ? '' : '临时交易记录未删除',
        errors: data.errors || [],
    });
}

async function onTradeFileSelected(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = '';
    if (!file || state.tradeUploadBusy) return;
    if (!/\.(xlsx|xls)$/i.test(file.name)) {
        showFloat({
            key: 'upload',
            title: '上传交易流水',
            status: '提示',
            tone: 'warning',
            message: '仅支持 Excel 文件（.xlsx/.xls）',
            duration: 6000,
            closable: true,
        });
        return;
    }

    setTradeUploadBusy(true);
    showUploadProgress(file.name);
    try {
        const res = await fetch(
            `${API_BASE}api/trades/import?filename=${encodeURIComponent(file.name)}`,
            {
                method: 'POST',
                headers: { 'Content-Type': 'application/octet-stream' },
                body: file,
            }
        );
        const text = await res.text();
        let data = null;
        try {
            data = text ? JSON.parse(text) : null;
        } catch (e) {
            data = text;
        }
        if (!res.ok) {
            const detail = data && data.detail;
            const message = (typeof detail === 'string' && detail) ||
                (detail && detail.message) || `上传失败 (${res.status})`;
            throw new Error(message);
        }
        showUploadResult(data);
    } catch (err) {
        showUploadResult({ error: err.message });
    } finally {
        setTradeUploadBusy(false);
    }
}

async function refreshCurrentTab() {
    if (state.activeTab === 'holding' || state.activeTab === 'history') {
        try {
            const data = await apiFetch('api/holdings-history');
            state.items.holding = data.holding || [];
            state.items.history = data.history || [];
            renderStandardTab('holding');
            renderStandardTab('history');
        } catch (e) {
            /* 刷新失败时保留原数据 */
        }
    } else if (state.activeTab === 'daily') {
        renderDaily();
    } else if (state.activeTab !== 'trade') {
        renderStandardTab(state.activeTab);
    }
    refreshTradeStats();
    loadDates();
}

/* ---------- 状态栏日期 ---------- */

async function loadVersion() {
    try {
        const data = await apiFetch('api/version');
        const el = $('#status-version');
        if (el) el.textContent = data.version || '--';
    } catch (err) {
        appendLog(`版本号获取失败: ${err.message}`);
    }
}

async function loadDates() {
    try {
        const data = await apiFetch('api/status/dates');
        $('#status-stock-date').textContent = data.stock_date || '--';
        $('#status-trade-date').textContent = data.trade_date || '--';
    } catch (err) {
        appendLog(`状态日期获取失败: ${err.message}`);
    }
}

/* ---------- 初始化 ---------- */

function bind(selector, event, handler) {
    const el = $(selector);
    if (el) el.addEventListener(event, handler);
}

function setupButtons() {
    bind('#btn-migrate', 'click', chooseTradeFile);

    const tradeFile = $('#trade-file');
    if (tradeFile) tradeFile.addEventListener('change', onTradeFileSelected);

    setupKlineFrame();
}

document.addEventListener('DOMContentLoaded', () => {
    buildTables();
    // 回填上次保存的勾选状态：菜单勾选与表头高亮
    syncTotalFilterMenu();
    setupTabs();
    setupRowEvents();
    setupButtons();
    initScoreChart();
    renderAllStandardTabs();
    renderDaily();
    refreshTradeStats();
    loadDates();
    loadVersion();
    setInterval(loadDates, 60000);
    loadStartupHoldings()
        .then(restoreLastJobs)
        // 页面加载/刷新后自动发起筛选；若已有任务在跑则静默接管
        .then(() => startJob('screen'));
});
