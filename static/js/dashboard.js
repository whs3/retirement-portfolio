'use strict';

const TYPE_LABELS = {
  stock:       'Stock',
  bond:        'Bond',
  etf:         'ETF',
  mutual_fund: 'Mutual Fund',
  cash:        'Cash',
};

const TYPE_COLORS = {
  stock:       '#2563eb',
  bond:        '#16a34a',
  etf:         '#d97706',
  mutual_fund: '#7c3aed',
};

let allocationChart   = null;
let categoryChart     = null;
let ownerChart        = null;
let accountTypeChart  = null;

const OWNER_COLORS = {
  'Akiko':       '#db2777',
  'Bill':        '#2563eb',
  'Joint':       '#16a34a',
  'Unassigned':  '#94a3b8',
};

const ACCOUNT_TYPE_COLORS = {
  '401k':        '#16a34a',
  '403b':        '#15803d',
  'Broker':      '#0891b2',
  'Cash Management': '#65a30d',
  'IRA':         '#d97706',
  'Rollover IRA':'#7c3aed',
  'Roth IRA':    '#ea580c',
  'Unassigned':  '#94a3b8',
};

// Palette for dynamically-generated category colors (cycles if more than 12 categories)
const CATEGORY_COLORS = [
  '#2563eb','#16a34a','#d97706','#7c3aed','#db2777','#0891b2',
  '#65a30d','#ea580c','#9333ea','#0284c7','#15803d','#b45309',
];

function fmt(n) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n);
}

function fmtPct(n) {
  return n.toFixed(2) + '%';
}

function fmtSigned(n) {
  return (n > 0 ? '+' : '') + fmt(n);
}

function fmtIsoDate(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('en-US', {
    month: 'short', day: 'numeric', year: 'numeric',
  });
}

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function renderPeriod(p) {
  const gainEl = document.getElementById('periodGain-' + p.key);
  const pctEl = document.getElementById('periodPct-' + p.key);
  const sinceEl = document.getElementById('periodSince-' + p.key);
  if (!gainEl || !pctEl || !sinceEl) return;

  gainEl.className = 'card-value';
  pctEl.className = 'card-sub';
  sinceEl.className = 'period-since';
  gainEl.removeAttribute('title');

  if (!p.available || p.gain == null) {
    gainEl.textContent = '—';
    pctEl.textContent = '—';
    sinceEl.textContent = 'Not enough history';
    return;
  }

  const pos = p.gain > 0;
  const neg = p.gain < 0;
  const tone = pos ? 'text-success' : (neg ? 'text-danger' : '');
  gainEl.textContent = fmtSigned(p.gain);
  pctEl.textContent = (pos ? '+' : '') + fmtPct(p.gain_pct);
  if (tone) {
    gainEl.classList.add(tone);
    pctEl.classList.add(tone);
  }
  sinceEl.textContent = 'since ' + fmtIsoDate(p.start_date);
  if (p.partial) {
    sinceEl.textContent += ' · closest snapshot';
    sinceEl.classList.add('is-partial');
  }
  let title = fmt(p.start_value) + ' on ' + fmtIsoDate(p.start_date);
  if (p.net_flow) {
    const direction = p.net_flow > 0 ? 'deposits' : 'withdrawals';
    title += '. Excludes ' + fmt(Math.abs(p.net_flow)) + ' of net ' + direction;
  }
  gainEl.title = title;
}

async function loadPeriodReturns() {
  try {
    const data = await apiFetch('/api/portfolio/returns');
    for (const period of data.periods || []) renderPeriod(period);
  } catch (err) {
    document.querySelectorAll('.period-since').forEach(el => {
      el.textContent = 'Could not load';
    });
    console.error('loadPeriodReturns failed:', err);
  }
}

async function loadSummary() {
  try {
    const data = await apiFetch('/api/portfolio/summary');

    document.getElementById('totalValue').textContent   = fmt(data.total_value);
    document.getElementById('totalCost').textContent    = fmt(data.total_cost);

    const glEl    = document.getElementById('gainLoss');
    const glPctEl = document.getElementById('gainLossPct');
    const pos     = data.gain_loss >= 0;

    glEl.textContent    = fmt(data.gain_loss);
    glEl.className      = 'card-value ' + (pos ? 'text-success' : 'text-danger');
    glPctEl.textContent = (pos ? '+' : '') + fmtPct(data.gain_loss_pct);
    glPctEl.className   = 'card-sub '   + (pos ? 'text-success' : 'text-danger');

    const catAlloc     = [...(data.category_allocation || [])].sort((a, b) => b.value - a.value);
    const ownerAlloc   = (data.owner_allocation || []).filter(a => a.owner !== 'Unassigned').sort((a, b) => b.value - a.value);
    const accountAlloc = (data.account_type_allocation || []).filter(a => a.account_type !== 'Unassigned').sort((a, b) => b.value - a.value);

    renderCategoryChart(catAlloc);
    renderCategoryTable(catAlloc);
    renderOwnerChart(ownerAlloc);
    renderAccountTypeChart(accountAlloc);
  } catch (err) {
    // Show a non-fatal error in the summary area
    const status = document.getElementById('refreshStatus');
    if (status) {
      status.textContent = `Failed to load portfolio summary: ${err.message}`;
      status.style.display = 'block';
      status.classList.add('alert-danger');
    }
    console.error('loadSummary failed:', err);
  }
}

function driftSuggestion(r) {
  if (r.action === 'Sell' && r.trades && r.trades.length) {
    const t = r.trades[0];
    const label = t.ticker || t.name || 'this holding';
    const where = [t.owner, t.account_type].filter(Boolean).join("'s ");
    return `selling ${label}${where ? ' in ' + where : ''}`;
  }
  if (r.action === 'Buy') {
    const held = (r.positions || []).find(p => p.current_value > 0);
    if (held) {
      const label = held.ticker || held.name || 'this category';
      return `buying into an account that already holds ${label}`;
    }
  }
  return r.action === 'Sell' ? 'selling' : 'buying';
}

async function loadDriftAlerts() {
  const box  = document.getElementById('driftAlerts');
  const list = document.getElementById('driftAlertsList');
  try {
    const data = await apiFetch('/api/rebalance');
    const threshold = Number(data.drift_threshold_pts);
    const title = document.getElementById('driftAlertsTitle');
    if (title && Number.isFinite(threshold)) {
      const shown = Number.isInteger(threshold) ? String(threshold) : threshold.toFixed(1);
      title.textContent = `Off target by ${shown} points or more:`;
    }
    const drifted = (data.recommendations || [])
      .filter(r => r.target_pct > 0 && (r.action === 'Buy' || r.action === 'Sell'))
      .sort((a, b) => Math.abs(b.current_pct - b.target_pct) - Math.abs(a.current_pct - a.target_pct));

    if (!drifted.length) {
      box.style.display = 'none';
      return;
    }

    list.innerHTML = drifted.map(r => {
      const diff       = r.current_pct - r.target_pct;
      const isOver     = diff > 0;
      const direction  = isOver ? 'over' : 'under';
      const suggestion = driftSuggestion(r);
      return `<p class="drift-alert-item">
        <strong>${esc(r.category)}</strong> is ${Math.abs(diff).toFixed(1)} pts ${direction} target
        (${r.current_pct.toFixed(1)}% vs ${r.target_pct.toFixed(1)}% target) — consider ${esc(suggestion)}.
      </p>`;
    }).join('');
    box.style.display = 'block';
  } catch (err) {
    // Non-fatal: leave the banner hidden rather than surface a second error box.
    box.style.display = 'none';
    console.error('loadDriftAlerts failed:', err);
  }
}

function renderAllocationChart(allocation) {
  const canvas = document.getElementById('allocationChart');
  const ctx    = canvas.getContext('2d');

  if (allocationChart) allocationChart.destroy();

  if (!allocation.length) {
    canvas.parentElement.innerHTML = '<p class="text-muted text-center">No holdings yet.</p>';
    return;
  }

  allocationChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels:   allocation.map(a => TYPE_LABELS[a.asset_type] ?? a.asset_type),
      datasets: [{
        data:            allocation.map(a => a.value),
        backgroundColor: allocation.map(a => TYPE_COLORS[a.asset_type] ?? '#94a3b8'),
        borderWidth: 2,
        borderColor: '#fff',
      }],
    },
    options: {
      responsive:          true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'right',
          labels: {
            generateLabels: (chart) => {
              return chart.data.labels.map((label, i) => ({
                text: `${label} (${allocation[i].percentage.toFixed(1)}%)`,
                fillStyle: chart.data.datasets[0].backgroundColor[i],
                strokeStyle: '#fff',
                lineWidth: 2,
                hidden: false,
                index: i,
              }));
            },
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const a = allocation[ctx.dataIndex];
              return ` ${fmt(a.value)} (${fmtPct(a.percentage)})`;
            },
          },
        },
      },
    },
  });
}

function renderAllocationTable(allocation) {
  const tbody = document.getElementById('allocationBody');
  if (!allocation.length) {
    tbody.innerHTML = '<tr><td colspan="3" class="text-center text-muted">No holdings yet.</td></tr>';
    return;
  }
  tbody.innerHTML = allocation.map(a => `
    <tr>
      <td><span class="badge badge-${a.asset_type}">${TYPE_LABELS[a.asset_type] ?? a.asset_type}</span></td>
      <td class="text-right">${fmt(a.value)}</td>
      <td class="text-right">${fmtPct(a.percentage)}</td>
    </tr>
  `).join('');
}

function renderOwnerChart(ownerAllocation) {
  const canvas = document.getElementById('ownerChart');
  const ctx    = canvas.getContext('2d');

  if (ownerChart) ownerChart.destroy();

  if (!ownerAllocation.length) {
    canvas.parentElement.innerHTML = '<p class="text-muted text-center">No holdings yet.</p>';
    document.getElementById('ownerBody').innerHTML =
      '<tr><td colspan="3" class="text-center text-muted">No holdings yet.</td></tr>';
    return;
  }

  const colors = ownerAllocation.map(a => OWNER_COLORS[a.owner] ?? '#94a3b8');

  ownerChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels:   ownerAllocation.map(a => a.owner),
      datasets: [{ data: ownerAllocation.map(a => a.value), backgroundColor: colors, borderWidth: 2, borderColor: '#fff' }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'right',
          labels: {
            generateLabels: (chart) => chart.data.labels.map((label, i) => ({
              text: `${label} (${ownerAllocation[i].percentage.toFixed(1)}%)`,
              fillStyle: colors[i], strokeStyle: '#fff', lineWidth: 2, hidden: false, index: i,
            })),
          },
        },
        tooltip: { callbacks: { label: (ctx) => ` ${fmt(ownerAllocation[ctx.dataIndex].value)} (${fmtPct(ownerAllocation[ctx.dataIndex].percentage)})` } },
      },
    },
  });

  document.getElementById('ownerBody').innerHTML = ownerAllocation.map(a => `
    <tr>
      <td>${esc(a.owner)}</td>
      <td class="text-right">${fmt(a.value)}</td>
      <td class="text-right">${fmtPct(a.percentage)}</td>
    </tr>`).join('');
}

function renderAccountTypeChart(accountTypeAllocation) {
  const canvas = document.getElementById('accountTypeChart');
  const ctx    = canvas.getContext('2d');

  if (accountTypeChart) accountTypeChart.destroy();

  if (!accountTypeAllocation.length) {
    canvas.parentElement.innerHTML = '<p class="text-muted text-center">No holdings yet.</p>';
    document.getElementById('accountTypeBody').innerHTML =
      '<tr><td colspan="3" class="text-center text-muted">No holdings yet.</td></tr>';
    return;
  }

  const colors = accountTypeAllocation.map(a => ACCOUNT_TYPE_COLORS[a.account_type] ?? '#94a3b8');

  accountTypeChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels:   accountTypeAllocation.map(a => a.account_type),
      datasets: [{ data: accountTypeAllocation.map(a => a.value), backgroundColor: colors, borderWidth: 2, borderColor: '#fff' }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'right',
          labels: {
            generateLabels: (chart) => chart.data.labels.map((label, i) => ({
              text: `${label} (${accountTypeAllocation[i].percentage.toFixed(1)}%)`,
              fillStyle: colors[i], strokeStyle: '#fff', lineWidth: 2, hidden: false, index: i,
            })),
          },
        },
        tooltip: { callbacks: { label: (ctx) => ` ${fmt(accountTypeAllocation[ctx.dataIndex].value)} (${fmtPct(accountTypeAllocation[ctx.dataIndex].percentage)})` } },
      },
    },
  });

  document.getElementById('accountTypeBody').innerHTML = accountTypeAllocation.map(a => `
    <tr>
      <td>${esc(a.account_type)}</td>
      <td class="text-right">${fmt(a.value)}</td>
      <td class="text-right">${fmtPct(a.percentage)}</td>
    </tr>`).join('');
}

function renderCategoryChart(categoryAllocation) {
  const canvas = document.getElementById('categoryChart');
  const ctx    = canvas.getContext('2d');

  if (categoryChart) categoryChart.destroy();

  if (!categoryAllocation || !categoryAllocation.length) {
    canvas.parentElement.innerHTML = '<p class="text-muted text-center">No holdings yet.</p>';
    return;
  }

  const colors = categoryAllocation.map((_, i) => CATEGORY_COLORS[i % CATEGORY_COLORS.length]);

  categoryChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels:   categoryAllocation.map(a => a.category),
      datasets: [{
        data:            categoryAllocation.map(a => a.value),
        backgroundColor: colors,
        borderWidth: 2,
        borderColor: '#fff',
      }],
    },
    options: {
      responsive:          true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'right',
          labels: {
            generateLabels: (chart) => {
              return chart.data.labels.map((label, i) => ({
                text: `${label} (${categoryAllocation[i].percentage.toFixed(1)}%)`,
                fillStyle: chart.data.datasets[0].backgroundColor[i],
                strokeStyle: '#fff',
                lineWidth: 2,
                hidden: false,
                index: i,
              }));
            },
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const a = categoryAllocation[ctx.dataIndex];
              return ` ${fmt(a.value)} (${fmtPct(a.percentage)})`;
            },
          },
        },
      },
    },
  });
}

function renderCategoryTable(categoryAllocation) {
  const tbody = document.getElementById('categoryBody');
  const tfoot = document.getElementById('categoryFoot');
  if (!categoryAllocation || !categoryAllocation.length) {
    tbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No holdings yet.</td></tr>';
    tfoot.innerHTML = '';
    return;
  }
  tbody.innerHTML = categoryAllocation.map(a => `
    <tr>
      <td>${esc(a.category)}</td>
      <td class="text-right">${a.positions}</td>
      <td class="text-right">${fmt(a.value)}</td>
      <td class="text-right">${fmtPct(a.percentage)}</td>
    </tr>
  `).join('');

  const totalPositions = categoryAllocation.reduce((s, a) => s + a.positions, 0);
  const totalValue     = categoryAllocation.reduce((s, a) => s + a.value, 0);
  const totalPct       = categoryAllocation.reduce((s, a) => s + a.percentage, 0);
  tfoot.innerHTML = `
    <tr style="font-weight:600;border-top:2px solid var(--border)">
      <td>Total</td>
      <td class="text-right">${totalPositions}</td>
      <td class="text-right">${fmt(totalValue)}</td>
      <td class="text-right">${fmtPct(totalPct)}</td>
    </tr>`;
}

let holdingsGroups = [];
let sortCol = 'current_value';
let sortDir = -1;  // 1 = asc, -1 = desc

async function loadHoldings() {
  const tbody = document.getElementById('holdingsBody');
  try {
    const holdings = await apiFetch('/api/holdings');

    if (!holdings.length) {
      tbody.innerHTML = `<tr><td colspan="10" class="text-center text-muted" style="padding:2rem">
        No holdings yet. <a href="/holdings">Add your first holding.</a></td></tr>`;
      return;
    }

    // Group by ticker (blank ticker = its own row keyed by id)
    const groups = {};
    for (const h of holdings) {
      const key = h.ticker || `__no_ticker_${h.id}`;
      if (!groups[key]) {
        groups[key] = { ticker: h.ticker, name: h.name, asset_type: h.asset_type,
                        category: h.category, shares: 0, cost_basis: 0, current_value: 0 };
      }
      groups[key].shares        += h.shares;
      groups[key].cost_basis    += h.cost_basis;
      groups[key].current_value += h.current_value;
    }

    // Pre-compute derived sort fields
    holdingsGroups = Object.values(groups).map(g => ({
      ...g,
      gain:    g.current_value - g.cost_basis,
      gainPct: g.cost_basis > 0 ? (g.current_value - g.cost_basis) / g.cost_basis * 100 : 0,
      pps:     g.shares > 0 ? g.current_value / g.shares : 0,
    }));

    renderHoldingsTable();
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="10" class="text-center text-danger">Failed to load holdings: ${esc(err.message)}</td></tr>`;
    console.error('loadHoldings failed:', err);
  }
}

function sortHoldings(col) {
  sortDir = col === sortCol ? -sortDir : 1;
  sortCol = col;
  renderHoldingsTable();
}

function renderHoldingsTable() {
  const tbody = document.getElementById('holdingsBody');

  // Hide sold residuals after cent rounding (e.g. SPAB at -0.01000000003 → -$0.01).
  // Raw abs(v) > 0.01 still lets those float-noise values through.
  const isSignificant = v => Math.abs(Math.round(Number(v) * 100) / 100) > 0.01;
  const sorted = [...holdingsGroups].filter(g => isSignificant(g.current_value)).sort((a, b) => {
    const av = a[sortCol] ?? '';
    const bv = b[sortCol] ?? '';
    if (typeof av === 'string') return av.localeCompare(bv) * sortDir;
    return (av - bv) * sortDir;
  });

  // Update sort indicators
  document.querySelectorAll('.sort-indicator').forEach(el => {
    const col = el.dataset.col;
    el.textContent = col === sortCol ? (sortDir === 1 ? ' ↑' : ' ↓') : '';
  });

  tbody.innerHTML = sorted.map(g => {
    const cls = g.gain >= 0 ? 'text-success' : 'text-danger';
    return `
    <tr>
      <td><strong>${esc(g.ticker) || '—'}</strong></td>
      <td>${esc(g.name)}</td>
      <td><span class="badge badge-${g.asset_type}">${TYPE_LABELS[g.asset_type] ?? g.asset_type}</span></td>
      <td>${esc(g.category) || '—'}</td>
      <td class="text-right">${g.shares > 0 ? g.shares.toFixed(4) : '—'}</td>
      <td class="text-right">${g.pps > 0 ? fmt(g.pps) : '—'}</td>
      <td class="text-right">${fmt(g.cost_basis)}</td>
      <td class="text-right">${fmt(g.current_value)}</td>
      <td class="text-right ${cls}">${fmt(g.gain)}</td>
      <td class="text-right ${cls}">${(g.gain >= 0 ? '+' : '')}${fmtPct(g.gainPct)}</td>
    </tr>`;
  }).join('');
}

function updateTimestamp(when) {
  const d = when instanceof Date ? when : new Date();
  document.getElementById('lastUpdated').textContent =
    'As of ' + d.toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short', timeZone: document.querySelector('meta[name="server-timezone"]').content });
}

let refreshInFlight = false;

async function refreshPrices(opts = {}) {
  const silent = !!opts.silent;
  if (refreshInFlight) return;
  refreshInFlight = true;

  const btn    = document.getElementById('refreshBtn');
  const status = document.getElementById('refreshStatus');

  if (btn) {
    btn.disabled    = true;
    btn.textContent = 'Refreshing…';
  }
  if (!silent && status) {
    status.style.display = 'none';
    status.className     = 'alert';
  }
  paintRefreshStatus();

  try {
    const data = await apiFetch('/api/holdings/refresh-prices', { method: 'POST' });

    const parts = [];
    if (data.updated.length) parts.push(`Updated ${data.updated.length} holding(s).`);
    if (data.skipped.length) parts.push(`Skipped (no price): ${data.skipped.join(', ')}.`);
    if (data.errors.length)  parts.push(`Errors: ${data.errors.map(e => `${e.ticker} — ${e.error}`).join('; ')}.`);

    if (status && (!silent || data.errors.length)) {
      status.textContent   = parts.join('  ') || 'No tickered holdings to update.';
      status.style.display = 'block';
      status.className     = 'alert';
      status.classList.add(data.errors.length ? 'alert-danger' : 'alert-success');
    }

    lastRefreshAt = new Date();
    updateTimestamp(lastRefreshAt);
    loadSummary();
    loadPeriodReturns();
    loadHoldings();
    loadDriftAlerts();
  } catch (err) {
    if (status) {
      status.textContent   = `Request failed: ${err.message}`;
      status.style.display = 'block';
      status.className     = 'alert alert-danger';
    }
  } finally {
    refreshInFlight = false;
    if (btn) {
      btn.disabled    = false;
      btn.textContent = 'Refresh Prices';
    }
    paintRefreshStatus();
  }
}

const DEFAULT_REFRESH_MINUTES = 15;

let currentRefreshMinutes = DEFAULT_REFRESH_MINUTES;
let lastPositiveMinutes = DEFAULT_REFRESH_MINUTES;
let intervalSaveTimer = null;
let priceRefreshTimer = null;
let countdownTimer = null;
let nextRefreshAt = 0;
let lastRefreshAt = null;

function formatCountdown(ms) {
  const totalSec = Math.max(0, Math.ceil(ms / 1000));
  const m = Math.floor(totalSec / 60);
  const s = String(totalSec % 60).padStart(2, '0');
  return `${m}:${s}`;
}

function paintRefreshStatus() {
  const status = document.getElementById('refreshIntervalStatus');
  if (!status) return;
  if (currentRefreshMinutes <= 0) {
    status.textContent = 'off';
    return;
  }
  if (refreshInFlight) {
    status.textContent = 'refreshing prices…';
    return;
  }
  const every = currentRefreshMinutes === 1 ? 'every 1 min' : `every ${currentRefreshMinutes} min`;
  if (nextRefreshAt) {
    status.textContent = `${every} · next ${formatCountdown(nextRefreshAt - Date.now())}`;
  } else {
    status.textContent = every;
  }
}

function stopPriceRefreshTimer() {
  if (priceRefreshTimer) {
    clearTimeout(priceRefreshTimer);
    priceRefreshTimer = null;
  }
  if (countdownTimer) {
    clearInterval(countdownTimer);
    countdownTimer = null;
  }
  nextRefreshAt = 0;
}

function schedulePriceRefresh(minutes) {
  stopPriceRefreshTimer();
  if (minutes <= 0) {
    paintRefreshStatus();
    return;
  }
  nextRefreshAt = Date.now() + minutes * 60 * 1000;
  priceRefreshTimer = setTimeout(async () => {
    await refreshPrices({ silent: true });
    if (currentRefreshMinutes > 0) schedulePriceRefresh(currentRefreshMinutes);
  }, minutes * 60 * 1000);
  countdownTimer = setInterval(paintRefreshStatus, 1000);
  paintRefreshStatus();
}

function applyRefreshWidget(minutes) {
  const input = document.getElementById('refreshIntervalInput');
  const offBtn = document.getElementById('refreshOffBtn');
  const widget = document.getElementById('autoRefreshWidget');
  if (!input || !offBtn || !widget) return;

  currentRefreshMinutes = minutes;
  if (minutes > 0) lastPositiveMinutes = minutes;

  input.value = String(minutes);
  widget.classList.toggle('is-off', minutes <= 0);
  offBtn.textContent = minutes <= 0 ? 'On' : 'Off';
  offBtn.title = minutes <= 0
    ? `Turn auto-refresh on (${lastPositiveMinutes} min)`
    : 'Turn auto-refresh off';

  schedulePriceRefresh(minutes);
}

async function loadRefreshSetting() {
  try {
    const data = await apiFetch('/api/settings');
    const minutes = parseInt(data.price_refresh_minutes, 10);
    applyRefreshWidget(Number.isFinite(minutes) ? minutes : DEFAULT_REFRESH_MINUTES);
  } catch (err) {
    applyRefreshWidget(DEFAULT_REFRESH_MINUTES);
    console.error('loadRefreshSetting failed:', err);
  }
}

async function saveRefreshInterval(minutes) {
  const status = document.getElementById('refreshIntervalStatus');
  applyRefreshWidget(minutes);
  if (status) status.textContent = 'saving…';
  try {
    await apiFetch('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ price_refresh_minutes: String(minutes) }),
    });
    paintRefreshStatus();
  } catch (err) {
    if (status) status.textContent = err.message || 'Save failed';
    console.error('saveRefreshInterval failed:', err);
  }
}

function queueRefreshIntervalSave(raw) {
  const minutes = parseInt(raw, 10);
  if (!Number.isFinite(minutes) || minutes < 0 || minutes > 1440) return;
  if (intervalSaveTimer) clearTimeout(intervalSaveTimer);
  intervalSaveTimer = setTimeout(() => saveRefreshInterval(minutes), 400);
}

function initRefreshWidget() {
  const input = document.getElementById('refreshIntervalInput');
  const offBtn = document.getElementById('refreshOffBtn');
  if (!input || !offBtn) return;

  input.addEventListener('input', () => queueRefreshIntervalSave(input.value));
  input.addEventListener('change', () => {
    const minutes = parseInt(input.value, 10);
    if (!Number.isFinite(minutes) || minutes < 0 || minutes > 1440) {
      applyRefreshWidget(currentRefreshMinutes);
      return;
    }
    if (intervalSaveTimer) clearTimeout(intervalSaveTimer);
    saveRefreshInterval(minutes);
  });
  offBtn.addEventListener('click', () => {
    if (intervalSaveTimer) clearTimeout(intervalSaveTimer);
    if (currentRefreshMinutes > 0) {
      saveRefreshInterval(0);
    } else {
      saveRefreshInterval(lastPositiveMinutes || DEFAULT_REFRESH_MINUTES);
    }
  });
}

document.addEventListener('DOMContentLoaded', () => {
  updateTimestamp();
  initRefreshWidget();
  loadRefreshSetting();
  loadSummary();
  loadPeriodReturns();
  loadHoldings();
  loadDriftAlerts();
});
