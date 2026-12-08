import { apiRequest, showToast } from '../api.js';
import { escHtml } from '../i18n.js';

const ASPECT_PRESETS = {
  original: { label: 'မူရင်းအချိုးအတိုင်း (Original)', w: null, h: null },
  fb_portrait: { label: 'Facebook Portrait (4:5 · 1080×1350)', w: 1080, h: 1350 },
  fb_square: { label: 'Facebook Square (1:1 · 1080×1080)', w: 1080, h: 1080 },
  fb_landscape: { label: 'Facebook Landscape (16:9 · 1280×720)', w: 1280, h: 720 },
  tiktok_vertical: { label: 'TikTok / Reels Vertical (9:16 · 1080×1920)', w: 1080, h: 1920 },
};

function applyUnsharpSharpen(ctx, w, h, amount) {
  if (!amount || amount <= 0) return;
  const imgData = ctx.getImageData(0, 0, w, h);
  const src = imgData.data;
  const out = new Uint8ClampedArray(src);
  const k = Math.min(1.0, amount / 100) * 0.65;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const idx = (y * w + x) * 4;
      for (let c = 0; c < 3; c++) {
        const center = src[idx + c];
        const neighbors =
          (src[((y - 1) * w + x) * 4 + c] +
            src[((y + 1) * w + x) * 4 + c] +
            src[(y * w + (x - 1)) * 4 + c] +
            src[(y * w + (x + 1)) * 4 + c]) *
          0.25;
        out[idx + c] = Math.max(0, Math.min(255, Math.round(center + (center - neighbors) * k * 2.2)));
      }
    }
  }
  imgData.data.set(out);
  ctx.putImageData(imgData, 0, 0);
}

export async function renderMediaView(container, ctx, params = {}) {
  const [mediaRes, brandRes] = await Promise.all([
    apiRequest('/api/media'),
    apiRequest('/api/brand-assets'),
  ]);
  const assets = (mediaRes.assets || []).filter((a) => a.media_type === 'image');
  const presets = mediaRes.export_presets || {};
  const st = mediaRes.storage || {};
  let selectedId = params.id || (assets[0] ? assets[0].id : null);
  let selected = assets.find((a) => a.id === selectedId) || null;
  let sliderPct = 50;

  container.innerHTML = `
    <div class="card-header">
      <div>
        <h1>ဓာတ်ပုံ ပြင်ဆင်ရန်နှင့် စံပယ်တံဆိပ်ထည့်ရန် (Image Studio)</h1>
        <p class="muted small" style="margin:0">ဘရောက်ဇာထဲတွင် တိုက်ရိုက် စံပယ်အမှတ်တံဆိပ်ထည့်ခြင်း၊ ဖြတ်ညှိခြင်း၊ အရောင်ကြည်လင်စေခြင်းနှင့် သင့်စက်ထဲသို့ ချက်ချင်းဒေါင်းလုဒ်ဆွဲခြင်း</p>
      </div>
      <div class="btn-row">
        <a class="btn btn-sm btn-primary" href="/api/media/official-logo" download="sabei_official_logo.png">⬇ တရားဝင် စံပယ်တံဆိပ် PNG</a>
        <button class="btn btn-sm" id="btn-ext-photo-prompt">🤖 AI ပုံပြင်ညွှန်ကြားချက်</button>
      </div>
    </div>

    <!-- Primary Browser-Side Lightweight Image Studio (Zero Server RAM & Zero Permanent Storage — Section 4) -->
    <div class="card card-highlight">
      <div class="card-header">
        <div>
          <h3>⚡ ဘရောက်ဇာတွင်း ဓာတ်ပုံပြင်ဆင်ခြင်းနှင့် တံဆိပ်ထည့်ခြင်း</h3>
          <p class="small muted" style="margin:0">ပုံများကို ဆာဗာပေါ်သို့ အမြဲတမ်း မတင်ဘဲ သင့်စက်ထဲတွင်သာ မြန်ဆန်လုံခြုံစွာ ပြင်ဆင်ဒေါင်းလုဒ်ဆွဲနိုင်ပါသည်။</p>
        </div>
        <span class="badge badge-green">Browser-Side · Direct Download</span>
      </div>

      <div class="grid-3" style="align-items:end">
        <div class="field" style="margin:0">
          <label for="cb-files">ဓာတ်ပုံရွေးရန် (JPG, PNG, WEBP — အများအပြား တစ်ပြိုင်နက် ရွေးနိုင်သည်)</label>
          <input type="file" id="cb-files" accept=".jpg,.jpeg,.png,.webp" multiple />
        </div>
        <div class="field" style="margin:0">
          <label for="cb-aspect">ပလက်ဖောင်း အရွယ်အစားနှင့် ဖြတ်ညှိမှု (Crop / Resize)</label>
          <select id="cb-aspect">
            ${Object.entries(ASPECT_PRESETS).map(([k, p]) => `<option value="${k}">${escHtml(p.label)}</option>`).join('')}
          </select>
        </div>
        <div class="field" style="margin:0">
          <label for="cb-pos">စံပယ်အမှတ်တံဆိပ် နေရာ</label>
          <select id="cb-pos">
            <option value="top_right">ညာဘက် အပေါ်ထောင့် (Top Right)</option>
            <option value="top_left">ဘယ်ဘက် အပေါ်ထောင့် (Top Left)</option>
            <option value="bottom_right">ညာဘက် အောက်ထောင့် (Bottom Right)</option>
            <option value="bottom_left">ဘယ်ဘက် အောက်ထောင့် (Bottom Left)</option>
            <option value="top_center">အပေါ် အလယ် (Top Center)</option>
          </select>
        </div>
      </div>

      <div class="grid-3" style="margin-top:0.75rem">
        <div class="field" style="margin:0"><label class="small">တံဆိပ်အရွယ် (<span id="cb-scale-lbl">15</span>%)</label><input type="range" id="cb-scale" min="6" max="28" value="15" /></div>
        <div class="field" style="margin:0"><label class="small">တံဆိပ် ထင်ရှားမှု (<span id="cb-op-lbl">92</span>%)</label><input type="range" id="cb-op" min="25" max="100" value="92" /></div>
        <div class="field" style="margin:0"><label class="small">ကြည်လင်ပြတ်သားမှု — Sharpness (<span id="cb-sharp-lbl">0</span>%)</label><input type="range" id="cb-sharp" min="0" max="100" value="0" /></div>
      </div>

      <div class="grid-3" style="margin-top:0.55rem">
        <div class="field" style="margin:0"><label class="small">အလင်း — Brightness (<span id="cb-bright-lbl">100</span>%)</label><input type="range" id="cb-bright" min="70" max="135" value="100" /></div>
        <div class="field" style="margin:0"><label class="small">ပြတ်သားမှု — Contrast (<span id="cb-contrast-lbl">100</span>%)</label><input type="range" id="cb-contrast" min="70" max="135" value="100" /></div>
        <div class="field" style="margin:0"><label class="small">အရောင်တောက်ပမှု — Saturation (<span id="cb-sat-lbl">100</span>%)</label><input type="range" id="cb-sat" min="40" max="160" value="100" /></div>
      </div>

      <div style="display:flex;flex-wrap:wrap;gap:1rem;align-items:center;justify-content:space-between;margin-top:0.8rem">
        <div style="display:flex;flex-wrap:wrap;gap:1rem" class="small">
          <label><input type="checkbox" id="cb-apply-logo" checked /> စံပယ်တရားဝင် အမှတ်တံဆိပ် ထည့်မည်</label>
          <label><input type="checkbox" id="cb-pad-mode" /> ဖြတ်မပစ်ဘဲ နို့နှစ်ရောင်ဘောင်ဖြင့် ထားမည် (Fit Frame)</label>
        </div>
        <div class="btn-row">
          <button class="btn btn-sm" id="btn-cb-reset">↺ မူလအတိုင်း ပြန်ထားမည်</button>
          <button class="btn btn-primary" id="btn-cb-download" disabled>⬇ ပြင်ပြီးပုံ ဒေါင်းလုဒ်ဆွဲမည်</button>
        </div>
      </div>

      <div id="cb-preview-wrap" style="display:none;margin-top:0.9rem">
        <div class="grid-2">
          <div>
            <div class="small muted" style="margin-bottom:0.25rem">မူရင်းပုံ (Before)</div>
            <img id="cb-before-img" alt="Original preview" style="width:100%;max-height:300px;object-fit:contain;border-radius:8px;background:var(--bg-surface-alt)" />
          </div>
          <div>
            <div class="small muted" style="margin-bottom:0.25rem">ပြင်ဆင်ပြီးပုံ (After — တံဆိပ်နှင့် အရောင်ချိန်ညှိပြီး)</div>
            <canvas id="cb-canvas" style="width:100%;max-height:300px;object-fit:contain;border-radius:8px;background:var(--bg-surface-alt)"></canvas>
          </div>
        </div>
        <div id="cb-batch-info" class="small muted" style="margin-top:0.45rem"></div>
      </div>

      <div class="alert alert-info small" style="margin-top:0.85rem;margin-bottom:0">
        <strong>ℹ️ အခြေခံ ပုံပြင်ဆင်မှုနှင့် ဗီဒီယိုလမ်းညွှန်:</strong>
        ဤနေရာရှိ အလင်း/အရောင်/ကြည်လင်မှု ချိန်ညှိချက်များသည် အခြေခံဓာတ်ပုံပြင်ဆင်မှုသာဖြစ်ပြီး အခပေး AI ပြန်လည်ဖန်တီးခြင်း (AI Retouching) မဟုတ်ပါ — အိမ်ခြံမြေ၏ မူရင်းအခြေအနေကို မပြောင်းလဲစေပါ။
        ဗီဒီယိုများအတွက် အပေါ်ရှိ <strong>“⬇ တရားဝင် စံပယ်တံဆိပ် PNG”</strong> ကို ဒေါင်းလုဒ်ဆွဲ၍ မိမိအသုံးပြုနေကျ ဗီဒီယိုအက်ပ်တွင် တိုက်ရိုက်ထည့်သွင်းနိုင်ပါသည်။
      </div>
    </div>

    <!-- Official Sabei Brand Assets -->
    <div class="card">
      <h3>🏛️ စံပယ် တရားဝင် အမှတ်တံဆိပ်နှင့် အရောင်စံနှုန်းများ</h3>
      <div class="grid-3">
        ${(brandRes.brand_assets || []).map((b) => `
          <div class="card" style="margin:0;background:var(--bg-surface-alt)">
            <strong>${escHtml(b.name_my)}</strong>
            <div class="small muted">${escHtml(b.asset_type)} · v${b.version} ${b.is_official_default ? '· ⭐ Default' : ''}</div>
            <div class="small muted" style="margin-top:0.25rem">${escHtml(b.provenance_note || '')}</div>
          </div>
        `).join('')}
      </div>
    </div>

    <!-- Optional Temporary Server Image Fallback (Collapsed by default so UI remains clean) -->
    <details class="card" ${selected ? 'open' : ''}>
      <summary style="cursor:pointer;font-weight:600">📤 ဆာဗာယာယီ ဓာတ်ပုံပြင်ဆင်မှု (ရွေးချယ်သုံးနိုင် · ${st.ttl_minutes || 30} မိနစ်အကြာ အလိုအလျောက်ရှင်းမည် · ${st.used_mb ?? 0}/${st.limit_mb ?? 120} MB)</summary>
      <div style="margin-top:0.85rem">
        <div class="grid-3" style="align-items:end;margin-bottom:0.85rem">
          <div class="field" style="margin:0">
            <label for="med-file">ဓာတ်ပုံ တင်ရန် (JPG, PNG, WEBP — အများဆုံး 10 MB)</label>
            <input type="file" id="med-file" accept=".jpg,.jpeg,.png,.webp" />
          </div>
          <div style="display:flex;flex-direction:column;gap:0.35rem">
            <label class="small"><input type="checkbox" id="med-auto-brand" checked /> တင်လိုက်သည်နှင့် စံပယ်တံဆိပ် အလိုအလျောက်ထည့်မည်</label>
            <label class="small"><input type="checkbox" id="med-prop-photo" /> အိမ်ခြံမြေ ပိုင်ဆိုင်မှုဓာတ်ပုံဖြစ်သည်</label>
          </div>
          <div class="btn-row">
            <button class="btn btn-primary" id="btn-med-upload">📤 ယာယီတင်မည်</button>
            <button class="btn btn-sm" id="btn-clean-temp">🧹 ယာယီဖိုင်ရှင်းမည်</button>
          </div>
        </div>

        ${selected ? `
          <div class="grid-2" style="align-items:start;margin-bottom:0.85rem">
            <div>
              <div class="card-header">
                <strong>${escHtml(selected.original_filename)}</strong>
                <div class="btn-row">
                  <a class="btn btn-sm btn-primary" href="/api/media/${escHtml(selected.id)}/file?version=processed" download="sabei_branded_${escHtml(selected.original_filename)}">⬇ ဒေါင်းလုဒ်</a>
                  <button class="btn btn-sm" id="btn-med-reset">↺ မူရင်း</button>
                </div>
              </div>
              <div class="ba-container" id="ba-box">
                <img src="/api/media/${escHtml(selected.id)}/file?version=processed&t=${Date.now()}" alt="Processed preview" />
                <div class="ba-overlay" id="ba-overlay" style="clip-path:inset(0 ${100 - sliderPct}% 0 0)">
                  <img src="/api/media/${escHtml(selected.id)}/file?version=original" alt="Original preview" />
                </div>
                <span class="ba-label" style="left:10px">မူရင်း</span>
                <span class="ba-label" style="right:10px">ပြင်ပြီး</span>
              </div>
              <input type="range" id="ba-slider" min="0" max="100" value="${sliderPct}" style="margin-top:0.5rem" />
            </div>
            <div>
              <div class="field"><label>တံဆိပ်နေရာ</label>
                <select id="ed-logo-pos">
                  <option value="auto_smart">✨ အလိုအလျောက် အသင့်လျော်ဆုံးထောင့်</option>
                  <option value="top_right">ညာဘက် အပေါ်ထောင့်</option>
                  <option value="top_left">ဘယ်ဘက် အပေါ်ထောင့်</option>
                  <option value="bottom_right">ညာဘက် အောက်ထောင့်</option>
                  <option value="bottom_left">ဘယ်ဘက် အောက်ထောင့်</option>
                </select>
              </div>
              <div class="field"><label>ပလက်ဖောင်း အရွယ်အစား</label>
                <select id="ed-preset">
                  <option value="">မူရင်းအချိုးအတိုင်း</option>
                  ${Object.entries(presets).map(([k, p]) => `<option value="${k}">${escHtml(p.label_my)}</option>`).join('')}
                </select>
              </div>
              <button class="btn btn-primary btn-sm" id="btn-apply-process">✨ ဆာဗာဖြင့် ပြန်လည်ပြင်ဆင်မည်</button>
            </div>
          </div>
        ` : ''}

        ${assets.length ? `
          <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:0.75rem">
            ${assets.map((a) => `
              <div class="card btn-select-media" data-id="${escHtml(a.id)}" style="margin:0;padding:0.45rem;cursor:pointer;${selected && selected.id === a.id ? 'border:2px solid var(--bg-brand)' : ''}">
                <img src="/api/media/${escHtml(a.id)}/file?version=processed&t=${Date.now()}" alt="${escHtml(a.original_filename)}" style="width:100%;height:96px;object-fit:cover;border-radius:6px" />
                <div class="small" style="margin-top:0.3rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(a.original_filename)}</div>
              </div>
            `).join('')}
          </div>
        ` : '<p class="small muted">လက်ရှိတွင် ယာယီတင်ထားသော ပုံမရှိပါ (ဘရောက်ဇာတွင်း တိုက်ရိုက်ပြင်ဆင်ခြင်းကို အပေါ်တွင် အသုံးပြုနိုင်ပါသည်)။</p>'}
      </div>
    </details>
  `;

  // Browser-side Canvas Image Studio logic (Section 4)
  let cbFiles = [];
  let cbActiveIndex = 0;
  let cbLogoImg = null;
  let cbBeforeObjUrl = null;

  const loadOfficialLogo = () =>
    new Promise((resolve) => {
      if (cbLogoImg) return resolve(cbLogoImg);
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = () => {
        cbLogoImg = img;
        resolve(img);
      };
      img.onerror = () => resolve(null);
      img.src = '/api/media/official-logo';
    });

  const renderFileToCanvas = async (file, canvas) => {
    const logo = await loadOfficialLogo();
    const imgUrl = URL.createObjectURL(file);
    try {
      const img = await new Promise((res, rej) => {
        const el = new Image();
        el.onload = () => res(el);
        el.onerror = rej;
        el.src = imgUrl;
      });

      const presetKey = container.querySelector('#cb-aspect').value || 'original';
      const preset = ASPECT_PRESETS[presetKey] || ASPECT_PRESETS.original;
      const padMode = container.querySelector('#cb-pad-mode').checked;

      let outW = img.naturalWidth;
      let outH = img.naturalHeight;
      if (preset.w && preset.h) {
        outW = preset.w;
        outH = preset.h;
      } else if (Math.max(outW, outH) > 2048) {
        const s = 2048 / Math.max(outW, outH);
        outW = Math.round(outW * s);
        outH = Math.round(outH * s);
      }

      canvas.width = outW;
      canvas.height = outH;
      const c = canvas.getContext('2d');
      c.fillStyle = '#F7F5F0';
      c.fillRect(0, 0, outW, outH);

      const br = Number(container.querySelector('#cb-bright').value || 100);
      const co = Number(container.querySelector('#cb-contrast').value || 100);
      const sat = Number(container.querySelector('#cb-sat').value || 100);
      c.filter = `brightness(${br}%) contrast(${co}%) saturate(${sat}%)`;

      const srcRatio = img.naturalWidth / Math.max(1, img.naturalHeight);
      const dstRatio = outW / Math.max(1, outH);
      if (preset.w && preset.h) {
        if (padMode) {
          let dw = outW, dh = outH, dx = 0, dy = 0;
          if (srcRatio > dstRatio) {
            dh = Math.round(outW / srcRatio);
            dy = Math.round((outH - dh) / 2);
          } else {
            dw = Math.round(outH * srcRatio);
            dx = Math.round((outW - dw) / 2);
          }
          c.drawImage(img, dx, dy, dw, dh);
        } else {
          let sx = 0, sy = 0, sw = img.naturalWidth, sh = img.naturalHeight;
          if (srcRatio > dstRatio) {
            sw = Math.round(img.naturalHeight * dstRatio);
            sx = Math.round((img.naturalWidth - sw) / 2);
          } else {
            sh = Math.round(img.naturalWidth / dstRatio);
            sy = Math.round((img.naturalHeight - sh) / 2);
          }
          c.drawImage(img, sx, sy, sw, sh, 0, 0, outW, outH);
        }
      } else {
        c.drawImage(img, 0, 0, outW, outH);
      }
      c.filter = 'none';

      const sharpAmt = Number(container.querySelector('#cb-sharp').value || 0);
      if (sharpAmt > 0 && outW * outH <= 2600000) {
        applyUnsharpSharpen(c, outW, outH, sharpAmt);
      }

      if (container.querySelector('#cb-apply-logo').checked && logo) {
        const scalePct = Number(container.querySelector('#cb-scale').value || 15) / 100;
        const opacity = Number(container.querySelector('#cb-op').value || 92) / 100;
        const pos = container.querySelector('#cb-pos').value || 'top_right';
        // Preserve official logo's exact aspect ratio (never distort!)
        const lw = Math.max(48, Math.round(Math.min(outW, outH) * scalePct));
        const lh = Math.round(lw * (logo.naturalHeight / Math.max(1, logo.naturalWidth)));
        const m = Math.max(16, Math.round(Math.min(outW, outH) * 0.035));
        let lx = outW - lw - m;
        let ly = m;
        if (pos === 'top_left') { lx = m; ly = m; }
        else if (pos === 'bottom_right') { lx = outW - lw - m; ly = outH - lh - m; }
        else if (pos === 'bottom_left') { lx = m; ly = outH - lh - m; }
        else if (pos === 'top_center') { lx = Math.round((outW - lw) / 2); ly = m; }
        c.save();
        c.globalAlpha = opacity;
        c.drawImage(logo, lx, ly, lw, lh);
        c.restore();
      }
    } finally {
      URL.revokeObjectURL(imgUrl);
    }
  };

  const syncSliderLabels = () => {
    container.querySelector('#cb-scale-lbl').textContent = container.querySelector('#cb-scale').value;
    container.querySelector('#cb-op-lbl').textContent = container.querySelector('#cb-op').value;
    container.querySelector('#cb-bright-lbl').textContent = container.querySelector('#cb-bright').value;
    container.querySelector('#cb-contrast-lbl').textContent = container.querySelector('#cb-contrast').value;
    container.querySelector('#cb-sat-lbl').textContent = container.querySelector('#cb-sat').value;
    container.querySelector('#cb-sharp-lbl').textContent = container.querySelector('#cb-sharp').value;
  };

  const refreshBrowserPreview = async () => {
    syncSliderLabels();
    if (!cbFiles.length) return;
    const activeFile = cbFiles[cbActiveIndex] || cbFiles[0];
    const wrap = container.querySelector('#cb-preview-wrap');
    const beforeImg = container.querySelector('#cb-before-img');
    const canvas = container.querySelector('#cb-canvas');
    wrap.style.display = 'block';
    if (cbBeforeObjUrl) URL.revokeObjectURL(cbBeforeObjUrl);
    cbBeforeObjUrl = URL.createObjectURL(activeFile);
    beforeImg.src = cbBeforeObjUrl;
    await renderFileToCanvas(activeFile, canvas);
    container.querySelector('#cb-batch-info').textContent =
      cbFiles.length > 1
        ? `ရွေးချယ်ထားသော ပုံ ${cbFiles.length} ပုံလုံးကို ဒေါင်းလုဒ်ခလုတ်ဖြင့် တစ်ပြိုင်နက် သိမ်းဆည်းနိုင်ပါသည်။ (လက်ရှိနမူနာ: ${activeFile.name})`
        : `အသင့်ဖြစ်ပါပြီ — "${activeFile.name}" (${canvas.width}×${canvas.height} px)`;
    container.querySelector('#btn-cb-download').disabled = false;
  };

  container.querySelector('#cb-files')?.addEventListener('change', (ev) => {
    cbFiles = Array.from(ev.target.files || []);
    cbActiveIndex = 0;
    refreshBrowserPreview();
  });

  ['#cb-aspect', '#cb-pos', '#cb-scale', '#cb-op', '#cb-bright', '#cb-contrast', '#cb-sat', '#cb-sharp', '#cb-apply-logo', '#cb-pad-mode'].forEach((sel) => {
    container.querySelector(sel)?.addEventListener('input', refreshBrowserPreview);
    container.querySelector(sel)?.addEventListener('change', refreshBrowserPreview);
  });

  container.querySelector('#btn-cb-reset')?.addEventListener('click', () => {
    container.querySelector('#cb-aspect').value = 'original';
    container.querySelector('#cb-pos').value = 'top_right';
    container.querySelector('#cb-scale').value = '15';
    container.querySelector('#cb-op').value = '92';
    container.querySelector('#cb-bright').value = '100';
    container.querySelector('#cb-contrast').value = '100';
    container.querySelector('#cb-sat').value = '100';
    container.querySelector('#cb-sharp').value = '0';
    container.querySelector('#cb-apply-logo').checked = true;
    container.querySelector('#cb-pad-mode').checked = false;
    refreshBrowserPreview();
    showToast('ချိန်ညှိချက်များကို မူလအတိုင်း ပြန်လည်ထားရှိပြီးပါပြီ။');
  });

  container.querySelector('#btn-cb-download')?.addEventListener('click', async () => {
    if (!cbFiles.length) return;
    const tmpCanvas = document.createElement('canvas');
    for (const f of cbFiles) {
      await renderFileToCanvas(f, tmpCanvas);
      const a = document.createElement('a');
      a.href = tmpCanvas.toDataURL('image/jpeg', 0.92);
      a.download = `sabei_branded_${f.name.replace(/\.[^.]+$/, '')}.jpg`;
      a.click();
    }
    showToast(`စံပယ်တံဆိပ်ပါပုံ ${cbFiles.length} ပုံ ဒေါင်းလုဒ်ဆွဲပြီးပါပြီ။`);
  });

  container.querySelector('#btn-ext-photo-prompt')?.addEventListener('click', () => {
    ctx.navigate('content', { tab: 'prompt_gen' });
  });

  container.querySelector('#btn-clean-temp')?.addEventListener('click', async () => {
    try {
      const res = await apiRequest('/api/media/cleanup-temp?ttl_minutes=0', { method: 'POST' });
      showToast(res.message_my || 'ယာယီဖိုင်များ ရှင်းလင်းပြီးပါပြီ။');
      renderMediaView(container, ctx, {});
    } catch (err) {
      showToast(err.message, true);
    }
  });

  container.querySelector('#btn-med-upload')?.addEventListener('click', async () => {
    const file = container.querySelector('#med-file').files[0];
    if (!file) return showToast('ဓာတ်ပုံဖိုင် အရင်ရွေးပါ။', true);
    const fd = new FormData();
    fd.append('file', file);
    fd.append('auto_brand', container.querySelector('#med-auto-brand').checked ? 'true' : 'false');
    fd.append('is_property_photo', container.querySelector('#med-prop-photo').checked ? 'true' : 'false');
    try {
      const res = await apiRequest('/api/media/upload', { method: 'POST', body: fd });
      showToast('ဓာတ်ပုံ ယာယီတင်သွင်းပြီးပါပြီ။');
      ctx.navigate('media', { id: res.asset.id });
    } catch (err) {
      showToast(err.message, true);
    }
  });

  container.querySelectorAll('.btn-select-media').forEach((card) => {
    card.addEventListener('click', () => ctx.navigate('media', { id: card.dataset.id }));
  });

  if (selected) {
    container.querySelector('#ba-slider')?.addEventListener('input', (ev) => {
      sliderPct = Number(ev.target.value);
      const ov = container.querySelector('#ba-overlay');
      if (ov) ov.style.clipPath = `inset(0 ${100 - sliderPct}% 0 0)`;
    });
    container.querySelector('#btn-med-reset')?.addEventListener('click', async () => {
      await apiRequest(`/api/media/${selected.id}/reset`, { method: 'POST' });
      showToast('မူရင်းပုံအတိုင်း ပြန်လည်ထားရှိပြီးပါပြီ။');
      renderMediaView(container, ctx, { id: selected.id });
    });
    container.querySelector('#btn-apply-process')?.addEventListener('click', async () => {
      const preset = container.querySelector('#ed-preset').value || null;
      await apiRequest(`/api/media/${selected.id}/process`, {
        method: 'POST',
        body: {
          export_preset: preset,
          apply_logo: true,
          logo_position: container.querySelector('#ed-logo-pos').value,
          platform_hint: preset === 'tiktok_vertical' ? 'tiktok' : 'facebook',
        },
      });
      showToast('ပုံပြင်ဆင်ခြင်းနှင့် စံပယ်တံဆိပ်ထည့်ခြင်း ပြီးဆုံးပါပြီ။');
      renderMediaView(container, ctx, { id: selected.id });
    });
  }
}
