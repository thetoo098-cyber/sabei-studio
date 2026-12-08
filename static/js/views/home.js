import { apiRequest, showToast } from '../api.js';
import { CATEGORY_MY, INTEGRATION_STATUS_MY, STATUS_MY, escHtml, fmtNum, statusBadgeClass } from '../i18n.js';

export async function renderHomeView(container, ctx) {
  container.innerHTML = `<div class="card"><p class="muted">ပင်မစာမျက်နှာကို ပြင်ဆင်နေပါသည်...</p></div>`;
  const data = await apiRequest('/api/dashboard/home');
  const ns = ctx.user.numeral_style || 'arabic';

  // Role 1: Staff Member Personalized Burmese Workspace (Section 12 & 13)
  if (data.dashboard_role === 'staff_member') {
    const k = data.kpis;
    container.innerHTML = `
      <div class="card card-highlight">
        <div class="card-header">
          <div>
            <div class="eyebrow">SABEI STUDIO · ရုံးဝန်ထမ်း လုပ်ငန်းခွင် · ${escHtml(data.today_mmt)}</div>
            <h1>${escHtml(data.greeting.headline)}</h1>
            <p class="muted" style="margin-bottom:0">${escHtml(data.greeting.subtitle)}</p>
          </div>
          <div class="btn-row">
            <button class="btn btn-primary" id="btn-staff-new-draft">＋ မူကြမ်းအသစ် ပြင်ဆင်မည်</button>
            <button class="btn" data-goto="media">🖼️ ဓာတ်ပုံ တံဆိပ်ထည့်ရန်</button>
          </div>
        </div>
      </div>

      <div class="grid-4" style="margin-bottom:1rem">
        <div class="kpi-card"><div class="kpi-label">မိမိပြင်ဆင်ဆဲ မူကြမ်းများ</div><div class="kpi-value">${fmtNum(k.my_active_drafts, ns)}</div><div class="kpi-sub">အတည်ပြုရန် ပေးပို့နိုင်သည်</div></div>
        <div class="kpi-card"><div class="kpi-label">ဒီနေ့ တင်ရန်အစီအစဉ်</div><div class="kpi-value">${fmtNum(k.posts_today, ns)}</div><div class="kpi-sub">ပြက္ခဒိန်မှတ်တမ်း</div></div>
        <div class="kpi-card"><div class="kpi-label">ဒီအပတ် တင်ရန်အစီအစဉ်</div><div class="kpi-value">${fmtNum(k.posts_this_week, ns)}</div><div class="kpi-sub">စုစုပေါင်း ပို့စ်များ</div></div>
        <div class="kpi-card"><div class="kpi-label">သိမ်းထားသော ပုံ/ဗီဒီယို</div><div class="kpi-value">${fmtNum(k.media_library_count, ns)}</div><div class="kpi-sub">မီဒီယာ စာကြည့်တိုက်</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h3>✍️ ယနေ့ ပြင်ဆင်ရန် မူကြမ်းများ</h3>
            <button class="btn btn-sm" data-goto="content">အားလုံးကြည့်ရန်</button>
          </div>
          ${(data.assigned_drafts || []).length ? data.assigned_drafts.map((d) => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;padding:0.55rem 0;border-bottom:1px solid var(--border-subtle)">
              <div>
                <strong style="font-size:0.9rem">${escHtml(d.title)}</strong>
                <div class="small muted">${escHtml(d.platform.toUpperCase())} · <span class="badge ${statusBadgeClass(d.status)}">${escHtml(STATUS_MY[d.status] || d.status)}</span></div>
              </div>
              <button class="btn btn-sm btn-primary btn-open-draft" data-draft-id="${escHtml(d.id)}">ပြင်ဆင်မည်</button>
            </div>
          `).join('') : '<div class="empty-state small">လက်ရှိတွင် ပြင်ဆင်ဆဲ မူကြမ်းမရှိသေးပါ။ “＋ မူကြမ်းအသစ် ပြင်ဆင်မည်” ကို နှိပ်၍ စတင်ပါ။</div>'}
        </div>

        <div>
          <div class="card">
            <div class="card-header"><h3>📅 လာမည့် တင်ရန်ပြက္ခဒိန်</h3><button class="btn btn-sm" data-goto="calendar">ပြက္ခဒိန်ဖွင့်ရန်</button></div>
            ${(data.upcoming_schedule || []).length ? data.upcoming_schedule.map((u) => `
              <div style="padding:0.45rem 0;border-bottom:1px solid var(--border-subtle)" class="small">
                <strong>${escHtml(u.title || 'အစီအစဉ်')}</strong> — ${escHtml(u.entry_date)} ${escHtml(u.entry_time)} MMT
              </div>
            `).join('') : '<p class="small muted">လာမည့်ရက်များအတွက် စီစဉ်ထားသော ပို့စ် မရှိသေးပါ။</p>'}
          </div>
          <div class="card">
            <div class="card-header"><h3>📖 အသုံးပြုနည်း လမ်းညွှန်များ</h3><button class="btn btn-sm" data-goto="tutorials">အားလုံးကြည့်ရန်</button></div>
            ${(data.quick_tutorials || []).map((t) => `
              <div style="display:flex;justify-content:space-between;align-items:center;padding:0.4rem 0;border-bottom:1px solid var(--border-subtle)">
                <span class="small">${escHtml(t.title_my)}</span>
                <button class="btn btn-sm btn-open-tut" data-slug="${escHtml(t.slug)}">ဖတ်မည်</button>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
    `;
    container.querySelector('#btn-staff-new-draft')?.addEventListener('click', async () => {
      const res = await apiRequest('/api/content/drafts', {
        method: 'POST',
        body: { title: 'ခေါင်းစဉ်အသစ် — မူကြမ်း', platform: 'facebook', caption_my: '' },
      });
      ctx.navigate('content', { tab: 'editor', id: res.draft.id });
    });
    container.querySelectorAll('.btn-open-draft').forEach((b) => b.addEventListener('click', () => ctx.navigate('content', { tab: 'editor', id: b.dataset.draftId })));
    container.querySelectorAll('.btn-open-tut').forEach((b) => b.addEventListener('click', () => ctx.navigate('tutorials', { slug: b.dataset.slug })));
    container.querySelectorAll('[data-goto]').forEach((b) => b.addEventListener('click', () => ctx.navigate(b.dataset.goto)));
    return;
  }

  // Role 2 & 3: Business Owner & Technical Administrator Dashboard
  const rec = data.primary_recommendation;
  const kpis = data.kpis;
  const adminSum = data.admin_summary || null;

  container.innerHTML = `
    <div class="card card-highlight">
      <div class="card-header">
        <div>
          <div class="eyebrow">SABEI STUDIO · ${data.dashboard_role === 'technical_admin' ? 'TECHNICAL ADMIN CONTROL' : 'လုပ်ငန်းပိုင်ရှင် ပင်မထိန်းချုပ်ခန်း'} · ${escHtml(data.today_mmt)}</div>
          <h1>${escHtml(data.greeting.headline)}</h1>
          <p class="muted" style="margin-bottom:0">${escHtml(data.greeting.subtitle)}</p>
        </div>
        <div class="btn-row">
          <button class="btn btn-primary" id="btn-home-ai">✨ စံပယ် AI လက်ထောက်</button>
          <button class="btn" id="btn-home-refresh">↻ အကြံပြုချက် အသစ်စစ်ရန်</button>
        </div>
      </div>
    </div>

    ${adminSum ? `
      <div class="card" style="border-left:4px solid var(--accent-champagne)">
        <div class="card-header" style="margin-bottom:0.4rem">
          <h3>🛡️ System Health & Zero-Spend Financial Guard (Admin Only)</h3>
          <div class="btn-row">
            <button class="btn btn-sm btn-primary" id="btn-open-fin-dash">Financial Protection →</button>
            <button class="btn btn-sm" data-goto="admin">Diagnostics</button>
          </div>
        </div>
        <div class="grid-4">
          <div class="small"><strong>Financial Cap:</strong> USD 0.00 LOCKED · Blocked Ops: ${adminSum.blocked_financial_ops ?? 0}</div>
          <div class="small"><strong>Database:</strong> ${escHtml(adminSum.database.engine.toUpperCase())} (${adminSum.database.table_count} tables)</div>
          <div class="small"><strong>Storage / RAM:</strong> ${escHtml((adminSum.storage.backend || 'ephemeral').toUpperCase())} (${adminSum.storage.used_mb ?? 0}/${adminSum.storage.limit_mb} MB) · RAM ${adminSum.memory?.rss_mb ?? '—'}/${adminSum.memory?.host_memory_limit_mb ?? 512} MB</div>
          <div class="small"><strong>Access & AI:</strong> ${adminSum.active_users} user(s) · Staff Onboarding ${adminSum.staff_onboarding_enabled ? 'ON' : 'OFF (2-User)'} · AI ${adminSum.ai_quota.company_daily_used}/${adminSum.ai_quota.company_daily_limit}</div>
        </div>
      </div>
    ` : ''}

    <div class="grid-4" style="margin-bottom:1rem">
      <div class="kpi-card">
        <div class="kpi-label">ဒီနေ့ တင်ရန်စီစဉ်ထားသော ပို့စ်</div>
        <div class="kpi-value">${fmtNum(kpis.posts_today, ns)}</div>
        <div class="kpi-sub">ပြက္ခဒိန်မှတ်တမ်းအစစ်</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">ဒီအပတ် တင်ရန်စီစဉ်ထားသော ပို့စ်</div>
        <div class="kpi-value">${fmtNum(kpis.posts_this_week, ns)}</div>
        <div class="kpi-sub">ပုံမှန်ရည်မှန်းချက် — တစ်ပတ် ၄ ခု</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">မကြာသေးမီက ကြည့်ရှုမှု (Views)</div>
        <div class="kpi-value">${kpis.recent_views === null ? '—' : fmtNum(kpis.recent_views, ns)}</div>
        <div class="kpi-sub">${escHtml(kpis.recent_views_note_my)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">အတည်ပြုချက် လိုအပ်နေသော ပို့စ်</div>
        <div class="kpi-value">${fmtNum(kpis.awaiting_approval, ns)}</div>
        <div class="kpi-sub">မူကြမ်းနှင့် ဥပဒေစိစစ်ဆဲ</div>
      </div>
    </div>

    <div class="card card-highlight">
      <div class="card-header">
        <div>
          <span class="badge badge-green">⭐ ဒီနေ့အတွက် အဓိကအကြံပြုချက်</span>
          ${rec && rec.requires_legal_review ? '<span class="badge badge-amber" style="margin-left:0.35rem">⚖️ ဥပဒေစိစစ်ရန် လိုအပ်သည်</span>' : ''}
          <h2 style="margin-top:0.4rem">${rec ? escHtml(rec.title_my) : 'ဒီနေ့အတွက် အကြံပြုချက် မရှိသေးပါ'}</h2>
        </div>
        ${rec ? `<span class="badge badge-blue">${escHtml(rec.platform.toUpperCase())}</span>` : ''}
      </div>
      ${rec ? `
        <p>${escHtml(rec.reason_my)}</p>
        <div class="grid-2" style="margin:0.75rem 0">
          <div class="alert alert-info" style="margin:0">
            <strong>⏰ အကြံပြု တင်ရန်အချိန်</strong><br/>
            ${escHtml(rec.suggested_time_window)}<br/>
            <span class="small muted">${escHtml(data.posting_time.explanation_my)}</span>
          </div>
          <div class="alert" style="margin:0;background:var(--bg-surface-alt)">
            <strong>🎨 လိုအပ်သော ပြင်ဆင်မှု</strong><br/>
            ${escHtml(rec.production_requirements_my)}<br/>
            <span class="small muted">အမျိုးအစား: ${escHtml(CATEGORY_MY[rec.category] || rec.category)}</span>
          </div>
        </div>
        <div class="btn-row" style="margin-top:0.85rem">
          <button class="btn btn-primary" id="btn-accept-primary">✍️ ဤခေါင်းစဉ်ဖြင့် မူကြမ်းဖွင့်ပြီး ပြင်ဆင်မည်</button>
          <button class="btn" id="btn-compare-primary">🔍 ယခင်တင်ဖူးလား နှိုင်းယှဉ်စစ်မည်</button>
          <button class="btn" id="btn-reject-primary">✕ အခြားခေါင်းစဉ် ရွေးမည်</button>
        </div>
      ` : '<p class="muted">အကြံပြုချက်အသစ် ရယူရန် အပေါ်ရှိ ခလုတ်ကို နှိပ်ပါ။</p>'}
    </div>

    ${data.daily_recommendations.length > 1 ? `
      <details class="card">
        <summary style="cursor:pointer;font-weight:600">အခြား ရွေးချယ်နိုင်သော ခေါင်းစဉ်များ (${fmtNum(data.daily_recommendations.length - 1, ns)} ခု) — နှိပ်၍ကြည့်ရန်</summary>
        <div class="grid-2" style="margin-top:0.75rem">
          ${data.daily_recommendations.slice(1, 5).map((r) => `
            <div class="card" style="margin:0;background:var(--bg-surface-alt)">
              <div class="card-header" style="margin-bottom:0.35rem">
                <strong style="font-size:0.93rem">${escHtml(r.title_my)}</strong>
                <span class="badge badge-neutral">${escHtml(r.platform.toUpperCase())}</span>
              </div>
              <p class="small muted" style="margin-bottom:0.5rem">${escHtml(r.reason_my)}</p>
              <button class="btn btn-sm btn-primary btn-use-rec" data-rec-id="${escHtml(r.id)}">ဤခေါင်းစဉ်ကို ရွေးမည်</button>
            </div>
          `).join('')}
        </div>
      </details>
    ` : ''}

    <div class="grid-2">
      <div>
        <div class="card">
          <div class="card-header">
            <h3>အတည်ပြုချက် လိုအပ်နေသော အကြောင်းအရာများ</h3>
            <button class="btn btn-sm" data-goto="content">အားလုံးကြည့်ရန်</button>
          </div>
          ${data.pending_approvals.length ? data.pending_approvals.map((d) => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;padding:0.55rem 0;border-bottom:1px solid var(--border-subtle)">
              <div>
                <div style="font-weight:600;font-size:0.9rem">${escHtml(d.title)}</div>
                <div class="small muted">${escHtml(d.platform.toUpperCase())} · <span class="badge ${statusBadgeClass(d.status)}">${escHtml(STATUS_MY[d.status] || d.status)}</span></div>
              </div>
              <button class="btn btn-sm btn-primary btn-open-draft" data-draft-id="${escHtml(d.id)}">ဖွင့်ရန်</button>
            </div>
          `).join('') : `<div class="empty-state small">လက်ရှိတွင် အတည်ပြုချက် စောင့်ဆိုင်းနေသော မူကြမ်း မရှိသေးပါ။</div>`}
        </div>

        ${(data.staff_onboarding_enabled || data.dashboard_role === 'technical_admin') ? `
          <div class="card">
            <h3>👥 လတ်တလော လုပ်ငန်းလှုပ်ရှားမှု မှတ်တမ်း</h3>
            ${(data.employee_activity || []).length ? data.employee_activity.map((a) => `
              <div class="small" style="padding:0.4rem 0;border-bottom:1px solid var(--border-subtle)">
                <strong>${escHtml(a.display_name || 'အဖွဲ့ဝင်')}</strong> — ${escHtml(a.action)} <span class="muted">(${escHtml((a.created_at || '').slice(0, 16))})</span>
              </div>
            `).join('') : '<p class="small muted">လတ်တလော လှုပ်ရှားမှု မရှိသေးပါ။</p>'}
          </div>
        ` : ''}
      </div>

      <div>
        <div class="card">
          <div class="card-header">
            <h3>လာမည့် တင်ရန်အစီအစဉ်များ</h3>
            <button class="btn btn-sm" data-goto="calendar">ပြက္ခဒိန်ဖွင့်ရန်</button>
          </div>
          ${data.upcoming_schedule.length ? data.upcoming_schedule.map((u) => `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:0.5rem 0;border-bottom:1px solid var(--border-subtle)">
              <div>
                <div style="font-weight:600;font-size:0.9rem">${escHtml(u.title || 'အစီအစဉ်')}</div>
                <div class="small muted">📅 ${escHtml(u.entry_date)} · ${escHtml(u.entry_time)} MMT · ${escHtml(u.platform.toUpperCase())}</div>
              </div>
              <span class="badge ${statusBadgeClass(u.status)}">${escHtml(STATUS_MY[u.status] || u.status)}</span>
            </div>
          `).join('') : `<div class="empty-state small">လာမည့်ရက်များအတွက် စီစဉ်ထားသော ပို့စ် မရှိသေးပါ။</div>`}
        </div>

        <div class="card">
          <h3>သတိပြုရန် အကြံပြုချက်များ</h3>
          ${data.alerts_and_suggestions.length ? data.alerts_and_suggestions.map((s) => `
            <div class="alert ${s.priority === 'high' ? 'alert-warning' : 'alert-info'}" style="display:flex;justify-content:space-between;gap:0.5rem;align-items:flex-start">
              <div>
                <strong>${escHtml(s.title_my)}</strong>
                <div class="small">${escHtml(s.message_my)}</div>
              </div>
              <div class="btn-row" style="flex-shrink:0">
                <button class="btn btn-sm btn-primary btn-alert-go" data-route="${escHtml(s.action_route)}">${escHtml(s.action_label_my)}</button>
                <button class="btn btn-sm btn-dismiss-alert" data-key="${escHtml(s.key)}" title="ပိတ်ရန်">✕</button>
              </div>
            </div>
          `).join('') : `<p class="muted small">အရေးကြီး သတိပေးချက် မရှိပါ။</p>`}
          <div class="small muted" style="margin-top:0.5rem">
            ချိတ်ဆက်မှု အခြေအနေ — ${data.social_accounts.map((a) => `${a.platform.toUpperCase()}: ${INTEGRATION_STATUS_MY[a.connection_status] || a.connection_status}`).join(' · ')}
          </div>
        </div>
      </div>
    </div>
  `;

  async function acceptRecommendation(recObj) {
    const outline = (recObj.criteria_breakdown && recObj.criteria_breakdown.draft_outline_my) || recObj.reason_my;
    await apiRequest('/api/recommendations/feedback', {
      method: 'POST',
      body: { recommendation_id: recObj.id, category: recObj.category, action: 'accepted' },
    });
    const res = await apiRequest('/api/content/drafts', {
      method: 'POST',
      body: {
        title: recObj.title_my,
        platform: recObj.platform,
        content_format: recObj.content_format,
        category: recObj.category,
        caption_my: outline,
        planned_date: data.today_mmt,
        planned_time: '19:00',
        recommendation_id: recObj.id,
        ai_original_output: outline,
        ai_provider_used: 'local_functional',
      },
    });
    showToast('မူကြမ်းအသစ် ပြင်ဆင်ပြီးပါပြီ။');
    ctx.navigate('content', { id: res.draft.id });
  }

  container.querySelector('#btn-home-ai')?.addEventListener('click', () => ctx.openAssistant());
  container.querySelector('#btn-open-fin-dash')?.addEventListener('click', () => ctx.navigate('admin', { tab: 'financial' }));
  container.querySelector('#btn-home-refresh')?.addEventListener('click', async () => {
    await apiRequest('/api/recommendations/refresh', { method: 'POST' });
    showToast('အကြံပြုချက်များကို အသစ်ပြန်လည်တွက်ချက်ပြီးပါပြီ။');
    renderHomeView(container, ctx);
  });
  if (rec) {
    container.querySelector('#btn-accept-primary')?.addEventListener('click', () => acceptRecommendation(rec));
    container.querySelector('#btn-compare-primary')?.addEventListener('click', () => acceptRecommendation(rec));
    container.querySelector('#btn-reject-primary')?.addEventListener('click', async () => {
      await apiRequest('/api/recommendations/feedback', {
        method: 'POST',
        body: { recommendation_id: rec.id, category: rec.category, action: 'rejected' },
      });
      await apiRequest('/api/recommendations/refresh', { method: 'POST' });
      showToast('အခြားခေါင်းစဉ်အသစ် ရွေးချယ်ပေးနေပါသည်။');
      renderHomeView(container, ctx);
    });
  }
  container.querySelectorAll('.btn-use-rec').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = data.daily_recommendations.find((r) => r.id === btn.dataset.recId);
      if (target) acceptRecommendation(target);
    });
  });
  container.querySelectorAll('.btn-open-draft').forEach((btn) => btn.addEventListener('click', () => ctx.navigate('content', { id: btn.dataset.draftId })));
  container.querySelectorAll('[data-goto]').forEach((btn) => btn.addEventListener('click', () => ctx.navigate(btn.dataset.goto)));
  container.querySelectorAll('.btn-alert-go').forEach((btn) => btn.addEventListener('click', () => { window.location.hash = btn.dataset.route || '#content'; }));
  container.querySelectorAll('.btn-dismiss-alert').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await apiRequest('/api/recommendations/feedback', { method: 'POST', body: { suggestion_key: btn.dataset.key, action: 'dismissed' } });
      renderHomeView(container, ctx);
    });
  });
}
