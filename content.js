/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * content.js — jembatan popup/background <-> halaman (isolated world).
 *  - kumpulkan sumber: HTML segar + DOM + pagehook (MAIN world) + network (background)
 *  - subtitle dari <track> + scan .vtt/.srt
 *  - lapor jumlah ke background untuk badge ikon
 *
 * ANTI-STUCK: tiap langkah punya timeout; FLUSH_GET_SOURCES SELALU dibalas
 * (parsial bila perlu) supaya popup tidak menggantung di "Mendeteksi media…".
 */
let PAGE_MEDIA = []; // dari pagehook (MAIN world)

const COLLECT_BUDGET_MS = Number(globalThis.__FLUSH_BUDGET_MS) || 12000;
// inner timeout harus muat dalam budget: kalau kepepet, yang menang jaring
// pengaman budget (partial), bukan hang.
const FETCH_TIMEOUT_MS = Math.min(8000, Math.round(COLLECT_BUDGET_MS * 0.6));
const NET_MSG_TIMEOUT_MS = Math.min(2000, Math.round(COLLECT_BUDGET_MS * 0.25));

// Fallback: inject pagehook.js via <script> tag (dipakai bila manifest
// world:"MAIN" tidak bekerja, mis. headless/Chrome lama). pagehook.js
// idempoten (guard __FLUSH_HOOKED), jadi double-inject aman.
(function injectHookFallback() {
  try {
    if (document.documentElement.dataset.__flushInjected) return;
    document.documentElement.dataset.__flushInjected = '1';
    const s = document.createElement('script');
    s.src = chrome.runtime.getURL('pagehook.js');
    s.onload = () => s.remove();
    (document.head || document.documentElement).append(s);
  } catch (_) {}
})();

window.addEventListener('message', ev => {
  if (ev.source !== window || !ev.data || !ev.data.__flush) return;
  if (ev.data.type === 'FLUSH_PAGE_MEDIA' && Array.isArray(ev.data.urls)) {
    let changed = false;
    for (const u of ev.data.urls) {
      if (!PAGE_MEDIA.includes(u)) { PAGE_MEDIA.push(u); changed = true; }
    }
    if (changed && PAGE_MEDIA.length > 500) PAGE_MEDIA = PAGE_MEDIA.slice(-500);
  }
});

function withTimeout(promise, ms, fallback) {
  return Promise.race([
    promise,
    new Promise(res => setTimeout(() => res(fallback), ms)),
  ]);
}

function safeOuter() {
  try { return document.documentElement.outerHTML; } catch (_) { return ''; }
}

/** Gambar preview halaman: og:image / twitter:image / image_src / <video poster> / img pertama. */
function pagePoster() {
  const meta = sel => { const m = document.querySelector(sel); return (m && (m.content || m.href)) || ''; };
  let p = meta('meta[property="og:image"]') || meta('meta[property="og:image:url"]') ||
    meta('meta[property="og:image:secure_url"]') || meta('meta[name="twitter:image"]') ||
    meta('meta[name="twitter:image:src"]') || meta('link[rel="image_src"]');
  if (!p) { const v = document.querySelector('video[poster]'); if (v && v.poster) p = v.poster; }
  if (!p) { const im = document.querySelector('img[src]'); if (im) p = im.src; }
  if (!p) return '';
  try { return new URL(p, location.href).href; } catch { return p; }
}

/**
 * Ambil HTML halaman — dengan batas waktu + guard content-type.
 * Kasus nyata yang bikin popup macet: fetch(location.href) ikut men-stream
 * body file video (content-type video/mp4) ratusan MB, atau server tidak
 * pernah menutup response -> abort 8 dtk, jangan .text() file media.
 */
async function fetchPageHtml() {
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), FETCH_TIMEOUT_MS);
    const r = await withTimeout(
      fetch(location.href, { credentials: 'include', signal: ctrl.signal }),
      FETCH_TIMEOUT_MS,
      null
    );
    clearTimeout(timer);
    if (r) {
      const ct = (r.headers.get('content-type') || '').toLowerCase();
      const isText = !ct || /^(text\/|application\/(json|xhtml\+xml|xml|javascript))/.test(ct);
      if (r.ok && isText) {
        const text = await withTimeout(r.text(), FETCH_TIMEOUT_MS, null);
        if (text != null) return text;
      }
    }
  } catch (_) {}
  return safeOuter();
}

function hookExtraItems() {
  return PAGE_MEDIA.map(u => ({ url: u, label: FLUSH.labelFromUrl(u) || 'auto', kind: FLUSH.kindOf(u), from: 'pagehook' }));
}

async function getNetworkItems() {
  try {
    const resp = await withTimeout(
      chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_GET_NETWORK' }),
      NET_MSG_TIMEOUT_MS,
      null
    );
    if (resp && resp.ok) return resp.items;
  } catch (_) {}
  return [];
}

async function collect() {
  const base = location.href;
  // fetch() bisa mengembalikan versi halaman yang berbeda (login wall / versi
  // server) sementara JSON media ada di DOM yang sudah dirender. Pindai keduanya.
  const html = [(await fetchPageHtml()) || '', safeOuter()].join('\n');
  const subs = FLUSH.parseSubtitles(html, document, base);
  const network = await getNetworkItems();
  const merged = FLUSH.gather(html, document, base, [...hookExtraItems(), ...network]);
  const hasRealMedia = merged.some(s => s.kind === 'video' || s.kind === 'audio' || s.kind === 'hls' || s.kind === 'dash');
  if (!hasRealMedia) {
    // Tidak ada media langsung di halaman ini — video kemungkinan disembunyikan
    // di halaman player bertingkat (detik.watch dkk). Minta background menelusuri
    // (host_permissions, bebas CORS). Seed html = hemat 1 fetch.
    const deep = await withTimeout(
      chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_RESOLVE', url: base, pageHtml: (html || '').slice(0, 800000) }),
      Math.min(9000, Math.round(COLLECT_BUDGET_MS * 0.75)),
      null
    );
    if (deep && deep.ok && Array.isArray(deep.items)) {
      const seen = new Set(merged.map(s => s.url));
      for (const it of deep.items) {
        if (!seen.has(it.url)) {
          seen.add(it.url);
          merged.push(it);
        }
      }
      merged.sort((a, b) => {
        const rank = s => ({ video: 0, audio: 1, hls: 2, dash: 3, sub: 4, other: 5 })[s.kind] ?? 6;
        return rank(a) - rank(b);
      });
    }
  }
  const title = (document.querySelector('meta[property="og:title"]')?.content || document.title || '').trim();
  // hanya VIDEO (langsung / HLS / DASH); audio, subtitle, segmen, other dibuang
  const vids = merged.filter(s => s.kind === 'video' || s.kind === 'hls' || s.kind === 'dash');
  return { ok: true, sources: vids, subs: [], title: title || document.title, href: base, poster: pagePoster() };
}

/** Jawaban darurat tanpa jaringan — dipakai saat budget habis. */
function collectFast() {
  const base = location.href;
  const html = safeOuter();
  const vids = FLUSH.gather(html, document, base, hookExtraItems())
    .filter(s => s.kind === 'video' || s.kind === 'hls' || s.kind === 'dash');
  return {
    ok: true,
    partial: true,
    sources: vids,
    subs: [],
    title: document.title,
    href: base,
    poster: pagePoster(),
  };
}

/** Situs menolak halaman ini di tingkat jaringan (Bilibili: 错误号 412).
 *  Tidak ada media yang bisa diambil sampai blokirnya turun. */
function pageBlocked412() {
  try {
    const host = location.hostname || '';
    if (!/bilibili\.com$/i.test(host)) return false;
    const text = (document.body && document.body.innerText) || '';
    return /错误号[:：]\s*412/.test(text) || /security control policy/i.test(text);
  } catch (_) { return false; }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  // Ambil file media dari konteks halaman: fetch di sini otomatis membawa Referer halaman,
  // jadi CDN yang menolak hotlink (mis. overfetch.video) tetap melayani.
  if (msg && msg.type === 'FLUSH_PAGE_INFO') {
    (async () => {
      try {
        const r = await fetch(msg.url, { credentials: 'include' });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const ctype = (r.headers.get('content-type') || '').toLowerCase().split(';')[0].trim();
        if (/^(text\/html|application\/json|text\/plain)/.test(ctype)) {
          throw new Error(`sumber membalas ${ctype || 'tanpa content-type'} (bukan video) — coba buka halamannya sekali lalu ulangi`);
        }
        const len = Number(r.headers.get('content-length') || 0);
        if (len > 400 * 1024 * 1024) throw new Error('file > 400 MB — pakai cara biasa');
        const blob = await r.blob();
        if (!blob.size) throw new Error('isi kosong');
        const href = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = href;
        a.download = msg.filename || 'video.mp4';
        a.style.display = 'none';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(href), 60_000);
        sendResponse({ ok: true, size: blob.size, type: blob.type });
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  if (!msg || msg.type !== 'FLUSH_GET_SOURCES') return;
  const withBlocked = r => {
    if (r && (!r.sources || !r.sources.length) && pageBlocked412()) return { ...r, blocked412: true };
    return r;
  };
  let done = false;
  const finish = resp => {
    if (done) return;
    done = true;
    sendResponse(resp);
  };
  setTimeout(() => finish(withBlocked(collectFast())), COLLECT_BUDGET_MS); // jaring pengaman anti-macet
  (async () => { try { finish(withBlocked(await collect())); } catch (e) { finish({ ok: false, error: String((e && e.message) || e) }); } })();
  return true; // async
});

// badge awal saat halaman selesai load
window.addEventListener('load', () => {
  setTimeout(async () => {
    try {
      const resp = await collect();
      chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_BADGE', count: resp.sources.length });
    } catch (_) { /* abaikan */ }
  }, 2500);
});
