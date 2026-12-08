import { apiRequest, showToast } from '../api.js';
import { escHtml, statusBadgeClass } from '../i18n.js';

export async function renderKnowledgeView(container, ctx, params = {}) {
  const tab = params.tab || 'kb';
  container.innerHTML = `
    <div class="card-header">
      <div>
        <h1>အသိပညာဘဏ်နှင့် မြန်မာအိမ်ခြံမြေ သုတေသန</h1>
        <p class="muted small" style="margin:0">စံပယ်၏ အတည်ပြုပြီး အချက်အလက်များ၊ တရားဝင်ဝဘ်ဆိုက် စစ်ဆေးတင်သွင်းမှုနှင့် ဈေးကွက်သုတေသန</p>
      </div>
      <button class="btn btn-sm btn-accent" id="btn-web-sync">🌐 ဝဘ်ဆိုက်အချက်အလက် အသစ်စစ်ရန်</button>
    </div>
    <div class="tabs">
      <button class="tab-btn ${tab === 'kb' ? 'active' : ''}" data-ktab="kb">စံပယ် အသိပညာဘဏ်</button>
      <button class="tab-btn ${tab === 'research' ? 'active' : ''}" data-ktab="research">မြန်မာအိမ်ခြံမြေ သုတေသန</button>
    </div>
    <div id="kb-sub"></div>
  `;
  container.querySelectorAll('[data-ktab]').forEach((b) => {
    b.addEventListener('click', () => ctx.navigate('knowledge', { tab: b.dataset.ktab }));
  });
  container.querySelector('#btn-web-sync').addEventListener('click', async () => {
    try {
      const res = await apiRequest('/api/website-sync/check', { method: 'POST' });
      showToast(res.status === 'pending_review' ? 'ဝဘ်ဆိုက်မှ အချက်အလက် စစ်ဆေးပြီး Review Queue ထဲ ထည့်ပြီးပါပြီ။' : res.message_my, res.status !== 'pending_review');
    } catch (err) {
      showToast(err.message, true);
    }
  });

  const sub = container.querySelector('#kb-sub');
  if (tab === 'kb') await renderKnowledgeBase(sub, ctx);
  else await renderResearchCentre(sub, ctx);
}

async function renderKnowledgeBase(el, ctx) {
  const res = await apiRequest('/api/knowledge');
  const entries = res.entries || [];
  el.innerHTML = `
    <div class="card">
      <h3>＋ အသိပညာအချက်အလက် အသစ်ထည့်ရန်</h3>
      <div class="grid-2">
        <div class="field"><label>ခေါင်းစဉ် (မြန်မာ)</label><input type="text" id="kb-title" /></div>
        <div class="field"><label>အမျိုးအစား</label>
          <select id="kb-cat">
            <option value="educational_topics">ပညာပေး ခေါင်းစဉ်များ</option>
            <option value="approved_legal_terminology">ဥပဒေအသုံးအနှုန်းများ</option>
            <option value="faq">အမေးများသော မေးခွန်းများ</option>
            <option value="verified_regulatory">အတည်ပြုပြီး စည်းမျဉ်းကိုးကားချက်</option>
            <option value="marketing_strategy">စျေးကွက်မဟာဗျူဟာ</option>
            <option value="services">ဝန်ဆောင်မှုများ</option>
          </select>
        </div>
      </div>
      <div class="field"><label>အကြောင်းအရာ</label><textarea id="kb-content" rows="3"></textarea></div>
      <div style="display:flex;gap:1rem;align-items:center;margin-bottom:0.75rem" class="small">
        <label><input type="checkbox" id="kb-conf" /> လျှို့ဝှက်အချက်အလက် (ပြင်ပ AI သို့ မပို့ရ)</label>
      </div>
      <button class="btn btn-primary btn-sm" id="btn-kb-add">သိမ်းဆည်းမည်</button>
    </div>

    ${entries.map((e) => `
      <div class="card">
        <div class="card-header" style="margin-bottom:0.35rem">
          <div>
            <strong>${escHtml(e.title_my)}</strong>
            <div class="small muted">${escHtml(e.category)} · v${e.version} · ရင်းမြစ်: ${escHtml(e.source_name || 'Sabei')}</div>
          </div>
          <div class="btn-row">
            <span class="badge ${statusBadgeClass(e.verification_status)}">${escHtml(e.verification_status)}</span>
            ${e.is_confidential ? '<span class="badge badge-red">🔒 Confidential</span>' : ''}
          </div>
        </div>
        <p class="small" style="white-space:pre-wrap;margin:0">${escHtml(e.content_my)}</p>
      </div>
    `).join('')}
  `;
  el.querySelector('#btn-kb-add').addEventListener('click', async () => {
    const title = el.querySelector('#kb-title').value.trim();
    const content = el.querySelector('#kb-content').value.trim();
    if (!title || !content) return showToast('ခေါင်းစဉ်နှင့် အကြောင်းအရာ ထည့်ပါ။', true);
    await apiRequest('/api/knowledge', {
      method: 'POST',
      body: {
        title_my: title,
        category: el.querySelector('#kb-cat').value,
        content_my: content,
        is_confidential: el.querySelector('#kb-conf').checked,
      },
    });
    showToast('အသိပညာဘဏ်တွင် ထည့်သွင်းပြီးပါပြီ။');
    renderKnowledgeBase(el, ctx);
  });
}

async function renderResearchCentre(el, ctx) {
  const res = await apiRequest('/api/research');
  const articles = res.articles || [];
  el.innerHTML = `
    <div class="card">
      <h3>＋ မြန်မာအိမ်ခြံမြေ သတင်း/စည်းမျဉ်း သုတေသန မှတ်တမ်းထည့်ရန်</h3>
      <div class="grid-3">
        <div class="field"><label>ခေါင်းစဉ်</label><input type="text" id="res-title" /></div>
        <div class="field"><label>ထုတ်ဝေသည့်ဌာန / သတင်းဌာန</label><input type="text" id="res-pub" /></div>
        <div class="field"><label>သက်ဆိုင်သည့် ဒေသ/မြို့နယ်</label><input type="text" id="res-jur" value="ရန်ကုန်တိုင်း / မြောက်ဒဂုံ" /></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>မူရင်းလင့်ခ် (URL)</label><input type="url" id="res-url" placeholder="https://..." /></div>
        <div class="field"><label>အမျိုးအစား ခွဲခြားချက်</label>
          <select id="res-cls">
            <option value="confirmed_fact">အတည်ပြုပြီး အချက်အလက် (Confirmed Fact)</option>
            <option value="reported_information" selected>သတင်းဖော်ပြချက် (Reported Info)</option>
            <option value="estimate">ခန့်မှန်းချက် (Estimate)</option>
            <option value="unverified_claim">မစိစစ်ရသေး (Unverified)</option>
          </select>
        </div>
      </div>
      <div class="field"><label>အကျဉ်းချုပ် (မြန်မာ)</label><textarea id="res-sum" rows="3"></textarea></div>
      <button class="btn btn-primary btn-sm" id="btn-res-add">သုတေသန မှတ်တမ်းတင်မည်</button>
    </div>

    ${articles.length ? articles.map((a) => `
      <div class="card">
        <div class="card-header" style="margin-bottom:0.35rem">
          <div>
            <strong>${escHtml(a.source_title)}</strong>
            <div class="small muted">${escHtml(a.publisher)} · ဒေသ: ${escHtml(a.jurisdiction)} · ${escHtml(a.classification)}</div>
          </div>
          <div class="btn-row">
            <span class="badge ${statusBadgeClass(a.verification_status)}">${escHtml(a.verification_status)}</span>
            ${a.verification_status !== 'verified' ? `<button class="btn btn-sm btn-primary btn-ver-res" data-id="${escHtml(a.id)}">✓ အတည်ပြုမည်</button>` : ''}
          </div>
        </div>
        <p class="small">${escHtml(a.summary_my)}</p>
        ${a.source_url ? `<a class="small" href="${escHtml(a.source_url)}" target="_blank" rel="noopener">↗ မူရင်းလင့်ခ်</a>` : ''}
      </div>
    `).join('') : '<div class="empty-state small">သုတေသနမှတ်တမ်း မရှိသေးပါ။ တရားဝင် ဌာနဆိုင်ရာ ထုတ်ပြန်ချက်များနှင့် သတင်းအကျဉ်းများကို ထည့်သွင်းသိမ်းဆည်းနိုင်ပါသည်။</div>'}
  `;
  el.querySelector('#btn-res-add').addEventListener('click', async () => {
    try {
      await apiRequest('/api/research', {
        method: 'POST',
        body: {
          source_title: el.querySelector('#res-title').value.trim(),
          publisher: el.querySelector('#res-pub').value.trim(),
          jurisdiction: el.querySelector('#res-jur').value.trim(),
          source_url: el.querySelector('#res-url').value.trim(),
          classification: el.querySelector('#res-cls').value,
          summary_my: el.querySelector('#res-sum').value.trim(),
        },
      });
      showToast('သုတေသနမှတ်တမ်း သိမ်းဆည်းပြီးပါပြီ။');
      renderResearchCentre(el, ctx);
    } catch (err) {
      showToast(err.message, true);
    }
  });
  el.querySelectorAll('.btn-ver-res').forEach((b) => {
    b.addEventListener('click', async () => {
      await apiRequest(`/api/research/${b.dataset.id}/verify?verification_status=verified`, { method: 'PATCH' });
      showToast('သုတေသနအချက်အလက် အတည်ပြုပြီးပါပြီ။');
      renderResearchCentre(el, ctx);
    });
  });
}
