/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * background.js — service worker MV3:
 *  1. webRequest observer: catat URL media per tab (deteksi level network)
 *  2. badge ikon per tab (VDH-style)
 *  3. chrome.downloads untuk file langsung
 *  4. orkestrasi unduh HLS lewat offscreen document (fetch + dekripsi + blob)
 */
// extract.js = pustaka murni; load untuk deep-resolve URL media tanpa ekstensi
try { importScripts('extract.js'); } catch (_) { /* loader tanpa importScripts (VM test) */ }

// MV3: variabel global SW HILANG saat service worker tidur (~30 dtk idle).
// NET_CACHE = cache memori; sumber-kebenaran = chrome.storage.session (survive restart
// SW, dibersihkan saat browser ditutup). Jangan pernah andalkan global saja.
const NET_CACHE = new Map(); // tabId -> Map<url, item> (cache, dibacking storage.session)
const netKey = tabId => 'flush_net_' + tabId;

async function netLoad(tabId) {
  if (NET_CACHE.has(tabId)) return NET_CACHE.get(tabId);
  let arr = [];
  try {
    const o = await chrome.storage.session.get(netKey(tabId));
    arr = (o && o[netKey(tabId)]) || [];
  } catch (_) { /* storage.session tak tersedia (VM test) */ }
  const m = new Map(arr.map(it => [it.url, it]));
  NET_CACHE.set(tabId, m);
  return m;
}

function netSave(tabId, m) {
  try { chrome.storage.session.set({ [netKey(tabId)]: [...m.values()] }).catch(() => {}); } catch (_) {}
}

// ---------- webRequest observer ----------
chrome.webRequest.onHeadersReceived.addListener(
  details => {
    if (details.tabId < 0) return;
    const ct = ((details.responseHeaders || []).find(h => h.name.toLowerCase() === 'content-type')?.value || '').toLowerCase();
    const u = details.url;
    const isMedia = /^(video|audio)\//.test(ct)
      || /mpegurl|dash\+xml/.test(ct)
      || FLUSH_KIND_RE.test(u)
      || FLUSH_HINT_RE.test(u); // URL tanpa ekstensi: videoplayback/get_file/mime=
    if (!isMedia) return;
    recordNet(details.tabId, { url: u, kind: netKind(ct, u), label: netLabel(u), from: 'network' });
  },
  { urls: ['<all_urls>'] },
  ['responseHeaders']
);

// extract.js belum tentu ter-load di SW -> regex lokal ringkas
const FLUSH_KIND_RE = /\.(mp4|m4v|webm|mkv|mov|mp3|m4a|aac|ogg|opus|wav|flac|m3u8|mpd)(?:\/|[?#]|$)/i;
// URL media TANPA ekstensi (YouTube googlevideo, KVS get_file, mime= di query)
const FLUSH_HINT_RE = /\/videoplayback\b|\/get_file\/|\/video\/tos\/|[?&](?:mime|type)=(?:video|audio)|\/manifest\/(?:dash|hls)\b/i;

function netKind(ct, u) {
  // fbcdn memecah satu video menjadi potongan byte-range: itu fragmen DASH,
  // bukan file utuh — jangan pernah ditawarkan sebagai video (hasilnya rusak).
  if (/fbcdn\.net/i.test(u) && /[?&]byte(?:start|end)=/i.test(u)) return 'seg';
  if (/mpegurl|\.m3u8/i.test(ct + u)) return 'hls';
  if (/dash\+xml|\.mpd/i.test(ct + u)) return 'dash';
  if (/^audio\//.test(ct) || /\.(mp3|m4a|aac|ogg|opus|wav|flac)/i.test(u)) return 'audio';
  return 'video';
}

function netLabel(u) {
  const m = /[_/-](\d{3,4})p(?:[_/-]|\.|$)/i.exec(u);
  return m ? m[1] + 'p' : 'auto';
}

async function recordNet(tabId, item) {
  const m = await netLoad(tabId); // muat dari storage bila SW baru bangun (global kosong)
  if (m.has(item.url)) return;
  m.set(item.url, item);
  setBadge(tabId, m.size);
  netSave(tabId, m); // write-through -> survive SW restart
}

function setBadge(tabId, count) {
  chrome.action.setBadgeText({ tabId, text: count > 0 ? String(count) : '' }).catch(() => {});
  chrome.action.setBadgeBackgroundColor({ tabId, color: '#e04a1f' }).catch(() => {});
}

chrome.tabs.onRemoved.addListener(tabId => {
  NET_CACHE.delete(tabId);
  try { chrome.storage.session.remove(netKey(tabId)).catch(() => {}); } catch (_) {}
});

// ---------- unduhan HLS via offscreen ----------
const OFFSCREEN_URL = 'offscreen.html';

async function ensureOffscreen() {
  try {
    const contexts = await chrome.runtime.getContexts({ contextTypes: ['OFFSCREEN_DOCUMENT'] });
    if (contexts.length > 0) return;
  } catch (_) { /* getContexts tidak ada -> coba create */ }
  try {
    await chrome.offscreen.createDocument({ url: OFFSCREEN_URL, reasons: ['BLOBS'], justification: 'Merakit file hasil unduhan HLS menjadi satu blob untuk chrome.downloads' });
  } catch (_) { /* sudah ada */ }
}

async function startHlsDownload(tabId, variantUrl, title, label, filename) {
  await ensureOffscreen();
  let referer = '';
  try { if (tabId != null && tabId >= 0) referer = (await chrome.tabs.get(tabId))?.url || ''; } catch (_) {}
  const resp = await chrome.runtime.sendMessage({
    flush: 'offscreen',
    type: 'FLUSH_HLS_FETCH',
    tabId,
    variantUrl,
    title,
    label,
    referer,
    filename,
  });
  if (!resp || !resp.ok) throw new Error((resp && resp.error) || 'offscreen gagal');
  // unduhan sudah dipicu dari dokumen offscreen (anchor + download);
  // chrome.downloads dari SW tidak bisa menyelamatkan blob milik offscreen.
  setProgress(tabId, null);
  return { filename: resp.filename, size: resp.size, segments: resp.segments, viaExtension: true };
}

// safeFilename inline (SW tidak selalu load extract.js)
function FLUSH_SAFE(title, label, ext) {
  let t = String(title || 'video').replace(/[<>:"/\\|?*\u0000-\u001f]/g, ' ').replace(/\s+/g, ' ').trim();
  t = t.replace(/[. ]+$/g, '');
  if (!t) t = 'video';
  if (t.length > 140) t = t.slice(0, 140).trim();
  const q = label && label !== 'auto' ? ` [${label}]` : '';
  return `${t}${q}.${ext}`;
}

function setProgress(tabId, prog) {
  chrome.storage.session.set({ ['flush_progress_' + tabId]: prog }).catch(() => {});
}

// ---------- message router ----------
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.flush) return; // pesan tanpa flush -> listener lain (content/popup legacy)

  // pesan DARI offscreen (progress)
  if (msg.flush === 'background' && msg.type === 'FLUSH_HLS_PROGRESS') {
    setProgress(msg.tabId, msg);
    if (msg.total) setBadge(msg.tabId, 0); // sibuk
    return;
  }

  if (msg.flush !== 'background') return; // bukan untuk SW

  // --- handler utama ---
  if (msg.type === 'FLUSH_GET_NETWORK') {
    const tabId = msg.tabId ?? sender.tab?.id ?? -1;
    (async () => {
      try { sendResponse({ ok: true, items: [...(await netLoad(tabId)).values()] }); }
      catch (_) { sendResponse({ ok: true, items: [] }); }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_BADGE') {
    const tabId = sender.tab?.id;
    if (tabId != null && tabId >= 0) {
      (async () => {
        let net = 0;
        try { net = (await netLoad(tabId)).size || 0; } catch (_) {}
        setBadge(tabId, Math.max(net, msg.count || 0));
        sendResponse({ ok: true });
      })();
      return true;
    }
    sendResponse({ ok: true });
    return;
  }

  if (msg.type === 'FLUSH_DOWNLOAD') {
    (async () => {
      try { sendResponse(await smartDownload({ ...msg, tabId: msg.tabId ?? sender.tab?.id })); }
      catch (err) { sendResponse({ ok: false, error: String((err && err.message) || err) }); }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_RESOLVE') {
    // telusuri rantai halaman player -> daftar media nyata (untuk popup "pindai dalam")
    (async () => {
      try {
        const items = await deepResolve(msg.url, msg.pageHtml);
        sendResponse({ ok: true, items });
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_HLS_VARIANTS') {
    // fetch master playlist dari SW (host_permissions -> bebas CORS) -> daftar kualitas
    (async () => {
      try {
        const r = await fetch(msg.url);
        const text = await r.text();
        if (/#EXT-X-STREAM-INF/i.test(text)) {
          const variants = parseMaster(text, msg.url);
          sendResponse({ ok: true, variants });
        } else if (/#EXTM3U/i.test(text)) {
          sendResponse({ ok: true, variants: [{ url: msg.url, label: msg.label || 'auto', resolution: '', bandwidth: 0, single: true }] });
        } else {
          sendResponse({ ok: false, error: 'Bukan playlist HLS valid' });
        }
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_DOWNLOAD_HLS') {
    (async () => {
      try {
        const tabId = msg.tabId ?? sender.tab?.id ?? -1;
        sendResponse({ ok: true, ...(await startHlsDownload(tabId, msg.variantUrl, msg.title, msg.label, msg.filename)) });
      } catch (e) { sendResponse({ ok: false, error: String((e && e.message) || e) }); }
    })();
    return true;
  }

  // offscreen minta aturan Referer untuk sebuah origin (playlist/segmen CDN)
  if (msg.type === 'FLUSH_DNR_REFERER') {
    (async () => {
      try { sendResponse({ ok: !!(await addOriginRefererRule(msg.origin, msg.referer, msg.ttlMs)) }); }
      catch (e) { sendResponse({ ok: false, error: String((e && e.message) || e) }); }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_DOWNLOAD_SUB') {
    const filename = FLUSH_SAFE(msg.title || 'subtitle', msg.label || 'sub', FLUSH_EXT(msg.url) || 'vtt');
    (async () => {
      try { sendResponse({ ok: true, id: await chrome.downloads.download({ url: msg.url, filename }) }); }
      catch (err) { sendResponse({ ok: false, error: String((err && err.message) || err) }); }
    })();
    return true;
  }
});

function FLUSH_EXT(u) {
  const m = /\.([a-z0-9]{2,4})\/?(?:[?#]|$)/i.exec(String(u || ''));
  return m ? m[1].toLowerCase() : 'mp4';
}

// ---------- unduh file media lintas-host lewat halaman (Referer/CDN hotlink) ----------
/**
 * CDN seperti overfetch.video menolak unduhan tanpa Referer halaman player.
 * chrome.downloads tidak bisa menyetel Referer, jadi kalau host media beda dengan
 * host halaman (atau unduhan gagal), file diambil dari konteks halaman (fetch di
 * content script -> Referer otomatis = URL halaman) lalu disimpan sebagai blob.
 * Berjalan sepenuhnya di browser: tanpa server, tanpa proses eksternal.
 */
async function downloadViaPage(tabId, url, filename) {
  if (tabId == null || tabId < 0) return { ok: false, error: 'tab tidak diketahui' };
  try {
    const r = await chrome.tabs.sendMessage(tabId, { type: 'FLUSH_FETCH_BLOB', url, filename });
    return r || { ok: false, error: 'tidak ada jawaban dari halaman' };
  } catch (e) {
    return { ok: false, error: 'halaman tidak bisa dipakai: ' + String((e && e.message) || e) };
  }
}

/** Unduhan lewat chrome.downloads; error-nya dipantau, lalu diulang lewat halaman. */
const pendingDl = new Map();
try {
  chrome.downloads?.onChanged?.addListener(d => {
    const err = d && d.error && d.error.current;
    if (!err) return;
    const p = pendingDl.get(d.id);
    if (!p) return;
    pendingDl.delete(d.id);
    downloadViaPage(p.tabId, p.url, p.filename).catch(() => {});
  });
} catch (_) { /* mock/lingkungan tanpa downloads API */ }

async function startDownload(url, filename, opts = {}) {
  // DownloadOptions tidak punya properti referrer (hanya url/filename/headers/…),
  // jadi Referer dipasang lewat aturan DNR yang dibiarkan hidup selama unduhan.
  if (opts.referrer) await addRefererRule(url, opts.referrer, opts.refererMs || 180000);
  const o = { url, filename, saveAs: !!opts.saveAs };
  const id = await chrome.downloads.download(o);
  if (opts.tabId != null && opts.tabId >= 0) pendingDl.set(id, { tabId: opts.tabId, url, filename });
  return id;
}

// ---------- ambil lintas-origin dari origin ekstensi + Referer via DNR ----------
// fetch tidak boleh menyetel header Referer, dan CDN hotlink menolak 403 tanpa
// Referer. Solusi MV3: aturan DNR sesi yang menyuntik Referer, lalu fetch dari
// dokumen offscreen (origin ekstensi + host_permissions = bebas CORS).
const DNR_RESOURCE_TYPES = ['xmlhttprequest', 'media', 'other', 'object', 'sub_frame'];
let dnrSeq = 4000;

async function withReferer(url, referer, fn) {
  const id = await addRefererRule(url, referer);
  try {
    return await fn();
  } finally {
    if (id != null) {
      try { await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [id] }); } catch (_) {}
    }
  }
}

/** Pasang aturan DNR yang menyuntik Referer untuk satu URL. Kembalikan id atau null. */
async function addRefererRule(url, referer, ttlMs = 0) {
  const dnr = chrome.declarativeNetRequest;
  if (!dnr || !dnr.updateSessionRules) return null;
  const id = ++dnrSeq;
  try {
    await dnr.updateSessionRules({
      addRules: [{
        id,
        priority: 1,
        action: {
          type: 'modifyHeaders',
          requestHeaders: [{ header: 'referer', operation: 'set', value: referer }],
        },
        condition: { urlFilter: '|' + url + '|', resourceTypes: DNR_RESOURCE_TYPES },
      }],
    });
  } catch (_) {
    return null; // DNR menolak (izin/URL aneh) -> jalan tanpa Referer
  }
  if (ttlMs > 0) {
    setTimeout(() => {
      try { chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [id] }).catch(() => {}); } catch (_) {}
    }, ttlMs);
  }
  return id;
}

/** Pasang aturan DNR Referer untuk SELURUH origin (dipakai perakit HLS: playlist,
 *  kunci AES, init, dan segmen bisa berada di host/path berbeda). Satu aturan per
 *  origin, dibiarkan hidup selama proses (ttlMs), lalu dicabut. */
async function addOriginRefererRule(origin, referer, ttlMs = 900000) {
  const dnr = chrome.declarativeNetRequest;
  if (!dnr || !dnr.updateSessionRules) return null;
  let base;
  try { base = new URL(origin).origin; } catch { return null; }
  if (!base || base === 'null' || !referer) return null;
  const id = ++dnrSeq;
  try {
    await dnr.updateSessionRules({
      addRules: [{
        id,
        priority: 1,
        action: {
          type: 'modifyHeaders',
          requestHeaders: [{ header: 'referer', operation: 'set', value: referer }],
        },
        // '|' = anchor awal; cocok untuk semua path di origin itu
        condition: { urlFilter: '|' + base + '/', resourceTypes: DNR_RESOURCE_TYPES },
      }],
    });
  } catch (_) {
    return null;
  }
  if (ttlMs > 0) {
    setTimeout(() => {
      try { chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [id] }).catch(() => {}); } catch (_) {}
    }, ttlMs);
  }
  return id;
}

/** Unduh lewat dokumen offscreen: isi file diverifikasi dulu (bukan HTML), lalu blob. */
async function fetchViaExtension(url, pageUrl, filename) {
  await ensureOffscreen();
  return await withReferer(url, pageUrl, async () => {
    try {
      const r = await chrome.runtime.sendMessage({ flush: 'offscreen', type: 'FLUSH_BLOB_FETCH', url, filename });
      return r || { ok: false, error: 'offscreen tidak menjawab' };
    } catch (e) {
      return { ok: false, error: 'offscreen gagal: ' + String((e && e.message) || e) };
    }
  });
}

function revokeBlobSoon(blobUrl) {
  setTimeout(() => {
    try { chrome.runtime.sendMessage({ flush: 'offscreen', type: 'FLUSH_BLOB_REVOKE', blobUrl }).catch(() => {}); } catch (_) {}
  }, 90_000);
}

// ---------- smart download: probe content-type dulu, anti "download jadi html" ----------
const EXT_CT = {
  'video/mp4': 'mp4', 'video/webm': 'webm', 'video/x-matroska': 'mkv', 'video/quicktime': 'mov',
  'audio/mpeg': 'mp3', 'audio/mp4': 'm4a', 'audio/aac': 'aac', 'audio/ogg': 'ogg', 'audio/flac': 'flac',
  'application/vnd.apple.mpegurl': 'm3u8', 'application/dash+xml': 'mpd',
  'text/vtt': 'vtt',
};

function extFromCt(ct) {
  ct = String(ct || '').toLowerCase();
  for (const k of Object.keys(EXT_CT)) if (ct.startsWith(k)) return EXT_CT[k];
  return null;
}

/** HEAD/GET ringan: dapatkan content-type nyata tanpa mengunduh body. */
async function probeContentType(url) {
  try {
    const r = await fetch(url, { method: 'HEAD', credentials: 'include' });
    let ct = (r.headers.get('content-type') || '').toLowerCase();
    if (!ct || r.status === 405 || r.status === 501) {
      // server tolak HEAD -> ambil 1 byte saja
      const r2 = await fetch(url, { headers: { Range: 'bytes=0-0' }, credentials: 'include' });
      ct = (r2.headers.get('content-type') || '').toLowerCase();
    }
    return ct;
  } catch (_) {
    return '';
  }
}

/** HTML? -> telusuri rantai embed sampai ketemu media nyata. */
async function deepResolve(url, seedHtml) {
  if (typeof FLUSH !== 'undefined' && FLUSH.scanHtmlDeep) {
    return FLUSH.scanHtmlDeep(fetch, url, { maxFetch: 8, timeoutMs: 6000, seedHtml });
  }
  return []; // extract.js tidak termuat -> tidak bisa resolve
}

// Situs yang aliran videonya dirakit JavaScript / butuh signature + PO token:
// tidak mungkin diambil langsung dari browser, login tidak menolong.
const NEED_EXTRACTOR = [
  ['youtube.com', 'YouTube'], ['youtu.be', 'YouTube'],
  ['tiktok.com', 'TikTok'], ['instagram.com', 'Instagram'],
  ['vimeo.com', 'Vimeo'], ['dailymotion.com', 'Dailymotion'],
  ['soundcloud.com', 'SoundCloud'], ['bilibili.com', 'Bilibili'],
  ['twitch.tv', 'Twitch'], ['facebook.com', 'Facebook'],
  ['x.com', 'X/Twitter'], ['twitter.com', 'X/Twitter'],
];

/** Pesan untuk situs yang videonya dikunci tanda tangan/token (mustahil dari browser). */
function extractorHint(pageUrl) {
  let host = '';
  try { host = new URL(pageUrl).hostname.replace(/^www\./, ''); } catch { return ''; }
  const hit = NEED_EXTRACTOR.find(([d]) => host === d || host.endsWith('.' + d));
  if (!hit) return '';
  return `${hit[1]}: video dirakit JavaScript dan dikunci signature/PO token oleh penyedianya, `
    + `jadi tidak bisa diambil dari browser — login pun tidak menolong. `
    + `Coba unduh lewat aplikasi resmi situs itu, atau buka halaman lain yang menyajikan file videonya langsung.`;
}

/**
 * Unduh dengan jaminan bukan halaman HTML:
 *  1. probe content-type;
 *  2. kalau text/html -> deep resolve, pilih media terbaik;
 *  3. host CDN beda dengan host halaman -> ambil lewat konteks halaman (Referer benar);
 *  4. ekstensi filename disesuaikan content-type asli.
 */
/** URL halaman asli (Referer) — popup mengirimnya, kalau tidak ada ambil dari tab. */
async function pageUrlOf(msg) {
  if (msg.pageUrl && /^https?:/i.test(msg.pageUrl)) return msg.pageUrl;
  if (msg.tabId != null && msg.tabId >= 0 && chrome.tabs && chrome.tabs.get) {
    try {
      const t = await chrome.tabs.get(msg.tabId);
      if (t && /^https?:/i.test(t.url || '')) return t.url;
    } catch (_) { /* tab hilang */ }
  }
  return msg.url;
}

/** Bilibili: player memakai DASH (.m4s) yang video-saja dan kerap membalas 403
 *  untuk GET biasa. Halaman yang sama menyediakan MP4 utuh (ada suara) lewat
 *  playurl resmi. Panggilannya dijalankan DI DALAM halaman (MAIN world) supaya
 *  header asal-usulnya bilibili.com — permintaan dari origin ekstensi ditolak
 *  WAF Bilibili dengan HTTP 412. Satu permintaan saja, tanpa percobaan berulang. */
async function resolveBilibiliMp4(pageUrl, tabId) {
  const m = /(BV[0-9A-Za-z]{10})/.exec(String(pageUrl || ''));
  if (!m || tabId == null || tabId < 0) return null;
  if (!chrome.scripting || !chrome.scripting.executeScript) return null;
  const bvid = m[1];
  try {
    const [out] = await chrome.scripting.executeScript({
      target: { tabId },
      world: 'MAIN',
      func: async (bv) => {
        const html = document.documentElement ? document.documentElement.innerHTML : '';
        let cid = 0;
        const mc = /"cid":(\d{6,})/.exec(html);
        if (mc) cid = Number(mc[1]);
        if (!cid) {
          try { cid = (window.__INITIAL_STATE__ && (window.__INITIAL_STATE__.videoData || {}).cid) || (window.__INITIAL_STATE__ || {}).cid || 0; } catch (_) {}
        }
        if (!cid) return { ok: false, error: 'cid tidak ditemukan di halaman' };
        const url = `https://api.bilibili.com/x/player/playurl?bvid=${bv}&cid=${cid}&fnval=1&qn=120&fnver=0&fourk=1`;
        const r = await fetch(url, { credentials: 'include' });
        if (r.status === 412) return { ok: false, blocked: true, error: 'HTTP 412 (kontrol keamanan Bilibili)' };
        const j = await r.json().catch(() => null);
        if (!j) return { ok: false, error: 'jawaban bukan JSON (HTTP ' + r.status + ')' };
        if (j.code !== 0) return { ok: false, code: j.code, error: j.message || ('kode ' + j.code) };
        const d = j.data && Array.isArray(j.data.durl) ? j.data.durl[0] : null;
        if (!d || !d.url) return { ok: false, error: 'sumber mp4 tidak tersedia untuk video ini' };
        return { ok: true, url: String(d.url), backup: (d.backup_url || [])[0] || '', quality: j.data.quality || 0, size: d.size || 0 };
      },
      args: [bvid],
    });
    const res = (out && out.result) || null;
    if (!res || !res.ok) return res || null;
    return res;
  } catch (_) {
    return null;
  }
}

async function smartDownload(msg) {
  const pageUrl = await pageUrlOf(msg); // URL halaman asli — dipakai sebagai Referer
  let url = msg.url;
  let resolvedFrom = null;
  const hostOf = u => { try { return new URL(u).host; } catch { return ''; } };
  const fromSource = msg.kind === 'video' || msg.kind === 'dash' || msg.kind === 'hls';

  // HLS: yang ada di tangan kita playlist (.m3u8), bukan file. Rakit segmennya di
  // offscreen (varian tertinggi = sumber, init+AES didukung) lalu picu unduhan.
  if (msg.kind === 'hls' || /\.m3u8(?:[?#]|$)/i.test(String(url))) {
    try {
      const r = await startHlsDownload(msg.tabId ?? -1, url, msg.label || msg.title, msg.label, msg.filename);
      return { ok: true, viaExtension: true, hls: true, filename: r.filename, size: r.size, segments: r.segments, resolvedFrom: pageUrl };
    } catch (e) {
      return { ok: false, error: 'HLS gagal dirakit: ' + String((e && e.message) || e) };
    }
  }
  if (msg.kind === 'dash' || /\.mpd(?:[?#]|$)/i.test(String(url))) {
    return { ok: false, error: 'Aliran DASH (.mpd) tidak didukung: manifest-nya memecah video jadi segmen terpisah tanpa indeks yang bisa digabung aman di browser.' };
  }

  // Bilibili: lompati m4s video-saja -> MP4 utuh (video+suara) dari playurl resmi.
  if (fromSource && /(^|\.)bilibili\.com$/i.test(hostOf(pageUrl).replace(/:\d+$/, ''))) {
    const bili = await resolveBilibiliMp4(pageUrl, msg.tabId);
    if (bili && bili.blocked) {
      return {
        ok: false,
        error: 'Bilibili menolak permintaan ini (HTTP 412 — kontrol keamanan). Muat ulang halaman videonya, tunggu sekitar satu menit, lalu ulangi.',
      };
    }
    if (bili && bili.url) {
      const got = await fetchViaExtension(bili.url, pageUrl, msg.filename);
      if (got && got.ok && got.blobUrl) {
        revokeBlobSoon(got.blobUrl);
        return {
          ok: true, viaExtension: true, bilibili: true, quality: bili.quality,
          filename: got.filename || msg.filename, size: got.size, resolvedFrom: pageUrl,
        };
      }
    }
  }

  // Sumber yang sudah dikenali penyadap/popup: ambil lewat konteks halaman DULU.
  // fetch di service worker tidak bisa menyetel Referer, dan CDN hotlink membalas
  // HTML 403 — dulu itu disalahartikan sebagai "bukan file media".
  if (fromSource && msg.tabId != null && msg.tabId >= 0 && hostOf(url) !== hostOf(pageUrl)) {
    // 1) jalur pasti: fetch dari origin ekstensi (bebas CORS) + Referer via DNR,
    //    isi diverifikasi dulu supaya tidak ada "video.mp4" berisi HTML 403.
    const extFetch = await fetchViaExtension(url, pageUrl, msg.filename);
    if (extFetch && extFetch.ok && extFetch.blobUrl) {
      // unduhan sudah dipicu dari dokumen offscreen (anchor + download)
      revokeBlobSoon(extFetch.blobUrl);
      return { ok: true, viaExtension: true, filename: extFetch.filename || msg.filename, size: extFetch.size, resolvedFrom: pageUrl };
    }
    const because = String((extFetch && extFetch.error) || '');
    // CDN benar-benar menolak (HTTP 4xx/5xx atau balas HTML) -> jangan simpan file palsu.
    // Sebelum menyerah, coba konteks halaman: cookie first-party + Referer asli sering
    // jadi pembeda untuk CDN yang mengikat sesi (TikTok/Vimeo).
    if (/HTTP \d{3}|bukan video|halaman HTML/i.test(because)) {
      const viaPage = msg.tabId != null && msg.tabId >= 0 ? await downloadViaPage(msg.tabId, url, msg.filename) : null;
      if (viaPage && viaPage.ok) {
        return { ok: true, viaPage: true, filename: viaPage.filename || msg.filename, size: viaPage.size, resolvedFrom: pageUrl };
      }
      return {
        ok: false,
        error: `Sumber menolak unduhan lintas-host (${because}). Putar videonya sekali di halaman lalu ulangi; kalau tetap gagal, file ini memang dikunci hotlink.`,
      };
    }
    // 2) unduhan native + properti referrer (streaming, tanpa batas memori)
    try {
      const id = await startDownload(url, msg.filename, { saveAs: !!msg.saveAs, tabId: msg.tabId, referrer: pageUrl });
      return { ok: true, id, viaReferrer: true, filename: msg.filename, resolvedFrom: pageUrl };
    } catch (_) { /* lanjut ke konteks halaman */ }
    // 3) terakhir: konteks halaman (hanya jalan kalau CDN mengizinkan CORS)
    const viaPage = await downloadViaPage(msg.tabId, url, msg.filename);
    if (viaPage && viaPage.ok) return { ok: true, viaPage: true, filename: msg.filename, resolvedFrom: pageUrl };
    return { ok: false, error: `Unduhan gagal: ${because || (viaPage && viaPage.error) || 'tidak diketahui'}` };
  }

  // jangan probe untuk URL yang sudah jelas media
  const known = FLUSH_KIND_RE.test(url) || FLUSH_HINT_RE.test(url);
  if (!known && !fromSource) {
    const ct = await probeContentType(url);
    const isHtml = /text\/html|application\/xhtml/.test(ct) || (!extFromCt(ct) && !FLUSH_KIND_RE.test(url) && !FLUSH_HINT_RE.test(url) && /html|^$/i.test(ct));
    if (isHtml) {
      // ini halaman player (detik.watch dkk) — cari media asli di dalamnya
      const items = await deepResolve(url);
      const best = (typeof FLUSH !== 'undefined' && FLUSH.pickBestMedia) ? FLUSH.pickBestMedia(items) : null;
      if (!best) {
        const hint = extractorHint(pageUrl);
        if (hint) return { ok: false, error: hint, needExtractor: true };
        return {
          ok: false,
          error: 'URL ini halaman HTML, bukan file media — video tidak ditemukan di dalamnya (butuh login/JS).',
        };
      }
      resolvedFrom = url;
      url = best.url;
    }
  }

  // pastikan URL akhir benar-benar media; kalau masih HTML, coba lewat halaman dulu
  if (!FLUSH_KIND_RE.test(url) && !FLUSH_HINT_RE.test(url)) {
    const ct = await probeContentType(url);
    if (/text\/html|application\/xhtml/.test(ct)) {
      let pageErr = '';
      if (msg.tabId != null && msg.tabId >= 0) {
        const viaPage = await downloadViaPage(msg.tabId, url, msg.filename);
        if (viaPage && viaPage.ok) return { ok: true, viaPage: true, filename: msg.filename, resolvedFrom: pageUrl };
        pageErr = String((viaPage && viaPage.error) || '');
      }
      // content script tidak bisa dipakai (bukan ditolak CDN) -> masih ada harapan
      // lewat chrome.downloads; kalau CDN-nya sendiri yang menolak, jangan buat file HTML.
      const noPage = /halaman tidak bisa dipakai|tidak ada jawaban/i.test(pageErr);
      if (!noPage) {
        return { ok: false, error: 'Sumber menolak permintaan langsung (403) — video butuh login/cookie atau hotlink dikunci.' };
      }
    }
  }

  const ext = FLUSH_EXT(url);
  // msg.filename dibuat popup dari URL lama — paksa ekstensinya ikut URL final
  let filename = msg.filename
    ? String(msg.filename).replace(/\.[A-Za-z0-9]{2,4}$/, '') + '.' + ext
    : FLUSH_SAFE('video', msg.label, ext);

  // CDN hotlink: host media beda dengan host halaman -> ambil lewat konteks halaman
  // (Referer otomatis benar), fallback ke chrome.downloads kalau gagal.
  const pageHost = (() => { try { return new URL(resolvedFrom || pageUrl).host; } catch { return ''; } })();
  const mediaHost = (() => { try { return new URL(url).host; } catch { return ''; } })();
  if (resolvedFrom && pageHost && mediaHost && pageHost !== mediaHost && msg.tabId != null && msg.tabId >= 0) {
    const viaPage = await downloadViaPage(msg.tabId, url, filename);
    if (viaPage && viaPage.ok) return { ok: true, viaPage: true, filename, resolvedFrom };
  }

  const id = await startDownload(url, filename, { saveAs: !!msg.saveAs, tabId: msg.tabId });
  return { ok: true, id, filename, resolvedFrom };
}

// parse master playlist (inline supaya SW independen dari extract.js)
function parseMaster(text, base) {
  const lines = String(text).split(/\r?\n/);
  const out = [];
  let pending = null;
  for (const raw of lines) {
    const line = raw.trim();
    if (line.startsWith('#EXT-X-STREAM-INF:')) {
      const attrs = line.slice('#EXT-X-STREAM-INF:'.length);
      const bw = /BANDWIDTH=(\d+)/i.exec(attrs);
      const res = /RESOLUTION=(\d+x\d+)/i.exec(attrs);
      pending = { bandwidth: bw ? Number(bw[1]) : 0, resolution: res ? res[1] : '', label: res ? res[1].split('x')[1] + 'p' : 'auto' };
    } else if (line && !line.startsWith('#') && pending) {
      try { out.push({ url: new URL(line, base).href, ...pending, kind: 'hls' }); } catch (_) {}
      pending = null;
    }
  }
  out.sort((a, b) => b.bandwidth - a.bandwidth);
  return out;
}
