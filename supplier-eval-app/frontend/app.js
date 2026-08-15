const API = '';
let currentSupplier = null;
let currentSource = 'seed'; // 'seed' | 'upload'
let charts = {};
const CHARTS_AVAILABLE = typeof Chart !== 'undefined';

if (!CHARTS_AVAILABLE) {
  console.error(
    'Chart.js failed to load from every configured source (see CHART_JS_SOURCES in index.html). ' +
    'Scorecards and reports will still work, but the trend charts will be hidden. ' +
    'This is almost always a blocked/offline network — see README "Charts not loading".'
  );
}

// API path helpers so the rest of the UI logic doesn't care which dataset is active
function apiPaths(source) {
  if (source === 'upload') {
    return {
      suppliers: `${API}/api/upload/suppliers`,
      compare: `${API}/api/upload/suppliers/compare`,
      metrics: (s) => `${API}/api/upload/suppliers/${encodeURIComponent(s)}/metrics`,
      orders: (s) => `${API}/api/upload/orders?supplier=${encodeURIComponent(s)}`,
      reportGenerate: `${API}/api/upload/report/generate`,
      reportPdf: `${API}/api/upload/report/pdf`,
    };
  }
  return {
    suppliers: `${API}/api/suppliers`,
    compare: `${API}/api/suppliers/compare`,
    metrics: (s) => `${API}/api/suppliers/${encodeURIComponent(s)}/metrics`,
    orders: (s) => `${API}/api/orders?supplier=${encodeURIComponent(s)}`,
    reportGenerate: `${API}/api/report/generate`,
    reportPdf: `${API}/api/report/pdf`,
  };
}

async function fetchJSON(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed: ${res.status}`);
  }
  return res.json();
}

async function loadSuppliers() {
  const suppliers = await fetchJSON(`${API}/api/suppliers`);
  const compare = await fetchJSON(`${API}/api/suppliers/compare`);
  const riskBySupplier = {};
  compare.forEach(c => riskBySupplier[c.supplier] = c.risk_band);

  const list = document.getElementById('supplier-list');
  list.innerHTML = '';
  suppliers.forEach(s => {
    const item = document.createElement('div');
    item.className = 'supplier-item';
    item.dataset.supplier = s.supplier;
    const band = riskBySupplier[s.supplier] || 'Medium';
    item.innerHTML = `
      <span class="risk-dot ${band}"></span>
      <span class="s-name">${s.supplier.replace(/_/g, ' ')}</span>
      <span class="s-cat">${s.item_category}</span>
    `;
    item.addEventListener('click', () => selectSupplier(s.supplier, item, 'seed'));
    list.appendChild(item);
  });

  if (suppliers.length) {
    selectSupplier(suppliers[0].supplier, list.children[0], 'seed');
  }
}

function setActiveSidebar(el) {
  document.querySelectorAll('.supplier-item').forEach(n => n.classList.remove('active'));
  if (el) el.classList.add('active');
}

async function selectSupplier(supplier, el, source = 'seed') {
  currentSupplier = supplier;
  currentSource = source;
  setActiveSidebar(el);
  document.getElementById('empty-state').style.display = 'none';
  document.getElementById('content').style.display = 'block';
  const badge = source === 'upload'
    ? '<span class="source-badge upload">Uploaded CSV</span>'
    : '<span class="source-badge">Seed dataset</span>';
  document.getElementById('supplier-heading').innerHTML = `Scorecard — ${supplier.replace(/_/g, ' ')}${badge}`;
  document.getElementById('report-output').innerHTML = '<div class="empty-state">No report generated yet for this supplier.</div>';
  document.getElementById('pdf-btn').disabled = true;

  const paths = apiPaths(source);
  const [metrics, orders] = await Promise.all([
    fetchJSON(paths.metrics(supplier)),
    fetchJSON(paths.orders(supplier)),
  ]);

  renderKPIs(metrics.summary);
  renderCharts(metrics);
  renderOrders(orders.slice(0, 40));
}

function renderKPIs(s) {
  const strip = document.getElementById('kpi-strip');
  strip.innerHTML = `
    <div class="kpi-card">
      <div class="label">On-time delivery</div>
      <div class="value">${s.on_time_delivery_pct}<span class="unit">%</span></div>
    </div>
    <div class="kpi-card">
      <div class="label">Avg delivery time</div>
      <div class="value">${s.avg_delivery_days}<span class="unit">d</span></div>
    </div>
    <div class="kpi-card">
      <div class="label">Defect rate</div>
      <div class="value">${s.defect_rate_pct}<span class="unit">%</span></div>
    </div>
    <div class="kpi-card">
      <div class="label">Compliance</div>
      <div class="value">${s.compliance_pct}<span class="unit">%</span></div>
    </div>
    <div class="kpi-card risk">
      <div class="label">Risk score (${s.risk_band})</div>
      <div class="value ${s.risk_band}">${s.risk_score}</div>
    </div>
  `;
}

function destroyChart(key) {
  if (charts[key]) { charts[key].destroy(); delete charts[key]; }
}

const pieDefaults = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { position: 'bottom', labels: { color: '#8b93a3', font: { size: 10 }, boxWidth: 10, padding: 10 } },
    tooltip: { callbacks: { label: (ctx) => `${ctx.label}: ${ctx.parsed}%` } },
  },
};

function renderCharts(metrics) { 
  if (!CHARTS_AVAILABLE) {
    ['chart-delivery', 'chart-defect', 'chart-price'].forEach(id => { 
      const canvas = document.getElementById(id);
      if (canvas && !canvas.dataset.fallbackShown) {
        canvas.dataset.fallbackShown = '1';
        canvas.insertAdjacentHTML(
          'afterend',
          '<div class="empty-state" style="padding:20px 0;">Chart.js didn\'t load (offline/blocked network) — see README "Charts not loading". KPI numbers and reports below are unaffected.</div>'
        );
        canvas.style.display = 'none';
      }
    });
    return;
  }

  destroyChart('delivery'); destroyChart('defect'); destroyChart('price');

  const s = metrics.summary;

  const dctx = document.getElementById('chart-delivery').getContext('2d');
  charts.delivery = new Chart(dctx, { 
    type: 'pie',
    data: {
      labels: ['On-time', 'Late'],
      datasets: [{
        data: [s.on_time_delivery_pct, round1(100 - s.on_time_delivery_pct)],
        backgroundColor: ['#49b3a8', '#cf5b4f'],
        borderColor: '#1c212b',
        borderWidth: 2,
      }],
    },
    options: pieDefaults,
  });

  const fctx = document.getElementById('chart-defect').getContext('2d');
  charts.defect = new Chart(fctx, {
    type: 'pie',
    data: {
      labels: ['Good units', 'Defective units'],
      datasets: [{
        data: [round1(100 - s.defect_rate_pct), s.defect_rate_pct],
        backgroundColor: ['#5b8fd4', '#cf5b4f'],
        borderColor: '#1c212b',
        borderWidth: 2,
      }],
    },
    options: pieDefaults,
  });

  const pctx = document.getElementById('chart-price').getContext('2d');
  const pricePoints = metrics.price_trend;
  const priceColors = pricePoints.map((_, i) => periodColor(i, pricePoints.length));
  charts.price = new Chart(pctx, {
    type: 'pie',
    data: {
      labels: pricePoints.map(p => p.period),
      datasets: [{
        data: pricePoints.map(p => p.avg_price),
        backgroundColor: priceColors,
        borderColor: '#1c212b',
        borderWidth: 2,
      }],
    },
    options: {
      ...pieDefaults,
      plugins: {
        ...pieDefaults.plugins,
        legend: { ...pieDefaults.plugins.legend, display: pricePoints.length <= 12 },
        tooltip: { callbacks: { label: (ctx) => `${ctx.label}: $${ctx.parsed.toFixed(2)} avg` } },
      },
    },
  });
}

// Distinct color per pie slice for charts with a variable number of periods
function periodColor(i, total) {
  const hue = Math.round((360 / Math.max(total, 1)) * i);
  return `hsl(${hue}, 55%, 55%)`;
}

function round1(n) { return Math.round(n * 10) / 10; }

function renderOrders(orders) {
  const body = document.getElementById('orders-body');
  body.innerHTML = orders.map(o => `
    <tr>
      <td>${o.po_id}</td>
      <td>${o.order_date || '—'}</td>
      <td>${o.delivery_date || '—'}</td>
      <td>${o.item_category}</td>
      <td><span class="status-pill ${o.order_status.replace(/\s+/g, '')}">${o.order_status}</span></td>
      <td>${o.quantity}</td>
      <td>$${o.negotiated_price.toFixed(2)}</td>
      <td>${o.defective_units}</td>
      <td>${o.compliance}</td>
    </tr>
  `).join('');
}

// --- Very small markdown renderer for the AI report output ---
function renderMarkdown(md) {
  const lines = md.split('\n');
  let html = '';
  let inList = false;
  for (let raw of lines) {
    const line = raw.trim();
    if (!line) { if (inList) { html += '</ul>'; inList = false; } continue; }
    if (line.startsWith('## ')) {
      if (inList) { html += '</ul>'; inList = false; }
      html += `<h2>${line.slice(3)}</h2>`;
    } else if (line.startsWith('- ') || line.startsWith('* ')) {
      if (!inList) { html += '<ul>'; inList = true; }
      html += `<li>${inlineMd(line.slice(2))}</li>`;
    } else {
      if (inList) { html += '</ul>'; inList = false; }
      html += `<p>${inlineMd(line)}</p>`;
    }
  }
  if (inList) html += '</ul>';
  return html;
}

function inlineMd(t) {
  return t
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>');
}

let lastExtraContext = '', lastTone = 'professional';

async function generateReport() {
  if (!currentSupplier) return;
  const btn = document.getElementById('generate-btn');
  const output = document.getElementById('report-output');
  const extra_context = document.getElementById('extra-context').value.trim();
  const tone = document.getElementById('tone').value;
  lastExtraContext = extra_context; lastTone = tone;

  btn.disabled = true;
  btn.innerHTML = '<span class="loading-spin"></span>Generating…';
  output.innerHTML = '<div class="empty-state">Analyzing supplier KPIs and stakeholder feedback…</div>';

  try {
    const paths = apiPaths(currentSource);
    const res = await fetchJSON(paths.reportGenerate, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ supplier: currentSupplier, extra_context, tone }),
    });
    output.innerHTML = `<span class="engine-tag">ENGINE: ${res.generated_with.toUpperCase()}</span>` + renderMarkdown(res.report_markdown);
    document.getElementById('pdf-btn').disabled = false;
  } catch (e) {
    output.innerHTML = `<div class="empty-state">Failed to generate report: ${e.message}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = 'Generate Report';
  }
}

async function downloadPDF() {
  if (!currentSupplier) return;
  const paths = apiPaths(currentSource);
  const res = await fetch(paths.reportPdf, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ supplier: currentSupplier, extra_context: lastExtraContext, tone: lastTone }),
  });
  if (!res.ok) { alert('Failed to generate PDF'); return; }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${currentSupplier}_evaluation_report.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

document.getElementById('generate-btn').addEventListener('click', generateReport);
document.getElementById('pdf-btn').addEventListener('click', downloadPDF);

// --- CSV upload: manually load a custom dataset and generate reports from it ---

function renderUploadSupplierList(suppliers) {
  const list = document.getElementById('upload-supplier-list');
  list.innerHTML = '';
  suppliers.forEach(s => {
    const item = document.createElement('div');
    item.className = 'supplier-item';
    item.dataset.supplier = s.supplier;
    item.innerHTML = `
      <span class="risk-dot Medium"></span>
      <span class="s-name">${s.supplier.replace(/_/g, ' ')}</span>
      <span class="s-cat">${s.item_category}</span>
    `;
    item.addEventListener('click', () => selectSupplier(s.supplier, item, 'upload'));
    list.appendChild(item);
  });
  document.getElementById('clear-upload-btn').style.display = suppliers.length ? 'block' : 'none';
}

async function uploadCSV() {
  const input = document.getElementById('csv-file-input');
  const status = document.getElementById('upload-status');
  const btn = document.getElementById('upload-btn');

  if (!input.files || !input.files.length) {
    status.textContent = 'Choose a .csv file first.';
    status.className = 'upload-status error';
    return;
  }

  const formData = new FormData();
  formData.append('file', input.files[0]);

  btn.disabled = true;
  btn.textContent = 'Uploading…';
  status.textContent = '';
  status.className = 'upload-status';

  try {
    const res = await fetch(`${API}/api/upload`, { method: 'POST', body: formData });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `Upload failed: ${res.status}`);

    status.textContent = `Loaded ${body.rows_loaded} rows · ${body.suppliers.length} supplier(s) from ${body.filename}`;
    status.className = 'upload-status ok';
    renderUploadSupplierList(body.suppliers);

    if (body.suppliers.length) {
      const firstEl = document.getElementById('upload-supplier-list').children[0];
      selectSupplier(body.suppliers[0].supplier, firstEl, 'upload');
    }
  } catch (e) {
    status.textContent = `Error: ${e.message}`;
    status.className = 'upload-status error';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Upload & Analyze';
  }
}

async function clearUpload() {
  await fetch(`${API}/api/upload`, { method: 'DELETE' }).catch(() => {});
  document.getElementById('upload-supplier-list').innerHTML = '';
  document.getElementById('clear-upload-btn').style.display = 'none';
  document.getElementById('upload-status').textContent = '';
  document.getElementById('csv-file-input').value = '';

  if (currentSource === 'upload') {
    currentSupplier = null;
    document.getElementById('content').style.display = 'none';
    document.getElementById('empty-state').style.display = 'block';
    document.getElementById('empty-state').textContent = 'Select a supplier from the manifest to load its scorecard.';
  }
}

document.getElementById('upload-btn').addEventListener('click', uploadCSV);
document.getElementById('clear-upload-btn').addEventListener('click', clearUpload);

loadSuppliers().catch(e => {
  document.getElementById('empty-state').textContent = `Failed to load suppliers: ${e.message}`;
});
