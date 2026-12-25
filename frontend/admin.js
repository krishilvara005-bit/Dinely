/* =========================================================================
   ADMIN ANALYTICS DASHBOARD — data fetching + Chart.js rendering
   ========================================================================= */

// Custom date-range filter for the Dashboard tab. Both null = use each
// endpoint's own default window (last 14 days / 30 days / etc.) - set by
// the filter bar's Apply button, cleared by Reset.
let dashboardDateRange = { start: null, end: null };

function rangeQueryString() {
    if (!dashboardDateRange.start || !dashboardDateRange.end) return '';
    return `?start_date=${dashboardDateRange.start}&end_date=${dashboardDateRange.end}`;
}

/* =========================================================================
   ADMIN AUTH — token storage + a fetch wrapper that attaches it
   ========================================================================= */

const ADMIN_TOKEN_KEY = 'tsh_admin_token';

function getAdminToken() {
    return sessionStorage.getItem(ADMIN_TOKEN_KEY);
}

function setAdminToken(token) {
    sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
}

function clearAdminToken() {
    sessionStorage.removeItem(ADMIN_TOKEN_KEY);
}

async function adminFetch(url, options = {}) {
    const headers = Object.assign({}, options.headers, { 'X-Admin-Token': getAdminToken() || '' });
    const res = await fetch(url, Object.assign({}, options, { headers }));
    if (res.status === 401) {
        // Token missing/expired - drop back to the login gate.
        clearAdminToken();
        showLoginGate();
    }
    return res;
}

function showLoginGate() {
    document.getElementById('admin-protected-content').style.display = 'none';
    document.getElementById('admin-login-gate').style.display = 'flex';
}

function showAdminContent() {
    document.getElementById('admin-login-gate').style.display = 'none';
    document.getElementById('admin-protected-content').style.display = '';
}

document.getElementById('admin-login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const password = document.getElementById('admin-login-password').value;
    const errorEl = document.getElementById('admin-login-error');
    errorEl.textContent = '';
    try {
        const res = await fetch('/api/admin/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ password }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Login failed');
        setAdminToken(data.token);
        document.getElementById('admin-login-password').value = '';
        showAdminContent();
        startAdminDashboard();
    } catch (err) {
        errorEl.textContent = err.message;
    }
});

document.getElementById('admin-logout-btn').addEventListener('click', async () => {
    try { await adminFetch('/api/admin/logout', { method: 'POST' }); } catch (e) { /* ignore */ }
    clearAdminToken();
    showLoginGate();
});

const PALETTE = {


    forest: '#163B2C',
    forestLight: '#2F6B4E',
    gold: '#EF9B4E',
    goldLight: '#FFC183',
    chili: '#A63A2D',
    ink: '#14201A',
    muted: '#6E6455',
    grid: 'rgba(30, 58, 44, 0.08)',
};

Chart.defaults.font.family = "'Work Sans', sans-serif";
Chart.defaults.color = PALETTE.muted;

let charts = {};

function destroyCharts() {
    Object.values(charts).forEach((c) => c && c.destroy());
    charts = {};
}

function currency(n) {
    return '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
}

function baseLineOptions(yPrefix) {
    return {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
            x: { grid: { display: false } },
            y: {
                beginAtZero: true,
                grid: { color: PALETTE.grid },
                ticks: {
                    callback: (v) => (yPrefix ? yPrefix + v : v),
                },
            },
        },
    };
}

// Same shape as baseLineOptions, but with light-on-dark tick/grid colors for
// charts that sit on the dark "AI panel" background.
function baseLineOptionsOnDark(yPrefix) {
    const lightMuted = 'rgba(247, 241, 227, 0.65)';
    return {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
            x: { grid: { display: false }, ticks: { color: lightMuted } },
            y: {
                beginAtZero: true,
                grid: { color: 'rgba(255, 255, 255, 0.10)' },
                ticks: {
                    color: lightMuted,
                    callback: (v) => (yPrefix ? yPrefix + v : v),
                },
            },
        },
    };
}

function renderDailyRevenue(data) {
    const ctx = document.getElementById('chart-daily-revenue');
    charts.daily = new Chart(ctx, {
        type: 'line',
        data: {
            labels: data.map((d) => d.label),
            datasets: [{
                label: 'Revenue',
                data: data.map((d) => d.revenue),
                borderColor: PALETTE.forest,
                backgroundColor: 'rgba(30, 58, 44, 0.12)',
                fill: true,
                tension: 0.35,
                pointRadius: 3,
                pointBackgroundColor: PALETTE.forest,
            }],
        },
        options: {
            ...baseLineOptions('₹'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => currency(c.parsed.y) } },
            },
        },
    });
}

function renderWeeklyRevenue(data) {
    const ctx = document.getElementById('chart-weekly-revenue');
    charts.weekly = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.map((d) => d.label),
            datasets: [{
                label: 'Revenue',
                data: data.map((d) => d.revenue),
                backgroundColor: PALETTE.gold,
                borderRadius: 6,
                maxBarThickness: 34,
            }],
        },
        options: {
            ...baseLineOptions('₹'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => currency(c.parsed.y) } },
            },
        },
    });
}

function renderMonthlyRevenue(data) {
    const ctx = document.getElementById('chart-monthly-revenue');
    charts.monthly = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.map((d) => d.label),
            datasets: [{
                label: 'Revenue',
                data: data.map((d) => d.revenue),
                backgroundColor: PALETTE.forestLight,
                borderRadius: 6,
                maxBarThickness: 40,
            }],
        },
        options: {
            ...baseLineOptions('₹'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => currency(c.parsed.y) } },
            },
        },
    });
}

function renderFoodRanking(canvasId, data, color) {
    const ctx = document.getElementById(canvasId);
    charts[canvasId] = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.map((d) => d.name),
            datasets: [{
                label: 'Quantity ordered',
                data: data.map((d) => d.quantity),
                backgroundColor: color,
                borderRadius: 6,
                maxBarThickness: 26,
            }],
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                x: { beginAtZero: true, grid: { color: PALETTE.grid } },
                y: { grid: { display: false } },
            },
        },
    });
}

function renderPeakHours(data) {
    const ctx = document.getElementById('chart-peak-hours');
    charts.peak = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.map((d) => d.label),
            datasets: [{
                label: 'Orders',
                data: data.map((d) => d.orders),
                backgroundColor: data.map((d) =>
                    d.orders === Math.max(...data.map((x) => x.orders)) && d.orders > 0
                        ? PALETTE.chili
                        : PALETTE.goldLight
                ),
                borderRadius: 4,
                maxBarThickness: 22,
            }],
        },
        options: {
            ...baseLineOptions(''),
            plugins: { legend: { display: false } },
        },
    });
}

function renderCustomerGrowth(data) {
    const ctx = document.getElementById('chart-customer-growth');
    charts.growth = new Chart(ctx, {
        type: 'line',
        data: {
            labels: data.map((d) => d.label),
            datasets: [{
                label: 'Cumulative orders',
                data: data.map((d) => d.cumulativeOrders),
                borderColor: PALETTE.chili,
                backgroundColor: 'rgba(166, 58, 45, 0.10)',
                fill: true,
                tension: 0.35,
                pointRadius: 2,
            }],
        },
        options: baseLineOptions(''),
    });
}

function renderAovTrend(data) {
    const ctx = document.getElementById('chart-aov-trend');
    charts.aov = new Chart(ctx, {
        type: 'line',
        data: {
            labels: data.map((d) => d.label),
            datasets: [{
                label: 'Avg order value',
                data: data.map((d) => d.averageOrderValue),
                borderColor: PALETTE.forest,
                backgroundColor: PALETTE.gold,
                pointBackgroundColor: PALETTE.gold,
                pointRadius: 4,
                tension: 0.3,
            }],
        },
        options: {
            ...baseLineOptions('₹'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => currency(c.parsed.y) } },
            },
        },
    });
}

/* =========================================================================
   OPERATIONS: STAFF PERFORMANCE & TABLE UTILIZATION
   ========================================================================= */

function renderStaffPerformance(data) {
    const rangeLabel = dashboardDateRange.start ? `${dashboardDateRange.start} to ${dashboardDateRange.end}` : 'All time';
    document.getElementById('note-staff-performance').textContent = rangeLabel;

    const active = data.staff.filter((s) => s.ordersHandled > 0);
    const ctx = document.getElementById('chart-staff-performance');
    if (charts.staffPerformance) charts.staffPerformance.destroy();
    charts.staffPerformance = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.staff.map((s) => s.name),
            datasets: [{
                label: 'Revenue generated',
                data: data.staff.map((s) => s.revenueGenerated),
                backgroundColor: PALETTE.gold,
                borderRadius: 6,
            }],
        },
        options: {
            ...baseLineOptions('₹'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => currency(c.parsed.y) } },
            },
        },
    });

    document.getElementById('staff-performance-table-body').innerHTML = data.staff.map((s) => `
        <tr>
            <td>${s.name}</td>
            <td>${s.role}</td>
            <td>${s.ordersHandled}</td>
            <td>${currency(s.revenueGenerated)}</td>
            <td>${currency(s.avgOrderValue)}</td>
        </tr>
    `).join('') || '<tr><td colspan="5">No staff on the roster yet.</td></tr>';

    document.getElementById('staff-performance-unassigned-note').textContent =
        `Unassigned orders in this window: ${data.unassigned.orders} (${currency(data.unassigned.revenue)}) — only orders assigned to a staff member via the Orders tab count above.`;
}

async function loadStaffPerformance() {
    try {
        const res = await adminFetch(`/api/analytics/staff-performance${rangeQueryString()}`);
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        renderStaffPerformance(await res.json());
    } catch (err) {
        document.getElementById('staff-performance-unassigned-note').textContent = `Couldn't load staff performance: ${err.message}`;
    }
}

function utilizationChip(pct) {
    const cls = pct >= 60 ? 'chip-ok' : pct >= 25 ? 'chip-warn' : 'chip-muted';
    return `<span class="chip ${cls}">${pct}%</span>`;
}

function renderTableUtilization(data) {
    document.getElementById('note-table-utilization').textContent = `${data.windowStart} to ${data.windowEnd}`;

    const ctx = document.getElementById('chart-table-utilization');
    if (charts.tableUtilization) charts.tableUtilization.destroy();
    charts.tableUtilization = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.tables.map((t) => t.label),
            datasets: [{
                label: 'Utilization %',
                data: data.tables.map((t) => t.utilizationPct),
                backgroundColor: PALETTE.forestLight,
                borderRadius: 6,
            }],
        },
        options: {
            ...baseLineOptions('%'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => `${c.parsed.y}%` } },
            },
        },
    });

    document.getElementById('table-utilization-table-body').innerHTML = data.tables.map((t) => `
        <tr>
            <td>${t.label}</td>
            <td>${t.section}</td>
            <td>${t.capacity}</td>
            <td>${t.reservationCount}</td>
            <td>${t.avgPartySize}</td>
            <td>${utilizationChip(t.utilizationPct)}</td>
        </tr>
    `).join('') || '<tr><td colspan="6">No tables configured.</td></tr>';
}

async function loadTableUtilization() {
    try {
        const res = await adminFetch(`/api/analytics/table-utilization${rangeQueryString()}`);
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        renderTableUtilization(await res.json());
    } catch (err) {
        document.getElementById('table-utilization-table-body').innerHTML = `<tr><td colspan="6">Couldn't load: ${err.message}</td></tr>`;
    }
}

/* =========================================================================
   AI SALES PREDICTION
   ========================================================================= */

// Consistent color per algorithm, reused across chips, the bar chart, and the fit rings.
const MODEL_COLORS = {
    'Linear Regression': PALETTE.forestLight,
    'Random Forest': PALETTE.goldLight,
    'XGBoost': PALETTE.chili,
};

function modelColor(name) {
    return MODEL_COLORS[name] || PALETTE.goldLight;
}

function renderModelChips(containerEl, byModel) {
    containerEl.innerHTML = Object.entries(byModel)
        .map(([name, value]) =>
            `<span class="ai-model-chip" style="--chip-color:${modelColor(name)}">${name}: ${currency(value)}</span>`
        )
        .join('');
}

function renderTomorrow(tomorrow) {
    document.getElementById('ai-tomorrow-date').textContent = tomorrow.label;
    document.getElementById('ai-tomorrow-value').textContent = currency(tomorrow.predictedRevenue);
    renderModelChips(document.getElementById('ai-tomorrow-chips'), tomorrow.byModel);
}

function renderWeekend(weekend) {
    document.getElementById('ai-weekend-date').textContent = weekend.label;
    document.getElementById('ai-weekend-value').textContent = currency(weekend.predictedRevenue);
    document.getElementById('ai-weekend-note').textContent =
        `Sat ${currency(weekend.saturdayRevenue)} + Sun ${currency(weekend.sundayRevenue)}`;
}

function renderFestival(festival) {
    const nameEl = document.getElementById('ai-festival-name');
    const valueEl = document.getElementById('ai-festival-value');
    const boostEl = document.getElementById('ai-festival-boost');

    if (!festival) {
        nameEl.textContent = 'No festival in range';
        valueEl.textContent = '—';
        boostEl.innerHTML = '';
        return;
    }

    nameEl.textContent = `${festival.name} · ${festival.label}`;
    valueEl.textContent = currency(festival.predictedRevenue);

    if (festival.historicalBoostPct === null || festival.historicalBoostPct === undefined) {
        boostEl.innerHTML = `<div class="ai-card-note">${festival.daysAway} day${festival.daysAway === 1 ? '' : 's'} away</div>`;
        return;
    }
    const up = festival.historicalBoostPct >= 0;
    boostEl.innerHTML = `
        <span class="ai-boost-pill ${up ? 'up' : 'down'}">
            <i class="fas fa-arrow-${up ? 'up' : 'down'}"></i> ${Math.abs(festival.historicalBoostPct)}% vs normal days
        </span>
        <div class="ai-card-note">${festival.daysAway} day${festival.daysAway === 1 ? '' : 's'} away</div>
    `;
}

function renderMonth(month) {
    document.getElementById('ai-month-date').textContent = month.label;
    document.getElementById('ai-month-value').textContent = currency(month.projectedTotal);
    document.getElementById('ai-month-note').textContent =
        `${currency(month.actualSoFar)} so far + ${currency(month.projectedRemaining)} projected`;
    const pct = Math.min(100, Math.round((month.daysElapsed / month.daysInMonth) * 100));
    document.getElementById('ai-month-bar').style.width = pct + '%';
}

function renderModelCompareChart(tomorrow) {
    const ctx = document.getElementById('chart-ai-model-compare');
    const entries = Object.entries(tomorrow.byModel);
    charts.aiCompare = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: entries.map(([name]) => name),
            datasets: [{
                label: 'Predicted revenue',
                data: entries.map(([, value]) => value),
                backgroundColor: entries.map(([name]) => modelColor(name)),
                borderRadius: 6,
                maxBarThickness: 46,
            }],
        },
        options: {
            ...baseLineOptionsOnDark('₹'),
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (c) => currency(c.parsed.y) } },
            },
        },
    });
}

function renderFitList(modelFitR2) {
    const el = document.getElementById('ai-fit-list');
    el.innerHTML = Object.entries(modelFitR2)
        .map(([name, score], i) => {
            const pct = score === null ? 0 : Math.max(0, Math.min(100, Math.round(score * 100)));
            const scoreLabel = score === null ? 'n/a' : score.toFixed(3);
            const color = modelColor(name);
            return `
                <div class="ai-fit-ring-item" style="animation-delay:${i * 0.08}s">
                    <div class="ai-fit-ring" style="--pct:${pct}; --ring-color:${color}">
                        <div class="ai-fit-ring-inner">${scoreLabel}</div>
                    </div>
                    <div class="ai-fit-ring-label">${name}</div>
                </div>
            `;
        })
        .join('');
}

async function loadPredictions() {
    const loadingEl = document.getElementById('ai-predict-loading');
    const contentEl = document.getElementById('ai-predict-content');
    const emptyEl = document.getElementById('ai-predict-empty');

    loadingEl.style.display = '';
    contentEl.style.display = 'none';
    emptyEl.style.display = 'none';

    try {
        const res = await adminFetch('/api/analytics/predictions');
        const data = await res.json();

        loadingEl.style.display = 'none';

        if (!data.available) {
            emptyEl.style.display = '';
            document.getElementById('ai-predict-empty-msg').textContent =
                data.reason || 'More order history is needed before the model can forecast.';
            return;
        }

        contentEl.style.display = '';

        document.getElementById('ai-xgb-badge').textContent =
            data.usingRealXgboost ? 'XGBoost' : 'XGBoost (Gradient Boosting fallback)';

        renderTomorrow(data.tomorrow);
        renderWeekend(data.weekend);
        renderFestival(data.festival);
        renderMonth(data.month);
        if (charts.aiCompare) charts.aiCompare.destroy();
        renderModelCompareChart(data.tomorrow);
        renderFitList(data.modelFitR2);
    } catch (err) {
        loadingEl.style.display = 'none';
        contentEl.style.display = 'none';
        emptyEl.style.display = '';
        document.getElementById('ai-predict-empty-msg').textContent =
            `Couldn't load predictions (${err.message}). Make sure the Flask backend is running.`;
    }
}

function renderStats(totals, peakHourLabel) {
    document.getElementById('stat-total-revenue').textContent = currency(totals.totalRevenue);
    document.getElementById('stat-total-orders-sub').textContent = `${totals.totalMenuItems} menu items`;
    document.getElementById('stat-total-orders').textContent = totals.totalOrders.toLocaleString('en-IN');
    document.getElementById('stat-aov').textContent = currency(totals.averageOrderValue);
    document.getElementById('stat-peak-hour').textContent = peakHourLabel || '—';
}

async function loadAnalytics(isRefresh) {
    const loadingEl = document.getElementById('admin-loading');
    const contentEl = document.getElementById('admin-content');
    const emptyEl = document.getElementById('admin-empty');
    const refreshBtn = document.getElementById('admin-refresh-btn');
    const refreshIcon = refreshBtn.querySelector('i');

    if (isRefresh) {
        refreshIcon.classList.add('spinning');
    } else {
        loadingEl.style.display = '';
        contentEl.style.display = 'none';
        emptyEl.style.display = 'none';
    }

    try {
        const res = await adminFetch(`/api/analytics/summary${rangeQueryString()}`);
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        const data = await res.json();

        loadingEl.style.display = 'none';

        if (!data.totals.totalOrders) {
            contentEl.style.display = 'none';
            emptyEl.style.display = '';
            return;
        }

        emptyEl.style.display = 'none';
        contentEl.style.display = '';

        const rangeLabel = data.dateRange.isCustom
            ? `${data.dateRange.start} to ${data.dateRange.end}`
            : null;
        document.getElementById('note-daily-revenue').textContent = rangeLabel || 'Last 14 days';
        document.getElementById('note-weekly-revenue').textContent = rangeLabel || 'Last 8 weeks';
        document.getElementById('note-monthly-revenue').textContent = rangeLabel || 'Last 6 months';
        document.getElementById('note-customer-growth').textContent = rangeLabel || 'Last 14 days';
        document.getElementById('note-aov-trend').textContent = rangeLabel ? `Weekly trend, ${rangeLabel}` : 'Weekly trend, last 8 weeks';

        destroyCharts();
        renderStats(data.totals, data.peakHourLabel);
        renderDailyRevenue(data.dailyRevenue);
        renderWeeklyRevenue(data.weeklyRevenue);
        renderMonthlyRevenue(data.monthlyRevenue);
        renderFoodRanking('chart-most-ordered', data.mostOrdered, PALETTE.forest);
        renderFoodRanking('chart-least-ordered', data.leastOrdered, PALETTE.chili);
        renderPeakHours(data.peakHours);
        renderCustomerGrowth(data.customerGrowth);
        renderAovTrend(data.averageOrderValueTrend);

        document.getElementById('admin-updated').textContent =
            'Updated ' + new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
    } catch (err) {
        loadingEl.style.display = 'none';
        contentEl.style.display = 'none';
        emptyEl.style.display = '';
        emptyEl.innerHTML = `
            <i class="fas fa-triangle-exclamation"></i>
            <h3>Couldn't load analytics</h3>
            <p>${err.message}. Make sure the Flask backend is running.</p>
        `;
    } finally {
        refreshIcon.classList.remove('spinning');
    }
}

function formatReservationTime(timeStr) {
    const [hour, minute] = timeStr.split(':').map(Number);
    const suffix = hour < 12 ? 'AM' : 'PM';
    let display = hour % 12;
    if (display === 0) display = 12;
    return `${display}:${String(minute).padStart(2, '0')} ${suffix}`;
}

let cachedReservations = [];

async function loadReservations() {
    const tbody = document.getElementById('reservations-table-body');
    const table = document.getElementById('reservations-table');
    const emptyEl = document.getElementById('reservations-empty');
    const noteEl = document.getElementById('reservations-count-note');

    try {
        const res = await adminFetch('/api/reservations');
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        const reservations = await res.json();
        cachedReservations = reservations;

        if (!reservations.length) {
            table.style.display = 'none';
            emptyEl.style.display = '';
            noteEl.textContent = 'No bookings yet';
            return;
        }

        table.style.display = '';
        emptyEl.style.display = 'none';
        noteEl.textContent = `${reservations.length} booking${reservations.length === 1 ? '' : 's'}, soonest first`;

        tbody.innerHTML = reservations.map(r => `
            <tr>
                <td>${r.date}</td>
                <td>${formatReservationTime(r.time)}</td>
                <td>${r.tableLabel}</td>
                <td>${r.section}</td>
                <td>${r.guests}</td>
                <td>${r.guestName}</td>
                <td>${r.guestPhone || '—'}</td>
                <td><span class="resv-status-chip">${r.status}</span></td>
            </tr>
        `).join('');
    } catch (err) {
        table.style.display = 'none';
        emptyEl.style.display = '';
        emptyEl.textContent = `Couldn't load reservations (${err.message}).`;
    }
}

/* =========================================================================
   ADMIN: TABLE RESERVATIONS - CALENDAR VIEW
   Reuses the same public month-summary endpoint the customer-facing
   Availability Calendar uses (no PII in it); clicking a day lists that
   day's actual bookings from the reservations already fetched by
   loadReservations() above, so no extra request is needed for the detail.
   ========================================================================= */

const ADMIN_MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
let adminCalMonthCursor = new Date();
adminCalMonthCursor.setDate(1);

document.getElementById('reservations-view-list-btn').addEventListener('click', () => switchReservationsView('list'));
document.getElementById('reservations-view-calendar-btn').addEventListener('click', () => switchReservationsView('calendar'));

function switchReservationsView(view) {
    document.getElementById('reservations-view-list-btn').classList.toggle('active', view === 'list');
    document.getElementById('reservations-view-calendar-btn').classList.toggle('active', view === 'calendar');
    document.getElementById('reservations-list-wrap').style.display = view === 'list' ? '' : 'none';
    document.getElementById('reservations-calendar-wrap').style.display = view === 'calendar' ? '' : 'none';
    if (view === 'calendar') loadAdminMonthCalendar();
}

document.getElementById('admin-cal-month-prev').addEventListener('click', () => {
    adminCalMonthCursor = new Date(adminCalMonthCursor.getFullYear(), adminCalMonthCursor.getMonth() - 1, 1);
    loadAdminMonthCalendar();
});
document.getElementById('admin-cal-month-next').addEventListener('click', () => {
    adminCalMonthCursor = new Date(adminCalMonthCursor.getFullYear(), adminCalMonthCursor.getMonth() + 1, 1);
    loadAdminMonthCalendar();
});
document.getElementById('admin-cal-day-detail-close').addEventListener('click', () => {
    document.getElementById('admin-cal-day-detail').style.display = 'none';
});

function adminIsoDate(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

async function loadAdminMonthCalendar() {
    const year = adminCalMonthCursor.getFullYear();
    const month = adminCalMonthCursor.getMonth() + 1;
    const heading = document.getElementById('admin-cal-month-heading');
    const grid = document.getElementById('admin-cal-month-grid');
    heading.textContent = `${ADMIN_MONTH_NAMES[month - 1]} ${year}`;
    grid.innerHTML = '<p class="resv-calendar-loading">Loading&hellip;</p>';
    try {
        const res = await adminFetch(`/api/reservations/month-summary?year=${year}&month=${month}`);
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        renderAdminMonthGrid(year, month, (await res.json()).days);
    } catch (err) {
        grid.innerHTML = `<p class="resv-calendar-loading">Couldn't load the calendar (${err.message}).</p>`;
    }
}

function renderAdminMonthGrid(year, month, days) {
    const grid = document.getElementById('admin-cal-month-grid');
    const firstOfMonth = new Date(year, month - 1, 1);
    const leadingBlanks = (firstOfMonth.getDay() + 6) % 7;
    const todayIso = adminIsoDate(new Date());

    let html = '';
    for (let i = 0; i < leadingBlanks; i++) {
        html += '<div class="resv-calendar-day resv-calendar-day-blank"></div>';
    }
    days.forEach((day) => {
        const dayNum = parseInt(day.date.slice(-2), 10);
        const classes = ['resv-calendar-day', `resv-day-${day.busyLevel}`];
        if (day.date === todayIso) classes.push('is-today');
        html += `
            <button type="button" class="${classes.join(' ')}" data-date="${day.date}">
                <span class="resv-calendar-day-num">${dayNum}</span>
                ${day.reservationCount > 0 ? `<span class="resv-calendar-day-count">${day.reservationCount} booked</span>` : ''}
            </button>
        `;
    });
    grid.innerHTML = html;

    grid.querySelectorAll('.resv-calendar-day:not(.resv-calendar-day-blank)').forEach((el) => {
        el.addEventListener('click', () => showAdminDayDetail(el.dataset.date));
    });
}

function showAdminDayDetail(dateStr) {
    const panel = document.getElementById('admin-cal-day-detail');
    const heading = document.getElementById('admin-cal-day-detail-heading');
    const body = document.getElementById('admin-cal-day-detail-body');

    const dayReservations = cachedReservations.filter((r) => r.date === dateStr);
    const d = new Date(`${dateStr}T00:00:00`);
    heading.textContent = d.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });

    body.innerHTML = dayReservations.length
        ? dayReservations.map((r) => `
            <div class="admin-cal-day-row">
                <span>${formatReservationTime(r.time)} &middot; ${r.tableLabel} (${r.section}) &middot; ${r.guests} guest${r.guests === 1 ? '' : 's'}</span>
                <span class="admin-cal-day-row-name">${r.guestName}${r.guestPhone ? ` &middot; ${r.guestPhone}` : ''}</span>
                <span class="resv-status-chip">${r.status}</span>
            </div>
        `).join('')
        : '<p class="admin-card-note">No bookings this day.</p>';

    panel.style.display = '';
    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function segmentLabel(segment) {
    const labels = {
        'loyal-big-spender': 'Loyal big spender \u2192 % discount',
        'treat-upsell': 'Rarely orders a treat \u2192 free item',
        'lapsed': 'Lapsed customer \u2192 win-back discount',
        'welcome': 'Promising first order \u2192 welcome discount',
        'anonymous-large-order': 'Large order, no phone \u2192 small discount',
    };
    return labels[segment] || segment;
}

function couponTypeIcon(couponType) {
    return couponType === 'FREE_ITEM' ? 'fa-gift' : 'fa-percent';
}

function renderCouponBreakdown(breakdown) {
    const container = document.getElementById('coupon-breakdown-list');
    if (!breakdown.length) {
        container.innerHTML = '<p class="admin-card-note">No coupons issued yet.</p>';
        return;
    }
    container.innerHTML = breakdown.map(row => `
        <div class="coupon-breakdown-row">
            <div class="coupon-breakdown-icon"><i class="fas ${couponTypeIcon(row.couponType)}"></i></div>
            <div class="coupon-breakdown-info">
                <strong>${segmentLabel(row.segment)}</strong>
                <span>${row.issuedCount} issued &middot; ${currency(row.totalSavings)} in rewards</span>
            </div>
        </div>
    `).join('');
}

function renderCouponRecent(recent) {
    const container = document.getElementById('coupon-recent-list');
    if (!recent.length) {
        container.innerHTML = '<p class="admin-card-note">No coupons issued yet.</p>';
        return;
    }
    container.innerHTML = recent.map(row => `
        <div class="coupon-breakdown-row">
            <div class="coupon-breakdown-icon"><i class="fas ${couponTypeIcon(row.couponType)}"></i></div>
            <div class="coupon-breakdown-info">
                <strong>${row.title}</strong>
                <span>Order ${row.orderId} &middot; ${row.date} &middot; ${currency(row.savings)}</span>
            </div>
        </div>
    `).join('');
}

async function loadCoupons() {
    const loadingEl = document.getElementById('coupons-loading');
    const contentEl = document.getElementById('coupons-content');
    const emptyEl = document.getElementById('coupons-empty');

    loadingEl.style.display = '';
    contentEl.style.display = 'none';
    emptyEl.style.display = 'none';

    try {
        const res = await adminFetch('/api/analytics/coupons');
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        const data = await res.json();

        loadingEl.style.display = 'none';

        if (!data.ordersWithCoupon) {
            emptyEl.style.display = '';
            return;
        }

        contentEl.style.display = '';
        document.getElementById('stat-coupon-orders').textContent = data.totalOrders.toLocaleString('en-IN');
        document.getElementById('stat-coupon-issued').textContent = data.ordersWithCoupon.toLocaleString('en-IN');
        document.getElementById('stat-coupon-rate').textContent = `${Math.round(data.couponRate * 100)}%`;
        document.getElementById('stat-coupon-savings').textContent = currency(data.totalSavingsGiven);

        renderCouponBreakdown(data.breakdown);
        renderCouponRecent(data.recent);
    } catch (err) {
        loadingEl.style.display = 'none';
        contentEl.style.display = 'none';
        emptyEl.style.display = '';
        emptyEl.innerHTML = `
            <i class="fas fa-triangle-exclamation"></i>
            <h3>Couldn't load coupon data</h3>
            <p>${err.message}. Make sure the Flask backend is running.</p>
        `;
    }
}

document.getElementById('admin-refresh-btn').addEventListener('click', () => {
    loadAnalytics(true);
    loadPredictions();
    loadReservations();
    loadCoupons();
    loadStaffPerformance();
    loadTableUtilization();
    if (document.getElementById('admin-tab-control').style.display !== 'none') {
        reloadActiveControlSubtab();
    }
});

function startAdminDashboard() {
    if (window.__adminDashboardStarted) return;
    window.__adminDashboardStarted = true;
    loadAnalytics(false);
    loadPredictions();
    loadReservations();
    loadCoupons();
    loadStaffPerformance();
    loadTableUtilization();
}

/* ---------------- Date-range filter bar ---------------- */

document.getElementById('filter-apply-btn').addEventListener('click', () => {
    const start = document.getElementById('filter-start-date').value;
    const end = document.getElementById('filter-end-date').value;
    if (!start || !end) {
        alert('Pick both a start and end date.');
        return;
    }
    if (start > end) {
        alert('Start date must be before end date.');
        return;
    }
    dashboardDateRange = { start, end };
    loadAnalytics(true);
    loadStaffPerformance();
    loadTableUtilization();
});

document.getElementById('filter-reset-btn').addEventListener('click', () => {
    document.getElementById('filter-start-date').value = '';
    document.getElementById('filter-end-date').value = '';
    dashboardDateRange = { start: null, end: null };
    loadAnalytics(true);
    loadStaffPerformance();
    loadTableUtilization();
});

/* ---------------- CSV / PDF export ---------------- */

async function downloadViaAdminFetch(url, filename) {
    try {
        const res = await adminFetch(url);
        if (!res.ok) throw new Error(`Server responded ${res.status}`);
        const blob = await res.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
    } catch (err) {
        alert(`Export failed: ${err.message}`);
    }
}

document.getElementById('export-csv-btn').addEventListener('click', () => {
    downloadViaAdminFetch(`/api/admin/export/orders.csv${rangeQueryString()}`, 'orders.csv');
});

document.getElementById('export-pdf-btn').addEventListener('click', () => {
    downloadViaAdminFetch(`/api/admin/export/report.pdf${rangeQueryString()}`, 'analytics-report.pdf');
});

// If a token from an earlier login this tab session is still around, skip
// straight past the login gate; otherwise stay locked until they log in.
if (getAdminToken()) {
    showAdminContent();
    startAdminDashboard();
} else {
    showLoginGate();
}

/* =========================================================================
   TOP-LEVEL TABS: Dashboard <-> Control Panel
   ========================================================================= */

document.querySelectorAll('.admin-toptab').forEach((btn) => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.admin-toptab').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        const target = btn.dataset.toptab;
        document.getElementById('admin-tab-dashboard').style.display = target === 'dashboard' ? '' : 'none';
        document.getElementById('admin-tab-control').style.display = target === 'control' ? '' : 'none';
        if (target === 'control' && !window.__controlPanelLoaded) {
            window.__controlPanelLoaded = true;
            loadMenuManage();
            loadInventory();
            loadStaff();
            loadOrders();
            loadCustomers();
        }
    });
});

function reloadActiveControlSubtab() {
    const active = document.querySelector('.admin-subtab.active');
    if (!active) return;
    ({ menu: loadMenuManage, inventory: loadInventory, staff: loadStaff, orders: loadOrders, customers: loadCustomers }[active.dataset.subtab] || (() => {}))();
}

/* =========================================================================
   CONTROL PANEL — sub-tabs
   ========================================================================= */

document.querySelectorAll('.admin-subtab').forEach((btn) => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.admin-subtab').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        document.querySelectorAll('.admin-subpanel').forEach((p) => { p.style.display = 'none'; });
        document.getElementById(`subpanel-${btn.dataset.subtab}`).style.display = '';
    });
});

function formMsg(elId, text, isError) {
    const el = document.getElementById(elId);
    el.textContent = text;
    el.className = 'admin-form-msg ' + (isError ? 'error' : 'success');
    setTimeout(() => { el.textContent = ''; el.className = 'admin-form-msg'; }, 4000);
}

/* ---------------- MENU: Add Food / Edit Price / Remove Food ---------------- */

async function loadMenuManage() {
    const body = document.getElementById('menu-manage-body');
    const note = document.getElementById('menu-manage-count');
    try {
        const res = await adminFetch('/api/menu');
        const items = await res.json();
        note.textContent = `${items.length} dishes on the live menu`;
        body.innerHTML = items.map((item) => `
            <tr data-id="${item.id}">
                <td>${item.id}</td>
                <td class="cell-name">${item.name}</td>
                <td class="cell-category">${item.category || ''}</td>
                <td class="cell-price">${currency(item.price)}</td>
                <td class="cell-tags">${(item.tags || []).join(', ')}</td>
                <td>
                    <button class="admin-row-btn edit" data-action="edit-menu"><i class="fas fa-pen"></i> Edit Price</button>
                    <button class="admin-row-btn delete" data-action="delete-menu"><i class="fas fa-trash"></i> Remove</button>
                </td>
            </tr>
        `).join('');
    } catch (err) {
        note.textContent = `Couldn't load menu: ${err.message}`;
    }
}

document.getElementById('add-food-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const payload = {
        name: document.getElementById('food-name').value.trim(),
        price: parseFloat(document.getElementById('food-price').value),
        category: document.getElementById('food-category').value,
        tags: document.getElementById('food-tags').value.split(',').map((t) => t.trim()).filter(Boolean),
        imageUrl: document.getElementById('food-image').value.trim(),
        description: document.getElementById('food-description').value.trim(),
        calories: document.getElementById('food-calories').value ? Number(document.getElementById('food-calories').value) : null,
        protein: document.getElementById('food-protein').value ? Number(document.getElementById('food-protein').value) : null,
        carbs: document.getElementById('food-carbs').value ? Number(document.getElementById('food-carbs').value) : null,
        fat: document.getElementById('food-fat').value ? Number(document.getElementById('food-fat').value) : null,
    };
    try {
        const res = await adminFetch('/api/admin/menu', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Failed to add item');
        formMsg('add-food-msg', `Added "${data.name}" to the menu.`, false);
        document.getElementById('add-food-form').reset();
        loadMenuManage();
    } catch (err) {
        formMsg('add-food-msg', err.message, true);
    }
});

document.getElementById('menu-manage-body').addEventListener('click', async (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    const row = btn.closest('tr');
    const itemId = row.dataset.id;

    if (btn.dataset.action === 'delete-menu') {
        if (!confirm('Remove this dish from the menu?')) return;
        const res = await adminFetch(`/api/admin/menu/${itemId}`, { method: 'DELETE' });
        if (res.ok) { row.remove(); } else { alert('Could not remove item.'); }
        return;
    }

    if (btn.dataset.action === 'edit-menu') {
        const priceCell = row.querySelector('.cell-price');
        const currentPrice = priceCell.textContent.replace(/[^\d.]/g, '');
        priceCell.innerHTML = `<input type="number" min="0" step="1" value="${currentPrice}" class="edit-price-input" style="width:90px;">`;
        btn.textContent = '';
        btn.innerHTML = '<i class="fas fa-check"></i> Save';
        btn.dataset.action = 'save-menu';
        btn.classList.remove('edit');
        btn.classList.add('save');
        return;
    }

    if (btn.dataset.action === 'save-menu') {
        const newPrice = parseFloat(row.querySelector('.edit-price-input').value);
        const res = await adminFetch(`/api/admin/menu/${itemId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ price: newPrice }),
        });
        if (res.ok) {
            loadMenuManage();
        } else {
            alert('Could not update price.');
        }
    }
});

/* ---------------- INVENTORY ---------------- */

function stockChip(item) {
    if (item.lowStock) return `<span class="chip chip-danger">Low Stock</span>`;
    return `<span class="chip chip-ok">OK</span>`;
}

async function loadInventory() {
    const body = document.getElementById('inventory-table-body');
    const note = document.getElementById('inventory-count-note');
    try {
        const res = await adminFetch('/api/admin/inventory');
        const items = await res.json();
        const lowCount = items.filter((i) => i.lowStock).length;
        note.textContent = `${items.length} items tracked${lowCount ? ` · ${lowCount} low on stock` : ''}`;
        body.innerHTML = items.map((item) => `
            <tr data-id="${item.id}">
                <td>${item.itemName}</td>
                <td>${item.category || ''}</td>
                <td>${item.quantity} ${item.unit}</td>
                <td>${item.reorderLevel} ${item.unit}</td>
                <td>${stockChip(item)}</td>
                <td>${item.lastRestocked || ''}</td>
                <td>
                    <button class="admin-row-btn edit" data-action="restock"><i class="fas fa-boxes-packing"></i> Restock</button>
                    <button class="admin-row-btn delete" data-action="delete-inventory"><i class="fas fa-trash"></i> Remove</button>
                </td>
            </tr>
        `).join('');
    } catch (err) {
        note.textContent = `Couldn't load inventory: ${err.message}`;
    }
}

document.getElementById('add-inventory-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const payload = {
        itemName: document.getElementById('inv-name').value.trim(),
        category: document.getElementById('inv-category').value.trim(),
        quantity: parseFloat(document.getElementById('inv-quantity').value),
        unit: document.getElementById('inv-unit').value,
        reorderLevel: parseFloat(document.getElementById('inv-reorder').value || 0),
    };
    try {
        const res = await adminFetch('/api/admin/inventory', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Failed to add item');
        formMsg('add-inventory-msg', `Added "${data.itemName}" to inventory.`, false);
        document.getElementById('add-inventory-form').reset();
        loadInventory();
    } catch (err) {
        formMsg('add-inventory-msg', err.message, true);
    }
});

document.getElementById('inventory-table-body').addEventListener('click', async (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    const row = btn.closest('tr');
    const itemId = row.dataset.id;

    if (btn.dataset.action === 'delete-inventory') {
        if (!confirm('Remove this inventory item?')) return;
        const res = await adminFetch(`/api/admin/inventory/${itemId}`, { method: 'DELETE' });
        if (res.ok) { row.remove(); } else { alert('Could not remove item.'); }
        return;
    }

    if (btn.dataset.action === 'restock') {
        const amount = prompt('New quantity on hand:');
        if (amount === null || amount === '') return;
        const res = await adminFetch(`/api/admin/inventory/${itemId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ quantity: parseFloat(amount) }),
        });
        if (res.ok) { loadInventory(); } else { alert('Could not update stock.'); }
    }
});

/* ---------------- STAFF ---------------- */

function staffStatusChip(status) {
    if (status === 'Active') return `<span class="chip chip-ok">Active</span>`;
    if (status === 'On Leave') return `<span class="chip chip-warn">On Leave</span>`;
    return `<span class="chip chip-muted">${status}</span>`;
}

async function loadStaff() {
    const body = document.getElementById('staff-table-body');
    const note = document.getElementById('staff-count-note');
    try {
        const res = await adminFetch('/api/admin/staff');
        const items = await res.json();
        note.textContent = `${items.length} team members`;
        body.innerHTML = items.map((s) => `
            <tr data-id="${s.id}">
                <td>${s.name}</td>
                <td>${s.role}</td>
                <td>${s.phone || ''}</td>
                <td>${s.shift}</td>
                <td>${staffStatusChip(s.status)}</td>
                <td>${s.joinedDate}</td>
                <td>
                    <button class="admin-row-btn edit" data-action="toggle-staff">
                        <i class="fas fa-rotate"></i> ${s.status === 'Active' ? 'Mark On Leave' : 'Mark Active'}
                    </button>
                    <button class="admin-row-btn delete" data-action="delete-staff"><i class="fas fa-trash"></i> Remove</button>
                </td>
            </tr>
        `).join('');
    } catch (err) {
        note.textContent = `Couldn't load staff: ${err.message}`;
    }
}

document.getElementById('add-staff-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const payload = {
        name: document.getElementById('staff-name').value.trim(),
        role: document.getElementById('staff-role').value.trim(),
        phone: document.getElementById('staff-phone').value.trim(),
        email: document.getElementById('staff-email').value.trim(),
        shift: document.getElementById('staff-shift').value,
    };
    try {
        const res = await adminFetch('/api/admin/staff', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Failed to add staff member');
        formMsg('add-staff-msg', `Added "${data.name}" to the roster.`, false);
        document.getElementById('add-staff-form').reset();
        loadStaff();
    } catch (err) {
        formMsg('add-staff-msg', err.message, true);
    }
});

document.getElementById('staff-table-body').addEventListener('click', async (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    const row = btn.closest('tr');
    const staffId = row.dataset.id;

    if (btn.dataset.action === 'delete-staff') {
        if (!confirm('Remove this staff member?')) return;
        const res = await adminFetch(`/api/admin/staff/${staffId}`, { method: 'DELETE' });
        if (res.ok) { row.remove(); } else { alert('Could not remove staff member.'); }
        return;
    }

    if (btn.dataset.action === 'toggle-staff') {
        const isActive = btn.textContent.includes('On Leave');
        const res = await adminFetch(`/api/admin/staff/${staffId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: isActive ? 'On Leave' : 'Active' }),
        });
        if (res.ok) { loadStaff(); } else { alert('Could not update status.'); }
    }
});

/* ---------------- ORDERS ---------------- */

function orderStatusOptions(current) {
    const statuses = ['Pending', 'Preparing', 'Ready', 'Completed', 'Cancelled'];
    return statuses.map((s) => `<option value="${s}" ${s === current ? 'selected' : ''}>${s}</option>`).join('');
}

function orderTypeCellHtml(o) {
    const icons = { 'Dine-in': 'fa-utensils', 'Takeaway': 'fa-bag-shopping', 'Delivery': 'fa-motorcycle' };
    const icon = icons[o.orderType] || 'fa-bag-shopping';
    let html = `<span class="chip chip-muted"><i class="fas ${icon}"></i> ${o.orderType || 'Takeaway'}</span>`;
    if (o.orderType === 'Delivery' && o.deliveryAddress) {
        html += `<div class="order-address-note" title="${o.deliveryAddress}"><i class="fas fa-location-dot"></i> ${o.deliveryAddress}</div>`;
    }
    return html;
}

function paymentCellHtml(o) {
    const status = o.paymentStatus || 'Not Required';
    const chipClass = { Paid: 'chip-ok', Pending: 'chip-warn', Failed: 'chip-danger', 'Not Required': 'chip-muted' }[status] || 'chip-muted';
    return `
        <div>${o.paymentMethod || 'Cash on Delivery'}</div>
        <span class="chip ${chipClass}">${status}</span>
    `;
}

function staffAssignOptions(staffList, currentId) {
    const options = ['<option value="">Unassigned</option>'];
    staffList.forEach((s) => {
        options.push(`<option value="${s.id}" ${s.id === currentId ? 'selected' : ''}>${s.name}</option>`);
    });
    return options.join('');
}

async function loadOrders() {
    const body = document.getElementById('orders-table-body');
    const note = document.getElementById('orders-count-note');
    try {
        const [ordersRes, staffRes] = await Promise.all([
            adminFetch('/api/admin/orders'),
            adminFetch('/api/admin/staff'),
        ]);
        const orders = await ordersRes.json();
        const staffList = staffRes.ok ? await staffRes.json() : [];
        note.textContent = `${orders.length} most recent orders`;
        body.innerHTML = orders.map((o) => `
            <tr data-order-id="${o.orderId}">
                <td><code>${o.orderId}</code></td>
                <td>${o.orderDate}</td>
                <td>${orderTypeCellHtml(o)}</td>
                <td>${o.itemCount} item${o.itemCount === 1 ? '' : 's'}</td>
                <td>${currency(o.total)}</td>
                <td>${o.customerPhone || '&mdash;'}</td>
                <td>${paymentCellHtml(o)}</td>
                <td>${o.couponType && o.couponType !== 'NONE' ? '<span class="chip chip-warn">Yes</span>' : '&mdash;'}</td>
                <td>
                    <select class="order-status-select" data-action="order-status">
                        ${orderStatusOptions(o.status)}
                    </select>
                </td>
                <td>
                    <select class="order-staff-select" data-action="order-staff">
                        ${staffAssignOptions(staffList, o.assignedStaffId)}
                    </select>
                </td>
            </tr>
        `).join('');
    } catch (err) {
        note.textContent = `Couldn't load orders: ${err.message}`;
    }
}

document.getElementById('orders-table-body').addEventListener('change', async (e) => {
    const statusSelect = e.target.closest('select[data-action="order-status"]');
    if (statusSelect) {
        const orderId = statusSelect.closest('tr').dataset.orderId;
        const res = await adminFetch(`/api/admin/orders/${orderId}/status`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: statusSelect.value }),
        });
        if (!res.ok) alert('Could not update order status.');
        return;
    }

    const staffSelect = e.target.closest('select[data-action="order-staff"]');
    if (staffSelect) {
        const orderId = staffSelect.closest('tr').dataset.orderId;
        const res = await adminFetch(`/api/admin/orders/${orderId}/staff`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ staffId: staffSelect.value ? Number(staffSelect.value) : null }),
        });
        if (!res.ok) alert('Could not update staff assignment.');
    }
});

/* ---------------- LIVE ORDER UPDATES (WebSocket) ---------------- */
// Pushes from app.py's admin_orders room whenever any order is created or
// changes status - refreshes the Orders table instantly if it's the active
// tab, and (debounced, so a burst of events doesn't hammer the server)
// refreshes the Dashboard's revenue/staff/table charts too if that's the
// active top-level tab. Falls back gracefully (badges hidden) if the
// socket.io client script didn't load.
let dashboardLiveRefreshTimer = null;

if (typeof io === 'function') {
    const ordersSocket = io();
    ordersSocket.on('connect', () => ordersSocket.emit('subscribe_admin_orders'));
    ordersSocket.on('order_status', () => {
        const ordersPanel = document.getElementById('subpanel-orders');
        if (ordersPanel && ordersPanel.style.display !== 'none') {
            loadOrders();
        }

        const dashboardTab = document.getElementById('admin-tab-dashboard');
        if (dashboardTab && dashboardTab.style.display !== 'none' && window.__adminDashboardStarted) {
            clearTimeout(dashboardLiveRefreshTimer);
            dashboardLiveRefreshTimer = setTimeout(() => {
                loadAnalytics(true);
                loadStaffPerformance();
                loadTableUtilization();
            }, 1500);
        }
    });
} else {
    const liveBadge = document.getElementById('orders-live-badge');
    if (liveBadge) liveBadge.style.display = 'none';
    const dashboardBadge = document.getElementById('dashboard-live-badge');
    if (dashboardBadge) dashboardBadge.style.display = 'none';
}

/* ---------------- CUSTOMERS ---------------- */

function tierChip(tier) {
    if (tier === 'VIP') return `<span class="chip chip-warn">VIP</span>`;
    if (tier === 'Regular') return `<span class="chip chip-ok">Regular</span>`;
    return `<span class="chip chip-muted">New</span>`;
}

async function loadCustomers() {
    const body = document.getElementById('customers-table-body');
    const note = document.getElementById('customers-count-note');
    try {
        const res = await adminFetch('/api/admin/customers');
        const customers = await res.json();
        note.textContent = `${customers.length} customers with a phone number on file`;
        body.innerHTML = customers.map((c) => `
            <tr>
                <td>${c.phone}</td>
                <td>${c.orderCount}</td>
                <td>${currency(c.totalSpent)}</td>
                <td>${currency(c.avgSpend)}</td>
                <td>${c.lastOrderDate}</td>
                <td>${tierChip(c.tier)}</td>
            </tr>
        `).join('');
    } catch (err) {
        note.textContent = `Couldn't load customers: ${err.message}`;
    }
}
