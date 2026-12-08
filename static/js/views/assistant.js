import { apiRequest, showToast } from '../api.js';
import { escHtml } from '../i18n.js';

const chatHistory = [];

export function openAssistantDrawer(ctx) {
  const root = document.getElementById('assistant-drawer-root');
  if (!root) return;
  const addr = ctx.user?.preferred_address || 'မေမေ';

  if (!chatHistory.length) {
    chatHistory.push({
      role: 'ai',
      text: `မင်္ဂလာပါ ${addr}။ ဒီနေ့ စံပယ်အတွက် ဘာကူညီပေးရမလဲ။`,
    });
  }

  const quickPrompts = [
    'ဒီနေ့ ဘာတင်ရမလဲ။',
    'ဘယ်အချိန်တင်ရင် ကောင်းမလဲ။',
    'ဂရန်မြေ အကြောင်း တင်ဖူးလား။',
    'ဒီလ ဘယ်အကြောင်းအရာ လူကြိုက်အများဆုံးလဲ။',
    'TikTok မှာ ဗီဒီယို ဘယ်လိုတင်ရမလဲ။',
    'စံပယ်အမှတ်တံဆိပ် ထည့်ပေးပါ။',
  ];

  function draw() {
    root.innerHTML = `
      <div class="drawer-backdrop" id="ai-backdrop">
        <div class="drawer-panel" role="dialog" aria-label="စံပယ် AI လက်ထောက်">
          <div style="padding:0.9rem 1.1rem;border-bottom:1px solid var(--border-subtle);display:flex;justify-content:space-between;align-items:center;background:var(--bg-brand);color:#fff">
            <div>
              <strong>✨ စံပယ် AI လက်ထောက်</strong>
              <div style="font-size:0.75rem;opacity:0.85">စံပယ်ဒေတာအစစ်ဖြင့် ကူညီပေးပါသည်</div>
            </div>
            <button id="ai-close" class="btn btn-sm" style="background:rgba(255,255,255,0.18);color:#fff;border:none">✕</button>
          </div>
          <div class="chat-messages" id="ai-msg-list">
            ${chatHistory.map((m, idx) => `
              <div class="chat-bubble ${m.role === 'user' ? 'chat-user' : 'chat-ai'}">
                <div>${escHtml(m.text)}</div>
                ${m.action_route ? `<div style="margin-top:0.5rem"><button class="btn btn-sm btn-primary ai-go-route" data-route="${escHtml(m.action_route)}">သက်ဆိုင်ရာ စာမျက်နှာဖွင့်ရန် →</button></div>` : ''}
                ${m.pending_action && !m.confirmed ? `<div style="margin-top:0.5rem"><button class="btn btn-sm btn-accent ai-confirm-btn" data-idx="${idx}">✔ ${escHtml(m.pending_action.label_my)}</button></div>` : ''}
              </div>
            `).join('')}
          </div>
          <div style="padding:0.5rem 0.9rem;border-top:1px solid var(--border-subtle);display:flex;flex-wrap:wrap;gap:0.35rem;background:var(--bg-surface-alt)">
            ${quickPrompts.map((p) => `<button class="btn btn-sm ai-quick-pill" data-q="${escHtml(p)}" style="font-size:0.76rem;min-height:30px">${escHtml(p)}</button>`).join('')}
          </div>
          <form id="ai-form" style="padding:0.75rem 0.9rem;border-top:1px solid var(--border-subtle);display:flex;gap:0.5rem">
            <input type="text" id="ai-input" placeholder="မေးလိုသည်ကို မြန်မာလို ရိုက်ထည့်ပါ..." autocomplete="off" />
            <button type="submit" class="btn btn-primary">ပို့မည်</button>
          </form>
        </div>
      </div>
    `;

    const msgList = root.querySelector('#ai-msg-list');
    if (msgList) msgList.scrollTop = msgList.scrollHeight;

    root.querySelector('#ai-close').addEventListener('click', () => { root.innerHTML = ''; });
    root.querySelector('#ai-backdrop').addEventListener('click', (e) => {
      if (e.target.id === 'ai-backdrop') root.innerHTML = '';
    });

    async function sendText(text, confirmAction = null) {
      if (!text && !confirmAction) return;
      if (text) chatHistory.push({ role: 'user', text });
      draw();
      try {
        const res = await apiRequest('/api/ai/assistant', {
          method: 'POST',
          body: { message: text || 'confirm', confirm_action: confirmAction },
        });
        chatHistory.push({
          role: 'ai',
          text: res.reply_my,
          action_route: res.action_route,
          pending_action: res.requires_confirmation ? res.pending_action : null,
        });
      } catch (err) {
        chatHistory.push({ role: 'ai', text: err.message });
      }
      draw();
    }

    root.querySelector('#ai-form').addEventListener('submit', (ev) => {
      ev.preventDefault();
      const inp = root.querySelector('#ai-input');
      const val = inp.value.trim();
      if (val) sendText(val);
    });
    root.querySelectorAll('.ai-quick-pill').forEach((b) => {
      b.addEventListener('click', () => sendText(b.dataset.q));
    });
    root.querySelectorAll('.ai-go-route').forEach((b) => {
      b.addEventListener('click', () => {
        root.innerHTML = '';
        window.location.hash = b.dataset.route;
      });
    });
    root.querySelectorAll('.ai-confirm-btn').forEach((b) => {
      b.addEventListener('click', async () => {
        const item = chatHistory[Number(b.dataset.idx)];
        if (!item || !item.pending_action) return;
        item.confirmed = true;
        showToast('အတည်ပြုပြီး လုပ်ဆောင်နေပါသည်...');
        await sendText('', item.pending_action);
      });
    });
  }

  draw();
}
