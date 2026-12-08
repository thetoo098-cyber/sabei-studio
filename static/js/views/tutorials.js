import { apiRequest, copyToClipboard, showToast } from '../api.js';
import { escHtml } from '../i18n.js';

export async function renderTutorialsView(container, ctx, params = {}) {
  const res = await apiRequest('/api/tutorials');
  const tutorials = res.tutorials || [];
  let selectedSlug = params.slug || (tutorials[0] ? tutorials[0].slug : null);
  let active = tutorials.find((t) => t.slug === selectedSlug) || tutorials[0];

  container.innerHTML = `
    <div class="card-header">
      <div>
        <h1>အသုံးပြုနည်း လမ်းညွှန် (Burmese Tutorial Academy)</h1>
        <p class="muted small" style="margin:0">နည်းပညာအခေါ်အဝေါ် ရှုပ်ထွေးမှုမရှိဘဲ တစ်ဆင့်ချင်း လက်တွေ့အသုံးပြုနိုင်သော မြန်မာလမ်းညွှန်များ</p>
      </div>
    </div>

    <!-- Conversational Tutorial Assistant (Section 53) -->
    <div class="card card-highlight">
      <h3>💬 လမ်းညွှန်မေးခွန်း တိုက်ရိုက်မေးရန်</h3>
      <div style="display:flex;gap:0.5rem;flex-wrap:wrap">
        <input type="text" id="tut-ask-q" placeholder="ဥပမာ — TikTok မှာ ဗီဒီယို ဘယ်လိုတင်ရမလဲ။ / Facebook မှာ တင်ချိန် ဘယ်လိုသတ်မှတ်ရမလဲ။" style="flex:1;min-width:220px" />
        <button class="btn btn-primary" id="btn-tut-ask">မေးမည်</button>
      </div>
      <div id="tut-ask-ans" style="margin-top:0.75rem"></div>
    </div>

    <div class="grid-2" style="grid-template-columns:minmax(240px, 300px) 1fr;align-items:start">
      <!-- Tutorial List -->
      <div class="card" style="padding:0.65rem">
        ${tutorials.map((t) => `
          <button class="nav-item ${active && active.slug === t.slug ? 'active' : ''} btn-sel-tut" data-slug="${escHtml(t.slug)}">
            <span>📘</span>
            <span style="font-size:0.88rem">${escHtml(t.tool_name)}</span>
          </button>
        `).join('')}
      </div>

      <!-- Selected Tutorial Detail -->
      ${active ? `
        <div class="card">
          <div class="card-header">
            <div>
              <span class="badge badge-green">${escHtml(active.tool_name)}</span>
              <span class="small muted" style="margin-left:0.5rem">နောက်ဆုံးစိစစ်ရက်: ${escHtml(active.last_verified_date)}</span>
              <h2 style="margin-top:0.35rem">${escHtml(active.title_my)}</h2>
            </div>
            <a class="btn btn-sm btn-primary" href="${escHtml(active.official_url)}" target="_blank" rel="noopener">↗ တရားဝင် ဝဘ်ဆိုက်ဖွင့်ရန်</a>
          </div>
          <p>${escHtml(active.intro_my)}</p>
          <div class="alert alert-info small"><strong>ဘာအတွက် အသုံးဝင်သလဲ:</strong> ${escHtml(active.use_cases_my)}</div>

          <h3 style="margin-top:1rem">လက်တွေ့ အဆင့်ဆင့် လမ်းညွှန်</h3>
          ${(active.steps || []).map((s) => `
            <div style="border:1px solid var(--border-subtle);border-radius:10px;padding:0.85rem;margin-bottom:0.65rem;background:var(--bg-surface-alt)">
              <strong>အဆင့် ${s.step_number}။ ${escHtml(s.title_my)}</strong>
              <p class="small" style="margin:0.3rem 0">${escHtml(s.instruction_my)}</p>
              ${s.example_my ? `<div class="small muted">💡 ${escHtml(s.example_my)}</div>` : ''}
              ${s.illustration_note_my ? `<div class="small muted" style="font-style:italic">🖼️ ${escHtml(s.illustration_note_my)}</div>` : ''}
            </div>
          `).join('')}

          ${(active.copyable_prompts || []).length ? `
            <h3>ကူးယူသုံးနိုင်သော နမူနာညွှန်ကြားချက်များ</h3>
            ${active.copyable_prompts.map((p) => `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;padding:0.6rem 0.75rem;border:1px solid var(--border-subtle);border-radius:8px;margin-bottom:0.5rem">
                <span class="small">${escHtml(p)}</span>
                <button class="btn btn-sm btn-copy-tut" data-txt="${escHtml(p)}">📋 ကူးယူ</button>
              </div>
            `).join('')}
          ` : ''}

          <div class="grid-2" style="margin-top:1rem">
            <div class="alert alert-warning small" style="margin:0"><strong>သတိပြုရန် ကန့်သတ်ချက်:</strong><br/>${escHtml(active.limitations_my)}</div>
            <div class="alert" style="margin:0;background:var(--bg-surface-alt)" class="small"><strong>အဖြစ်များသော အမှားနှင့် ဖြေရှင်းနည်း:</strong><br/>${escHtml(active.common_errors_my)} — ${escHtml(active.troubleshooting_my)}</div>
          </div>
          <p class="small" style="margin-top:0.75rem"><strong>ရရှိမည့်ရလဒ်:</strong> ${escHtml(active.expected_result_my)}</p>
        </div>
      ` : ''}
    </div>
  `;

  container.querySelectorAll('.btn-sel-tut').forEach((b) => {
    b.addEventListener('click', () => ctx.navigate('tutorials', { slug: b.dataset.slug }));
  });
  container.querySelectorAll('.btn-copy-tut').forEach((b) => {
    b.addEventListener('click', () => copyToClipboard(b.dataset.txt));
  });
  container.querySelector('#btn-tut-ask').addEventListener('click', async () => {
    const q = container.querySelector('#tut-ask-q').value.trim();
    if (!q) return showToast('မေးခွန်း ထည့်ပါ။', true);
    const ans = await apiRequest('/api/tutorials/ask', { method: 'POST', body: { question: q } });
    container.querySelector('#tut-ask-ans').innerHTML = `
      <div class="alert alert-info" style="white-space:pre-wrap;margin:0">${escHtml(ans.answer_my)}</div>
    `;
  });
}
