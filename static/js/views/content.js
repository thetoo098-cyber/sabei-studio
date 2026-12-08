import { apiRequest, copyToClipboard, showToast } from '../api.js';
import { CATEGORY_MY, STATUS_MY, escHtml, fmtNum, statusBadgeClass } from '../i18n.js';

let autosaveTimer = null;

export async function renderContentView(container, ctx, params = {}) {
  const activeTab = params.tab || (params.id ? 'editor' : 'list');
  const draftId = params.id || null;

  container.innerHTML = `
    <div class="card-header">
      <div>
        <h1>အကြောင်းအရာများ စီမံခန့်ခွဲရန်</h1>
        <p class="muted" style="margin:0">မူကြမ်းရေးသားခြင်း၊ ယခင်ပို့စ်နှင့် နှိုင်းယှဉ်ခြင်း၊ ဥပဒေစိစစ်ခြင်းနှင့် AI ညွှန်ကြားချက် ဖန်တီးခြင်း</p>
      </div>
      <div class="btn-row">
        <button class="btn btn-primary" id="btn-new-draft">＋ ပို့စ်အသစ် ဖန်တီးမည်</button>
      </div>
    </div>
    <div class="tabs">
      <button class="tab-btn ${activeTab === 'list' ? 'active' : ''}" data-ctab="list">မူကြမ်းစာရင်း</button>
      <button class="tab-btn ${activeTab === 'editor' ? 'active' : ''}" data-ctab="editor">စာတည်းဖြတ်ရန်နှင့် နှိုင်းယှဉ်ရန်</button>
      <button class="tab-btn ${activeTab === 'ai_studio' ? 'active' : ''}" data-ctab="ai_studio">AI စာရေးလက်ထောက်</button>
      <button class="tab-btn ${activeTab === 'prompt_gen' ? 'active' : ''}" data-ctab="prompt_gen">ChatGPT / Gemini ညွှန်ကြားချက်</button>
    </div>
    <div id="content-subview"></div>
  `;

  container.querySelectorAll('[data-ctab]').forEach((b) => {
    b.addEventListener('click', () => ctx.navigate('content', { tab: b.dataset.ctab, id: draftId }));
  });
  container.querySelector('#btn-new-draft').addEventListener('click', async () => {
    const res = await apiRequest('/api/content/drafts', {
      method: 'POST',
      body: { title: 'ခေါင်းစဉ်အသစ် — စံပယ်ပညာပေးပို့စ်', platform: 'facebook', caption_my: '' },
    });
    ctx.navigate('content', { tab: 'editor', id: res.draft.id });
  });

  const sub = container.querySelector('#content-subview');
  if (activeTab === 'list') await renderDraftList(sub, ctx);
  else if (activeTab === 'editor') await renderDraftEditor(sub, ctx, draftId);
  else if (activeTab === 'ai_studio') await renderAIWritingStudio(sub, ctx);
  else if (activeTab === 'prompt_gen') await renderPromptGenerator(sub, ctx);
}

async function renderDraftList(el, ctx) {
  const res = await apiRequest('/api/content/drafts');
  const drafts = res.drafts || [];
  if (!drafts.length) {
    el.innerHTML = `<div class="empty-state"><p>မူကြမ်းများ မရှိသေးပါ။ အပေါ်ရှိ “＋ ပို့စ်အသစ် ဖန်တီးမည်” ခလုတ်ကို နှိပ်၍ စတင်နိုင်ပါသည်။</p></div>`;
    return;
  }
  el.innerHTML = `
    <div class="card table-wrap">
      <table>
        <thead>
          <tr><th>ခေါင်းစဉ်</th><th>ပလက်ဖောင်း</th><th>အမျိုးအစား</th><th>တင်မည့်ရက်</th><th>အခြေအနေ</th><th>လုပ်ဆောင်ရန်</th></tr>
        </thead>
        <tbody>
          ${drafts.map((d) => `
            <tr>
              <td>
                <strong>${escHtml(d.title)}</strong>
                ${d.requires_legal_review ? `<div class="small">${d.legal_verified ? '✅ ဥပဒေစိစစ်ပြီး' : '⚠️ ဥပဒေစိစစ်ရန် လိုအပ်'}</div>` : ''}
              </td>
              <td><span class="badge badge-blue">${escHtml(d.platform.toUpperCase())}</span></td>
              <td class="small">${escHtml(CATEGORY_MY[d.category] || d.category)}</td>
              <td class="small">${escHtml(d.planned_date || 'မသတ်မှတ်ရသေး')} ${escHtml(d.planned_time || '')}</td>
              <td><span class="badge ${statusBadgeClass(d.status)}">${escHtml(STATUS_MY[d.status] || d.status)}</span></td>
              <td><button class="btn btn-sm btn-primary btn-edit-d" data-id="${escHtml(d.id)}">ပြင်ဆင်မည်</button></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
  el.querySelectorAll('.btn-edit-d').forEach((b) => {
    b.addEventListener('click', () => ctx.navigate('content', { tab: 'editor', id: b.dataset.id }));
  });
}

async function renderDraftEditor(el, ctx, draftId) {
  let targetId = draftId;
  if (!targetId) {
    const listRes = await apiRequest('/api/content/drafts');
    if (listRes.drafts && listRes.drafts.length) targetId = listRes.drafts[0].id;
    else {
      el.innerHTML = `<div class="empty-state"><p>တည်းဖြတ်ရန် မူကြမ်းမရှိသေးပါ။ “＋ ပို့စ်အသစ် ဖန်တီးမည်” ကို နှိပ်ပါ။</p></div>`;
      return;
    }
  }

  const [{ draft }, mediaRes] = await Promise.all([
    apiRequest(`/api/content/drafts/${targetId}`),
    apiRequest('/api/media'),
  ]);
  const allMedia = mediaRes.assets || [];
  const legal = draft.legal_scan || { requires_legal_review: false, flags: [], spelling_warnings: [] };
  const sim = draft.similarity || { matches: [], assessment_my: '' };
  const safety = draft.publication_safety_review || {};
  const ns = ctx.user.numeral_style || 'arabic';
  const perms = ctx.user.permissions || [];
  const canApprove = perms.includes('content.approve');
  const canLegalVerify = perms.includes('content.legal_verify');
  const canPublish = perms.includes('content.publish_record');
  const canDelete = perms.includes('content.delete');
  let draftVersion = Number(draft.version || 1);

  el.innerHTML = `
    <div class="grid-2" style="align-items:start">
      <!-- Left: Full Content Editor -->
      <div>
        <div class="card">
          <div class="card-header">
            <div>
              <span class="badge ${statusBadgeClass(draft.status)}">${escHtml(STATUS_MY[draft.status] || draft.status)}</span>
              <span id="autosave-status" class="small muted" style="margin-left:0.5rem">သိမ်းဆည်းပြီး</span>
            </div>
            <div class="btn-row">
              <button class="btn btn-sm" id="btn-save-draft">💾 သိမ်းဆည်းမည်</button>
              ${canDelete ? '<button class="btn btn-sm btn-danger" id="btn-archive-draft">သိမ်းထားမည် (Archive)</button>' : ''}
            </div>
          </div>
          ${draft.approval_invalidated_reason ? `<div class="alert alert-warning small">⚠️ ${escHtml(draft.approval_invalidated_reason)}</div>` : ''}

          <div class="field">
            <label for="ed-title">ခေါင်းစဉ်</label>
            <input type="text" id="ed-title" value="${escHtml(draft.title)}" />
          </div>
          <div class="grid-3">
            <div class="field">
              <label for="ed-platform">ပလက်ဖောင်း</label>
              <select id="ed-platform">
                <option value="facebook" ${draft.platform === 'facebook' ? 'selected' : ''}>Facebook</option>
                <option value="tiktok" ${draft.platform === 'tiktok' ? 'selected' : ''}>TikTok</option>
              </select>
            </div>
            <div class="field">
              <label for="ed-date">တင်မည့်ရက်စွဲ</label>
              <input type="date" id="ed-date" value="${escHtml(draft.planned_date || '')}" />
            </div>
            <div class="field">
              <label for="ed-time">တင်မည့်အချိန် (MMT)</label>
              <input type="time" id="ed-time" value="${escHtml(draft.planned_time || '19:00')}" />
            </div>
          </div>
          <div class="grid-2">
            <div class="field">
              <label for="ed-category">အမျိုးအစား</label>
              <select id="ed-category">
                ${Object.entries(CATEGORY_MY).map(([k, v]) => `<option value="${k}" ${draft.category === k ? 'selected' : ''}>${escHtml(v)}</option>`).join('')}
              </select>
            </div>
            <div class="field">
              <label for="ed-hashtags">Hashtags (ကော်မာခံရေးပါ)</label>
              <input type="text" id="ed-hashtags" value="${escHtml((draft.hashtags || []).join(', '))}" />
            </div>
          </div>
          <div class="field">
            <label for="ed-caption">မြန်မာစာသား (Caption)</label>
            <textarea id="ed-caption" rows="7">${escHtml(draft.caption_my)}</textarea>
          </div>
          <div class="field">
            <label for="ed-cta">ဆက်သွယ်ရန် စာသား (Call to Action)</label>
            <input type="text" id="ed-cta" value="${escHtml(draft.cta_my || '')}" placeholder="ဥပမာ — Hotline 09 5032315 သို့ ဆက်သွယ်နိုင်ပါသည်။" />
          </div>
          <div class="field">
            <label for="ed-vscript">ဗီဒီယို ပြောစာ (TikTok / Reels Script — ရွေးချယ်နိုင်)</label>
            <textarea id="ed-vscript" rows="3">${escHtml(draft.video_script_my || '')}</textarea>
          </div>
          <div class="btn-row">
            <button class="btn btn-sm" id="btn-adapt-tt">🎬 TikTok ပုံစံသို့ ပြောင်းမည်</button>
            <button class="btn btn-sm" id="btn-copy-caption">📋 စာသားအပြည့်အစုံ ကူးယူမည်</button>
            <button class="btn btn-sm" id="btn-check-sim">🔍 ယခင်ပို့စ်နှင့် ပြန်နှိုင်းယှဉ်မည်</button>
          </div>
        </div>

        <!-- Media Attachment -->
        <div class="card">
          <div class="card-header">
            <h3>တွဲဖက်ထားသော ဓာတ်ပုံ / ဗီဒီယို</h3>
            <button class="btn btn-sm btn-primary" id="btn-goto-media">🖼️ ဓာတ်ပုံအသစ်တင် / တံဆိပ်ထည့်ရန်</button>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:0.75rem;margin-bottom:0.75rem">
            ${(draft.media_items || []).length ? draft.media_items.map((m) => `
              <div style="width:140px;border:1px solid var(--border-subtle);border-radius:8px;padding:0.4rem;text-align:center">
                ${m.media_type === 'image' ? `<img src="/api/media/${escHtml(m.id)}/file?version=processed&t=${Date.now()}" alt="${escHtml(m.original_filename)}" style="width:100%;height:92px;object-fit:cover;border-radius:6px" />` : `<div style="height:92px;display:flex;align-items:center;justify-content:center;background:#111;color:#fff;border-radius:6px">🎬 Video</div>`}
                <div class="small" style="margin-top:0.25rem">${m.has_official_logo ? '✅ စံပယ်တံဆိပ်ပါ' : '⚠️ တံဆိပ်မပါသေး'}</div>
                <div class="btn-row" style="justify-content:center;margin-top:0.25rem">
                  <a class="btn btn-sm" href="/api/media/${escHtml(m.id)}/file?version=processed" download>⬇</a>
                  <button class="btn btn-sm btn-danger btn-remove-media" data-mid="${escHtml(m.id)}">✕</button>
                </div>
              </div>
            `).join('') : '<p class="muted small">တွဲဖက်ထားသော ပုံ/ဗီဒီယို မရှိသေးပါ။</p>'}
          </div>
          ${allMedia.length ? `
            <div style="display:flex;gap:0.5rem;align-items:center">
              <select id="sel-attach-media">
                <option value="">— သိမ်းထားသော ဓာတ်ပုံ/ဗီဒီယို ရွေးတွဲရန် —</option>
                ${allMedia.map((m) => `<option value="${escHtml(m.id)}">${escHtml(m.original_filename)} ${m.has_official_logo ? '(တံဆိပ်ပါပြီး)' : '(တံဆိပ်မပါသေး)'}</option>`).join('')}
              </select>
              <button class="btn btn-sm btn-primary" id="btn-attach-media">တွဲမည်</button>
            </div>
          ` : ''}
        </div>

        <!-- Revision History -->
        <div class="card">
          <h3>မူကြမ်း ပြင်ဆင်မှုမှတ်တမ်း (${fmtNum((draft.revisions || []).length, ns)} ကြိမ်)</h3>
          <div style="max-height:180px;overflow-y:auto">
            ${(draft.revisions || []).map((rv) => `
              <div style="display:flex;justify-content:space-between;align-items:center;padding:0.4rem 0;border-bottom:1px solid var(--border-subtle)">
                <div class="small">ဗားရှင်း #${rv.revision_number} · ${escHtml(rv.title.slice(0, 42))} · <span class="muted">${escHtml(rv.created_at.slice(0, 16))}</span></div>
                <button class="btn btn-sm btn-restore-rev" data-rid="${escHtml(rv.id)}">ပြန်ယူမည်</button>
              </div>
            `).join('')}
          </div>
        </div>
      </div>

      <!-- Right: Legal Safety Gate, Approval & Final Publish + Platform Preview -->
      <div>
        <!-- Mandatory Legal Review Gate (Section 30) -->
        <div class="card ${legal.requires_legal_review && !draft.legal_verified ? 'card-highlight' : ''}">
          <h3>⚖️ ဥပဒေအချက်အလက် စိစစ်မှုနှင့် အတည်ပြုခြင်း</h3>
          ${legal.spelling_warnings && legal.spelling_warnings.length ? `
            <div class="alert alert-danger">
              <strong>စာလုံးပေါင်း ပြင်ရန်လိုအပ်သည်!</strong><br/>
              ${escHtml(legal.spelling_warnings[0].message_my)}
              <div style="margin-top:0.5rem"><button class="btn btn-sm btn-primary" id="btn-fix-garan">'ဂရန်' ဟု အလိုအလျောက် ပြင်မည်</button></div>
            </div>
          ` : ''}
          ${legal.requires_legal_review ? `
            <div class="alert ${draft.legal_verified ? 'alert-success' : 'alert-warning'}">
              ${draft.legal_verified
                ? '✅ ဥပဒေအချက်အလက် စိစစ်အတည်ပြုပြီးပါပြီ။'
                : `<strong>ဥပဒေစိစစ်ချက် လိုအပ်ပါသည်</strong><br/>${legal.flags.map((f) => `• ${escHtml(f.reason_my)}`).join('<br/>')}`}
            </div>
            ${!draft.legal_verified && canLegalVerify ? `
              <div class="field">
                <label for="ed-legal-src">ကိုးကားရင်းမြစ် (မဖြစ်မနေ ထည့်ပါ)</label>
                <input type="text" id="ed-legal-src" placeholder="ဥပမာ — စံပယ်ဥပဒေဌာန / YCDC စည်းမျဉ်း" />
              </div>
              <div class="grid-2">
                <div class="field"><label for="ed-legal-date">ထုတ်ပြန်/အကျုံးဝင်ရက်စွဲ (ရွေးချယ်နိုင်)</label><input type="date" id="ed-legal-date" /></div>
                <div class="field"><label for="ed-legal-notes">စိစစ်မှတ်ချက် (မဖြစ်မနေ)</label><input type="text" id="ed-legal-notes" placeholder="မူရင်းစည်းမျဉ်းနှင့် တိုက်ဆိုင်စစ်ဆေးပြီး" /></div>
              </div>
              <label class="small" style="display:block;margin-bottom:0.55rem"><input type="checkbox" id="ed-legal-confirm" /> ဤဥပဒေအချက်အလက်ကို တာဝန်ယူစိစစ်အတည်ပြုပါသည်</label>
              <button class="btn btn-accent" id="btn-legal-verify" style="margin-bottom:0.75rem">⚖️ ဥပဒေအချက်အလက် စိစစ်အတည်ပြုမည်</button>
            ` : ''}
          ` : '<p class="small muted">ဥပဒေဆိုင်ရာ အထူးသတိပြုရမည့် စကားလုံး မတွေ့ရပါ။</p>'}

          <!-- Final Publication Safety Review (Section 56) -->
          <div style="border-top:1px solid var(--border-subtle);padding-top:0.75rem;margin-top:0.5rem">
            <strong>နောက်ဆုံး စစ်ဆေးမှုနှင့် တင်ရန်အဆင့်</strong>
            <ul class="small" style="padding-left:1.2rem;margin:0.4rem 0 0.75rem">
              <li>ပလက်ဖောင်း: <strong>${escHtml(draft.platform.toUpperCase())}</strong> | ရက်/အချိန်: ${escHtml(draft.planned_date || 'မသတ်မှတ်သေး')} ${escHtml(draft.planned_time || '')} MMT</li>
              <li>ဥပဒေစိစစ်မှု: ${safety.legal_verified ? '✅ အဆင်သင့်ဖြစ်' : '⚠️ စိစစ်ရန်လိုအပ်'}</li>
              <li>စံပယ်အမှတ်တံဆိပ်: ${safety.has_media ? (safety.branding_verified ? '✅ ထည့်သွင်းပြီး' : '⚠️ တံဆိပ်မပါသေး') : 'ℹ️ ပုံမတွဲရသေး'}</li>
              <li>အလားတူပို့စ် သတိပေးချက်: ${safety.duplicate_warning ? '⚠️ အလွန်တူညီသော ယခင်ပို့စ်ရှိသည်' : '✅ ထပ်တူမကျပါ'}</li>
            </ul>
            <div class="btn-row">
              ${canApprove ? '<button class="btn btn-primary" id="btn-approve-draft">✅ အတည်ပြုမည်</button>' : '<button class="btn btn-primary" id="btn-submit-review">📤 ပိုင်ရှင်အတည်ပြုရန် ပေးပို့မည်</button>'}
              <a class="btn" href="/api/content/drafts/${escHtml(draft.id)}/export-zip">📦 ZIP ထုတ်ယူမည်</a>
              <a class="btn" href="${escHtml(safety.external_tool_url || 'https://business.facebook.com/')}" target="_blank" rel="noopener">↗ ${draft.platform === 'facebook' ? 'Meta Business Suite ဖွင့်ရန်' : 'TikTok Studio ဖွင့်ရန်'}</a>
            </div>
            ${canPublish ? `
              <div style="margin-top:0.75rem;display:flex;gap:0.5rem;flex-wrap:wrap">
                <input type="url" id="ed-pub-url" placeholder="တင်ပြီးသော Facebook / TikTok လင့်ခ် (ရွေးချယ်နိုင်)" style="flex:1;min-width:180px" />
                <button class="btn btn-accent" id="btn-record-published">📌 တင်ပြီးကြောင်း မှတ်တမ်းတင်မည်</button>
              </div>
            ` : ''}
          </div>
        </div>

        <!-- Realistic Platform Preview -->
        <div class="card">
          <h3>ပလက်ဖောင်း နမူနာမြင်ကွင်း (${draft.platform === 'facebook' ? 'Facebook' : 'TikTok'})</h3>
          <p class="small muted">အကြမ်းဖျင်း နမူနာမြင်ကွင်းသာ ဖြစ်ပါသည် (ပလက်ဖောင်းအစစ်နှင့် အသေးစိတ် အနည်းငယ်ကွာခြားနိုင်ပါသည်)။</p>
          ${draft.platform === 'facebook' ? `
            <div class="preview-fb">
              <div style="display:flex;align-items:center;gap:0.6rem;padding:0.75rem">
                <img src="/api/media/official-logo" alt="Sabei" style="width:38px;height:38px;border-radius:50%;object-fit:contain;border:1px solid var(--border-subtle)" />
                <div>
                  <strong style="font-size:0.9rem">Sabei Real Estate · စံပယ်အိမ်ခြံမြေ</strong>
                  <div class="small muted">${escHtml(draft.planned_date || 'ယနေ့')} · ${escHtml(draft.planned_time || '19:00')} MMT</div>
                </div>
              </div>
              <div style="padding:0 0.75rem 0.75rem;white-space:pre-wrap;font-size:0.88rem">${escHtml(draft.caption_my || '(စာသားမရေးရသေးပါ)')}</div>
              ${draft.media_items && draft.media_items[0] && draft.media_items[0].media_type === 'image' ? `<img src="/api/media/${escHtml(draft.media_items[0].id)}/file?version=processed" alt="Preview" style="width:100%;max-height:280px;object-fit:cover;display:block" />` : ''}
            </div>
          ` : `
            <div class="preview-tiktok">
              <div class="small" style="opacity:0.75">@sabei2017 · TikTok 9:16 Preview</div>
              <div style="text-align:center;opacity:0.85;margin:1rem 0">${draft.media_items && draft.media_items[0] ? '🎬 တွဲဖက်ထားသော မီဒီယာ အသင့်ရှိသည်' : 'ဗီဒီယို မတွဲရသေးပါ'}</div>
              <div style="font-size:0.82rem;white-space:pre-wrap">${escHtml((draft.caption_my || '').slice(0, 220))}</div>
            </div>
          `}
        </div>
      </div>
    </div>

    <!-- Mandatory Side-by-Side Similar Content Comparison (Section 20) -->
    <div class="card" id="similarity-section">
      <div class="card-header">
        <div>
          <h2>🔍 ယခင်တင်ခဲ့ဖူးသော အလားတူပို့စ်များနှင့် ဘေးချင်းယှဉ် စစ်ဆေးခြင်း</h2>
          <p class="muted small" style="margin:0">${escHtml(sim.assessment_my || '')}</p>
        </div>
        <span class="badge ${sim.matches && sim.matches.length ? 'badge-amber' : 'badge-green'}">
          ${sim.matches && sim.matches.length ? `ဆက်စပ်ပို့စ် ${fmtNum(sim.matches.length, ns)} ခု တွေ့ရှိ` : 'အကြောင်းအရာအသစ်'}
        </span>
      </div>
      ${sim.matches && sim.matches.length ? sim.matches.map((m) => `
        <div class="compare-grid" style="border:1px solid var(--border-subtle);border-radius:10px;padding:0.85rem;margin-bottom:0.85rem;background:var(--bg-surface-alt)">
          <div>
            <div class="eyebrow">အဆိုပြုထားသော ပို့စ်အသစ်</div>
            <strong>${escHtml(draft.title)}</strong>
            <p class="small" style="white-space:pre-wrap;margin-top:0.35rem">${highlightPhrases(draft.caption_my, m.matched_phrases)}</p>
          </div>
          <div style="border-left:2px solid var(--accent-champagne);padding-left:0.85rem">
            <div class="eyebrow">ယခင်တင်ခဲ့ဖူးသော ပို့စ် (${escHtml(m.platform.toUpperCase())} · ${escHtml((m.published_at || '').slice(0, 10))})</div>
            <strong>${escHtml(m.title)}</strong>
            <div class="btn-row" style="margin:0.3rem 0">
              <span class="badge badge-amber">တူညီမှု ${fmtNum(Math.round(m.overall_score * 100), ns)}%</span>
              <span class="badge badge-neutral">Views: ${m.metrics.views === null ? 'မသိရှိ' : fmtNum(m.metrics.views, ns)}</span>
              <span class="badge badge-neutral">Likes: ${m.metrics.reactions_likes === null ? 'မသိရှိ' : fmtNum(m.metrics.reactions_likes, ns)}</span>
              ${m.metrics.engagement_rate_by_views_pct !== null ? `<span class="badge badge-green">Eng: ${m.metrics.engagement_rate_by_views_pct}%</span>` : ''}
            </div>
            <p class="small" style="white-space:pre-wrap">${highlightPhrases(m.caption, m.matched_phrases)}</p>
            <div class="small muted">${escHtml(m.explanation_my)} ${escHtml(m.differences_my)}</div>
            ${m.permalink ? `<a class="small" href="${escHtml(m.permalink)}" target="_blank" rel="noopener">↗ မူရင်းပို့စ် ကြည့်ရန်</a>` : ''}
          </div>
        </div>
      `).join('') : '<div class="empty-state small">ယခင်တင်ခဲ့ဖူးသော ပို့စ်များနှင့် တူညီမှု မတွေ့ရပါ (သို့မဟုတ်) ယခင်ပို့စ်မှတ်တမ်း မတင်သွင်းရသေးပါ။</div>'}

      <!-- Founder Comparison Action Buttons (Section 20) -->
      <div class="btn-row" style="margin-top:0.75rem">
        <button class="btn btn-sm btn-primary btn-sim-action" data-act="continue">✔ ဤအတိုင်း ဆက်လုပ်မည်</button>
        <button class="btn btn-sm btn-sim-action" data-act="rewrite">✏️ ရှုထောင့်အသစ်ဖြင့် ပြန်ရေးမည်</button>
        <button class="btn btn-sm btn-sim-action" data-act="video">🎬 ဗီဒီယိုပုံစံ ပြောင်းမည်</button>
        <button class="btn btn-sm btn-sim-action" data-act="infographic">📊 ပုံပြ (Infographic) ပုံစံ ပြောင်းမည်</button>
        <button class="btn btn-sm btn-danger btn-sim-action" data-act="reject">✕ ဤခေါင်းစဉ် ပယ်ဖျက်မည်</button>
      </div>
      <p class="small muted" style="margin-top:0.5rem">${escHtml(sim.model_disclaimer_my || '')}</p>
    </div>
  `;

  let currentMediaIds = [...(draft.media_ids || [])];

  function collectPayload(isAutosave = false) {
    return {
      title: el.querySelector('#ed-title').value.trim() || 'ခေါင်းစဉ်အသစ်',
      platform: el.querySelector('#ed-platform').value,
      category: el.querySelector('#ed-category').value,
      planned_date: el.querySelector('#ed-date').value || null,
      planned_time: el.querySelector('#ed-time').value || '19:00',
      caption_my: el.querySelector('#ed-caption').value,
      cta_my: el.querySelector('#ed-cta').value,
      video_script_my: el.querySelector('#ed-vscript').value,
      hashtags: el.querySelector('#ed-hashtags').value.split(',').map((s) => s.trim()).filter(Boolean),
      media_ids: currentMediaIds,
      autosave: isAutosave,
      expected_version: draftVersion,
    };
  }

  async function saveNow(isAutosave = false) {
    clearTimeout(autosaveTimer);
    const statusEl = el.querySelector('#autosave-status');
    if (statusEl) statusEl.textContent = 'သိမ်းဆည်းနေသည်...';
    try {
      const saved = await apiRequest(`/api/content/drafts/${draft.id}`, { method: 'PUT', body: collectPayload(isAutosave) });
      if (saved && saved.draft && saved.draft.version) draftVersion = Number(saved.draft.version);
      if (statusEl) statusEl.textContent = 'သိမ်းဆည်းပြီးပါပြီ ✓';
      if (!isAutosave) {
        showToast('မူကြမ်းကို သိမ်းဆည်းပြီးပါပြီ။');
        renderDraftEditor(el, ctx, draft.id);
      }
    } catch (err) {
      showToast(err.message, true);
      if (err.status === 409) renderDraftEditor(el, ctx, draft.id);
    }
  }

  ['#ed-title', '#ed-caption', '#ed-cta', '#ed-vscript', '#ed-hashtags'].forEach((sel) => {
    el.querySelector(sel)?.addEventListener('input', () => {
      const statusEl = el.querySelector('#autosave-status');
      if (statusEl) statusEl.textContent = 'မသိမ်းရသေးပါ...';
      clearTimeout(autosaveTimer);
      autosaveTimer = setTimeout(() => saveNow(true).catch(() => {}), 1400);
    });
  });

  el.querySelector('#btn-save-draft')?.addEventListener('click', () => saveNow(false));
  el.querySelector('#btn-archive-draft')?.addEventListener('click', async () => {
    await apiRequest(`/api/content/drafts/${draft.id}`, { method: 'DELETE' });
    showToast('မူကြမ်းကို သိမ်းဆည်းစာရင်း (Archive) သို့ ရွှေ့ပြီးပါပြီ။');
    ctx.navigate('content', { tab: 'list' });
  });
  el.querySelector('#btn-fix-garan')?.addEventListener('click', async () => {
    await apiRequest(`/api/content/drafts/${draft.id}/fix-garan`, { method: 'POST' });
    showToast("'ဂရန်' ဟု စာလုံးပေါင်း ပြင်ဆင်ပြီးပါပြီ။");
    renderDraftEditor(el, ctx, draft.id);
  });
  el.querySelector('#btn-legal-verify')?.addEventListener('click', async () => {
    const src = el.querySelector('#ed-legal-src')?.value.trim();
    const sdate = el.querySelector('#ed-legal-date')?.value.trim() || '';
    const notes = el.querySelector('#ed-legal-notes')?.value.trim() || '';
    const confirmed = Boolean(el.querySelector('#ed-legal-confirm')?.checked);
    try {
      await apiRequest(`/api/content/drafts/${draft.id}/legal-verify`, {
        method: 'POST',
        body: { sources: src ? [src] : [], source_date: sdate, verification_notes: notes, confirmed },
      });
      showToast('ဥပဒေအချက်အလက် စိစစ်အတည်ပြုပြီးပါပြီ။');
      renderDraftEditor(el, ctx, draft.id);
    } catch (err) {
      showToast(err.message, true);
    }
  });
  el.querySelector('#btn-submit-review')?.addEventListener('click', async () => {
    clearTimeout(autosaveTimer);
    await saveNow(true);
    try {
      const res = await apiRequest(`/api/content/drafts/${draft.id}/submit-review`, { method: 'POST' });
      showToast(res.message_my);
      renderDraftEditor(el, ctx, draft.id);
    } catch (err) {
      showToast(err.message, true);
    }
  });
  el.querySelector('#btn-approve-draft')?.addEventListener('click', async () => {
    await saveNow(true);
    try {
      await apiRequest(`/api/content/drafts/${draft.id}/approve`, { method: 'POST' });
      showToast('အကြောင်းအရာကို အတည်ပြုပြီးပါပြီ။');
      renderDraftEditor(el, ctx, draft.id);
    } catch (err) {
      showToast(err.message, true);
    }
  });
  el.querySelector('#btn-record-published')?.addEventListener('click', async () => {
    const url = el.querySelector('#ed-pub-url').value.trim();
    try {
      await apiRequest(`/api/content/drafts/${draft.id}/manual-publish`, { method: 'POST', body: { permalink: url } });
      showToast('တင်ပြီးကြောင်း မှတ်တမ်းတင်ပြီးပါပြီ။');
      renderDraftEditor(el, ctx, draft.id);
    } catch (err) {
      showToast(err.message, true);
    }
  });
  el.querySelector('#btn-copy-caption')?.addEventListener('click', () => {
    const full = `${el.querySelector('#ed-caption').value}\n\n${el.querySelector('#ed-cta').value}\n\n${el.querySelector('#ed-hashtags').value}`.trim();
    copyToClipboard(full);
  });
  el.querySelector('#btn-adapt-tt')?.addEventListener('click', async () => {
    const res = await apiRequest('/api/content/adapt-platform', {
      method: 'POST',
      body: {
        title: el.querySelector('#ed-title').value,
        caption_my: el.querySelector('#ed-caption').value,
        target_platform: 'tiktok',
        cta_my: el.querySelector('#ed-cta').value,
      },
    });
    el.querySelector('#ed-platform').value = 'tiktok';
    el.querySelector('#ed-vscript').value = res.video_script_my;
    showToast('TikTok ဗီဒီယိုပြောစာ ပြင်ဆင်ပေးပြီးပါပြီ။');
  });
  el.querySelector('#btn-check-sim')?.addEventListener('click', () => saveNow(false));
  el.querySelector('#btn-goto-media')?.addEventListener('click', () => ctx.navigate('media'));
  el.querySelector('#btn-attach-media')?.addEventListener('click', async () => {
    const mid = el.querySelector('#sel-attach-media').value;
    if (!mid) return;
    if (!currentMediaIds.includes(mid)) currentMediaIds.push(mid);
    await saveNow(false);
  });
  el.querySelectorAll('.btn-remove-media').forEach((b) => {
    b.addEventListener('click', async () => {
      currentMediaIds = currentMediaIds.filter((id) => id !== b.dataset.mid);
      await saveNow(false);
    });
  });
  el.querySelectorAll('.btn-restore-rev').forEach((b) => {
    b.addEventListener('click', async () => {
      await apiRequest(`/api/content/drafts/${draft.id}/restore/${b.dataset.rid}`, { method: 'POST' });
      showToast('ယခင်ဗားရှင်းကို ပြန်လည်ယူပြီးပါပြီ။');
      renderDraftEditor(el, ctx, draft.id);
    });
  });
  el.querySelectorAll('.btn-sim-action').forEach((b) => {
    b.addEventListener('click', async () => {
      const act = b.dataset.act;
      if (act === 'continue') {
        showToast('ဤခေါင်းစဉ်အတိုင်း ဆက်လက်ပြင်ဆင်နိုင်ပါသည်။');
      } else if (act === 'rewrite') {
        const res = await apiRequest('/api/ai/write', {
          method: 'POST',
          body: { topic: el.querySelector('#ed-title').value, platform: el.querySelector('#ed-platform').value, tone: 'friendly', operation: 'write' },
        });
        el.querySelector('#ed-caption').value = res.caption_my;
        showToast('ရှုထောင့်အသစ်ဖြင့် ပြန်ရေးပေးပြီးပါပြီ။');
      } else if (act === 'video') {
        el.querySelector('#ed-platform').value = 'tiktok';
        el.querySelector('#btn-adapt-tt').click();
      } else if (act === 'infographic') {
        await apiRequest(`/api/content/drafts/${draft.id}`, {
          method: 'PUT',
          body: { ...collectPayload(false), content_format: 'infographic' },
        });
        showToast('Infographic ပုံပြပုံစံသို့ ပြောင်းလဲပြီးပါပြီ။');
      } else if (act === 'reject') {
        await apiRequest(`/api/content/drafts/${draft.id}/reject`, { method: 'POST', body: { reason: 'ယခင်ပို့စ်နှင့် တူညီနေသဖြင့် ပယ်ဖျက်' } });
        showToast('ခေါင်းစဉ်ကို ပယ်ဖျက်ပြီးပါပြီ။');
        ctx.navigate('home');
      }
    });
  });
}

function highlightPhrases(text, phrases = []) {
  let html = escHtml(text || '');
  (phrases || []).forEach((p) => {
    if (!p || p.length < 3) return;
    const ep = escHtml(p);
    html = html.split(ep).join(`<span class="highlight-phrase">${ep}</span>`);
  });
  return html;
}

async function renderAIWritingStudio(el, ctx) {
  el.innerHTML = `
    <div class="card">
      <h2>AI စာရေးလက်ထောက် (Burmese Content Writing Studio)</h2>
      <p class="muted small">စံပယ်၏ တရားဝင် အသိပညာဘဏ်နှင့် ယခင်ပို့စ်များကို ကိုးကား၍ မြန်မာစာမူကြမ်း ပြင်ဆင်ပေးပါသည်။</p>
      <div class="grid-3">
        <div class="field"><label>ခေါင်းစဉ်</label><input type="text" id="aiw-topic" placeholder="ဥပမာ — ဂရန်မြေ အမည်ပြောင်းရာတွင် သိထားသင့်သည်များ" /></div>
        <div class="field"><label>ပလက်ဖောင်း</label><select id="aiw-plat"><option value="facebook">Facebook</option><option value="tiktok">TikTok</option></select></div>
        <div class="field"><label>ရေးသားဟန် (Tone)</label>
          <select id="aiw-tone">
            <option value="educational">ပညာပေး (Educational)</option>
            <option value="friendly">ရင်းနှီးနွေးထွေး (Friendly)</option>
            <option value="formal">တရားဝင် (Formal)</option>
            <option value="concise">တိုတိုရှင်းရှင်း (Concise)</option>
            <option value="relatable">ပေါ့ပါးဖတ်လွယ် (Relatable)</option>
          </select>
        </div>
      </div>
      <div class="btn-row">
        <button class="btn btn-primary" id="btn-aiw-gen">✨ မြန်မာစာမူကြမ်း ရေးပေးပါ</button>
      </div>
      <div id="aiw-output" style="margin-top:1rem"></div>
    </div>
  `;
  el.querySelector('#btn-aiw-gen').addEventListener('click', async () => {
    const topic = el.querySelector('#aiw-topic').value.trim();
    if (!topic) return showToast('ခေါင်းစဉ် အရင်ထည့်ပါ။', true);
    const res = await apiRequest('/api/ai/write', {
      method: 'POST',
      body: { topic, platform: el.querySelector('#aiw-plat').value, tone: el.querySelector('#aiw-tone').value },
    });
    el.querySelector('#aiw-output').innerHTML = `
      <div class="alert alert-info small">${escHtml(res.limitation_note_my || 'AI API ဖြင့် ဖန်တီးပြီး')}</div>
      <textarea id="aiw-result-txt" rows="8">${escHtml(res.caption_my)}</textarea>
      <div class="btn-row" style="margin-top:0.6rem">
        <button class="btn btn-primary" id="btn-aiw-save">💾 မူကြမ်းအဖြစ် သိမ်းပြီး ဆက်ပြင်မည်</button>
        <button class="btn" id="btn-aiw-copy">📋 ကူးယူမည်</button>
      </div>
    `;
    el.querySelector('#btn-aiw-copy').addEventListener('click', () => copyToClipboard(el.querySelector('#aiw-result-txt').value));
    el.querySelector('#btn-aiw-save').addEventListener('click', async () => {
      const created = await apiRequest('/api/content/drafts', {
        method: 'POST',
        body: {
          title: res.title, platform: res.platform, caption_my: el.querySelector('#aiw-result-txt').value,
          video_script_my: res.video_script_my, cta_my: res.cta_my, hashtags: res.hashtags,
          ai_original_output: res.caption_my, ai_provider_used: res.provider_used,
        },
      });
      ctx.navigate('content', { tab: 'editor', id: created.draft.id });
    });
  });
}

async function renderPromptGenerator(el) {
  el.innerHTML = `
    <div class="card">
      <h2>ChatGPT / Gemini / Canva / NoLang ညွှန်ကြားချက် ဖန်တီးရန်</h2>
      <p class="muted small">Prompt Engineering နားလည်စရာ မလိုဘဲ စံပယ်၏ အချက်အလက်အပြည့်အစုံပါသော ညွှန်ကြားချက်ကို အလိုအလျောက် ထုတ်ပေးပါသည်။</p>
      <div class="grid-3">
        <div class="field"><label>အသုံးပြုမည့် AI ကိရိယာ</label>
          <select id="pg-tool">
            <option value="chatgpt_writing">ChatGPT (စာရေးရန်)</option>
            <option value="gemini_writing">Gemini (စာရေးရန်)</option>
            <option value="chatgpt_image">ChatGPT (ဓာတ်ပုံပြင်ရန် — Property Integrity ပါ)</option>
            <option value="gemini_image">Gemini (ဓာတ်ပုံပြင်ရန် — Property Integrity ပါ)</option>
            <option value="google_ai_studio_voice">Google AI Studio (အသံစမ်းသပ်ရန်)</option>
            <option value="nolang_video">NoLang (ပညာပေး ဗီဒီယိုတို)</option>
            <option value="canva_design">Canva (ပိုစတာ ဒီဇိုင်း)</option>
          </select>
        </div>
        <div class="field"><label>ခေါင်းစဉ် / ပုံအကြောင်းအရာ</label><input type="text" id="pg-topic" placeholder="ဥပမာ — ပါမစ်မြေနှင့် ဂရန်မြေ ကွာခြားချက်" /></div>
        <div class="field"><label>ပလက်ဖောင်း</label><select id="pg-plat"><option value="facebook">Facebook</option><option value="tiktok">TikTok</option></select></div>
      </div>
      <button class="btn btn-primary" id="btn-pg-run">⚡ ညွှန်ကြားချက် ထုတ်ပေးပါ</button>
      <div id="pg-out" style="margin-top:1rem"></div>
    </div>
  `;
  el.querySelector('#btn-pg-run').addEventListener('click', async () => {
    const topic = el.querySelector('#pg-topic').value.trim();
    if (!topic) return showToast('ခေါင်းစဉ် ထည့်ပါ။', true);
    const res = await apiRequest('/api/ai/prompt-generator', {
      method: 'POST',
      body: { target_tool: el.querySelector('#pg-tool').value, topic, platform: el.querySelector('#pg-plat').value },
    });
    el.querySelector('#pg-out').innerHTML = `
      <div class="alert alert-info small"><strong>လမ်းညွှန်ချက်:</strong> ${escHtml(res.instructions_my)}<br/>${escHtml(res.handoff_note_my)}</div>
      <textarea id="pg-prompt-box" rows="9" readonly>${escHtml(res.prompt)}</textarea>
      <div class="btn-row" style="margin-top:0.6rem">
        <button class="btn btn-primary" id="btn-pg-copy">📋 ညွှန်ကြားချက် ကူးယူမည်</button>
        <a class="btn" href="${escHtml(res.external_url)}" target="_blank" rel="noopener">↗ ဝဘ်ဆိုက် ဖွင့်ရန်</a>
      </div>
    `;
    el.querySelector('#btn-pg-copy').addEventListener('click', () => copyToClipboard(res.prompt));
  });
}
