import { apiRequest, copyToClipboard, showToast } from '../api.js';
import { escHtml } from '../i18n.js';

export async function renderAdminView(container, ctx, params = {}) {
  const perms = ctx.user.permissions || [];
  const isAdmin = perms.includes('admin.diagnostics');
  const canManageStaff = isAdmin || (perms.includes('staff.manage') && ctx.staffOnboardingEnabled);
  const canCompany = perms.includes('company.edit');
  const canBackup = perms.includes('backup.export');
  const tab = params.tab || 'preferences';

  container.innerHTML = `
    <div class="card-header">
      <div>
        <h1>ဆက်တင်နှင့် စီမံခန့်ခွဲမှု</h1>
        <p class="muted small" style="margin:0">ကိုယ်ပိုင်အသုံးပြုပုံ၊ ${canManageStaff ? 'အသုံးပြုသူစီမံခန့်ခွဲမှု၊ ' : ''}ကုမ္ပဏီအချက်အလက်နှင့် စနစ်ဆက်တင်များ</p>
      </div>
    </div>
    <div class="tabs">
      <button class="tab-btn ${tab === 'preferences' ? 'active' : ''}" data-stab="preferences">ကိုယ်ပိုင်ဆက်တင်</button>
      ${canCompany ? `<button class="tab-btn ${tab === 'company' ? 'active' : ''}" data-stab="company">စံပယ် ကုမ္ပဏီအချက်အလက်</button>` : ''}
      ${canManageStaff ? `<button class="tab-btn ${tab === 'users' ? 'active' : ''}" data-stab="users">${isAdmin ? 'အသုံးပြုသူနှင့် ဖိတ်ကြားလင့်ခ် (Admin)' : 'ဝန်ထမ်းများ စီမံခန့်ခွဲရန်'}</button>` : ''}
      ${canBackup || isAdmin ? `<button class="tab-btn ${tab === 'backup' ? 'active' : ''}" data-stab="backup">Backup ${isAdmin ? 'နှင့် Demo Mode' : ''}</button>` : ''}
      ${isAdmin ? `<button class="tab-btn ${tab === 'financial' ? 'active' : ''}" data-stab="financial">🛡️ Financial Protection ($0.00)</button>` : ''}
      ${isAdmin ? `<button class="tab-btn ${tab === 'diagnostics' ? 'active' : ''}" data-stab="diagnostics">နည်းပညာ စစ်ဆေးမှု (Admin)</button>` : ''}
    </div>
    <div id="admin-sub"></div>
  `;

  container.querySelectorAll('[data-stab]').forEach((b) => {
    b.addEventListener('click', () => ctx.navigate('admin', { tab: b.dataset.stab }));
  });

  const sub = container.querySelector('#admin-sub');
  if (tab === 'preferences') await renderPreferences(sub, ctx);
  else if (tab === 'company' && canCompany) await renderCompanyProfile(sub, ctx);
  else if (tab === 'users' && canManageStaff) await renderUsersAndInvites(sub, ctx, isAdmin);
  else if (tab === 'backup' && (canBackup || isAdmin)) await renderBackupAndDemo(sub, ctx, isAdmin);
  else if (tab === 'financial' && isAdmin) await renderFinancialProtection(sub, ctx);
  else if (tab === 'diagnostics' && isAdmin) await renderDiagnostics(sub, ctx);
  else await renderPreferences(sub, ctx);
}

async function renderPreferences(el, ctx) {
  const u = ctx.user;
  el.innerHTML = `
    <div class="card" style="max-width:640px">
      <h3>ကိုယ်ပိုင်အသုံးပြုမှု ဆက်တင်များ</h3>
      <div class="grid-2" style="align-items:end">
        <div class="field"><label>အမည် (Display Name)</label><input type="text" id="pref-name" value="${escHtml(u.display_name)}" /></div>
        <div class="field"><label>နှုတ်ဆက်ခေါ်ဝေါ်စေလိုသော အမည်</label><input type="text" id="pref-addr" value="${escHtml(u.preferred_address)}" /></div>
      </div>
      <div class="grid-3">
        <div class="field"><label>ဘာသာစကား</label>
          <select id="pref-lang">
            <option value="my" ${u.language === 'my' ? 'selected' : ''}>မြန်မာဘာသာ (Burmese)</option>
            <option value="en" ${u.language === 'en' ? 'selected' : ''}>English</option>
          </select>
        </div>
        <div class="field"><label>မျက်နှာပြင် အရောင်</label>
          <select id="pref-theme">
            <option value="light" ${u.theme === 'light' ? 'selected' : ''}>အလင်းပုံစံ (Light Default)</option>
            <option value="dark" ${u.theme === 'dark' ? 'selected' : ''}>အမှောင်ပုံစံ (Dark Mode)</option>
          </select>
        </div>
        <div class="field"><label>ဂဏန်းပုံစံ</label>
          <select id="pref-num">
            <option value="arabic" ${u.numeral_style === 'arabic' ? 'selected' : ''}>123 (Arabic)</option>
            <option value="burmese" ${u.numeral_style === 'burmese' ? 'selected' : ''}>၁၂၃ (မြန်မာဂဏန်း)</option>
          </select>
        </div>
      </div>
      <button class="btn btn-primary" id="btn-save-pref">💾 ဆက်တင် သိမ်းဆည်းမည်</button>
    </div>
  `;
  el.querySelector('#btn-save-pref').addEventListener('click', async () => {
    const res = await apiRequest('/api/auth/preferences', {
      method: 'PATCH',
      body: {
        display_name: el.querySelector('#pref-name').value.trim(),
        preferred_address: el.querySelector('#pref-addr').value.trim(),
        language: el.querySelector('#pref-lang').value,
        theme: el.querySelector('#pref-theme').value,
        numeral_style: el.querySelector('#pref-num').value,
      },
    });
    ctx.setUser(res.user);
    showToast('ဆက်တင်များ သိမ်းဆည်းပြီးပါပြီ။');
  });
}

async function renderCompanyProfile(el, ctx) {
  const res = await apiRequest('/api/company/profile');
  const p = res.profile || {};
  el.innerHTML = `
    <div class="card">
      <div class="card-header">
        <div>
          <h3>စံပယ် ကုမ္ပဏီ အချက်အလက်</h3>
          <div class="small muted">ရင်းမြစ်: ${escHtml(p.source_url || '')} · စိစစ်ချိန်: ${escHtml(p.last_verified_at || '')}</div>
        </div>
      </div>
      <div class="grid-2">
        <div class="field"><label>ကုမ္ပဏီအမည် (မြန်မာ)</label><input type="text" id="cp-my" value="${escHtml(p.company_name_my || '')}" /></div>
        <div class="field"><label>Company Name (English)</label><input type="text" id="cp-en" value="${escHtml(p.company_name_en || '')}" /></div>
      </div>
      <div class="field"><label>ရုံးခန်းလိပ်စာ (မြန်မာ)</label><input type="text" id="cp-addr" value="${escHtml(p.office_address_my || '')}" /></div>
      <div class="grid-2">
        <div class="field"><label>တစ်ပတ်လျှင် ပုံမှန်တင်လိုသော ပို့စ်အရေအတွက်</label><input type="number" id="cp-wtarget" min="1" max="14" value="${p.weekly_post_target || 4}" /></div>
        <div class="field" style="display:flex;align-items:center;padding-top:1.5rem">
          <label><input type="checkbox" id="cp-listings" ${p.allow_property_listings ? 'checked' : ''} /> အိမ်ခြံမြေ အရောင်း/အငှားစာရင်း အကြံပြုချက်များ ဖွင့်မည်</label>
        </div>
      </div>
      <div class="alert alert-info small">${escHtml(p.historical_follower_note || '')}</div>
      <button class="btn btn-primary" id="btn-save-cp">💾 ကုမ္ပဏီအချက်အလက် သိမ်းဆည်းမည်</button>
    </div>
  `;
  el.querySelector('#btn-save-cp').addEventListener('click', async () => {
    await apiRequest('/api/company/profile', {
      method: 'PATCH',
      body: {
        company_name_my: el.querySelector('#cp-my').value.trim(),
        company_name_en: el.querySelector('#cp-en').value.trim(),
        office_address_my: el.querySelector('#cp-addr').value.trim(),
        weekly_post_target: Number(el.querySelector('#cp-wtarget').value || 4),
        allow_property_listings: el.querySelector('#cp-listings').checked,
      },
    });
    showToast('ကုမ္ပဏီအချက်အလက် သိမ်းဆည်းပြီးပါပြီ။');
  });
}

async function renderBackupAndDemo(el, ctx, isAdmin) {
  el.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <h3>💾 လုပ်ငန်းဒေတာ Backup ထုတ်ယူခြင်း</h3>
        <p class="small muted">ကုမ္ပဏီပို့စ်များ၊ ပြက္ခဒိန်၊ စာရင်းအင်း၊ အသိပညာဘဏ်နှင့် သင်ခန်းစာအားလုံးကို ZIP ဖိုင်အဖြစ် သိမ်းဆည်းနိုင်ပါသည်။ စကားဝှက်နှင့် API Key များ လုံးဝမပါဝင်ပါ။</p>
        <a class="btn btn-primary" href="/api/backup/export">⬇ Backup ZIP ဒေါင်းလုဒ်ဆွဲမည်</a>
      </div>
      ${isAdmin ? `
        <div class="card">
          <h3>🧪 သီးသန့် စမ်းသပ်ပြသမှုစနစ် (Isolated Demo Mode)</h3>
          <p class="small muted">Demo Mode သည် သီးသန့် Database ဖိုင် (<code>sabei_studio_demo.db</code>) ကိုသာ အသုံးပြုသဖြင့် စံပယ်၏ လုပ်ငန်းဒေတာအစစ်များကို လုံးဝ မထိခိုက်စေပါ။</p>
          <button class="btn ${ctx.demoMode ? 'btn-danger' : 'btn-accent'}" id="btn-toggle-demo">
            ${ctx.demoMode ? '🔒 Demo Mode ပိတ်ပြီး Production သို့ ပြန်သွားမည်' : '🧪 Demo Mode ဖွင့်ပြီး နမူနာဒေတာ ကြည့်မည်'}
          </button>
        </div>
      ` : ''}
    </div>
  `;
  el.querySelector('#btn-toggle-demo')?.addEventListener('click', async () => {
    await apiRequest('/api/admin/demo-mode', { method: 'POST', body: { enabled: !ctx.demoMode } });
    window.location.reload();
  });
}

async function renderUsersAndInvites(el, ctx, isAdmin) {
  const [usersRes, invRes] = await Promise.all([
    apiRequest('/api/auth/users'),
    apiRequest('/api/auth/invitations'),
  ]);
  el.innerHTML = `
    <div class="card">
      <h3>✉️ ${isAdmin ? 'ဖိတ်ကြားလင့်ခ်အသစ် ဖန်တီးရန် (Invite-Only)' : 'ရုံးဝန်ထမ်းအသစ် ဖိတ်ကြားရန်'}</h3>
      <div class="grid-4" style="align-items:end">
        <div class="field"><label>အမည်</label><input type="text" id="inv-name" placeholder="ဥပမာ — Ma Su" /></div>
        <div class="field"><label>နှုတ်ဆက်အမည်</label><input type="text" id="inv-addr" placeholder="ဥပမာ — မစု" /></div>
        <div class="field"><label>အီးမေးလ် (ရွေးချယ်နိုင်)</label><input type="email" id="inv-email" /></div>
        <div class="field"><label>အခန်းကဏ္ဍ (Role)</label>
          <select id="inv-role">
            <option value="staff_member">ရုံးဝန်ထမ်း (Staff Member)</option>
            ${isAdmin ? '<option value="business_owner">လုပ်ငန်းပိုင်ရှင် (Business Owner)</option><option value="technical_admin">နည်းပညာ စီမံခန့်ခွဲသူ (Technical Admin)</option>' : ''}
          </select>
        </div>
      </div>
      <button class="btn btn-primary btn-sm" id="btn-gen-inv">🔗 တစ်ခါသုံး ဖိတ်ကြားလင့်ခ် ထုတ်မည်</button>
      <div id="inv-link-out" style="margin-top:0.75rem"></div>
    </div>

    <div class="card table-wrap">
      <h3>စနစ်အသုံးပြုသူများ</h3>
      <table>
        <thead><tr><th>အမည်</th><th>အီးမေးလ်</th><th>Role</th><th>အခြေအနေ</th><th>စီမံရန်</th></tr></thead>
        <tbody>
          ${(usersRes.users || []).map((u) => `
            <tr>
              <td><strong>${escHtml(u.display_name)}</strong> (${escHtml(u.preferred_address)})</td>
              <td>${escHtml(u.email)}</td>
              <td><span class="badge badge-blue">${escHtml(u.role_key)}</span></td>
              <td>${u.is_active ? '<span class="badge badge-green">Active</span>' : '<span class="badge badge-red">Deactivated</span>'}</td>
              <td>
                <div class="btn-row">
                  ${(isAdmin || u.role_key === 'staff_member') && u.id !== ctx.user.id ? `
                    <button class="btn btn-sm btn-toggle-active" data-uid="${escHtml(u.id)}" data-next="${u.is_active ? '0' : '1'}">${u.is_active ? 'ပိတ်မည်' : 'ပြန်ဖွင့်မည်'}</button>
                    <button class="btn btn-sm btn-reset-pw" data-uid="${escHtml(u.id)}">🔑 စကားဝှက်အသစ်လင့်ခ်</button>
                  ` : '<span class="small muted">—</span>'}
                </div>
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
      <div id="pw-reset-out" style="margin-top:0.75rem"></div>
    </div>
  `;

  el.querySelector('#btn-gen-inv').addEventListener('click', async () => {
    const name = el.querySelector('#inv-name').value.trim();
    if (!name) return showToast('ဖိတ်ကြားမည့်သူ၏ အမည်ထည့်ပါ။', true);
    try {
      const res = await apiRequest('/api/auth/invitations', {
        method: 'POST',
        body: {
          invitee_name: name,
          preferred_address: el.querySelector('#inv-addr').value.trim() || name,
          invitee_email: el.querySelector('#inv-email').value.trim() || null,
          role_key: el.querySelector('#inv-role').value,
        },
      });
      el.querySelector('#inv-link-out').innerHTML = `
        <div class="alert alert-success small">
          <strong>တစ်ခါသုံး ဖိတ်ကြားလင့်ခ် (${escHtml(res.expires_at)} အထိ):</strong><br/>
          <code style="word-break:break-all">${escHtml(res.invite_url)}</code>
          <div style="margin-top:0.5rem"><button class="btn btn-sm btn-primary" id="btn-copy-inv">📋 လင့်ခ် ကူးယူမည်</button></div>
        </div>
      `;
      el.querySelector('#btn-copy-inv').addEventListener('click', () => copyToClipboard(res.invite_url));
    } catch (err) {
      showToast(err.message, true);
    }
  });

  el.querySelectorAll('.btn-toggle-active').forEach((b) => {
    b.addEventListener('click', async () => {
      try {
        await apiRequest(`/api/auth/users/${b.dataset.uid}`, {
          method: 'PATCH',
          body: { is_active: b.dataset.next === '1' },
        });
        showToast('အသုံးပြုသူ အခြေအနေ ပြောင်းလဲပြီးပါပြီ။');
        renderUsersAndInvites(el, ctx, isAdmin);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  el.querySelectorAll('.btn-reset-pw').forEach((b) => {
    b.addEventListener('click', async () => {
      try {
        const res = await apiRequest('/api/auth/password-reset/create', {
          method: 'POST',
          body: { target_user_id: b.dataset.uid },
        });
        el.querySelector('#pw-reset-out').innerHTML = `
          <div class="alert alert-info small">
            <strong>၁ နာရီသက်တမ်းရှိ တစ်ခါသုံး စကားဝှက်ပြန်လည်သတ်မှတ်ရန် လင့်ခ်:</strong><br/>
            <code style="word-break:break-all">${escHtml(res.reset_url)}</code>
            <div style="margin-top:0.4rem"><button class="btn btn-sm btn-primary" id="btn-copy-rst">📋 ကူးယူမည်</button></div>
          </div>
        `;
        el.querySelector('#btn-copy-rst').addEventListener('click', () => copyToClipboard(res.reset_url));
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

async function renderFinancialProtection(el, ctx) {
  const fp = await apiRequest('/api/admin/financial-protection');
  const q = fp.ai_quotas || {};
  const sc = fp.storage_consumption || {};
  const pst = sc.production_storage || {};
  const dst = sc.demo_isolated_storage || {};
  const mem = fp.hosting_resources || {};
  const gd = sc.google_drive || {};

  el.innerHTML = `
    <div class="card card-highlight">
      <div class="card-header">
        <div>
          <span class="badge badge-green">🔒 PERMANENT ZERO-SPEND POLICY ACTIVE</span>
          <h2 style="margin-top:0.35rem">${escHtml(fp.policy_status)}</h2>
          <p class="small muted" style="margin:0">Configured Monthly Additional Spending Limit: <strong>USD ${Number(fp.configured_monthly_spending_limit_usd).toFixed(2)} (Immutable)</strong></p>
        </div>
        <button class="btn ${fp.emergency_integrations_disabled ? 'btn-primary' : 'btn-danger'}" id="btn-fin-emerg" style="white-space:normal;max-width:100%;text-align:center">
          ${fp.emergency_integrations_disabled ? '▶ Re-Enable Optional Free Integrations' : '🛑 Emergency Disable All External Integrations'}
        </button>
      </div>
    </div>

    <div class="grid-4" style="margin-bottom:1rem">
      <div class="kpi-card">
        <div class="kpi-label">Verified Provider Charges</div>
        <div class="kpi-value" style="font-size:1.15rem">Unverified</div>
        <div class="kpi-sub">No external billing API connected (never fabricated as $0)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Estimated App Charges</div>
        <div class="kpi-value">USD 0.00</div>
        <div class="kpi-sub">Application-side estimate (paid routes removed)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">AI Free Quota Remaining</div>
        <div class="kpi-value">${q.company_daily_remaining ?? 0} / ${q.company_daily_limit ?? 120}</div>
        <div class="kpi-sub">Resets ${escHtml((q.next_daily_refresh_mmt || '').slice(0, 16))} MMT</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Blocked Operations</div>
        <div class="kpi-value">${fp.blocked_operations_count ?? 0}</div>
        <div class="kpi-sub">Stopped before any spending/overage</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>📊 Free Resource Consumption</h3>
        <ul class="small">
          <li><strong>Database:</strong> ${escHtml((fp.database_consumption?.engine || '').toUpperCase())} · ${fp.database_consumption?.table_count ?? 0} tables · ${fp.database_consumption?.size_mb ?? ((fp.database_consumption?.size_bytes || 0) / (1024 * 1024)).toFixed(2)} MB</li>
          <li><strong>Production Media (${escHtml(pst.backend || 'ephemeral')}):</strong> ${pst.used_mb ?? 0} / ${pst.limit_mb ?? 120} MB (${pst.utilization_pct ?? 0}% · Permanent Storage: ${sc.permanent_storage_enabled ? 'Enabled' : 'Disabled by Default'})</li>
          <li><strong>Isolated Demo Media:</strong> ${dst.used_mb ?? 0} / ${dst.limit_mb ?? 50} MB (Physically isolated from Production)</li>
          <li><strong>Google Drive Archive:</strong> ${gd.enabled ? (gd.authorized ? 'Authorized' : 'Enabled (Awaiting OAuth)') : 'Disabled by Default'} (${gd.archived_file_count ?? 0} archived files)</li>
          <li><strong>Host Process Memory (RSS):</strong> ${mem.rss_mb ?? '—'} MB / ${mem.host_memory_limit_mb ?? 512} MB (${mem.memory_utilization_pct ?? '—'}%)</li>
        </ul>
      </div>

      <div class="card table-wrap">
        <h3>🔌 Integration Allowlist & Status</h3>
        <table>
          <thead><tr><th>Integration</th><th>Status</th><th>Cost Policy</th></tr></thead>
          <tbody>
            ${(fp.integrations || []).map((i) => `
              <tr>
                <td class="small"><strong>${escHtml(i.name)}</strong></td>
                <td><span class="badge ${i.status.includes('active') || i.status.includes('enabled') ? 'badge-green' : (i.status.includes('blocked') || i.status.includes('emergency') ? 'badge-red' : 'badge-neutral')}">${escHtml(i.status)}</span></td>
                <td class="small muted">${escHtml(i.cost_tier)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card table-wrap">
      <h3>🚫 Recent Blocked Financial / Quota Operations (${(fp.recent_blocked_operations || []).length})</h3>
      ${(fp.recent_blocked_operations || []).length ? `
        <table>
          <thead><tr><th>Time (UTC)</th><th>Provider</th><th>Operation</th><th>Reason</th></tr></thead>
          <tbody>
            ${fp.recent_blocked_operations.map((b) => `
              <tr>
                <td class="small">${escHtml(b.created_at)}</td>
                <td class="small"><code>${escHtml(b.provider_key)}</code></td>
                <td class="small">${escHtml(b.operation)}</td>
                <td class="small">${escHtml(b.reason_code)} — ${escHtml(b.reason_en)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      ` : '<p class="small muted">No blocked financial operations recorded yet.</p>'}
    </div>
  `;

  el.querySelector('#btn-fin-emerg').addEventListener('click', async () => {
    await apiRequest('/api/admin/financial-protection/emergency-switch', {
      method: 'PUT',
      body: { emergency_integrations_disabled: !fp.emergency_integrations_disabled },
    });
    showToast(!fp.emergency_integrations_disabled ? 'Emergency Integration Disable Switch ACTIVATED.' : 'Emergency Integration Switch cleared.');
    renderFinancialProtection(el, ctx);
  });
}

async function renderDiagnostics(el, ctx) {
  const [diag, audit] = await Promise.all([
    apiRequest('/api/admin/diagnostics'),
    apiRequest('/api/admin/audit-logs'),
  ]);
  const w = diag.mcda_weights || {};
  const ai = diag.ai_cost_controls || {};
  const st = diag.storage_health || {};
  el.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <h3>⚙️ Infrastructure & Security Diagnostics</h3>
        <ul class="small">
          <li>Version: <strong>${escHtml(diag.software_version)}</strong> (${escHtml(diag.environment)})</li>
          <li>Database: <strong>${escHtml(diag.database_health.engine.toUpperCase())}</strong> (${escHtml(diag.database_health.status)}, ${diag.database_health.table_count} tables)</li>
          <li>Media Storage: <strong>${escHtml((st.backend || 'local').toUpperCase())}</strong> (${st.used_mb ?? 0} / ${st.limit_mb ?? 950} MB · Ephemeral /tmp: ${st.is_ephemeral_tmp ? 'YES ⚠️' : 'NO ✅'})</li>
          <li>Server Video Processing: <strong>Removed (Lightweight Browser Image Studio Only)</strong></li>
          <li>Secrets Configured: FB=${diag.secrets_safe_summary.facebook_token_configured ? 'Yes' : 'No'} | TikTok=${diag.secrets_safe_summary.tiktok_token_configured ? 'Yes' : 'No'} | Postgres=${diag.secrets_safe_summary.database_url_configured ? 'Yes' : 'No'} | SupabaseStorage=${diag.secrets_safe_summary.supabase_storage_configured ? 'Yes' : 'No'}</li>
        </ul>
        <div class="btn-row">
          <button class="btn btn-sm" id="btn-sync-fb">↻ Test Facebook Sync</button>
          <button class="btn btn-sm" id="btn-sync-tt">↻ Test TikTok Sync</button>
        </div>
      </div>

      <div class="card">
        <h3>🛡️ AI Cost Protection & Emergency Kill Switch (USD ${ai.monthly_budget_usd} Budget)</h3>
        <div class="grid-3">
          <div class="field"><label class="small">Company / Day</label><input type="number" id="ai-cd" value="${ai.company_daily_limit || 120}" min="1" /></div>
          <div class="field"><label class="small">Employee / Day</label><input type="number" id="ai-ed" value="${ai.employee_daily_limit || 30}" min="1" /></div>
          <div class="field"><label class="small">Monthly Cap</label><input type="number" id="ai-mo" value="${ai.monthly_request_limit || 1500}" min="1" /></div>
        </div>
        <label class="small" style="display:block;margin-bottom:0.65rem">
          <input type="checkbox" id="ai-emerg" ${ai.emergency_disabled ? 'checked' : ''} /> <strong>🛑 Emergency AI Disable Switch</strong> (immediately halts all AI endpoints)
        </label>
        <button class="btn btn-primary btn-sm" id="btn-save-ai-ctrl">Save AI Quota & Kill Switch</button>
      </div>
    </div>

    <div class="card">
      <h3>⚖️ MCDA Weights Calibration (Must Sum to 100%)</h3>
      <div class="grid-4">
        ${Object.entries(w).map(([k, val]) => `
          <div class="field" style="margin-bottom:0.45rem"><label class="small">${escHtml(k)}</label><input type="number" class="mcda-w-inp" data-key="${escHtml(k)}" value="${val}" min="0" max="100" step="1" /></div>
        `).join('')}
      </div>
      <button class="btn btn-primary btn-sm" id="btn-save-weights">Save Calibrated Weights</button>
    </div>

    <div class="card table-wrap">
      <h3>📜 Technical Audit Log (Latest ${audit.audit_events.length})</h3>
      <table>
        <thead><tr><th>Time (UTC)</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
        <tbody>
          ${(audit.audit_events || []).slice(0, 25).map((ev) => `
            <tr>
              <td class="small">${escHtml(ev.created_at)}</td>
              <td><span class="badge badge-neutral">${escHtml(ev.action)}</span></td>
              <td class="small">${escHtml(ev.entity_type)} ${escHtml(ev.entity_id)}</td>
              <td class="small muted">${escHtml((ev.details_json || '').slice(0, 90))}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;

  el.querySelector('#btn-sync-fb').addEventListener('click', async () => {
    const r = await apiRequest('/api/social/sync/facebook', { method: 'POST' });
    showToast(r.message_my || r.error || `Facebook sync: ${r.status}`);
  });
  el.querySelector('#btn-sync-tt').addEventListener('click', async () => {
    const r = await apiRequest('/api/social/sync/tiktok', { method: 'POST' });
    showToast(r.message_my || r.error || `TikTok sync: ${r.status}`);
  });
  el.querySelector('#btn-save-ai-ctrl').addEventListener('click', async () => {
    await apiRequest('/api/admin/ai-controls', {
      method: 'PUT',
      body: {
        emergency_disabled: el.querySelector('#ai-emerg').checked,
        company_daily_limit: Number(el.querySelector('#ai-cd').value),
        employee_daily_limit: Number(el.querySelector('#ai-ed').value),
        monthly_request_limit: Number(el.querySelector('#ai-mo').value),
      },
    });
    showToast('AI quota and emergency controls updated.');
    renderDiagnostics(el, ctx);
  });
  el.querySelector('#btn-save-weights').addEventListener('click', async () => {
    const payload = {};
    el.querySelectorAll('.mcda-w-inp').forEach((inp) => { payload[inp.dataset.key] = Number(inp.value); });
    try {
      await apiRequest('/api/admin/weights', { method: 'PUT', body: { weights: payload } });
      showToast('MCDA weights updated (sum = 100%).');
    } catch (err) {
      showToast(err.message, true);
    }
  });
}
