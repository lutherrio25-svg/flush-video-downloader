/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * background.js — service worker MV3 (arsitektur: capture -> app):
 *  1. webRequest observer: catat URL media per tab (deteksi level network)
 *  2. badge ikon per tab (VDH-style)
 *  3. deep-resolve URL halaman player (extract.js) — lapisan penangkapan
 *  4. bridge WebSocket persisten ke aplikasi Flush (ws://127.0.0.1:6801):
 *     hasil deteksi dikirim ke app sebagai tugas unduh (pairing via token).
 *
 * Ekstensi TIDAK mengunduh sendiri — eksekusi unduhan (file/HLS/DASH,
 * ffmpeg, N_m3u8DL-RE) dijalankan aplikasi desktop.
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

// ---------- bridge WebSocket persisten ke aplikasi Flush ----------
// App menjalankan server WS di 127.0.0.1 (default 6801) dengan pairing token
// (menu Info app -> "Salin Token Bridge"). Koneksi auto-heal: SW bisa mati
// kapan saja, jadi alarm 30 detik menyambung ulang bila perlu.
const WS_URL_DEFAULT = 'ws://127.0.0.1:6801';
const BRIDGE_TOKEN_KEY = 'flush_bridge_token';
const WS_ALARM = 'flush_ws_reconnect';

let ws = null;
let wsWant = false;          // user sudah pairing (token tersimpan)
let wsBackoff = 1000;
let wsEchoSeq = 0;
let wsPending = new Map();   // echo_id -> {resolve, reject}
let wsStatus = 'idle';       // idle | connecting | open | bad_token | offline

async function bridgeToken() {
  try {
    const o = await chrome.storage.local.get(BRIDGE_TOKEN_KEY);
    return (o && o[BRIDGE_TOKEN_KEY]) || '';
  } catch (_) { return ''; }
}

function wsSetStatus(s) { wsStatus = s; }

async function ensureWs() {
  if (ws && ws.readyState === WebSocket.OPEN) return true;
  if (ws && ws.readyState === WebSocket.CONNECTING) return false;
  const token = await bridgeToken();
  if (!token) { wsSetStatus('idle'); return false; }
  wsWant = true;
  wsSetStatus('connecting');
  return await new Promise(resolve => {
    let sock;
    try { sock = new WebSocket(WS_URL_DEFAULT); } catch (_) { wsSetStatus('offline'); resolve(false); return; }
    ws = sock;
    let settled = false;
    const done = ok => { if (!settled) { settled = true; resolve(ok); } };

    sock.onopen = () => {
      sock.send(JSON.stringify({
        type: 'hello', token,
        client: 'flush-extension',
        version: (chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '0',
      }));
    };
    sock.onmessage = ev => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch (_) { return; }
      if (msg.type === 'hello_ok') {
        wsBackoff = 1000;
        wsSetStatus('open');
        done(true);
        return;
      }
      if (msg.type === 'hello_err') {
        wsSetStatus(msg.error === 'bad_token' ? 'bad_token' : 'offline');
        wsWant = msg.error !== 'bad_token';
        try { sock.close(); } catch (_) {}
        done(false);
        return;
      }
      // balasan add_task/task_err -> cocokkan dengan permintaan
      const echo = msg.echo_id;
      if (echo != null && wsPending.has(echo)) {
        const p = wsPending.get(echo);
        wsPending.delete(echo);
        p.resolve(msg);
      }
    };
    sock.onerror = () => { done(false); };
    sock.onclose = () => {
      if (ws === sock) ws = null;
      if (wsStatus === 'open') wsSetStatus('offline');
      done(false);
      if (wsWant) {
        setTimeout(() => { ensureWs().catch(() => {}); }, wsBackoff);
        wsBackoff = Math.min(wsBackoff * 2, 30000);
      }
    };
    setTimeout(() => done(false), 5000);
  });
}

/** Kirim satu tugas unduh ke app; balikan balasan server (task_added/task_err). */
async function sendTaskToApp(task) {
  if (!(await ensureWs())) {
    return {
      ok: false,
      error: wsStatus === 'bad_token'
        ? 'Token bridge salah — salin ulang token dari menu Info aplikasi Flush.'
        : 'Aplikasi Flush tidak terhubung — buka aplikasinya (127.0.0.1) lalu coba lagi.',
    };
  }
  const echo = ++wsEchoSeq;
  const payload = { type: 'add_task', ...task, echo_id: echo };
  return await new Promise(resolve => {
    wsPending.set(echo, {
      resolve: msg => resolve(
        msg.type === 'task_added'
          ? { ok: true, gid: msg.gid }
          : { ok: false, error: String(msg.error || 'tugas ditolak app') }),
    });
    try { ws.send(JSON.stringify(payload)); } catch (e) {
      wsPending.delete(echo);
      resolve({ ok: false, error: 'koneksi terputus: ' + String((e && e.message) || e) });
    }
    setTimeout(() => {
      if (wsPending.has(echo)) {
        wsPending.delete(echo);
        resolve({ ok: false, error: 'app tidak menjawab (timeout 15 dtk)' });
      }
    }, 15000);
  });
}

// alarm 30 detik: hidupkan kembali SW + sambung ulang bila putus
if (chrome.alarms && chrome.alarms.create) {
  chrome.alarms.create(WS_ALARM, { periodInMinutes: 0.5 });
}
if (chrome.alarms && chrome.alarms.onAlarm) {
  chrome.alarms.onAlarm.addListener(a => {
    if (a && a.name === WS_ALARM) ensureWs().catch(() => {});
  });
}
// mulai cek koneksi begitu SW hidup (kalau user sudah pairing)
bridgeToken().then(t => { if (t) ensureWs().catch(() => {}); });

/** HTML? -> telusuri rantai embed sampai ketemu media nyata. */
async function deepResolve(url, seedHtml) {
  if (typeof FLUSH !== 'undefined' && FLUSH.scanHtmlDeep) {
    return FLUSH.scanHtmlDeep(fetch, url, { maxFetch: 8, timeoutMs: 6000, seedHtml });
  }
  return []; // extract.js tidak termuat -> tidak bisa resolve
}

/** Bilibili: player memakai DASH (.m4s) video-saja + WAF 412 dari origin
 *  ekstensi. playurl resmi dipanggil DI DALAM halaman (MAIN world) — hanya
 *  menghasilkan URL MP4 utuh yang dikirim ke app, tanpa mengunduh. */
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
    return (out && out.result) || null;
  } catch (_) {
    return null;
  }
}

// ---------- message router ----------
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.flush) return; // pesan tanpa flush -> listener lain (content/popup legacy)

  if (msg.flush !== 'background') return; // bukan untuk SW

  // --- penangkapan ---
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

  // --- bridge ke app Flush ---
  if (msg.type === 'FLUSH_PAIR') {
    // simpan token dari user (Info app -> Salin Token Bridge) lalu sambungkan
    (async () => {
      try {
        const token = String(msg.token || '').trim();
        if (!token) { sendResponse({ ok: false, error: 'token kosong' }); return; }
        await chrome.storage.local.set({ [BRIDGE_TOKEN_KEY]: token });
        wsWant = true;
        wsBackoff = 1000;
        const ok = await ensureWs();
        sendResponse({ ok, status: wsStatus });
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_WS_STATUS') {
    sendResponse({ ok: true, status: wsStatus, want: wsWant });
    return;
  }

  if (msg.type === 'FLUSH_SEND_TO_APP') {
    // kirim sumber terdeteksi ke app sebagai tugas unduh
    (async () => {
      try {
        let url = String(msg.url || '');
        let name = msg.name || '';
        const page = String(msg.pageUrl || msg.page || '');
        let kind = msg.kind === 'stream' ? 'stream' : 'file';
        if (!url) { sendResponse({ ok: false, error: 'url kosong' }); return; }

        // Bilibili: MP4 utuh dari playurl (punya suara) menggantikan m4s video-saja
        const tabId = msg.tabId ?? sender.tab?.id ?? -1;
        const hostOf = u => { try { return new URL(u).host; } catch { return ''; } };
        if (kind === 'file' && /(^|\.)bilibili\.com$/i.test(hostOf(page).replace(/:\d+$/, ''))) {
          const bili = await resolveBilibiliMp4(page, tabId);
          if (bili && bili.url) { url = bili.url; kind = 'file'; }
          else if (bili && bili.blocked) {
            sendResponse({ ok: false, error: 'Bilibili menolak (HTTP 412). Muat ulang halaman, tunggu ~1 menit, lalu ulangi.' });
            return;
          }
        }

        const res = await sendTaskToApp({
          url, name, kind, page,
          resolve: !!msg.resolve,
          headers: msg.headers || undefined,
          dir: msg.dir || undefined,
        });
        sendResponse(res);
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }
});

// parse master playlist (inline supaya SW independen dari extract.js)
function parseMaster(text, baseUrl) {
  const out = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    if (!/^#EXT-X-STREAM-INF:/i.test(lines[i])) continue;
    const line = lines[i];
    let url = '', label = '', resolution = '', bandwidth = 0;
    const bw = /BANDWIDTH=(\d+)/i.exec(line);
    if (bw) bandwidth = Number(bw[1]);
    const res = /RESOLUTION=(\d+)x(\d+)/i.exec(line);
    if (res) resolution = res[2] + 'p';
    const name = /NAME="([^"]*)"/i.exec(line);
    if (name) label = name[1];
    for (let j = i + 1; j < lines.length && j < i + 6; j++) {
      const t = lines[j].trim();
      if (t && !t.startsWith('#')) { url = t; i = j; break; }
    }
    if (!url) continue;
    let abs = url;
    try { abs = new URL(url, baseUrl).href; } catch (_) {}
    if (!label) label = resolution || 'auto';
    out.push({ url: abs, label, resolution, bandwidth });
  }
  return out;
}
