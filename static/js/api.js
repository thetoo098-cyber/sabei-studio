// Clean Fetch API client with automatic CSRF double-submit header, session cookies & Burmese error handling

export class ApiError extends Error {
  constructor(message, status = 0, payload = null) {
    super(message);
    this.status = status;
    this.payload = payload;
  }
}

function readCookie(name) {
  const m = document.cookie.match(new RegExp('(?:^|; )' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '=([^;]*)'));
  return m ? decodeURIComponent(m[1]) : '';
}

export async function apiRequest(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = readCookie('sabei_csrf');
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const opts = {
    credentials: 'same-origin',
    ...options,
    method,
    headers,
  };
  if (opts.body && !(opts.body instanceof FormData) && typeof opts.body === 'object') {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (err) {
    throw new ApiError('အင်တာနက် သို့မဟုတ် ဆာဗာချိတ်ဆက်မှု ပြတ်တောက်နေပါသည်။ ခဏအကြာတွင် ပြန်လည်ကြိုးစားပါ။', 0);
  }
  const ct = res.headers.get('content-type') || '';
  const data = ct.includes('application/json') ? await res.json().catch(() => ({})) : await res.text();
  if (!res.ok) {
    if (res.status === 502 || res.status === 503 || res.status === 504) {
      throw new ApiError('ဆာဗာ ပြန်လည်နိုးထနေပါသည် (စက္ကန့် ၃၀ မှ ၆၀ ခန့် ကြာနိုင်ပါသည်)။ ခဏစောင့်ပြီး ပြန်လည်ကြိုးစားပါ။', res.status, data);
    }
    const msg = (data && (data.detail || data.message_my || data.error)) || `စနစ်အမှား (${res.status})`;
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), res.status, data);
  }
  return data;
}

export function showToast(message, isError = false) {
  const root = document.getElementById('toast-container');
  if (!root) return;
  const el = document.createElement('div');
  el.className = `toast ${isError ? 'error' : ''}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => el.remove(), 4600);
}

export async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    showToast('စာသားကို ကူးယူပြီးပါပြီ။');
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
    showToast('စာသားကို ကူးယူပြီးပါပြီ။');
  }
}
