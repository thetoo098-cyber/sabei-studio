import { apiRequest, showToast } from '../api.js';
import { STATUS_MY, escHtml, fmtNum, statusBadgeClass } from '../i18n.js';

const WEEKDAY_HEADERS = ['တနင်္လာ', 'အင်္ဂါ', 'ဗုဒ္ဓဟူး', 'ကြာသပတေး', 'သောကြာ', 'စနေ', 'တနင်္ဂနွေ'];

export async function renderCalendarView(container, ctx, params = {}) {
  const now = new Date();
  let year = Number(params.year) || now.getFullYear();
  let month = Number(params.month) || (now.getMonth() + 1);
  let filterPlatform = params.platform || 'all';
  let filterStatus = params.status || 'all';

  async function loadAndDraw() {
    const data = await apiRequest(`/api/calendar?year=${year}&month=${month}&platform=${filterPlatform}&status=${filterStatus}`);
    const entries = data.entries || [];
    const byDay = {};
    entries.forEach((e) => {
      const d = e.entry_date;
      if (!byDay[d]) byDay[d] = [];
      byDay[d].push(e);
    });
    const todayStr = new Date().toISOString().slice(0, 10);
    const ns = ctx.user.numeral_style || 'arabic';

    const cells = [];
    for (let i = 0; i < data.first_weekday; i++) cells.push('<div class="cal-cell" style="opacity:0.35"></div>');
    for (let day = 1; day <= data.days_in_month; day++) {
      const dStr = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
      const dayItems = byDay[dStr] || [];
      cells.push(`
        <div class="cal-cell ${dStr === todayStr ? 'today' : ''}" data-date="${dStr}">
          <div class="cal-day-num">
            <span>${fmtNum(day, ns)}</span>
            <button class="btn-add-day" data-date="${dStr}" title="ဤရက်တွင် ပို့စ်အသစ်ထည့်ရန်" style="border:none;background:transparent;cursor:pointer;color:var(--bg-brand);font-weight:700">+</button>
          </div>
          ${dayItems.map((it) => `
            <div class="cal-pill ${it.platform === 'tiktok' ? 'tiktok' : ''}" draggable="true" data-entry-id="${escHtml(it.id)}" data-draft-id="${escHtml(it.draft_id || '')}" title="${escHtml(it.title || '')}">
              ${it.platform === 'tiktok' ? '🎬' : '📘'} ${escHtml(it.entry_time)} ${escHtml((it.title || 'မူကြမ်း').slice(0, 18))}
            </div>
          `).join('')}
        </div>
      `);
    }

    container.innerHTML = `
      <div class="card-header">
        <div>
          <h1>လစဉ် အကြောင်းအရာ ပြက္ခဒိန်</h1>
          <p class="muted small" style="margin:0">ပုံမှန်ရည်မှန်းချက် — တစ်ပတ်လျှင် အရည်အသွေးမီ ပို့စ် ${fmtNum(data.weekly_post_target, ns)} ခု (နားရက်များ ထားနိုင်ပါသည်)</p>
        </div>
        <div class="btn-row">
          <button class="btn btn-sm" id="cal-prev">◀ ယခင်လ</button>
          <strong>${ns === 'burmese' ? fmtNum(String(year), ns) : String(year)} - ${fmtNum(String(month).padStart(2, '0'), ns)}</strong>
          <button class="btn btn-sm" id="cal-next">နောက်လ ▶</button>
          <button class="btn btn-sm" id="cal-today">ယနေ့</button>
          <button class="btn btn-sm btn-primary" id="cal-optimize">⚡ တစ်ပတ်စာ အကောင်းဆုံး စီစဉ်ပေးပါ</button>
        </div>
      </div>

      <div class="card" style="padding:0.75rem 1rem">
        <div class="btn-row">
          <label class="small">ပလက်ဖောင်း:</label>
          <select id="cal-plat" style="width:auto;min-height:36px">
            <option value="all" ${filterPlatform === 'all' ? 'selected' : ''}>အားလုံး</option>
            <option value="facebook" ${filterPlatform === 'facebook' ? 'selected' : ''}>Facebook</option>
            <option value="tiktok" ${filterPlatform === 'tiktok' ? 'selected' : ''}>TikTok</option>
          </select>
          <label class="small">အခြေအနေ:</label>
          <select id="cal-stat" style="width:auto;min-height:36px">
            <option value="all" ${filterStatus === 'all' ? 'selected' : ''}>အားလုံး</option>
            ${Object.entries(STATUS_MY).map(([k, v]) => `<option value="${k}" ${filterStatus === k ? 'selected' : ''}>${escHtml(v)}</option>`).join('')}
          </select>
          <span class="small muted">💡 ကွန်ပျူတာတွင် ပို့စ်ကတ်ကို ဆွဲရွှေ့ (Drag & Drop) နိုင်ပြီး အောက်ပါစာရင်းမှလည်း ရက်ပြောင်းနိုင်ပါသည်။</span>
        </div>
      </div>

      <div id="cal-opt-result"></div>

      <!-- Desktop Monthly Grid -->
      <div class="cal-grid" style="margin-bottom:0.35rem">${WEEKDAY_HEADERS.map((w) => `<div class="cal-day-header">${w}</div>`).join('')}</div>
      <div class="cal-grid" style="margin-bottom:1.25rem">${cells.join('')}</div>

      <!-- Accessible Agenda List (Works cleanly on mobile & keyboard!) -->
      <div class="card">
        <h3>ဤလအတွက် အစီအစဉ်စာရင်း (${fmtNum(entries.length, ns)} ခု)</h3>
        ${entries.length ? entries.map((e) => `
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.6rem;padding:0.65rem 0;border-bottom:1px solid var(--border-subtle)">
            <div>
              <strong>${escHtml(e.title || 'မူကြမ်း')}</strong>
              <div class="small muted">📅 ${escHtml(e.entry_date)} · ⏰ ${escHtml(e.entry_time)} MMT · ${escHtml(e.platform.toUpperCase())} · <span class="badge ${statusBadgeClass(e.status)}">${escHtml(STATUS_MY[e.status] || e.status)}</span></div>
            </div>
            <div class="btn-row">
              <input type="date" class="cal-move-date" data-eid="${escHtml(e.id)}" value="${escHtml(e.entry_date)}" style="width:auto;min-height:34px" aria-label="ရက်စွဲပြောင်းရန်" />
              <button class="btn btn-sm btn-primary btn-open-cal-draft" data-did="${escHtml(e.draft_id || '')}">ဖွင့်ရန်</button>
              <button class="btn btn-sm btn-dup-cal-draft" data-did="${escHtml(e.draft_id || '')}" data-date="${escHtml(e.entry_date)}">မိတ္တူပွား</button>
            </div>
          </div>
        `).join('') : '<div class="empty-state small">ဤလအတွက် စီစဉ်ထားသော ပို့စ် မရှိသေးပါ။</div>'}
      </div>
    `;

    container.querySelector('#cal-prev').addEventListener('click', () => {
      month -= 1; if (month < 1) { month = 12; year -= 1; } loadAndDraw();
    });
    container.querySelector('#cal-next').addEventListener('click', () => {
      month += 1; if (month > 12) { month = 1; year += 1; } loadAndDraw();
    });
    container.querySelector('#cal-today').addEventListener('click', () => {
      const n = new Date(); year = n.getFullYear(); month = n.getMonth() + 1; loadAndDraw();
    });
    container.querySelector('#cal-plat').addEventListener('change', (ev) => { filterPlatform = ev.target.value; loadAndDraw(); });
    container.querySelector('#cal-stat').addEventListener('change', (ev) => { filterStatus = ev.target.value; loadAndDraw(); });

    container.querySelectorAll('.btn-add-day').forEach((b) => {
      b.addEventListener('click', async () => {
        const res = await apiRequest('/api/content/drafts', {
          method: 'POST',
          body: { title: `${b.dataset.date} ပို့စ်အသစ်`, platform: 'facebook', planned_date: b.dataset.date, planned_time: '19:00' },
        });
        ctx.navigate('content', { tab: 'editor', id: res.draft.id });
      });
    });

    container.querySelectorAll('.cal-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        if (pill.dataset.draftId) ctx.navigate('content', { tab: 'editor', id: pill.dataset.draftId });
      });
      pill.addEventListener('dragstart', (ev) => {
        ev.dataTransfer.setData('text/plain', pill.dataset.entryId);
      });
    });
    container.querySelectorAll('.cal-cell[data-date]').forEach((cell) => {
      cell.addEventListener('dragover', (ev) => { ev.preventDefault(); cell.classList.add('drag-over'); });
      cell.addEventListener('dragleave', () => cell.classList.remove('drag-over'));
      cell.addEventListener('drop', async (ev) => {
        ev.preventDefault();
        cell.classList.remove('drag-over');
        const eid = ev.dataTransfer.getData('text/plain');
        if (!eid) return;
        await apiRequest(`/api/calendar/${eid}/reschedule`, { method: 'PATCH', body: { new_date: cell.dataset.date } });
        showToast(`${cell.dataset.date} သို့ ရက်ပြောင်းပြီးပါပြီ။`);
        loadAndDraw();
      });
    });

    container.querySelectorAll('.cal-move-date').forEach((inp) => {
      inp.addEventListener('change', async () => {
        await apiRequest(`/api/calendar/${inp.dataset.eid}/reschedule`, { method: 'PATCH', body: { new_date: inp.value } });
        showToast(`${inp.value} သို့ ရက်ပြောင်းပြီးပါပြီ။`);
        loadAndDraw();
      });
    });
    container.querySelectorAll('.btn-open-cal-draft').forEach((b) => {
      b.addEventListener('click', () => { if (b.dataset.did) ctx.navigate('content', { tab: 'editor', id: b.dataset.did }); });
    });
    container.querySelectorAll('.btn-dup-cal-draft').forEach((b) => {
      b.addEventListener('click', async () => {
        if (!b.dataset.did) return;
        await apiRequest(`/api/calendar/duplicate/${b.dataset.did}`, { method: 'POST', body: { target_date: b.dataset.date } });
        showToast('မူကြမ်းမိတ္တူ ပွားပြီးပါပြီ။');
        loadAndDraw();
      });
    });

    container.querySelector('#cal-optimize').addEventListener('click', async () => {
      const startDate = new Date().toISOString().slice(0, 10);
      const opt = await apiRequest('/api/calendar/optimize', {
        method: 'POST',
        body: { start_date: startDate, weekly_time_budget_minutes: 180, weekly_post_target: data.weekly_post_target },
      });
      container.querySelector('#cal-opt-result').innerHTML = `
        <div class="card card-highlight">
          <h3>⚡ အကောင်းဆုံး တစ်ပတ်စာ အကြံပြုအစီအစဉ် (${escHtml(opt.solver)})</h3>
          <p class="small muted">${escHtml(opt.note_my)}</p>
          ${opt.proposals.length ? opt.proposals.map((p) => `
            <div class="small" style="padding:0.35rem 0">📅 <strong>${escHtml(p.proposed_date)}</strong> (${escHtml(p.proposed_time)} MMT) — ${escHtml(p.title)} [${escHtml(p.platform.toUpperCase())}, ${p.effort_minutes} မိနစ်]</div>
          `).join('') : '<p class="small muted">အတည်ပြုပြီး (သို့မဟုတ်) ဥပဒေစိစစ်ပြီး မူကြမ်းများ ရှိမှသာ အလိုအလျောက် ရွေးချယ်စီစဉ်ပေးနိုင်ပါသည်။</p>'}
          ${opt.excluded_unverified_legal.length ? `<div class="alert alert-warning small" style="margin-top:0.5rem">ဥပဒေစိစစ်မှု မပြီးသေးသော မူကြမ်း ${opt.excluded_unverified_legal.length} ခုကို ဘေးကင်းရေးအရ ချန်လှပ်ထားပါသည်။</div>` : ''}
        </div>
      `;
    });
  }

  await loadAndDraw();
}
