# -*- coding: utf-8 -*-
"""
K线图窗口模块
单窗口，只显示最新双击的股票K线图
"""

import multiprocessing
from typing import List, Dict
from utils.logger import get_logger
from utils.window_state import load_window_state, save_window_state

logger = get_logger(__name__)


def get_kline_html() -> str:
    """生成K线图HTML页面（单股票版本）"""
    return '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>K线图</title>
    <script src="https://unpkg.com/lightweight-charts/dist/lightweight-charts.standalone.production.js"></script>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", Roboto, sans-serif;
            background: #1e1e1e;
            color: #d4d4d4;
            display: flex;
            flex-direction: column;
            height: 100vh;
        }
        #header {
            background: #252526;
            border-bottom: 1px solid #3c3c3c;
            padding: 12px 16px;
            font-size: 16px;
            font-weight: bold;
            flex-shrink: 0;
            display: flex;
            align-items: center;
            gap: 100px;
        }
        .vegas-toggle {
            font-size: inherit;
            font-weight: normal;
            line-height: 16px;
            display: flex;
            align-items: center;
            gap: 4px;
            cursor: pointer;
            user-select: none;
            color: #a0a0a0;
            white-space: nowrap;
        }
        .vegas-toggle input {
            cursor: pointer;
        }
        .indicator-panel {
            position: absolute;
            top: 8px;
            left: 176px;
            display: grid;
            grid-template-columns: auto 1fr;
            align-items: center;
            column-gap: 6px;
            width: 210px;
            height: 135px;
            box-sizing: border-box;
            padding: 7px 12px;
            background: rgba(37, 37, 38, 0.6);
            border: 1px solid rgba(85, 85, 85, 0.45);
            border-radius: 4px;
            box-shadow: none;
            backdrop-filter: blur(2px);
            -webkit-backdrop-filter: blur(2px);
            color: #d4d4d4;
            font-size: 11px;
            line-height: 16px;
            z-index: 1000;
            pointer-events: auto;
        }
        .indicator-value {
            color: #d4d4d4;
            text-align: right;
            white-space: nowrap;
            font-variant-numeric: tabular-nums;
            justify-self: end;
        }
        .indicator-blank {
            grid-column: 1 / -1;
            height: 16px;
        }
        /* 半透明浮层：文字加 1px 暗色阴影，保证压在 K 线上仍清晰 */
        .info-bar,
        .indicator-panel {
            text-shadow: 0 1px 1px rgba(0, 0, 0, 0.55);
        }
        /* 底板更透后，仅给文字块（标签/数值/开关行）加一层暗底，保证压红/绿柱时仍达 WCAG AA */
        .info-bar .label,
        .info-bar .value,
        .indicator-panel .vegas-toggle,
        .indicator-panel .indicator-value {
            background: rgba(24, 24, 24, 0.75);
            border-radius: 2px;
        }
        .vegas-toggle.disabled {
            cursor: default;
        }
        .vegas-toggle.disabled input {
            cursor: default;
        }
        #chart-container {
            flex: 1;
            position: relative;
            overflow: hidden;
        }
        .info-bar {
            position: absolute;
            top: 8px;
            left: 8px;
            display: grid;
            grid-template-columns: auto 1fr;
            column-gap: 6px;
            width: 160px;
            box-sizing: border-box;
            padding: 7px 12px;
            background: rgba(37, 37, 38, 0.6);
            border: 1px solid rgba(85, 85, 85, 0.45);
            border-radius: 4px;
            box-shadow: none;
            backdrop-filter: blur(2px);
            -webkit-backdrop-filter: blur(2px);
            font-size: 11px;
            line-height: 16px;
            font-variant-numeric: tabular-nums;
            z-index: 1000;
            pointer-events: none;
        }
        .info-bar:empty { display: none; }
        .info-bar .title,
        .indicator-panel .title {
            grid-column: 1 / -1;
            color: #e0e0e0;
            font-weight: 600;
            padding-bottom: 3px;
            margin-bottom: 3px;
            border-bottom: 1px solid #3c3c3c;
        }
        .info-bar .label { color: #a0a0a0; white-space: nowrap; }
        .info-bar .value { color: #d4d4d4; text-align: right; white-space: nowrap; justify-self: end; }
        .info-bar .value.up { color: #6ccb5f; }
        .info-bar .value.down { color: #f76363; }
        .info-bar .value.neutral { color: #d4d4d4; }
        .up { color: #6ccb5f; }
        .down { color: #f76363; }
        .neutral { color: #d4d4d4; }
        .mid { color: #e0a03c; }
    </style>
</head>
<body>
    <div id="header">
        <span id="header-title">K线图</span>
    </div>
    <div id="chart-container">
        <div class="info-bar" id="info-bar"></div>
        <div class="indicator-panel" id="indicator-panel">
            <div class="title" id="indicator-title">指标</div>
            <label class="vegas-toggle">
                <input type="checkbox" id="vegas-checkbox"> Vegas
            </label>
            <span id="vegas-trend" class="indicator-value"></span>
            <label class="vegas-toggle">
                <input type="checkbox" id="bollinger-checkbox"> Bollinger Bands
            </label>
            <span id="bollinger-bandwidth" class="bollinger-bandwidth indicator-value"></span>
            <label class="vegas-toggle">
                <input type="checkbox" id="ama-checkbox"> Adaptive MA
            </label>
            <span id="ama-value" class="indicator-value"></span>
            <label class="vegas-toggle disabled" id="atr-stop-label">
                <input type="checkbox" id="atr-stop-checkbox" disabled> ATRx3止损线
            </label>
            <span id="atr-stop-value" class="indicator-value"></span>
            <label class="vegas-toggle disabled" id="vp-slope-label">
                <input type="checkbox" disabled> VP Slope
            </label>
            <span id="vp-slope-value" class="indicator-value"></span>
            <div class="indicator-blank" aria-hidden="true"></div>
        </div>
    </div>
    
    <script>
        let chart = null;
        let candleSeries = null;
        let volumeSeries = null;
        let currentStockCode = null;
        let currentStockName = null;
        let ema12Series = null;
        let ema144Series = null;
        let ema576Series = null;
        let currentVegasData = null;
        let bbUpperSeries = null;
        let bbMiddleSeries = null;
        let bbLowerSeries = null;
        let currentBollingerData = null;
        let amaSeries = null;
        let currentAmaData = null;
        let atrStopSeries = null;
        let currentAtrStopData = null;
        let atrStopMap = {};
        let currentVpSlopeData = null;
        let latestBar = null;
        let prevCloseMap = {};
        let closeMap = {};
        let vegasIndexMap = {};
        const DEFAULT_VISIBLE_BARS = 120;
        const RANGE_SAVE_SUPPRESS_MS = 600;
        let uiState = { vegas: false, bollinger: false, ama: false, atrStop: null, visibleFrom: null, visibleBars: null };
        let rangeSaveTimer = null;
        let rangeSaveSuppressTimer = null;
        let rangeSaveSuppressed = false;
        let stockSwitchInProgress = false;
        let rangeUserGesture = false;
        let showStockToken = 0;
        let currentBarCount = 0;
        
        function initChart() {
            const container = document.getElementById('chart-container');
            
            chart = LightweightCharts.createChart(container, {
                width: container.clientWidth,
                height: container.clientHeight,
                layout: {
                    background: { type: 'solid', color: '#1e1e1e' },
                    textColor: '#d4d4d4',
                    fontFamily: getComputedStyle(document.body).fontFamily,
                },
                grid: {
                    vertLines: { color: 'rgba(192, 192, 192, 0.1)' },
                    horzLines: { color: 'rgba(192, 192, 192, 0.1)' },
                },
                crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
                rightPriceScale: { borderColor: 'rgba(192, 192, 192, 0.3)' },
                timeScale: {
                    borderColor: 'rgba(192, 192, 192, 0.3)',
                    timeVisible: true,
                    secondsVisible: false,
                },
            });
            
            candleSeries = chart.addSeries(LightweightCharts.CandlestickSeries, {
                upColor: '#6ccb5f', downColor: '#f76363',
                borderUpColor: '#6ccb5f', borderDownColor: '#f76363',
                wickUpColor: '#6ccb5f', wickDownColor: '#f76363',
            });
            
            volumeSeries = chart.addSeries(LightweightCharts.HistogramSeries, {
                priceFormat: { type: 'volume' },
                priceScaleId: 'volume',
            });
            chart.priceScale('volume').applyOptions({
                scaleMargins: { top: 0.8, bottom: 0 },
            });
            
            // 主价格轴上边距：库默认 top=0.2，会把最高柱顶固定在画布 20%（约 170px）处，
            // 与浮层下沿（143px+8px）几乎重合，看起来像 K 线被浮层挡住。收紧后 K 线可用满画布高度。
            chart.priceScale('right').applyOptions({
                scaleMargins: { top: 0.06, bottom: 0.1 },
            });
            
            // 监听resize
            const resizeObserver = new ResizeObserver(() => {
                chart.applyOptions({
                    width: container.clientWidth,
                    height: container.clientHeight,
                });
            });
            resizeObserver.observe(container);
            
            // 监听鼠标移动更新info bar
            chart.subscribeCrosshairMove(param => {
                if (!param.time || !param.point) {
                    updateInfoBar(latestBar);
                    updateBollingerBandwidth(null);
                    updateVpSlopeValue(null);
                    return;
                }
                const data = param.seriesData.get(candleSeries);
                const volData = param.seriesData.get(volumeSeries);
                updateBollingerBandwidth(param.time);
                updateVpSlopeValue(param.time);
                if (data) {
                    updateInfoBar({
                        time: param.time,
                        open: data.open, high: data.high,
                        low: data.low, close: data.close,
                        volume: volData ? volData.value : 0,
                        prevClose: prevCloseMap[param.time],
                    });
                }
            });
            
            // 只有用户手势（拖动/滚轮/触摸）触发的区间变化才保存；resize、切股和程序化套用不写回
            chart.timeScale().subscribeVisibleTimeRangeChange(() => {
                if (stockSwitchInProgress || rangeSaveSuppressed || !rangeUserGesture) return;
                scheduleRangeSave();
            });

            let pointerStart = null;
            container.addEventListener('pointerdown', (event) => {
                pointerStart = { x: event.clientX, y: event.clientY };
            }, true);
            container.addEventListener('pointermove', (event) => {
                if (!pointerStart) return;
                if (Math.abs(event.clientX - pointerStart.x) <= 2 &&
                    Math.abs(event.clientY - pointerStart.y) <= 2) return;
                pointerStart = null;
                rangeUserGesture = true;
            }, true);
            container.addEventListener('pointerup', () => {
                pointerStart = null;
                if (!rangeSaveTimer) rangeUserGesture = false;
            }, true);
            container.addEventListener('pointercancel', () => {
                pointerStart = null;
                if (!rangeSaveTimer) rangeUserGesture = false;
            }, true);
            container.addEventListener('wheel', () => { rangeUserGesture = true; }, { capture: true, passive: true });
            container.addEventListener('touchstart', () => { rangeUserGesture = true; }, { capture: true, passive: true });
            container.addEventListener('touchmove', () => { rangeUserGesture = true; }, { capture: true, passive: true });
            container.addEventListener('touchend', () => {
                if (!rangeSaveTimer) rangeUserGesture = false;
            }, true);
        }
        
        // 布林带开口率分档：10 来自筛选算法（trading_list.py 的 --bandwidth 默认 10.0，
        // bollingerband.py 用 bandwidth > threshold 判定开口）；5 为本轮新增的产品口径，算法中无此阈值
        const BB_BANDWIDTH_OPEN = 10.0;
        const BB_BANDWIDTH_CLOSE = 5.0;
        
        function setValueState(el, state) {
            if (!el) return;
            el.classList.remove('up', 'down', 'neutral', 'mid');
            el.classList.add(state);
        }
        
        function hasIndicatorData(time) {
            if (time == null) return false;
            const idx = vegasIndexMap[time];
            const vegasOk = idx !== undefined && currentVegasData && currentVegasData.ema144[idx] != null;
            const bw = currentBollingerData && currentBollingerData.bandwidthMap
                ? currentBollingerData.bandwidthMap[time] : null;
            const vp = currentVpSlopeData && currentVpSlopeData.longMap
                ? currentVpSlopeData.longMap[time] : null;
            return vegasOk && bw != null && vp != null;
        }
        
        // 十字线日期缺少任一指标数据时，整体回落到最后交易日，保证标题与各项数值一致
        function effectiveIndicatorTime(time) {
            if (hasIndicatorData(time)) return time;
            return latestBar ? latestBar.time : null;
        }
        
        function updateIndicatorTitle(time) {
            const el = document.getElementById('indicator-title');
            if (!el) return;
            const t = effectiveIndicatorTime(time);
            el.textContent = t ? `指标 ${t}` : '指标';
        }
        
        function updateVegasTrend(time) {
            // 与 tech/vegas.py calculate_vegas 一致：>=576 条三线排列，否则退化为两线
            const el = document.getElementById('vegas-trend');
            if (!el) return;
            const t = effectiveIndicatorTime(time);
            let state = 'neutral';
            let arrow = '—';
            const idx = t != null ? vegasIndexMap[t] : undefined;
            const close = t != null ? closeMap[t] : undefined;
            if (idx !== undefined && currentVegasData && close != null) {
                const e12 = currentVegasData.ema12[idx];
                const e144 = currentVegasData.ema144[idx];
                const e576 = currentVegasData.ema576[idx];
                if (e12 != null && e144 != null) {
                    arrow = '→';
                    if (e576 != null) {
                        if (close > e12 && e12 > e144 && e144 > e576) { state = 'up'; arrow = '↗'; }
                        else if (close < e12 && e12 < e144 && e144 < e576) { state = 'down'; arrow = '↘'; }
                    } else {
                        if (close > e12 && e12 > e144) { state = 'up'; arrow = '↗'; }
                        else if (close < e12 && e12 < e144) { state = 'down'; arrow = '↘'; }
                    }
                }
            }
            el.textContent = arrow;
            setValueState(el, state);
        }
        
        // ATR 止损价：仅持仓股可用（数据源 tech/atr_stop.get_holding_stop_info，与持仓tab同口径），
        // 数值取生效日期当日的止损线，与该日收盘比较上色
        function updateAtrValue(time) {
            const el = document.getElementById('atr-stop-value');
            if (!el) return;
            const t = effectiveIndicatorTime(time);
            const stop = t != null && atrStopMap[t] != null ? atrStopMap[t] : null;
            const close = t != null ? closeMap[t] : null;
            if (stop == null || close == null) {
                el.textContent = '—';
                setValueState(el, 'neutral');
                return;
            }
            el.textContent = stop.toFixed(2);
            setValueState(el, stop > close ? 'up' : stop < close ? 'down' : 'neutral');
        }

        // AMA（KAMA，Kaufman 自适应均线）数值：取生效日期当日值，与该日收盘比较上色
        function updateAmaValue(time) {
            const el = document.getElementById('ama-value');
            if (!el) return;
            const t = effectiveIndicatorTime(time);
            const v = t != null && currentAmaData && currentAmaData.amaMap ? currentAmaData.amaMap[t] : null;
            const close = t != null ? closeMap[t] : null;
            if (v == null || close == null) {
                el.textContent = '—';
                setValueState(el, 'neutral');
                return;
            }
            el.textContent = v.toFixed(2);
            setValueState(el, v > close ? 'up' : v < close ? 'down' : 'neutral');
        }
        
        function updateInfoBar(data) {
            const infoBar = document.getElementById('info-bar');
            if (!infoBar) return;
            
            if (!data) { 
                infoBar.innerHTML = ''; 
                atrStopMap = {};
                currentAmaData = null;
                updateIndicatorTitle(null);
                const trendEl = document.getElementById('vegas-trend');
                if (trendEl) { trendEl.textContent = '—'; setValueState(trendEl, 'neutral'); }
                const amaEl = document.getElementById('ama-value');
                if (amaEl) { amaEl.textContent = '—'; setValueState(amaEl, 'neutral'); }
                const atrEl = document.getElementById('atr-stop-value');
                if (atrEl) { atrEl.textContent = '—'; setValueState(atrEl, 'neutral'); }
                return; 
            }
            
            // 涨跌 = 当日收盘 − 前一日收盘（同一只股票）；首根 K 线无前收盘，显示占位符
            const hasPrev = data.prevClose != null && isFinite(data.prevClose);
            const change = hasPrev ? data.close - data.prevClose : 0;
            const changePct = hasPrev && data.prevClose ? change / data.prevClose * 100 : 0;
            const changeClass = !hasPrev ? 'neutral' : change > 0 ? 'up' : change < 0 ? 'down' : 'neutral';
            // 开高低收各自与昨收比较上色；无昨收时保持中性
            const priceClass = (v) => !hasPrev ? 'neutral'
                : v > data.prevClose ? 'up' : v < data.prevClose ? 'down' : 'neutral';
            const sign = change > 0 ? '+' : '';
            const changeText = hasPrev ? `${sign}${change.toFixed(2)} (${sign}${changePct.toFixed(2)}%)` : '—';
            
            infoBar.innerHTML = `
                <span class="title">${data.time || ''}</span>
                <span class="label">开盘</span><span class="value ${priceClass(data.open)}">${data.open.toFixed(2)}</span>
                <span class="label">最高</span><span class="value ${priceClass(data.high)}">${data.high.toFixed(2)}</span>
                <span class="label">最低</span><span class="value ${priceClass(data.low)}">${data.low.toFixed(2)}</span>
                <span class="label">收盘</span><span class="value ${priceClass(data.close)}">${data.close.toFixed(2)}</span>
                <span class="label">涨跌</span><span class="value ${changeClass}">${changeText}</span>
                <span class="label">成交量</span><span class="value">${formatVolume(data.volume)}</span>
            `;
            updateIndicatorTitle(data.time);
            updateVegasTrend(data.time);
            updateAmaValue(data.time);
            updateAtrValue(data.time);
        }
        
        function formatVolume(vol) {
            const v = vol / 1e6;
            return parseFloat(v.toFixed(v >= 10 ? 1 : 2)) + 'M';
        }
        
        function calcEMA(values, length) {
            const alpha = 2 / (length + 1);
            const result = new Array(values.length);
            result[0] = values[0];
            for (let i = 1; i < values.length; i++) {
                result[i] = alpha * values[i] + (1 - alpha) * result[i - 1];
            }
            return result;
        }
        
        function updateVegasSeries() {
            if (!chart) return;
            const checked = document.getElementById('vegas-checkbox').checked;
            
            if (checked && currentVegasData) {
                if (!ema12Series) {
                    ema12Series = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(255, 165, 0, 0.5)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                    ema144Series = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(255, 0, 0, 0.5)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                    ema576Series = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(0, 0, 255, 0.5)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                }
                
                const dates = currentVegasData.dates;
                ema12Series.setData(dates.map((date, i) => ({ time: date, value: currentVegasData.ema12[i] })));
                ema144Series.setData(dates.map((date, i) => ({ time: date, value: currentVegasData.ema144[i] })));
                ema576Series.setData(dates.map((date, i) => ({ time: date, value: currentVegasData.ema576[i] })));
            } else {
                if (ema12Series) ema12Series.setData([]);
                if (ema144Series) ema144Series.setData([]);
                if (ema576Series) ema576Series.setData([]);
            }
        }
        
        function calcBollinger(closes, period, mult) {
            const middle = calcEMA(closes, period);
            const upper = new Array(closes.length).fill(null);
            const lower = new Array(closes.length).fill(null);
            const bandwidth = new Array(closes.length).fill(null);
            for (let i = period - 1; i < closes.length; i++) {
                let sum = 0;
                for (let j = i - period + 1; j <= i; j++) sum += closes[j];
                const mean = sum / period;
                let sq = 0;
                for (let j = i - period + 1; j <= i; j++) {
                    const d = closes[j] - mean;
                    sq += d * d;
                }
                const std = Math.sqrt(sq / period);
                upper[i] = middle[i] + mult * std;
                lower[i] = middle[i] - mult * std;
                bandwidth[i] = (upper[i] - lower[i]) / middle[i] * 100;
            }
            return { middle, upper, lower, bandwidth };
        }
        
        function updateBollingerSeries() {
            if (!chart) return;
            const checked = document.getElementById('bollinger-checkbox').checked;
            
            if (checked && currentBollingerData) {
                if (!bbUpperSeries) {
                    bbUpperSeries = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(0, 255, 0, 0.5)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                    bbMiddleSeries = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(255, 255, 255, 0.5)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                    bbLowerSeries = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(0, 255, 0, 0.5)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                }
                
                const dates = currentBollingerData.dates;
                const upperData = [];
                const middleData = [];
                const lowerData = [];
                for (let i = 0; i < dates.length; i++) {
                    if (currentBollingerData.upper[i] != null) {
                        upperData.push({ time: dates[i], value: currentBollingerData.upper[i] });
                    }
                    if (currentBollingerData.middle[i] != null) {
                        middleData.push({ time: dates[i], value: currentBollingerData.middle[i] });
                    }
                    if (currentBollingerData.lower[i] != null) {
                        lowerData.push({ time: dates[i], value: currentBollingerData.lower[i] });
                    }
                }
                bbUpperSeries.setData(upperData);
                bbMiddleSeries.setData(middleData);
                bbLowerSeries.setData(lowerData);
            } else {
                if (bbUpperSeries) bbUpperSeries.setData([]);
                if (bbMiddleSeries) bbMiddleSeries.setData([]);
                if (bbLowerSeries) bbLowerSeries.setData([]);
            }
        }
        
        function calcAMA(closes, erPeriod, fastPeriod, slowPeriod) {
            const result = new Array(closes.length).fill(null);
            const fastSC = 2 / (fastPeriod + 1);
            const slowSC = 2 / (slowPeriod + 1);
            let ama = null;
            for (let i = erPeriod; i < closes.length; i++) {
                // 效率系数 ER = 价格位移 / 价格路径总长度（趋势越强越接近1）
                const change = Math.abs(closes[i] - closes[i - erPeriod]);
                let volatility = 0;
                for (let j = i - erPeriod + 1; j <= i; j++) {
                    volatility += Math.abs(closes[j] - closes[j - 1]);
                }
                const er = volatility === 0 ? 0 : change / volatility;
                // 平滑常数在快慢平滑之间随 ER 动态插值
                const sc = Math.pow(er * (fastSC - slowSC) + slowSC, 2);
                if (ama === null) {
                    // 用截至当前的平均价作为递归起点
                    let sum = 0;
                    for (let j = 0; j <= i; j++) sum += closes[j];
                    ama = sum / (i + 1);
                }
                ama = ama + sc * (closes[i] - ama);
                result[i] = ama;
            }
            return result;
        }
        
        function updateAmaSeries() {
            if (!chart) return;
            const checked = document.getElementById('ama-checkbox').checked;
            
            if (checked && currentAmaData) {
                if (!amaSeries) {
                    amaSeries = chart.addSeries(LightweightCharts.LineSeries, {
                        color: 'rgba(186, 85, 211, 0.8)',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                }
                
                const dates = currentAmaData.dates;
                const data = [];
                for (let i = 0; i < dates.length; i++) {
                    if (currentAmaData.ama[i] != null) {
                        data.push({ time: dates[i], value: currentAmaData.ama[i] });
                    }
                }
                amaSeries.setData(data);
            } else {
                if (amaSeries) amaSeries.setData([]);
            }
        }
        
        function updateAtrStopSeries() {
            if (!chart) return;
            const checkbox = document.getElementById('atr-stop-checkbox');
            const checked = checkbox.checked;

            if (checked && currentAtrStopData && currentAtrStopData.dates) {
                if (!atrStopSeries) {
                    atrStopSeries = chart.addSeries(LightweightCharts.LineSeries, {
                        color: '#ffffff',
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                }
                const data = [];
                for (let i = 0; i < currentAtrStopData.dates.length; i++) {
                    if (currentAtrStopData.stops[i] != null) {
                        data.push({
                            time: currentAtrStopData.dates[i],
                            value: currentAtrStopData.stops[i],
                        });
                    }
                }
                atrStopSeries.setData(data);
            } else {
                if (atrStopSeries) atrStopSeries.setData([]);
            }
        }
        
        function timeToKey(time) {
            if (typeof time === 'string') return time;
            if (time && time.year !== undefined) {
                const m = String(time.month).padStart(2, '0');
                const d = String(time.day).padStart(2, '0');
                return `${time.year}-${m}-${d}`;
            }
            return String(time);
        }
        
        function updateBollingerBandwidth(time) {
            const el = document.getElementById('bollinger-bandwidth');
            if (!el) return;
            
            const t = effectiveIndicatorTime(time);
            const bw = t && currentBollingerData && currentBollingerData.bandwidthMap
                ? currentBollingerData.bandwidthMap[t] : null;
            if (bw != null) {
                el.textContent = bw.toFixed(1) + '%';
                setValueState(el, bw > BB_BANDWIDTH_OPEN ? 'up' : bw < BB_BANDWIDTH_CLOSE ? 'down' : 'mid');
            } else {
                el.textContent = '—';
                setValueState(el, 'neutral');
            }
        }
        
        function calcLinregSlope(values, length) {
            const n = length;
            const sumX = n * (n - 1) / 2;
            const sumX2 = n * (n - 1) * (2 * n - 1) / 6;
            const denom = n * sumX2 - sumX * sumX;
            const result = new Array(values.length).fill(null);
            for (let i = n - 1; i < values.length; i++) {
                let sumY = 0;
                let sumXY = 0;
                for (let j = 0; j < n; j++) {
                    const y = values[i - n + 1 + j];
                    sumY += y;
                    sumXY += j * y;
                }
                result[i] = (n * sumXY - sumX * sumY) / denom;
            }
            return result;
        }
        
        function updateVpSlopeValue(time) {
            const el = document.getElementById('vp-slope-value');
            if (!el) return;
            
            const t = effectiveIndicatorTime(time);
            const longVal = t && currentVpSlopeData ? currentVpSlopeData.longMap[t] : null;
            const shortVal = t && currentVpSlopeData ? currentVpSlopeData.shortMap[t] : null;
            const stateOf = (v) => v > 0 ? 'up' : v < 0 ? 'down' : 'neutral';
            // 两个斜率各自按自身符号上色；与 vp_slope.py filter_stocks_by_slope 的 slope_long > 0 结论一致
            const parts = [];
            if (longVal != null) parts.push(`<span class="${stateOf(longVal)}">${longVal.toFixed(1)}%</span>`);
            if (shortVal != null) parts.push(`<span class="${stateOf(shortVal)}">${shortVal.toFixed(1)}%</span>`);
            el.innerHTML = parts.length ? parts.join(' / ') : '—';
            setValueState(el, 'neutral');
        }
        
        // 日期范围只存 visibleFrom（窗口左边界第一根的日期）和 visibleBars（窗口根数，含右侧空白）
        // 恢复时换算成 logical range 一次设定；旧状态没有 visibleBars 时回退为最多 120 根；桌面端存 window_state.json
        function saveUiState() {
            if (window.pywebview && window.pywebview.api && window.pywebview.api.save_ui_state) {
                window.pywebview.api.save_ui_state({
                    vegas: document.getElementById('vegas-checkbox').checked,
                    bollinger: document.getElementById('bollinger-checkbox').checked,
                    ama: document.getElementById('ama-checkbox').checked,
                    // null 表示用户从未显式改过 ATR 开关，持仓股默认勾选；true/false 为显式选择
                    atrStop: uiState.atrStop,
                    visibleFrom: uiState.visibleFrom || null,
                    visibleBars: uiState.visibleBars || null,
                });
            }
        }
        
        function saveVisibleRange() {
            if (!chart || stockSwitchInProgress || rangeSaveSuppressed) return;
            rangeUserGesture = false;
            const logical = chart.timeScale().getVisibleLogicalRange();
            const data = candleSeries && candleSeries.data ? candleSeries.data() : [];
            if (!logical || !data.length) return;
            // 左边界第一根对应的日期
            const fromIndex = Math.max(0, Math.min(data.length - 1, Math.floor(logical.from)));
            const from = timeToKey(data[fromIndex].time);
            // 窗口宽度（含右侧空白）
            const bars = Math.round((logical.to - logical.from + 1) * 100) / 100;
            if (!from || !isFinite(bars) || bars <= 0) return;
            if (uiState.visibleFrom !== from || Math.abs((Number(uiState.visibleBars) || 0) - bars) > 0.01) {
                uiState.visibleFrom = from;
                uiState.visibleBars = bars;
                saveUiState();
            }
        }
        
        function scheduleRangeSave() {
            if (stockSwitchInProgress || rangeSaveSuppressed || !rangeUserGesture) return;
            if (rangeSaveTimer) clearTimeout(rangeSaveTimer);
            rangeSaveTimer = setTimeout(() => {
                rangeSaveTimer = null;
                saveVisibleRange();
            }, 500);
        }
        
        // 程序化 setData/setVisibleLogicalRange 会触发订阅，短暂抑制避免自触发写回
        function beginRangeSuppression() {
            rangeSaveSuppressed = true;
            rangeUserGesture = false;
            if (rangeSaveTimer) {
                clearTimeout(rangeSaveTimer);
                rangeSaveTimer = null;
            }
            if (rangeSaveSuppressTimer) clearTimeout(rangeSaveSuppressTimer);
            rangeSaveSuppressTimer = setTimeout(() => {
                rangeSaveSuppressTimer = null;
                rangeSaveSuppressed = false;
            }, RANGE_SAVE_SUPPRESS_MS);
        }
        
        // 切股/重复点击前，把尚未落盘的用户拖动立即保存，避免防抖任务被取消
        function flushPendingRangeSave() {
            if (!rangeSaveTimer) return;
            clearTimeout(rangeSaveTimer);
            rangeSaveTimer = null;
            saveVisibleRange();
        }
        
        // 切股时短暂隐藏图表，避免 setData 到最终区间套用之间的中间帧被呈现
        function setChartVisibility(visible) {
            const container = document.getElementById('chart-container');
            if (container) container.style.visibility = visible ? '' : 'hidden';
        }
        
        // 等两帧再显示，确保 lightweight-charts 已按最终区间完成绘制
        function revealChartAfterRange(token) {
            requestAnimationFrame(() => {
                if (token !== showStockToken) return;
                requestAnimationFrame(() => {
                    if (token !== showStockToken) return;
                    setChartVisibility(true);
                });
            });
        }
        
        function waitForApi() {
            return new Promise((resolve) => {
                if (window.pywebview && window.pywebview.api) {
                    resolve();
                } else {
                    const check = () => {
                        if (window.pywebview && window.pywebview.api) {
                            resolve();
                        } else {
                            setTimeout(check, 100);
                        }
                    };
                    check();
                }
            });
        }
        
        async function showStock(stockCode, stockName) {
            // 重复点击同一只股票：保留当前视图，不重新套用保存区间
            flushPendingRangeSave();
            rangeUserGesture = false;
            if (chart && currentStockCode === stockCode && currentBarCount > 0) {
                return;
            }
            // 每次切股递增；过期请求与过期 reveal 直接丢弃，快速连点只呈现最后一只
            const token = ++showStockToken;
            // 新请求期间保持当前图表可见，避免数据加载等待时出现空白；数据到达后再短暂隐藏
            setChartVisibility(true);
            latestBar = null;
            prevCloseMap = {};
            updateInfoBar(null);
            // 切换股票期间禁止保存，防止请求等待期间把上一只股票的区间写回
            stockSwitchInProgress = true;
            if (rangeSaveTimer) {
                clearTimeout(rangeSaveTimer);
                rangeSaveTimer = null;
            }
            let revealScheduled = false;
            try {
                await waitForApi();
                await uiStateReady;
                if (token !== showStockToken) return;
                
                // 更新标题
                document.getElementById('header-title').textContent = `${stockCode} / ${stockName}`;
                
                currentStockCode = stockCode;
                currentStockName = stockName;
                
                // 如果chart未初始化，先初始化
                if (!chart) {
                    initChart();
                }
                
                // 加载数据（加载完整历史，缩放时由图表自行调整可见区间）
                const result = await window.pywebview.api.get_kline_data(stockCode, 2000);
                if (token !== showStockToken) return;
                if (result && result.length > 0) {
                    const candles = result.map(d => ({
                        time: d.date, open: d.open,
                        high: d.high, low: d.low, close: d.close,
                    }));
                    const volumes = result.map(d => ({
                        time: d.date, value: d.volume,
                        color: d.close >= d.open ? 'rgba(108, 203, 95, 0.3)' : 'rgba(247, 99, 99, 0.3)',
                    }));
                    
                    currentBarCount = candles.length;
                    // 数据到齐后隐藏，等最终区间一次设定完再双 rAF 显示，避免中间帧
                    setChartVisibility(false);
                    candleSeries.setData(candles);
                    volumeSeries.setData(volumes);
                    const last = result[result.length - 1];
                    prevCloseMap = {};
                    closeMap = {};
                    for (let i = 0; i < result.length; i++) {
                        prevCloseMap[result[i].date] = i > 0 ? result[i - 1].close : null;
                        closeMap[result[i].date] = result[i].close;
                    }
                    latestBar = {
                        time: last.date, open: last.open, high: last.high,
                        low: last.low, close: last.close, volume: last.volume,
                        prevClose: prevCloseMap[last.date],
                    };
                    updateInfoBar(latestBar);
                    
                    // 计算Vegas通道EMA数据（EMA12/144/576）
                    const closes = result.map(d => d.close);
                    currentVegasData = {
                        ema12: calcEMA(closes, 12),
                        ema144: calcEMA(closes, 144),
                        ema576: calcEMA(closes, 576),
                        dates: result.map(d => d.date),
                    };
                    vegasIndexMap = {};
                    currentVegasData.dates.forEach((d, i) => { vegasIndexMap[d] = i; });
                    updateVegasSeries();
                    updateVegasTrend(latestBar.time);
                    
                    // 计算布林带数据（中轨EMA20，上下轨±2倍标准差）
                    currentBollingerData = calcBollinger(closes, 20, 2.0);
                    currentBollingerData.dates = result.map(d => d.date);
                    currentBollingerData.bandwidthMap = {};
                    for (let i = 0; i < currentBollingerData.dates.length; i++) {
                        currentBollingerData.bandwidthMap[currentBollingerData.dates[i]] = currentBollingerData.bandwidth[i];
                    }
                    updateBollingerSeries();
                    updateBollingerBandwidth(null);
                    
                    // 计算AMA自适应均线数据（仅用于展示，不参与筛选）
                    currentAmaData = {
                        ama: calcAMA(closes, 10, 2, 30),
                        dates: result.map(d => d.date),
                    };
                    currentAmaData.amaMap = {};
                    currentAmaData.dates.forEach((d, i) => { currentAmaData.amaMap[d] = currentAmaData.ama[i]; });
                    updateAmaSeries();
                    updateAmaValue(latestBar.time);
                    
                    // 计算Volume Profile Slope数据（slope_long周期100，slope_short周期10，均转为相对收盘价的百分比）
                    const dates = result.map(d => d.date);
                    const slopeLong = calcLinregSlope(closes, 100);
                    const slopeShort = calcLinregSlope(closes, 10);
                    currentVpSlopeData = { longMap: {}, shortMap: {} };
                    for (let i = 0; i < dates.length; i++) {
                        const c = closes[i];
                        if (c && slopeLong[i] != null) {
                            currentVpSlopeData.longMap[dates[i]] = slopeLong[i] / c * 100;
                        }
                        if (c && slopeShort[i] != null) {
                            currentVpSlopeData.shortMap[dates[i]] = slopeShort[i] / c * 100;
                        }
                    }
                    updateVpSlopeValue(null);
                    
                    // 一次定位：左边界日期对应的下标 + 窗口宽度，直接换算成 logical range
                    beginRangeSuppression();
                    const totalBars = candles.length;
                    const savedBars = Number(uiState.visibleBars);
                    const savedBarsValid = isFinite(savedBars) && savedBars > 0;
                    let startIndex = 0;
                    if (uiState.visibleFrom) {
                        startIndex = candles.findIndex(c => c.time >= uiState.visibleFrom);
                        if (startIndex < 0) startIndex = 0;
                    }
                    // 老数据没有 visibleBars：默认显示从 visibleFrom 到最新，最多 120 根
                    let bars = savedBarsValid ? savedBars : DEFAULT_VISIBLE_BARS;
                    if (!savedBarsValid && uiState.visibleFrom) {
                        bars = Math.min(DEFAULT_VISIBLE_BARS, Math.max(1, totalBars - startIndex));
                    }
                    let rangeRestored = false;
                    if (uiState.visibleFrom) {
                        try {
                            chart.timeScale().setVisibleLogicalRange({
                                from: startIndex,
                                to: startIndex + bars - 1,
                            });
                            rangeRestored = true;
                        } catch (e) {
                            console.error('恢复日期范围失败:', e);
                        }
                    }
                    if (!rangeRestored) {
                        if (totalBars > bars) {
                            chart.timeScale().setVisibleLogicalRange({
                                from: totalBars - bars,
                                to: totalBars - 1,
                            });
                        } else {
                            chart.timeScale().fitContent();
                        }
                    }
                    // 最终区间已一次性设定，等两帧再显示，确保中间帧不呈现
                    revealScheduled = true;
                    revealChartAfterRange(token);
                }
                
                // 加载持仓 ATRx3 止损信息（仅持仓股可用，口径与持仓tab加粗一致）
                const atrInfo = await window.pywebview.api.get_atr_stop_info(stockCode);
                if (token !== showStockToken) return;
                const atrCb = document.getElementById('atr-stop-checkbox');
                const atrLabel = document.getElementById('atr-stop-label');
                const atrValue = document.getElementById('atr-stop-value');
                if (atrInfo && atrInfo.available) {
                    currentAtrStopData = atrInfo;
                    atrStopMap = {};
                    if (atrInfo.dates) {
                        for (let i = 0; i < atrInfo.dates.length; i++) {
                            atrStopMap[atrInfo.dates[i]] = atrInfo.stops ? atrInfo.stops[i] : null;
                        }
                    }
                    atrCb.disabled = false;
                    atrLabel.classList.remove('disabled');
                    // 用户未显式设置过则默认勾选，显式取消过则尊重用户选择
                    atrCb.checked = uiState.atrStop === null ? true : uiState.atrStop;
                    updateAtrValue(latestBar ? latestBar.time : null);
                } else {
                    currentAtrStopData = null;
                    atrStopMap = {};
                    atrCb.checked = false;
                    atrCb.disabled = true;
                    atrLabel.classList.add('disabled');
                    atrValue.textContent = '—';
                    setValueState(atrValue, 'neutral');
                }
                updateAtrStopSeries();
            } catch (e) {
                console.error('显示股票失败:', e);
            } finally {
                if (token === showStockToken) {
                    stockSwitchInProgress = false;
                    // 异常/空数据兜底显示，避免一直隐藏
                    if (!revealScheduled) setChartVisibility(true);
                }
            }
        }
        
        const uiStateReady = (async () => {
            try {
                await waitForApi();
                const state = await window.pywebview.api.get_ui_state();
                if (state) {
                    uiState.vegas = !!state.vegas;
                    uiState.bollinger = !!state.bollinger;
                    uiState.ama = !!state.ama;
                    uiState.atrStop = (state.atrStop === true || state.atrStop === false) ? state.atrStop : null;
                    uiState.visibleFrom = state.visibleFrom || null;
                    const savedBars = Number(state.visibleBars);
                    uiState.visibleBars = (isFinite(savedBars) && savedBars > 0) ? savedBars : null;
                    if (state.vegas) document.getElementById('vegas-checkbox').checked = true;
                    if (state.bollinger) document.getElementById('bollinger-checkbox').checked = true;
                    if (state.ama) document.getElementById('ama-checkbox').checked = true;
                }
            } catch (e) {
                console.error('加载UI状态失败:', e);
            }
            updateVegasSeries();
            updateBollingerSeries();
            updateAmaSeries();
        })();
        
        // Vegas复选框切换事件
        document.getElementById('vegas-checkbox').addEventListener('change', () => {
            updateVegasSeries();
            saveUiState();
        });
        // Bollinger Bands复选框切换事件
        document.getElementById('bollinger-checkbox').addEventListener('change', () => {
            updateBollingerSeries();
            saveUiState();
        });
        // AMA自适应均线复选框切换事件
        document.getElementById('ama-checkbox').addEventListener('change', () => {
            updateAmaSeries();
            saveUiState();
        });
        // ATRx3止损线复选框切换事件（仅持仓股可用；显式选择写入 atrStop，未设置时持仓股默认勾选）
        document.getElementById('atr-stop-checkbox').addEventListener('change', () => {
            uiState.atrStop = document.getElementById('atr-stop-checkbox').checked;
            updateAtrStopSeries();
            saveUiState();
        });
    </script>
</body>
</html>'''


class KLineAPI:
    """K线图数据API（供JavaScript调用）"""
    
    def get_ui_state(self) -> Dict:
        """
        获取K线窗口UI状态（复选框选中状态与可视范围）
        
        Returns:
            包含 vegas、bollinger、ama 复选框状态及 visibleFrom、visibleBars 的字典
        """
        state = load_window_state('kline_ui') or {}
        return {
            'vegas': bool(state.get('vegas', False)),
            'bollinger': bool(state.get('bollinger', False)),
            'ama': bool(state.get('ama', False)),
            'atrStop': state.get('atrStop'),
            'visibleFrom': state.get('visibleFrom'),
            'visibleBars': state.get('visibleBars'),
        }
    
    def save_ui_state(self, state: Dict) -> None:
        """
        保存K线窗口UI状态
        
        Args:
            state: 包含 vegas、bollinger、ama、atrStop、visibleFrom、visibleBars 的字典
        """
        save_window_state('kline_ui', {
            'vegas': bool(state.get('vegas', False)),
            'bollinger': bool(state.get('bollinger', False)),
            'ama': bool(state.get('ama', False)),
            'atrStop': state.get('atrStop'),
            'visibleFrom': state.get('visibleFrom'),
            'visibleBars': state.get('visibleBars'),
        })
    
    def get_kline_data(self, stock_code: str, days: int = 120) -> List[Dict]:
        """
        获取K线数据
        
        Args:
            stock_code: 股票代码
            days: 获取天数
        
        Returns:
            K线数据列表
        """
        from datetime import datetime, timedelta
        from data import read_data
        
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        
        df = read_data.get_stock_price_in_range(stock_code, start_date, end_date)
        
        if df.empty:
            return []
        
        result = []
        for _, row in df.iterrows():
            result.append({
                'date': row['date'].strftime('%Y-%m-%d'),
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': int(row['volume']),
            })
        
        return result

    def get_atr_stop_info(self, stock_code: str) -> Dict:
        """
        获取当前持仓股的 ATR(14)×3 移动止损信息。

        与持仓 tab 止损加粗共用 tech.atr_stop，保证口径完全一致。

        Args:
            stock_code: 股票代码

        Returns:
            可用时包含 available=True 及止损线序列、最新止损价、是否跌破；
            非持仓股、无买入记录或数据不足时返回 {'available': False}
        """
        try:
            from tech import atr_stop
            return atr_stop.get_holding_stop_info(stock_code)
        except Exception as e:
            logger.warning(f"获取 {stock_code} ATR止损信息失败: {e}")
            return {'available': False}


class KLineWindow:
    """K线图窗口类 - 单窗口，只显示最新双击的股票"""
    
    def __init__(self):
        """初始化K线图窗口"""
        self._process = None
        self._cmd_queue = None
        
    def show(self, stock_code: str, stock_name: str):
        """
        显示K线图（只显示最新双击的股票）
        
        Args:
            stock_code: 股票代码
            stock_name: 股票名称
        """
        try:
            # 如果进程不存在，启动新进程
            if self._process is None or not self._process.is_alive():
                logger.info(f"启动K线图进程: {stock_code} - {stock_name}")
                
                # 创建命令队列
                self._cmd_queue = multiprocessing.Queue()
                
                # 导入并启动子进程
                from kline_standalone import run_kline_window
                self._process = multiprocessing.Process(
                    target=run_kline_window,
                    args=(self._cmd_queue,)
                )
                self._process.daemon = True
                self._process.start()
                
                logger.info(f"K线图进程已启动，PID: {self._process.pid}")
                
                # 等待窗口初始化
                import time
                time.sleep(1)
            
            # 发送显示股票命令（只显示最新双击的股票）
            if self._cmd_queue is not None:
                self._cmd_queue.put({
                    'action': 'show_stock',
                    'stock_code': stock_code,
                    'stock_name': stock_name
                })
                logger.info(f"发送显示股票命令: {stock_code} - {stock_name}")
                
        except Exception as e:
            logger.error(f"显示K线图失败: {e}", exc_info=True)
    
    def close(self):
        """关闭K线图窗口"""
        if self._process and self._process.is_alive():
            try:
                # 发送关闭命令
                if self._cmd_queue is not None:
                    self._cmd_queue.put({'action': 'close'})
                
                # 等待进程退出
                self._process.join(timeout=2)
                
                # 如果进程仍在运行，强制终止
                if self._process.is_alive():
                    self._process.terminate()
                    self._process.join(timeout=1)
            except Exception as e:
                logger.error(f"关闭K线图窗口失败: {e}", exc_info=True)
        
        # 清理队列
        if self._cmd_queue is not None:
            try:
                self._cmd_queue.close()
                self._cmd_queue.join_thread()
            except:
                pass
        
        self._process = None
        self._cmd_queue = None
        logger.info("K线图窗口已关闭")
