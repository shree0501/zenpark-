const $ = id => document.getElementById(id);
let lots = [], cur = null, es = null;

async function api(path, opts) {
  const res = await fetch('/api' + path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'Request failed');
  return data;
}
const money = n => '₹' + Number(n).toFixed(2);

// ---------- lots ----------
async function loadLots() {
  lots = await api('/lots');
  $('lots').innerHTML = lots.map(l => {
    const cls = l.free_now === 0 ? 'none' : l.free_now < l.capacity * 0.15 ? 'low' : '';
    return `<div class="lot ${l.id === cur ? 'sel' : ''}" onclick="selectLot(${l.id})">
      <b>${l.name}</b><span class="free ${cls}">${l.free_now}</span> <small>/ ${l.capacity} free</small><br>
      <small>${money(l.price_per_hour)}/hr now · ${l.owner}</small></div>`;
  }).join('');
  if (cur === null && lots.length) selectLot(lots[0].id);
}

function selectLot(id) {
  cur = id;
  loadLots();
  loadForecast();
  connectCctv();
  getQuote();
}

// ---------- CCTV (Server-Sent Events) ----------
function connectCctv() {
  if (es) es.close();
  es = new EventSource(`/api/cctv/${cur}/stream`);
  es.onmessage = e => drawFeed(JSON.parse(e.data));
}

function drawFeed(f) {
  const cols = 10, w = 56, h = 62, gap = 6, top = 34;
  const rows = Math.ceil(f.total / cols);
  const c = $('cctv'), ctx = c.getContext('2d');
  c.width = 20 + cols * (w + gap);
  c.height = top + rows * (h + gap) + 10;
  ctx.fillStyle = '#14181d'; ctx.fillRect(0, 0, c.width, c.height);
  const occ = new Set(f.occupied), res = new Set(f.reserved);
  for (let i = 0; i < f.total; i++) {
    const n = i + 1, x = 14 + (i % cols) * (w + gap), y = top + Math.floor(i / cols) * (h + gap);
    ctx.strokeStyle = '#2ecc71'; ctx.lineWidth = 2; ctx.strokeRect(x, y, w, h);
    if (occ.has(n)) { ctx.fillStyle = '#c0392b'; ctx.fillRect(x + 8, y + 8, w - 16, h - 16);
                      ctx.fillStyle = '#e7d4d1'; ctx.fillRect(x + 12, y + 14, w - 24, 12); }
    else if (res.has(n)) { ctx.strokeStyle = '#f1c40f'; ctx.setLineDash([5, 4]); ctx.strokeRect(x + 3, y + 3, w - 6, h - 6); ctx.setLineDash([]); }
    ctx.fillStyle = '#8b97a5'; ctx.font = '10px monospace'; ctx.fillText(n, x + 3, y + h - 3);
  }
  ctx.fillStyle = '#ff4d4d'; ctx.font = 'bold 13px monospace';
  ctx.fillText(`● LIVE  CAM-${f.lot_id}  ${new Date(f.ts).toLocaleTimeString()}`, 14, 20);
  $('camInfo').textContent = `${f.free} free of ${f.total} · source: ${f.source}`;
}

// ---------- forecast ----------
async function loadForecast() {
  const d = await api(`/lots/${cur}/predict?hours=12`);
  $('forecast').innerHTML = d.forecast.map(r => {
    const pct = Math.round(r.occupancy * 100);
    return `<div class="bar" style="height:${Math.max(pct, 2)}%;opacity:${0.45 + r.occupancy * 0.55}" title="${r.predicted_free} spots free">
      <em>${r.predicted_free}</em><span>${r.local_hour}h</span></div>`;
  }).join('');
  $('quietest').textContent = `Bars show predicted occupancy; numbers are free spots. Quietest hour: ${d.quietest.local_hour}:00 (≈${d.quietest.predicted_free} free).`;
}

// ---------- booking ----------
function initForm() {
  $('hours').innerHTML = [1, 2, 3, 4, 6, 8, 12, 24].map(h => `<option value="${h}">${h} hour${h > 1 ? 's' : ''}</option>`).join('');
  const d = new Date(Date.now() + 3600e3); d.setMinutes(0, 0, 0);
  const pad = n => String(n).padStart(2, '0');
  $('start').value = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
  $('start').onchange = $('hours').onchange = getQuote;
  $('bookBtn').onclick = book;
  $('user').onchange = loadBookings;
}

const startISO = () => new Date($('start').value).toISOString();

async function getQuote() {
  if (cur === null || !$('start').value) return;
  try {
    const q = await api(`/lots/${cur}/quote?start=${encodeURIComponent(startISO())}&hours=${$('hours').value}`);
    const avg = q.breakdown.reduce((s, b) => s + b.multiplier, 0) / q.breakdown.length;
    $('quote').innerHTML = `<b>${money(q.total)}</b> total · average demand multiplier ×${avg.toFixed(2)}`;
  } catch (e) { $('quote').textContent = e.message; }
}

async function book() {
  const msg = $('msg');
  try {
    const b = await api('/bookings', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lot_id: cur, user: $('user').value.trim(), start: startISO(), hours: Number($('hours').value) }) });
    msg.className = 'ok'; msg.textContent = `Booked spot #${b.spot} at ${b.lot} for ${money(b.price)}`;
    loadBookings(); loadNetwork(); loadLots();
  } catch (e) { msg.className = 'err'; msg.textContent = e.message; }
}

async function loadBookings() {
  const user = $('user').value.trim();
  if (!user) return;
  const rows = await api('/bookings?user=' + encodeURIComponent(user));
  $('bookings').innerHTML = rows.length ? rows.map(b => `<div class="row"><span>#${b.id} ${b.lot} · spot ${b.spot}<br>
    <small>${new Date(b.start).toLocaleString()} · ${money(b.price)} · ${b.status}</small></span>
    ${b.status === 'CONFIRMED' ? `<button class="small" onclick="cancelBooking(${b.id})">Cancel</button>` : ''}</div>`).join('')
    : 'No bookings yet.';
}

async function cancelBooking(id) {
  try {
    const r = await api(`/bookings/${id}?user=${encodeURIComponent($('user').value.trim())}`, { method: 'DELETE' });
    $('msg').className = 'ok'; $('msg').textContent = `Cancelled. Refund: ${money(r.refund)}`;
    loadBookings(); loadNetwork();
  } catch (e) { $('msg').className = 'err'; $('msg').textContent = e.message; }
}

// ---------- network ----------
async function loadNetwork() {
  const [v, owners, chain] = await Promise.all([api('/network/verify'), api('/network/owners'), api('/network/chain?limit=5')]);
  $('chainStatus').textContent = v.valid ? `✅ Ledger verified · ${v.blocks} blocks` : `❌ Ledger broken at block ${v.broken_at}`;
  $('owners').innerHTML = owners.map(o => `<div class="row"><span>${o.owner} <small>(${o.lots} lots)</small></span><span>${money(o.earnings)}</span></div>`).join('');
  $('blocks').innerHTML = chain.map(b => `<div>#${b.idx} ${b.kind} · ${b.hash.slice(0, 16)}… ← ${b.prev_hash.slice(0, 8)}…</div>`).join('');
}

initForm();
loadLots().then(() => { loadBookings(); loadNetwork(); });
setInterval(loadLots, 5000);
setInterval(loadNetwork, 15000);
