import { apiRequest, showToast } from '../api.js';
import { CATEGORY_MY, INTEGRATION_STATUS_MY, escHtml, fmtNum, statusBadgeClass } from '../i18n.js';

export async function renderAnalyticsView(container, ctx, params = {}) {
  const tab = params.tab || 'overview';
  container.innerHTML = `
    <div class="card-header">
      <div>
        <h1>စာရင်းအင်းနှင့် ရလဒ်များ</h1>
        <p class="muted small" style="margin:0">Facebook နှင့် TikTok ရလဒ်အစစ်များ၊ အကောင်းဆုံးတင်ချိန်၊ ဖောက်သည်မေးမြန်းမှုနှင့် အစီရင်ခံစာများ</p>
      </div>
      <div class="btn-row">
        <a class="btn btn-sm btn-primary" href="/api/reports/weekly?format=pdf" target="_blank">📄 အပတ်စဉ် PDF</a>
        <a class="btn btn-sm" href="/api/reports/monthly?format=xlsx" target="_blank">📊 လစဉ် Excel</a>
        <a class="btn btn-sm" href="/api/reports/monthly?format=csv" target="_blank">⬇ CSV</a>
      </div>
    </div>
    <div class="tabs">
      <button class="tab-btn ${tab === 'overview' ? 'active' : ''}" data-atab="overview">အကျဉ်းချုပ်နှင့် အချိန်ဇယား</button>
      <button class="tab-btn ${tab === 'import' ? 'active' : ''}" data-atab="import">ဒေတာတင်သွင်းရန် (CSV/Excel)</button>
      <button class="tab-btn ${tab === 'archive' ? 'active' : ''}" data-atab="archive">ယခင်ပို့စ် မှတ်တမ်း</button>
      <button class="tab-btn ${tab === 'outcomes' ? 'active' : ''}" data-atab="outcomes">လုပ်ငန်းရလဒ်နှင့် စမ်းသပ်မှု</button>
      <button class="tab-btn ${tab === 'stats' ? 'active' : ''}" data-atab="stats">စာရင်းအင်း ခွဲခြမ်းစိတ်ဖြာမှု</button>
    </div>
    <div id="analytics-sub"></div>
  `;
  container.querySelectorAll('[data-atab]').forEach((b) => {
    b.addEventListener('click', () => ctx.navigate('analytics', { tab: b.dataset.atab }));
  });
  const sub = container.querySelector('#analytics-sub');
  if (tab === 'overview') await renderOverview(sub, ctx);
  else if (tab === 'import') await renderImportCentre(sub, ctx);
  else if (tab === 'archive') await renderArchive(sub, ctx);
  else if (tab === 'outcomes') await renderOutcomesAndExperiments(sub, ctx);
  else if (tab === 'stats') await renderStatisticalTab(sub, ctx);
}

async function renderOverview(el, ctx) {
  const [dash, timeOpt] = await Promise.all([
    apiRequest('/api/analytics/dashboard'),
    apiRequest('/api/analytics/posting-times'),
  ]);
  const ns = ctx.user.numeral_style || 'arabic';
  const comb = dash.combined;
  const fb = dash.facebook;
  const tt = dash.tiktok;

  el.innerHTML = `
    <div class="alert alert-info small">${escHtml(dash.metric_notes_my)}</div>
    ${!dash.has_data ? `
      <div class="empty-state" style="margin-bottom:1rem">
        <h3>လူမှုကွန်ရက် ရလဒ်ဒေတာ မချိတ်ဆက်/မတင်သွင်းရသေးပါ</h3>
        <p class="small">Sabei Studio သည် မရှိသေးသော စာရင်းအင်းဂဏန်းများကို အတုဖန်တီးဖော်ပြခြင်း လုံးဝမပြုပါ။ Meta Business Suite သို့မဟုတ် TikTok Studio မှ CSV/Excel ဖိုင်တင်သွင်းနိုင်သလို စမ်းသပ်ကြည့်လိုပါက ဆက်တင်ထဲတွင် သီးသန့် Demo Mode ဖွင့်ကြည့်နိုင်ပါသည်။</p>
        <div class="btn-row" style="justify-content:center;margin-top:0.75rem">
          <button class="btn btn-primary" id="btn-go-imp">📥 CSV / Excel တင်သွင်းမည်</button>
          <button class="btn" id="btn-try-demo">🧪 Demo Mode ဖြင့် နမူနာကြည့်မည်</button>
        </div>
      </div>
    ` : `
      <div class="grid-4" style="margin-bottom:1rem">
        <div class="kpi-card"><div class="kpi-label">စုစုပေါင်း ပို့စ်မှတ်တမ်း</div><div class="kpi-value">${fmtNum(comb.post_count, ns)}</div><div class="kpi-sub">FB: ${fmtNum(fb.post_count, ns)} · TikTok: ${fmtNum(tt.post_count, ns)}</div></div>
        <div class="kpi-card"><div class="kpi-label">စုစုပေါင်း Views</div><div class="kpi-value">${comb.views_total === null ? '—' : fmtNum(comb.views_total, ns)}</div><div class="kpi-sub">Median: ${comb.views_stats.median === null ? '—' : fmtNum(comb.views_stats.median, ns)}</div></div>
        <div class="kpi-card"><div class="kpi-label">Median Eng % (Views)</div><div class="kpi-value">${comb.engagement_by_views_pct.median === null ? '—' : comb.engagement_by_views_pct.median + '%'}</div><div class="kpi-sub">Reach Eng%: ${comb.engagement_by_reach_pct.median === null ? '—' : comb.engagement_by_reach_pct.median + '%'}</div></div>
        <div class="kpi-card"><div class="kpi-label">မှတ်တမ်းတင် မေးမြန်းမှုများ</div><div class="kpi-value">${fmtNum(dash.business_outcomes.total_recorded_inquiries, ns)}</div><div class="kpi-sub">ပြီးမြောက် ဆွေးနွေးမှု: ${fmtNum(dash.business_outcomes.consultations_completed, ns)}</div></div>
      </div>
    `}

    <!-- Intelligent Posting Time Optimization (Section 33) -->
    <div class="card card-highlight">
      <div class="card-header">
        <div>
          <h3>⏰ အကောင်းဆုံး ပို့စ်တင်ချိန် ခွဲခြမ်းစိတ်ဖြာမှု (မြန်မာစံတော်ချိန် MMT)</h3>
          <p style="margin:0.25rem 0 0">${escHtml(timeOpt.explanation_my)}</p>
        </div>
        <span class="badge ${timeOpt.has_sufficient_data ? 'badge-green' : 'badge-amber'}">
          ${timeOpt.has_sufficient_data ? 'အချက်အလက် လုံလောက်သည်' : 'စမ်းသပ်အဆင့် (Experimental)'}
        </span>
      </div>
      ${timeOpt.windows && timeOpt.windows.length ? `
        <div class="table-wrap" style="margin-top:0.75rem">
          <table>
            <thead><tr><th>အချိန်အပိုင်းအခြား (MMT)</th><th>ပို့စ်အရေအတွက်</th><th>Median Views</th><th>Bayesian Score</th><th>95% ခန့်မှန်းအကွာအဝေး</th></tr></thead>
            <tbody>
              ${timeOpt.windows.map((w) => `
                <tr>
                  <td><strong>${escHtml(w.label_my)}</strong> <span class="small muted">(${escHtml(w.hour_range)})</span></td>
                  <td>${fmtNum(w.sample_size, ns)}</td>
                  <td>${w.median_views === null ? 'မရှိသေး' : fmtNum(w.median_views, ns)}</td>
                  <td>${w.shrunk_score === null ? '—' : w.shrunk_score}</td>
                  <td class="small">${w.ci_95_low !== null ? `${w.ci_95_low} – ${w.ci_95_high}` : 'နမူနာ < 3'}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      ` : ''}
    </div>

    <!-- Platform Split & Category Pareto -->
    <div class="grid-2">
      <div class="card">
        <h3>ပလက်ဖောင်းအလိုက် အခြေအနေ</h3>
        ${dash.accounts.map((a) => `
          <div style="display:flex;justify-content:space-between;align-items:center;padding:0.55rem 0;border-bottom:1px solid var(--border-subtle)">
            <div>
              <strong>${escHtml(a.account_name)}</strong> (${escHtml(a.handle)})
              <div class="small muted">နောက်ဆုံး Sync: ${escHtml(a.last_synced_at || 'မလုပ်ရသေး')}</div>
            </div>
            <span class="badge ${statusBadgeClass(a.connection_status)}">${escHtml(INTEGRATION_STATUS_MY[a.connection_status] || a.connection_status)}</span>
          </div>
        `).join('')}
      </div>
      <div class="card">
        <h3>ခေါင်းစဉ်အမျိုးအစားအလိုက် Pareto ဝေစု</h3>
        ${dash.category_pareto.length ? dash.category_pareto.map((c) => `
          <div style="margin-bottom:0.6rem">
            <div style="display:flex;justify-content:space-between" class="small">
              <span>${escHtml(CATEGORY_MY[c.category] || c.category)}</span>
              <strong>${c.share_pct}% (စုပေါင်း ${c.cumulative_pct}%)</strong>
            </div>
            <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, c.share_pct)}%"></div></div>
          </div>
        `).join('') : '<p class="muted small">အမျိုးအစားအလိုက် ရလဒ်ဒေတာ မရှိသေးပါ။</p>'}
      </div>
    </div>
  `;

  el.querySelector('#btn-go-imp')?.addEventListener('click', () => ctx.navigate('analytics', { tab: 'import' }));
  el.querySelector('#btn-try-demo')?.addEventListener('click', async () => {
    await apiRequest('/api/admin/demo-mode', { method: 'POST', body: { enabled: true } });
    showToast('သီးသန့် Demo Mode ဖွင့်ပြီးပါပြီ။');
    window.location.reload();
  });
}

async function renderImportCentre(el, ctx) {
  let previewData = null;
  el.innerHTML = `
    <div class="card">
      <h2>📥 ဒေတာတင်သွင်းရန် စင်တာ (CSV / Excel / JSON)</h2>
      <p class="muted small">Facebook သို့မဟုတ် TikTok API အတည်ပြုချက် မရသေးခင်ကတည်းက Meta Business Suite / TikTok Studio မှ Export ဖိုင်များကို တင်သွင်းအသုံးပြုနိုင်ပါသည်။ မပါသော ကော်လံများကို သုည (0) ဟု ဘယ်တော့မှ မပြောင်းပါ။</p>
      <div class="btn-row" style="margin-bottom:1rem">
        <a class="btn btn-sm" href="/api/social/import/template/facebook">⬇ Facebook CSV နမူနာဖိုင်</a>
        <a class="btn btn-sm" href="/api/social/import/template/tiktok">⬇ TikTok CSV နမူနာဖိုင်</a>
      </div>
      <div class="grid-2">
        <div class="field"><label>ပလက်ဖောင်း ရွေးပါ</label><select id="imp-plat"><option value="facebook">Facebook</option><option value="tiktok">TikTok</option></select></div>
        <div class="field"><label>ဖိုင်ရွေးပါ (.csv, .xlsx, .json)</label><input type="file" id="imp-file" accept=".csv,.xlsx,.json" /></div>
      </div>
      <button class="btn btn-primary" id="btn-imp-preview">🔍 စစ်ဆေးပြီး အကြိုကြည့်မည် (Preview)</button>
      <div id="imp-preview-area" style="margin-top:1rem"></div>
    </div>
  `;

  el.querySelector('#btn-imp-preview').addEventListener('click', async () => {
    const file = el.querySelector('#imp-file').files[0];
    if (!file) return showToast('ဖိုင်အရင်ရွေးချယ်ပါ။', true);
    const plat = el.querySelector('#imp-plat').value;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('platform', plat);
    try {
      previewData = await apiRequest('/api/social/import/preview', { method: 'POST', body: fd });
      el.querySelector('#imp-preview-area').innerHTML = `
        <div class="alert alert-info small">
          စုစုပေါင်း: <strong>${previewData.total_rows}</strong> | မှန်ကန်သော အတန်း: <strong>${previewData.valid_rows}</strong> |
          ထပ်တူကျနေသည်: <strong>${previewData.duplicate_rows}</strong> | ပျက်စီး/မပြည့်စုံ: <strong>${previewData.invalid_rows}</strong>
        </div>
        <div class="table-wrap" style="max-height:260px;overflow-y:auto;margin-bottom:0.85rem">
          <table>
            <thead><tr><th>ခေါင်းစဉ်</th><th>ရက်စွဲ</th><th>Views</th><th>Reactions</th><th>ထပ်တူ?</th></tr></thead>
            <tbody>
              ${previewData.preview.map((r) => `
                <tr>
                  <td>${escHtml(r.title.slice(0, 50))}</td>
                  <td class="small">${escHtml(r.published_at.slice(0, 10))}</td>
                  <td>${r.views === null ? 'မရှိ' : r.views}</td>
                  <td>${r.reactions_likes === null ? 'မရှိ' : r.reactions_likes}</td>
                  <td>${r.is_duplicate ? '<span class="badge badge-amber">ထပ်တူ</span>' : '<span class="badge badge-green">အသစ်</span>'}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
        <button class="btn btn-primary" id="btn-imp-commit">✅ အတည်ပြု တင်သွင်းမည် (ထပ်တူများကို ကျော်မည်)</button>
      `;
      el.querySelector('#btn-imp-commit').addEventListener('click', async () => {
        const res = await apiRequest('/api/social/import/commit', {
          method: 'POST',
          body: { platform: plat, records: previewData.normalized_records, skip_duplicates: true },
        });
        showToast(`တင်သွင်းပြီးပါပြီ — အသစ် ${res.inserted} ခု၊ ကျော်သွားသည် ${res.skipped} ခု။`);
        ctx.navigate('analytics', { tab: 'overview' });
      });
    } catch (err) {
      showToast(err.message, true);
    }
  });
}

async function renderArchive(el, ctx) {
  const res = await apiRequest('/api/social/archive');
  const posts = res.posts || [];
  const ns = ctx.user.numeral_style || 'arabic';
  el.innerHTML = `
    <div class="card">
      <div class="card-header">
        <h3>ယခင်တင်ခဲ့ဖူးသော ပို့စ်မှတ်တမ်း (${fmtNum(posts.length, ns)} ခု)</h3>
        <div class="btn-row">
          <input type="text" id="arch-q" placeholder="မြန်မာစာလုံးဖြင့် ရှာရန်..." style="width:220px;min-height:36px" />
          <button class="btn btn-sm btn-primary" id="btn-arch-add">＋ ကိုယ်တိုင် ပို့စ်မှတ်တမ်းထည့်မည်</button>
        </div>
      </div>
      <div id="arch-manual-form" style="display:none;margin-bottom:1rem;padding:1rem;background:var(--bg-surface-alt);border-radius:10px">
        <div class="grid-3">
          <div class="field"><label>ပလက်ဖောင်း</label><select id="mp-plat"><option value="facebook">Facebook</option><option value="tiktok">TikTok</option></select></div>
          <div class="field"><label>တင်ခဲ့သည့်ရက်</label><input type="date" id="mp-date" value="${new Date().toISOString().slice(0, 10)}" /></div>
          <div class="field"><label>Views (မသိလျှင် ဗလာထားပါ)</label><input type="number" id="mp-views" /></div>
        </div>
        <div class="field"><label>ခေါင်းစဉ်</label><input type="text" id="mp-title" /></div>
        <div class="field"><label>စာသားအပြည့်အစုံ</label><textarea id="mp-cap" rows="3"></textarea></div>
        <button class="btn btn-primary btn-sm" id="btn-mp-save">သိမ်းဆည်းမည်</button>
      </div>
      <div id="arch-table" class="table-wrap">
        ${posts.length ? `
          <table>
            <thead><tr><th>ပလက်ဖောင်း</th><th>ခေါင်းစဉ်</th><th>ရက်စွဲ</th><th>Views</th><th>Likes</th><th>ရင်းမြစ်</th></tr></thead>
            <tbody>
              ${posts.map((p) => `
                <tr>
                  <td><span class="badge badge-blue">${escHtml(p.platform.toUpperCase())}</span></td>
                  <td><strong>${escHtml(p.title)}</strong><div class="small muted">${escHtml((p.caption || '').slice(0, 90))}</div></td>
                  <td class="small">${escHtml((p.published_at || '').slice(0, 10))}</td>
                  <td>${p.views === null ? '—' : fmtNum(p.views, ns)}</td>
                  <td>${p.reactions_likes === null ? '—' : fmtNum(p.reactions_likes, ns)}</td>
                  <td class="small">${escHtml(p.data_provenance)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        ` : '<div class="empty-state small">ယခင်တင်ခဲ့ဖူးသော ပို့စ်မှတ်တမ်း မရှိသေးပါ။</div>'}
      </div>
    </div>
  `;
  el.querySelector('#btn-arch-add').addEventListener('click', () => {
    const f = el.querySelector('#arch-manual-form');
    f.style.display = f.style.display === 'none' ? 'block' : 'none';
  });
  el.querySelector('#btn-mp-save').addEventListener('click', async () => {
    const title = el.querySelector('#mp-title').value.trim();
    if (!title) return showToast('ခေါင်းစဉ် ထည့်ပါ။', true);
    const vRaw = el.querySelector('#mp-views').value.trim();
    await apiRequest('/api/social/archive', {
      method: 'POST',
      body: {
        platform: el.querySelector('#mp-plat').value,
        title,
        caption: el.querySelector('#mp-cap').value.trim() || title,
        published_at: el.querySelector('#mp-date').value + 'T12:30:00Z',
        views: vRaw !== '' ? Number(vRaw) : null,
      },
    });
    showToast('ယခင်ပို့စ်မှတ်တမ်း သိမ်းဆည်းပြီးပါပြီ။');
    renderArchive(el, ctx);
  });
}

async function renderOutcomesAndExperiments(el, ctx) {
  const [dash, exps] = await Promise.all([
    apiRequest('/api/analytics/dashboard'),
    apiRequest('/api/analytics/experiments'),
  ]);
  const bo = dash.business_outcomes;
  el.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <h3>💼 ဖောက်သည် မေးမြန်းမှု မှတ်တမ်းတင်ရန်</h3>
        <div class="grid-2">
          <div class="field"><label>ရက်စွဲ</label><input type="date" id="inq-date" value="${new Date().toISOString().slice(0, 10)}" /></div>
          <div class="field"><label>ပလက်ဖောင်း</label><select id="inq-plat"><option value="facebook">Facebook</option><option value="tiktok">TikTok</option><option value="phone">Phone Hotline</option></select></div>
        </div>
        <div class="grid-2">
          <div class="field"><label>မေးမြန်းမှု အမျိုးအစား</label><select id="inq-type"><option value="legal_consultation">ဥပဒေအကြံပေး</option><option value="property_consultation">အိမ်ခြံမြေ အကျိုးဆောင်</option><option value="document_verification">စာရွက်စာတမ်း စစ်ဆေးခြင်း</option></select></div>
          <div class="field"><label>အရေအတွက်</label><input type="number" id="inq-cnt" value="1" min="1" /></div>
        </div>
        <div class="field"><label>မှတ်ချက် (ဖောက်သည်ကိုယ်ရေးလျှို့ဝှက်ချက် မထည့်ပါနှင့်)</label><input type="text" id="inq-note" /></div>
        <button class="btn btn-primary btn-sm" id="btn-save-inq">မှတ်တမ်းတင်မည်</button>
        <div class="small muted" style="margin-top:0.75rem">စုစုပေါင်း မှတ်တမ်းတင် မေးမြန်းမှု: <strong>${bo.total_recorded_inquiries}</strong> · ပြီးမြောက် ဆွေးနွေးမှု: <strong>${bo.consultations_completed}</strong></div>
      </div>

      <div class="card">
        <h3>🧪 ဈေးကွက်စမ်းသပ်မှု (Marketing Experiments)</h3>
        <div class="field"><label>စမ်းသပ်မှု ခေါင်းစဉ်</label><input type="text" id="exp-title" placeholder="ဥပမာ — ညနေ ၇ နာရီ vs မနက် ၉ နာရီ တင်ချိန် နှိုင်းယှဉ်မှု" /></div>
        <div class="grid-2">
          <div class="field"><label>Variant A</label><input type="text" id="exp-a" value="ညနေ ၆-၈ နာရီ" /></div>
          <div class="field"><label>Variant B</label><input type="text" id="exp-b" value="မနက် ၈-၁၀ နာရီ" /></div>
        </div>
        <button class="btn btn-primary btn-sm" id="btn-add-exp">စမ်းသပ်မှုအသစ် စတင်မည်</button>
        <div style="margin-top:0.85rem">
          ${(exps.experiments || []).map((e) => `
            <div class="alert" style="background:var(--bg-surface-alt)">
              <strong>${escHtml(e.experiment.title_my)}</strong> <span class="badge badge-neutral">${escHtml(e.experiment.status)}</span>
              <div class="small">A (n=${e.variant_a.n}): Median ${e.variant_a.median ?? '—'} | B (n=${e.variant_b.n}): Median ${e.variant_b.median ?? '—'}</div>
              <div class="small muted">${escHtml(e.statistical_comparison.note_my)}</div>
            </div>
          `).join('') || '<p class="small muted">စမ်းသပ်မှု မရှိသေးပါ။</p>'}
        </div>
      </div>
    </div>
  `;
  el.querySelector('#btn-save-inq').addEventListener('click', async () => {
    await apiRequest('/api/analytics/outcomes/inquiries', {
      method: 'POST',
      body: {
        inquiry_date: el.querySelector('#inq-date').value,
        source_platform: el.querySelector('#inq-plat').value,
        inquiry_type: el.querySelector('#inq-type').value,
        inquiry_count: Number(el.querySelector('#inq-cnt').value || 1),
        notes_my: el.querySelector('#inq-note').value,
      },
    });
    showToast('ဖောက်သည် မေးမြန်းမှု မှတ်တမ်းတင်ပြီးပါပြီ။');
    renderOutcomesAndExperiments(el, ctx);
  });
  el.querySelector('#btn-add-exp').addEventListener('click', async () => {
    const title = el.querySelector('#exp-title').value.trim();
    if (!title) return showToast('စမ်းသပ်မှု ခေါင်းစဉ် ထည့်ပါ။', true);
    await apiRequest('/api/analytics/experiments', {
      method: 'POST',
      body: {
        title_my: title,
        research_question_my: title,
        variant_a_label: el.querySelector('#exp-a').value,
        variant_b_label: el.querySelector('#exp-b').value,
      },
    });
    showToast('စမ်းသပ်မှုအသစ် ဖန်တီးပြီးပါပြီ။');
    renderOutcomesAndExperiments(el, ctx);
  });
}

async function renderStatisticalTab(el) {
  const [stats, dec] = await Promise.all([
    apiRequest('/api/analytics/statistical-insights'),
    apiRequest('/api/analytics/decisions/compare'),
  ]);
  el.innerHTML = `
    <div class="alert alert-info small">${escHtml(stats.disclaimer_my)}</div>
    <div class="grid-2">
      <div class="card">
        <h3>📈 လမ်းကြောင်း ခန့်မှန်းချက် (Time-Aware Forecasting)</h3>
        ${stats.forecasting.status === 'ready' ? `
          <p><strong>${escHtml(stats.forecasting.trend_label_my)}</strong></p>
          <ul class="small">
            <li>Method: ${escHtml(stats.forecasting.method)}</li>
            <li>EWMA မျှော်မှန်း Views: <strong>${stats.forecasting.ewma_expected_views}</strong></li>
            <li>Validation MAE (Holdout): ${stats.forecasting.validation_mae_views ?? '—'}</li>
            <li>Bootstrap 95% CI: ${stats.forecasting.bootstrap_95_ci_views.join(' – ')}</li>
          </ul>
        ` : `<p class="muted small">${escHtml(stats.forecasting.note_my)}</p>`}
      </div>
      <div class="card">
        <h3>🎯 MCDA · TOPSIS · Pareto နှိုင်းယှဉ်ချက်</h3>
        <p class="small muted">${escHtml(dec.method_notes_en)}</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>ခေါင်းစဉ်</th><th>MCDA</th><th>TOPSIS</th><th>Pareto</th></tr></thead>
            <tbody>
              ${(dec.recommendations || []).map((r) => `
                <tr>
                  <td class="small">${escHtml(r.title_my.slice(0, 40))}</td>
                  <td><strong>${r.mcda_score}</strong></td>
                  <td>${r.topsis_score}</td>
                  <td>${r.is_pareto_optimal ? '<span class="badge badge-green">Optimal</span>' : '—'}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}
