import { apiRequest, showToast } from './api.js';
import { escHtml, t } from './i18n.js';
import { renderHomeView } from './views/home.js';
import { renderContentView } from './views/content.js';
import { renderCalendarView } from './views/calendar.js';
import { renderAnalyticsView } from './views/analytics.js';
import { renderMediaView } from './views/media.js';
import { renderTutorialsView } from './views/tutorials.js';
import { renderKnowledgeView } from './views/knowledge.js';
import { renderAdminView } from './views/admin.js';
import { openAssistantDrawer } from './views/assistant.js';

const state = {
  initialized: true,
  bootstrapRequiresToken: false,
  staffOnboardingEnabled: false,
  googleOAuthEnabled: false,
  googleOAuthPrimary: false,
  user: null,
  demoMode: false,
  route: 'home',
  params: {},
};

function parseHash() {
  const raw = (window.location.hash || '#home').slice(1);
  const [path, query] = raw.split('?');
  const params = {};
  if (query) new URLSearchParams(query).forEach((v, k) => { params[k] = v; });
  return { route: path || 'home', params };
}

function applyThemeAndLang() {
  const theme = state.user?.theme || 'light';
  const lang = state.user?.language || 'my';
  document.documentElement.setAttribute('data-theme', theme);
  document.documentElement.setAttribute('lang', lang);
}

function navigate(route, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '')).toString();
  const nextHash = `#${route}${qs ? '?' + qs : ''}`;
  if (window.location.hash === nextHash) renderCurrentRoute();
  else window.location.hash = nextHash;
}

const ctx = {
  get user() { return state.user; },
  get demoMode() { return state.demoMode; },
  get staffOnboardingEnabled() { return state.staffOnboardingEnabled; },
  setUser(u) { state.user = u; applyThemeAndLang(); renderShell(); },
  navigate,
  openAssistant: () => openAssistantDrawer(ctx),
};

function hasPerm(perm) {
  return (state.user?.permissions || []).includes(perm);
}

async function renderCurrentRoute() {
  if (!state.user) return;
  const { route, params } = parseHash();
  state.route = route;
  state.params = params;
  updateActiveNav();
  window.scrollTo({ top: 0, behavior: 'instant' });
  const main = document.getElementById('page-content');
  if (!main) return;
  try {
    if (route === 'home') await renderHomeView(main, ctx);
    else if (route === 'content') await renderContentView(main, ctx, params);
    else if (route === 'calendar') await renderCalendarView(main, ctx, params);
    else if (route === 'analytics') {
      if (!hasPerm('analytics.view')) {
        main.innerHTML = `<div class="alert alert-warning">စာရင်းအင်းအသေးစိတ် ကြည့်ရှုခွင့်သည် လုပ်ငန်းပိုင်ရှင်နှင့် စီမံခန့်ခွဲသူများအတွက် သတ်မှတ်ထားပါသည်။</div>`;
        return;
      }
      await renderAnalyticsView(main, ctx, params);
    }
    else if (route === 'tutorials') await renderTutorialsView(main, ctx, params);
    else if (route === 'media') await renderMediaView(main, ctx, params);
    else if (route === 'knowledge') await renderKnowledgeView(main, ctx, params);
    else if (route === 'admin') await renderAdminView(main, ctx, params);
    else await renderHomeView(main, ctx);
  } catch (err) {
    if (err.status === 401) {
      state.user = null;
      renderAuthGate();
      return;
    }
    main.innerHTML = `<div class="alert alert-danger"><strong>အမှားဖြစ်ပွားပါသည်:</strong> ${escHtml(err.message)}</div>`;
  }
}

function updateActiveNav() {
  document.querySelectorAll('[data-nav]').forEach((el) => {
    el.classList.toggle('active', el.dataset.nav === state.route);
  });
}

function renderShell() {
  applyThemeAndLang();
  const lang = state.user?.language || 'my';
  const canAnalytics = hasPerm('analytics.view');
  const root = document.getElementById('app-root');

  root.innerHTML = `
    <div class="layout">
      <aside class="sidebar" aria-label="ပင်မလမ်းညွှန်">
        <div class="sidebar-brand">
          <img src="/api/media/official-logo" alt="Sabei Real Estate Logo" />
          <div>
            <div class="sidebar-title">SABEI STUDIO</div>
            <div class="sidebar-sub">THET SUITE · 002</div>
          </div>
        </div>

        <div class="nav-section-label">နေ့စဉ်လုပ်ငန်း</div>
        <button class="nav-item" data-nav="home"><span class="nav-icon">🏠</span><span>${t('navHome', lang)}</span></button>
        <button class="nav-item" data-nav="content"><span class="nav-icon">✍️</span><span>${t('navContent', lang)}</span></button>
        <button class="nav-item" data-nav="calendar"><span class="nav-icon">📅</span><span>${t('navCalendar', lang)}</span></button>
        ${canAnalytics ? `<button class="nav-item" data-nav="analytics"><span class="nav-icon">📊</span><span>${t('navAnalytics', lang)}</span></button>` : `<button class="nav-item" data-nav="media"><span class="nav-icon">🖼️</span><span>${t('navMedia', lang)}</span></button>`}
        <button class="nav-item" data-nav="tutorials"><span class="nav-icon">📖</span><span>${t('navTutorials', lang)}</span></button>

        <div class="nav-section-label" style="margin-top:0.65rem">အထောက်အကူပြု ကဏ္ဍများ</div>
        ${canAnalytics ? `<button class="nav-item" data-nav="media"><span class="nav-icon">🖼️</span><span>${t('navMedia', lang)}</span></button>` : ''}
        <button class="nav-item" data-nav="knowledge"><span class="nav-icon">📚</span><span>${t('navKnowledge', lang)}</span></button>
        <button class="nav-item" data-nav="admin"><span class="nav-icon">⚙️</span><span>${t('navSettings', lang)}</span></button>

        <div class="sidebar-footer">
          <div class="small" style="padding:0 0.5rem">
            <strong>${escHtml(state.user.display_name)}</strong>
            <div class="muted" style="font-size:0.75rem">${escHtml(state.user.role_name_my)}</div>
          </div>
          <button class="btn btn-sm" id="btn-theme-toggle">${state.user.theme === 'dark' ? '☀️ ' + t('lightMode', lang) : '🌙 ' + t('darkMode', lang)}</button>
          <button class="btn btn-sm btn-danger" id="btn-logout">${t('logout', lang)}</button>
        </div>
      </aside>

      <div class="main-col">
        ${state.demoMode ? `
          <div class="demo-banner" role="alert">
            <span>🧪 <strong>${t('demoBanner', lang)}</strong></span>
            <button class="btn btn-sm" id="btn-exit-demo">${t('exitDemo', lang)}</button>
          </div>
        ` : ''}

        <header class="topbar">
          <div class="topbar-left">
            <img src="/api/media/official-logo" alt="Sabei" style="width:32px;height:32px;border-radius:6px;object-fit:contain" />
            <div>
              <strong style="font-size:0.95rem;color:var(--bg-brand)">စံပယ် စတူဒီယို</strong>
              <span class="small muted" style="margin-left:0.4rem">· ${escHtml(state.user.preferred_address)} (${escHtml(state.user.role_name_my)})</span>
            </div>
          </div>
          <div class="topbar-right">
            <button class="btn btn-sm btn-primary" id="btn-top-ai">✨ ${t('navAssistant', lang)}</button>
            <button class="btn btn-sm" data-nav="media" title="ဓာတ်ပုံနှင့် ဗီဒီယို">🖼️</button>
            <button class="btn btn-sm" data-nav="admin" title="ဆက်တင်">⚙️</button>
          </div>
        </header>

        <main id="page-content" class="page-content"></main>
      </div>
    </div>

    <nav class="mobile-nav" aria-label="မိုဘိုင်းလမ်းညွှန်">
      <button class="mobile-nav-btn" data-nav="home"><span>🏠</span><span>ပင်မ</span></button>
      <button class="mobile-nav-btn" data-nav="content"><span>✍️</span><span>ပို့စ်</span></button>
      <button class="mobile-nav-btn" data-nav="calendar"><span>📅</span><span>ပြက္ခဒိန်</span></button>
      ${canAnalytics ? `<button class="mobile-nav-btn" data-nav="analytics"><span>📊</span><span>ရလဒ်</span></button>` : `<button class="mobile-nav-btn" data-nav="media"><span>🖼️</span><span>ပုံ</span></button>`}
      <button class="mobile-nav-btn" data-nav="tutorials"><span>📖</span><span>လမ်းညွှန်</span></button>
    </nav>
  `;

  root.querySelectorAll('[data-nav]').forEach((b) => {
    b.addEventListener('click', () => navigate(b.dataset.nav));
  });
  root.querySelector('#btn-top-ai').addEventListener('click', () => openAssistantDrawer(ctx));
  root.querySelector('#btn-theme-toggle').addEventListener('click', async () => {
    const nextTheme = state.user.theme === 'dark' ? 'light' : 'dark';
    const res = await apiRequest('/api/auth/preferences', { method: 'PATCH', body: { theme: nextTheme } });
    state.user = res.user;
    renderShell();
  });
  root.querySelector('#btn-logout').addEventListener('click', async () => {
    await apiRequest('/api/auth/logout', { method: 'POST' });
    state.user = null;
    state.demoMode = false;
    window.history.replaceState({}, '', '/');
    renderAuthGate();
  });
  root.querySelector('#btn-exit-demo')?.addEventListener('click', async () => {
    await apiRequest('/api/admin/demo-mode', { method: 'POST', body: { enabled: false } });
    window.location.reload();
  });

  renderCurrentRoute();
}

async function renderAuthGate() {
  document.documentElement.setAttribute('data-theme', 'light');
  const root = document.getElementById('app-root');
  const urlParams = new URLSearchParams(window.location.search);
  const inviteToken = urlParams.get('invite');
  const resetToken = urlParams.get('reset');

  // Case 0: Safe Single-Use Password Reset (?reset=TOKEN)
  if (resetToken) {
    root.innerHTML = `
      <div class="auth-page">
        <div class="auth-card">
          <div class="auth-brand">
            <img src="/api/media/official-logo" alt="Sabei Real Estate Official Logo" />
            <div>
              <div class="auth-eyebrow">SABEI STUDIO · စကားဝှက်အသစ် သတ်မှတ်ရန်</div>
              <h1 style="font-size:1.25rem;margin:0">စကားဝှက် ပြန်လည်သတ်မှတ်ပါ</h1>
            </div>
          </div>
          <form id="reset-form">
            <div class="field"><label>စကားဝှက်အသစ် (အနည်းဆုံး စာလုံး ၁၀ လုံး)</label><input type="password" id="rs-pass" minlength="10" required /></div>
            <button type="submit" class="btn btn-primary" style="width:100%">စကားဝှက်အသစ် သိမ်းဆည်းမည်</button>
          </form>
        </div>
      </div>
    `;
    root.querySelector('#reset-form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      try {
        const res = await apiRequest('/api/auth/password-reset/complete', {
          method: 'POST',
          body: { token: resetToken, new_password: root.querySelector('#rs-pass').value },
        });
        showToast(res.message_my);
        window.history.replaceState({}, '', '/');
        renderAuthGate();
      } catch (err) {
        showToast(err.message, true);
      }
    });
    return;
  }

  // Case 1: Single-Use Invitation Redemption (?invite=TOKEN)
  if (inviteToken) {
    let invInfo = null;
    try {
      invInfo = await apiRequest(`/api/auth/invitations/verify/${encodeURIComponent(inviteToken)}`);
    } catch (err) {
      root.innerHTML = `<div class="auth-page"><div class="auth-card"><div class="alert alert-danger">${escHtml(err.message)}</div><a class="btn btn-primary" href="/">ဝင်ရောက်ရန် စာမျက်နှာသို့</a></div></div>`;
      return;
    }
    root.innerHTML = `
      <div class="auth-page">
        <div class="auth-card">
          <div class="auth-brand">
            <img src="/api/media/official-logo" alt="Sabei Real Estate Official Logo" />
            <div>
              <div class="auth-eyebrow">SABEI STUDIO · ဖိတ်ကြားချက် အတည်ပြုရန်</div>
              <h1 style="font-size:1.25rem;margin:0">မင်္ဂလာပါ ${escHtml(invInfo.invitee_name)}</h1>
            </div>
          </div>
          <p class="small muted">အခန်းကဏ္ဍ: <strong>${escHtml(invInfo.role_name_my)}</strong> — စံပယ် စတူဒီယိုထဲ ဝင်ရောက်ရန် သင့်ကိုယ်ပိုင် အီးမေးလ်နှင့် စကားဝှက် သတ်မှတ်ပါ။</p>
          <form id="redeem-form">
            <div class="field"><label>အမည်</label><input type="text" id="r-name" value="${escHtml(invInfo.invitee_name)}" required /></div>
            <div class="field"><label>နှုတ်ဆက်ခေါ်ဝေါ်စေလိုသော အမည်</label><input type="text" id="r-addr" value="${escHtml(invInfo.preferred_address || invInfo.invitee_name)}" required /></div>
            <div class="field"><label>အီးမေးလ်</label><input type="email" id="r-email" value="${escHtml(invInfo.invitee_email || '')}" required /></div>
            <div class="field"><label>စကားဝှက်အသစ် (အနည်းဆုံး စာလုံး ၁၀ လုံး)</label><input type="password" id="r-pass" minlength="10" required /></div>
            <button type="submit" class="btn btn-primary" style="width:100%">အကောင့်ဖွင့်ပြီး ဝင်ရောက်မည်</button>
          </form>
        </div>
      </div>
    `;
    root.querySelector('#redeem-form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      try {
        const res = await apiRequest('/api/auth/invitations/redeem', {
          method: 'POST',
          body: {
            token: inviteToken,
            display_name: root.querySelector('#r-name').value.trim(),
            preferred_address: root.querySelector('#r-addr').value.trim(),
            email: root.querySelector('#r-email').value.trim(),
            password: root.querySelector('#r-pass').value,
          },
        });
        window.history.replaceState({}, '', '/');
        state.user = res.user;
        renderShell();
      } catch (err) {
        showToast(err.message, true);
      }
    });
    return;
  }

  // Case 2: Initial First-Time Setup (Protected in production by SABEI_BOOTSTRAP_TOKEN)
  if (!state.initialized) {
    root.innerHTML = `
      <div class="auth-page">
        <div class="auth-card">
          <div class="auth-brand">
            <img src="/api/media/official-logo" alt="Sabei Real Estate Official Logo" />
            <div>
              <div class="auth-eyebrow">THET SUITE · PRODUCT 002</div>
              <h1 style="font-size:1.25rem;margin:0">SABEI STUDIO စတင်သတ်မှတ်ရန်</h1>
            </div>
          </div>
          <p class="small muted">ပထမဆုံး နည်းပညာစီမံခန့်ခွဲသူ (Technical Administrator) အကောင့် ဖန်တီးပြီးမှ ဝန်ထမ်းများအတွက် ဖိတ်ကြားလင့်ခ် ထုတ်ပေးနိုင်ပါသည်။</p>
          <form id="boot-form">
            <div class="field"><label>အမည်</label><input type="text" id="b-name" value="Thet" required /></div>
            <div class="field"><label>အီးမေးလ်</label><input type="email" id="b-email" required /></div>
            <div class="field"><label>စကားဝှက် (အနည်းဆုံး ၁၀ လုံး)</label><input type="password" id="b-pass" minlength="10" required /></div>
            ${state.bootstrapRequiresToken ? '<div class="field"><label>Production Bootstrap Token</label><input type="password" id="b-token" required /></div>' : ''}
            <button type="submit" class="btn btn-primary" style="width:100%">စီမံခန့်ခွဲသူ အကောင့်ဖန်တီးမည်</button>
          </form>
        </div>
      </div>
    `;
    root.querySelector('#boot-form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      try {
        const res = await apiRequest('/api/auth/bootstrap', {
          method: 'POST',
          body: {
            display_name: root.querySelector('#b-name').value.trim(),
            preferred_address: root.querySelector('#b-name').value.trim(),
            email: root.querySelector('#b-email').value.trim(),
            password: root.querySelector('#b-pass').value,
            bootstrap_token: root.querySelector('#b-token')?.value || '',
          },
        });
        state.initialized = true;
        state.user = res.user;
        renderShell();
      } catch (err) {
        showToast(err.message, true);
      }
    });
    return;
  }

  // Case 3: Standard Private Website Sign In (Continue with Google primary when configured; emergency recovery collapsed!)
  const passwordFormHtml = `
    <form id="login-form">
      <div class="field"><label for="l-email">အီးမေးလ်</label><input type="email" id="l-email" autocomplete="email" required /></div>
      <div class="field"><label for="l-pass">စကားဝှက်</label><input type="password" id="l-pass" autocomplete="current-password" required /></div>
      <button type="submit" class="btn ${state.googleOAuthEnabled ? '' : 'btn-primary'}" style="width:100%">စနစ်ထဲသို့ ဝင်ရောက်မည်</button>
    </form>
  `;
  root.innerHTML = `
    <div class="auth-page">
      <div class="auth-card">
        <div class="auth-brand">
          <img src="/api/media/official-logo" alt="Sabei Real Estate Official Logo" />
          <div>
            <div class="auth-eyebrow">THET SUITE · PRODUCT 002</div>
            <h1 style="font-size:1.3rem;margin:0">SABEI STUDIO</h1>
          </div>
        </div>
        <p class="small muted">စံပယ် အိမ်ခြံမြေအကျိုးဆောင်နှင့် ဥပဒေကုမ္ပဏီ — ခွင့်ပြုထားသော သီးသန့်အကောင့်များဖြင့်သာ ဝင်ရောက်နိုင်ပါသည်။</p>
        ${state.googleOAuthEnabled ? `
          <a href="/api/auth/google/start" class="btn btn-primary" id="btn-google-signin" style="width:100%;display:block;text-align:center;margin-bottom:0.85rem;padding:0.75rem 1rem;white-space:normal;line-height:1.45;box-sizing:border-box">
            <span>🔐 Continue with Google</span>
            <span style="display:block;font-size:0.86rem;font-weight:500;opacity:0.95">Google အကောင့်ဖြင့် ဝင်ရောက်မည်</span>
          </a>
          <p class="small muted" style="text-align:center;margin-top:0;margin-bottom:0.85rem">ခွင့်ပြုထားသော Thet နှင့် မေမေ Google အကောင့် ၂ ခုသာ ဝင်ရောက်နိုင်ပါသည်။</p>
          <details style="margin-top:0.5rem">
            <summary class="small muted" style="cursor:pointer">⚙️ နည်းပညာစီမံခန့်ခွဲသူ အရေးပေါ်ဝင်ရောက်ရန် (Emergency Admin Recovery)</summary>
            <div style="margin-top:0.75rem">${passwordFormHtml}</div>
          </details>
        ` : `
          ${passwordFormHtml}
        `}
      </div>
    </div>
  `;
  root.querySelector('#login-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      const res = await apiRequest('/api/auth/login', {
        method: 'POST',
        body: {
          email: root.querySelector('#l-email').value.trim(),
          password: root.querySelector('#l-pass').value,
        },
      });
      state.user = res.user;
      renderShell();
    } catch (err) {
      showToast(err.message, true);
    }
  });
}

async function init() {
  window.addEventListener('hashchange', renderCurrentRoute);
  try {
    const st = await apiRequest('/api/auth/status');
    state.initialized = st.initialized;
    state.bootstrapRequiresToken = Boolean(st.bootstrap_requires_token);
    state.staffOnboardingEnabled = Boolean(st.staff_onboarding_enabled);
    state.googleOAuthEnabled = Boolean(st.google_oauth_enabled);
    state.googleOAuthPrimary = Boolean(st.google_oauth_primary);
    state.demoMode = Boolean(st.demo_mode);
    state.user = st.user;
    if (state.user) renderShell();
    else renderAuthGate();
  } catch (err) {
    document.getElementById('app-root').innerHTML = `<div class="auth-page"><div class="auth-card"><div class="alert alert-danger">${escHtml(err.message)}</div></div></div>`;
  }
}

init();
