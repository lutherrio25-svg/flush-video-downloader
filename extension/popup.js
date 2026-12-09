/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * popup.js — UI v3 "Flush Video Downloader": kartu video (thumbnail, chip jenis +
 * resolusi, judul, host), preview bersuara, kirim/salin per kartu.
 *
 * Arsitektur capture -> app: ekstensi MENANGKAP sumber media di halaman,
 * aksi "Kirim ke App" mengirim tugas unduh ke aplikasi Flush lewat bridge
 * WebSocket persisten (pairing via token dari menu Info app). Eksekusi
 * unduhan (file/HLS/DASH) dijalankan aplikasi desktop, bukan di browser.
 *
 * ANTI-STUCK: scan() punya watchdog 14 dtk; kalau content script tidak
 * menjawab, popup fallback ke cache network (webRequest) dari background —
 * popup tidak boleh menggantung di "Mendeteksi media…".
 */
const $ = sel => document.querySelector(sel);
let PAGE = { title: '', href: '', sources: [], subs: [] };
let scanTimer = null;

// ---------- bridge ke aplikasi Flush ----------
function appKind(kind) {
  return (kind === 'hls' || kind === 'dash') ? 'stream' : 'file';
}

/** Kirim satu sumber ke app sebagai tugas unduh. */
function sendToApp(task, btn) {
  const prev = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '…'; }
  setStatus('Mengirim ke aplikasi Flush…');
  chrome.runtime.sendMessage(
    { flush: 'background', type: 'FLUSH_SEND_TO_APP', ...task },
    r => {
      if (btn) btn.disabled = false;
      if (r && r.ok) {
        setStatus('Terkirim ke aplikasi Flush — unduhan dimulai' + (r.gid ? ' (' + r.gid + ')' : ''), 'ok');
        if (btn) { btn.textContent = '✓'; setTimeout(() => { btn.textContent = prev; }, 1500); }
      } else {
        setStatus('Gagal: ' + ((r && r.error) || 'tidak diketahui'), 'err');
        if (btn) { btn.textContent = 'Gagal'; setTimeout(() => { btn.textContent = prev; }, 2500); }
      }
    }
  );
}

function paintBridge(r) {
  const dot = $('#bridge-dot'), txt = $('#bridge-text'), setup = $('#bridge-setup');
  if (!txt) return;
  const s = (r && r.status) || 'idle';
  if (dot) dot.className = 'bridge-dot ' + s;
  if (s === 'open') { txt.textContent = 'App Flush: terhubung'; if (setup) setup.hidden = true; }
  else if (s === 'connecting') { txt.textContent = 'App Flush: menyambung…'; if (setup) setup.hidden = true; }
  else if (s === 'bad_token') { txt.textContent = 'App Flush: token salah'; if (setup) setup.hidden = false; }
  else if (s === 'offline') { txt.textContent = 'App Flush: tidak terbuka'; if (setup) setup.hidden = false; }
  else { txt.textContent = 'App Flush: belum pairing'; if (setup) setup.hidden = false; }
}

function refreshBridge() {
  chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_WS_STATUS' }, paintBridge);
}

const pairBtn = $('#bridge-pair');
if (pairBtn) pairBtn.onclick = () => {
  const setup = $('#bridge-setup');
  const tokenEl = $('#bridge-token');
  if (setup && setup.hidden) { setup.hidden = false; if (tokenEl) tokenEl.focus(); return; }
  const token = (tokenEl && tokenEl.value || '').trim();
  if (!token) { setStatus('Isi token bridge dari menu Info aplikasi Flush.', 'err'); return; }
  chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_PAIR', token }, r => {
    paintBridge(r);
    if (r && r.ok) setStatus('Tersambung ke aplikasi Flush.', 'ok');
    else setStatus('Gagal pairing: ' + ((r && r.error) || (r && r.status) || 'tidak diketahui'), 'err');
  });
};

const sendPageBtn = $('#btn-send-page');
if (sendPageBtn) sendPageBtn.onclick = () => {
  // URL halaman mentah -> app yang resolve (port extractor webhost di app)
  sendToApp({ url: PAGE.href, resolve: true, name: PAGE.title, page: PAGE.href }, sendPageBtn);
};

function setStatus(text, cls) {
  const el = $('#status');
  el.textContent = text;
  el.className = 'status' + (cls ? ' ' + cls : '');
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function scan() {
  setStatus('Mendeteksi media…');
  $('#list').innerHTML = '';
  $('#count').textContent = '';
  clearTimeout(scanTimer);

  const tab = await activeTab();
  if (!tab || !tab.id) { setStatus('Tidak ada tab aktif.', 'err'); return; }
  if (!/^https?:/.test(tab.url || '')) { setStatus('Halaman ini tidak bisa dipindai (chrome:// atau file).', 'err'); return; }

  // watchdog: content script punya budget sendiri (12 dtk) di content.js;
  // ini cadangan terakhir kalau pesan tidak balik sama sekali.
  scanTimer = setTimeout(() => {
    fallbackNetwork(tab, 'Pemindaian halaman lambat — menampilkan deteksi network.');
  }, 14000);

  chrome.tabs.sendMessage(tab.id, { type: 'FLUSH_GET_SOURCES' }, resp => {
    clearTimeout(scanTimer);
    if (chrome.runtime.lastError || !resp) {
      fallbackNetwork(tab, 'Content script belum masuk — reload tab untuk hasil lengkap.');
      return;
    }
    if (!resp.ok) { setStatus('Gagal memindai: ' + resp.error, 'err'); return; }
    renderAll(resp);
  });
}

/** Fallback: pakai cache webRequest di background (jalan walau content script gagal). */
function fallbackNetwork(tab, note) {
  chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_GET_NETWORK', tabId: tab.id }, r => {
    const items = (r && r.ok && r.items) || [];
    if (!items.length) { setStatus(note + ' Tidak ada media terdeteksi.', 'err'); return; }
    renderAll({ ok: true, title: tab.title || '', href: tab.url, sources: items, subs: [] }, note);
  });
}

function renderAll(resp, note) {
  PAGE = resp;
  PAGE.thumb = resp.poster || '';
  $('#page-title').textContent = resp.title || resp.href;
  $('#page-title').title = resp.title || resp.href;

  // HANYA video: kind video / hls / dash. Audio, subtitle, segmen, other, dan aset UI disembunyikan.
  const vids = (resp.sources || []).filter(s =>
    (s.kind === 'video' || s.kind === 'hls' || s.kind === 'dash') && !isUiAsset(s.url));
  const direct = vids.filter(s => s.kind === 'video').sort((a, b) => resRank(b) - resRank(a));
  const stream = vids.filter(s => s.kind === 'hls' || s.kind === 'dash').sort((a, b) => resRank(b) - resRank(a));

  // Satu kartu = satu VIDEO (varian resolusi/CDN-nya masuk picker), bukan semua video dilebur.
  const groupsDirect = groupByVideo(direct);
  const groupsStream = groupByVideo(stream);
  renderGroups(groupsDirect, groupsStream);

  const cards = groupsDirect.length + groupsStream.length;
  const total = vids.length;
  let suffix = resp.partial ? ' (parsial)' : '';
  if (note) suffix += ' — ' + note;
  const parts = [];
  if (groupsDirect.length) parts.push(`${groupsDirect.length} video`);
  if (groupsStream.length) parts.push(`${groupsStream.length} streaming`);
  if (total) parts.push(`${total} sumber`);
  const sum = cards ? parts.join(' · ') + suffix : null;
  if (!cards && resp.blocked412) {
    // Situs menolak halaman ini sendiri (bukan ekstensi): tidak ada yang bisa diunduh
    // sampai blokirnya turun. Jangan menyuruh "putar video" — videonya tak pernah dimuat.
    setStatus('Bilibili menolak halaman ini (HTTP 412 — kontrol keamanan situs, per IP/jaringan). Tunggu ±30–60 menit atau ganti jaringan, lalu muat ulang halaman. Bukan masalah ekstensi.', 'err');
  } else {
    setStatus(sum || emptyHint(), sum ? 'ok' : 'err');
  }
  $('#count').textContent = groupsStream.length ? `${cards} media` : `${cards} video`;
  saveHistory(cards);
}

// Situs yang videonya dikunci tanda tangan/token: jelaskan apa adanya, tanpa pesan generik.
function emptyHint() {
  let host = '';
  try { host = new URL(PAGE.href || '').hostname.replace(/^www\./, ''); } catch { /* url aneh */ }
  const map = [
    ['youtube.com', 'YouTube'], ['youtu.be', 'YouTube'],
    ['tiktok.com', 'TikTok'], ['instagram.com', 'Instagram'],
    ['vimeo.com', 'Vimeo'], ['dailymotion.com', 'Dailymotion'],
    ['soundcloud.com', 'SoundCloud'], ['bilibili.com', 'Bilibili'],
    ['twitch.tv', 'Twitch'], ['facebook.com', 'Facebook'],
    ['x.com', 'X/Twitter'], ['twitter.com', 'X/Twitter'],
  ];
  const hit = map.find(([d]) => host === d || host.endsWith('.' + d));
  if (hit) {
    const lock = hit[1] === 'YouTube' ? ' (video YouTube juga dikunci signature/PO token, jadi tetap tidak bisa diambil dari browser)' : '';
    return `${hit[1]}: belum ada video terdeteksi — putar videonya sekali supaya player memuat, lalu tekan pindai ulang${lock}.`;
  }
  return 'Tidak ada video terdeteksi';
}

/** Animasi/aset antarmuka CDN (mis. playback1.mp4 milik player TikTok) bukan video halaman. */
function isUiAsset(url) {
  try {
    const u = new URL(url);
    if (/(?:^|\.)ttwstatic\.com$/i.test(u.hostname) && /\.(mp4|webm|mov|m4v)$/i.test(u.pathname)) return true;
    if (/\/(?:webapp|_static|chunk|assets)\/.*\.(?:mp4|webm)$/i.test(u.pathname) && /(?:static|assets|cdn)\./i.test(u.hostname)) return true;
    return false;
  } catch { return false; }
}

/** ID media stabil dari CDN yang memecah satu video jadi banyak berkas
 *  (X: /ext_tw_video/<id>/pu/vid/1280x720/<hash>.mp4, IG, Dailymotion). */
function mediaId(u) {
  const host = u.hostname;
  let m;
  if (/(?:^|\.)twimg\.com$/i.test(host)) {
    m = /\/(?:ext_tw_video|amplify_video|tweet_video)\/(\d{6,25})\b/i.exec(u.pathname);
    if (m) return 'x:' + m[1];
  }
  if (/(?:^|\.)(?:instagram\.com|cdninstagram\.com|fbcdn\.net)$/i.test(host)) {
    m = /\/(\d{8,25})[-_./]/.exec(u.pathname);
    if (m) return 'ig:' + m[1];
  }
  if (/(?:^|\.)(?:dailymotion\.com|dmcdn\.net)$/i.test(host)) {
    m = /\/(?:video|embed\/video|cdn)\/([A-Za-z0-9]{5,12})\b/.exec(u.pathname);
    if (m) return 'dm:' + m[1].toLowerCase();
  }
  return null;
}

/** Kunci identitas video: id media bila ada, kalau tidak path tanpa penanda
 *  kualitas/resolusi/ekstensi. Semua varian satu video -> kunci sama. */
function videoKey(s) {
  let u;
  try { u = new URL(s.url); } catch { return String(s.url || ''); }
  if (typeof s.videoId === 'string' && s.videoId) return 'id:' + s.videoId;
  if (typeof s.id === 'string' && s.id) return 'id:' + s.id;
  const mid = mediaId(u);
  if (mid) return mid;
  let path = u.pathname
    .replace(/\.(mp4|webm|mov|m4v|mkv|flv|ts|m4s|m3u8|mpd)$/i, '')
    .replace(/(?:^|[._/-])\d{2,4}x\d{2,4}(?=[._/-]|$)/gi, '')
    .replace(/[._/-](2160|1440|1080|720|540|480|360|270|240|144|hd|sd|fhd|uhd|hq|lq)(?=[._/-]|$)/gi, '')
    .replace(/\/{2,}/g, '/')
    .replace(/\/+$/, '');
  // parameter yang benar-benar menandai video (bukan kualitas/bitrate)
  for (const key of ['id', 'video_id', 'vid', 'item_id', 'media_id']) {
    const v = u.searchParams.get(key);
    if (v) path += '#' + key + '=' + v;
  }
  return path.toLowerCase();
}

/** Kelompokkan sumber per video; tiap grup diurutkan resolusi tertinggi dulu. */
function groupByVideo(list) {
  const map = new Map();
  for (const s of list) {
    const k = videoKey(s);
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(s);
  }
  const groups = [...map.values()].map(g => g.sort((a, b) => resRank(b) - resRank(a)));
  groups.sort((a, b) => resRank(b[0]) - resRank(a[0]));
  return groups;
}

function renderGroups(groupsDirect, groupsStream) {
  const list = $('#list');
  list.innerHTML = '';
  const nDirect = groupsDirect.length;
  const nAll = nDirect + groupsStream.length;

  group(list, `Video (${nDirect})`, groupsDirect.map((g, i) => directRow(g, i, nAll)));
  group(list, `Streaming (${groupsStream.length})`, groupsStream.map((g, i) => streamRow(g, nDirect + i, nAll)));
}

function group(parent, title, rows) {
  if (!rows.length) return;
  const head = document.createElement('div');
  head.className = 'group-head';
  head.textContent = title;
  parent.append(head);
  for (const r of rows) parent.append(r);
}

function hostOf(u) {
  try { const x = new URL(u); return x.host + x.pathname.slice(0, 42); } catch { return String(u).slice(0, 56); }
}

/** Jenis video ringkas: HLS / DASH / SEGMEN / AUDIO / SUB / MP4 / WEBM … */
function kindLabel(s) {
  if (s.kind === 'hls') return 'HLS';
  if (s.kind === 'dash') return 'DASH';
  if (s.kind === 'seg') return 'SEGMEN';
  if (s.kind === 'audio') return 'AUDIO';
  if (s.kind === 'sub') return 'SUB';
  const e = (FLUSH.extOf(s.url) || '').replace('.', '').toUpperCase();
  return e || 'VIDEO';
}

function badgeClass(s) {
  if (s.kind === 'hls') return 'badge hls';
  if (s.kind === 'dash') return 'badge dash';
  if (s.kind === 'seg') return 'badge seg';
  if (s.kind === 'audio' || s.kind === 'sub' || s.kind === 'other') return 'badge other';
  return 'badge';
}

function videoTitle(s) {
  // Judul per video (dari JSON situs, mis. video_owner Facebook) menang atas
  // judul halaman — supaya kartu tidak semua kembar di feed Reels/Stories.
  if (s && s.title && String(s.title).trim()) return String(s.title).trim();
  const t = (PAGE.title || '').trim();
  if (t) return t;
  try {
    const f = decodeURIComponent((new URL(s.url).pathname.split('/').pop() || ''));
    return f || 'Video';
  } catch { return 'Video'; }
}

/** Thumbnail preview: thumbnail per video (dari JSON situs) > og:image halaman;
 *  fallback kotak FLUSH. Klik = putar preview. */
function thumbEl(getS) {
  const wrap = el('div', 'thumb');
  wrap.title = 'Putar preview (cek video + suara)';
  const src0 = typeof getS === 'function' ? getS() : getS;
  wrap.onclick = ev => {
    if (ev && ev.stopPropagation) ev.stopPropagation();
    const s = typeof getS === 'function' ? getS() : getS;
    if (s) openPlayer(s);
  };
  const src = (src0 && src0.poster) || PAGE.thumb;
  if (src) {
    const img = document.createElement('img');
    img.src = src;
    img.alt = 'preview';
    img.loading = 'lazy';
    img.referrerPolicy = 'no-referrer';
    img.onerror = () => { img.remove(); wrap.classList.add('empty'); };
    wrap.append(img);
  } else {
    wrap.classList.add('empty');
  }
  wrap.append(el('span', 'thumb-play', '▶'));
  return wrap;
}

/** Kepala kartu: thumbnail + judul + chip jenis + host (+ chip resolusi bila multi). */
function cardHead(s, isSource, getter) {
  const chips = el('div', 'chips',
    el('span', badgeClass(s), kindLabel(s)),
    el('span', 'chip host', hostOf(s.url)),
  );
  if (isSource) chips.append(el('span', 'chip src', 'SUMBER'));
  const titleEl = el('div', 'title', videoTitle(s));
  titleEl.title = videoTitle(s);
  const head = el('div', 'card-head', thumbEl(getter || (() => s)),
    el('div', 'info', titleEl, chips));
  head._chips = chips;
  head._title = titleEl;
  return head;
}

/** Peringkat resolusi numerik dari label ('1080p') atau resolution ('1920x1080'). */
function resRank(v) {
  const res = (v && v.resolution) || '';
  const m = /x(\d+)/i.exec(res);
  if (m) return Number(m[1]);
  const l = /(\d{3,4})p?/.exec(String((v && v.label) || ''));
  return l ? Number(l[1]) : 0;
}

function downloadHls(url, label, btn) {
  // unduh HLS kini dijalankan app (N_m3u8DL-RE + ffmpeg) — kita hanya
  // mengirim URL playlist/varian sebagai tugas unduh
  sendToApp({ url, kind: 'stream', name: PAGE.title, page: PAGE.href }, btn);
}

/** Label satu pilihan resolusi; pilihan pertama = sumber (tertinggi). */
function resLabel(v, i) {
  const base = v.label || 'auto';
  return i === 0 ? base + ' · SUMBER' : base;
}

/** Chip resolusi (kecil) di baris metadata; klik = menu pilihan. */
function attachResPicker(head, items, getCur, onPick) {
  if (!items || items.length < 2) return null;
  const chips = head._chips || head.querySelector('.chips');
  if (!chips) return null;
  const wrap = el('div', 'reswrap');
  const btn = el('button', 'chip resbtn');
  btn.type = 'button';
  btn.ariaLabel = 'Pilih resolusi';
  const menu = el('div', 'resmenu');
  menu.hidden = true;

  const paint = () => {
    const i = Math.max(0, items.indexOf(getCur()));
    btn.textContent = resLabel(items[i], i) + ' ▾';
  };
  items.forEach((v, i) => {
    const o = el('button', 'resopt' + (i === 0 ? ' top' : ''), resLabel(v, i));
    o.type = 'button';
    o.onclick = ev => {
      if (ev && ev.stopPropagation) ev.stopPropagation();
      menu.hidden = true;
      btn.ariaExpanded = 'false';
      onPick(v, i);
      paint();
    };
    menu.append(o);
  });
  btn.onclick = ev => {
    if (ev && ev.stopPropagation) ev.stopPropagation();
    menu.hidden = !menu.hidden;
    btn.ariaExpanded = String(!menu.hidden);
  };
  btn.ariaExpanded = 'false';
  wrap.append(btn, menu);
  chips.append(wrap);
  paint();
  return { paint };
}

/** Halaman dengan banyak video: beri nomor urut supaya kartunya bisa dibedakan. */
function tagTitle(head, idx, url) {
  const t = head._title || head.querySelector('.title');
  if (!t) return;
  t.textContent = `${t.textContent} · ${idx + 1}`;
  t.title = url;
}

/** Satu kartu untuk satu video; varian resolusinya dipilih dari picker. */
function directRow(list, idx = 0, total = 1) {
  const li = document.createElement('li');
  li.className = 'item card';
  let cur = list[0];

  const head = cardHead(cur, false, () => cur);
  if (total > 1) tagTitle(head, idx, cur.url);
  head.querySelector('.info').onclick = () => li.classList.toggle('open');

  const actions = el('div', 'card-actions');
  const btnDl = el('button', 'btn dl', 'Kirim ke App');
  btnDl.onclick = async () => {
    const tab = await activeTab().catch(() => null);
    sendToApp({
      url: cur.url,
      kind: appKind(cur.kind),
      name: FLUSH.safeFilename(PAGE.title, cur.label, FLUSH.extOf(cur.url)),
      page: PAGE.href,
      tabId: tab && tab.id,
    }, btnDl);
  };
  const btnCopy = el('button', 'btn copy', 'Salin');
  btnCopy.onclick = () => copyUrl(cur.url, btnCopy);

  const urlEl = el('div', 'url', cur.url);
  const picker = attachResPicker(head, list, () => cur, v => {
    cur = v;
    urlEl.textContent = v.url;
    btnDl.title = 'Kirim ke App: ' + resLabel(v, 0);
  });
  if (!picker && cur.label && cur.label !== 'auto') head._chips.append(el('span', 'chip q', cur.label));
  actions.append(btnDl, btnCopy);
  li.append(head, actions, urlEl);
  return li;
}

/** Satu kartu untuk satu aliran (HLS/DASH). Varian playlist yang sudah
 *  terdeteksi di halaman dipakai langsung; kalau cuma satu, master dibaca. */
function streamRow(list, idx = 0, total = 1) {
  const items = (Array.isArray(list) ? list : [list]).slice().sort((a, b) => resRank(b) - resRank(a));
  const li = document.createElement('li');
  li.className = 'item card';
  let cur = items[0];

  const head = cardHead(cur, false, () => cur);
  if (total > 1) tagTitle(head, idx, cur.url);
  head.querySelector('.info').onclick = () => li.classList.toggle('open');

  const actions = el('div', 'card-actions');
  const btnDl = el('button', 'btn dl', 'Kirim ke App');
  const btnCopy = el('button', 'btn copy', 'Salin');
  btnCopy.onclick = () => copyUrl(cur.url, btnCopy);
  const urlEl = el('div', 'url', cur.url);
  const arm = () => {
    btnDl.disabled = false;
    btnDl.onclick = () => downloadHls(cur.url, cur.label, btnDl);
  };
  li.append(head, actions, urlEl);

  if (items.length > 1) {
    // semua varian sudah ada di halaman -> jangan panggil network lagi
    attachResPicker(head, items, () => cur, v => { cur = v; urlEl.textContent = v.url; });
    arm();
    actions.append(btnDl, btnCopy);
    return li;
  }

  // hanya satu playlist: baca master untuk daftar resolusi; default tertinggi
  btnDl.disabled = true;
  chrome.runtime.sendMessage(
    { flush: 'background', type: 'FLUSH_HLS_VARIANTS', url: cur.url, label: cur.label },
    r => {
      const vars = (r && r.ok && r.variants && r.variants.length)
        ? r.variants.map(v => ({ ...v, kind: v.kind || cur.kind })).sort((a, b) => resRank(b) - resRank(a))
        : [];
      if (vars.length) {
        cur = vars[0];
        urlEl.textContent = cur.url;
        attachResPicker(head, vars, () => cur, v => { cur = v; urlEl.textContent = v.url; });
      }
      arm();
      actions.append(btnDl, btnCopy);
    }
  );
  return li;
}

function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  for (const k of kids) {
    if (k == null) continue;
    if (typeof k === 'string') e.textContent = (e.textContent || '') + k;
    else e.append(k);
  }
  return e;
}

async function copyUrl(url, btn) {
  try {
    await navigator.clipboard.writeText(url);
    btn.textContent = '✓';
    setTimeout(() => { btn.textContent = 'Salin'; }, 1500);
  } catch {
    setStatus('Clipboard diblokir browser.', 'err');
  }
}

async function saveHistory(total) {
  if (!total) return;
  try {
    const { flush_history = [] } = await chrome.storage.local.get('flush_history');
    flush_history.unshift({ ts: Date.now(), title: (PAGE.title || '').slice(0, 90), href: PAGE.href, count: total });
    await chrome.storage.local.set({ flush_history: flush_history.slice(0, 200) });
  } catch (_) {}
}

/** Preview in-popup: video + suara (tidak di-mute). HLS/DASH tidak diputar native. */
function openPlayer(s) {
  const wrap = $('#player'), v = $('#pv-video'), t = $('#pv-title'), m = $('#pv-msg');
  if (!wrap || !v) return;
  if (t) t.textContent = videoTitle(s);
  wrap.hidden = false;
  if (s.kind !== 'video') {
    v.hidden = true;
    if (m) {
      m.hidden = false;
      m.textContent = (s.kind === 'hls' || s.kind === 'dash')
        ? 'Stream ' + kindLabel(s) + ' tidak bisa diputar langsung di browser (butuh pemutar MSE). Pakai Unduh — hasil gabungan bisa diputar di pemutar lokal — atau CLI.'
        : 'Preview tidak tersedia untuk tipe ini.';
    }
    return;
  }
  if (m) m.hidden = true;
  v.hidden = false;
  v.src = s.url;
  v.onerror = () => {
    v.hidden = true;
    if (m) { m.hidden = false; m.textContent = 'Gagal memutar preview — sumbernya menolak hotlink atau butuh login. Coba Unduh.'; }
  };
  try { const p = v.play(); if (p && p.catch) p.catch(() => {}); } catch (_) {}
}

function closePlayer() {
  const wrap = $('#player'), v = $('#pv-video');
  if (v) {
    try { v.pause(); } catch (_) {}
    try { v.removeAttribute('src'); if (v.load) v.load(); } catch (_) {}
  }
  if (wrap) wrap.hidden = true;
}


// scan tepat sekali: jangan dobel (DOMContentLoaded + pemanggilan langsung)
$('#btn-rescan').onclick = scan;
refreshBridge();
{ const c = $('#pv-close'); if (c) c.onclick = closePlayer; }
{ const w = $('#player'); if (w) w.addEventListener('click', e => { if (e && e.target === w) closePlayer(); }); }
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', scan);
else scan();