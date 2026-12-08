/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * offscreen.js — dokumen offscreen (reason: BLOBS).
 * Tugas: ambil file media / rakit segmen HLS jadi satu Blob, lalu PICUL unduhannya
 * dari dokumen ini (anchor + atribut download).
 *
 * Kenapa anchor di sini? URL.createObjectURL TIDAK ada di service worker MV3, dan
 * blob milik offscreen tidak bisa diselamatkan chrome.downloads milik SW
 * (FILE_FAILED). Fetch di sini = origin ekstensi + host_permissions -> bebas CORS.
 * Referer disuntik background lewat aturan DNR per-origin (fetch tidak boleh
 * menyetel Referer sendiri).
 */
const MAX_TOTAL_BYTES = 900 * 1024 * 1024; // guard rakitan HLS
const MAX_SINGLE_BYTES = 512 * 1024 * 1024; // guard file tunggal
const SEG_CONCURRENCY = 4;
const BLOBS = new Map(); // blobUrl -> waktu dibuat
const REFERED_ORIGINS = new Set(); // origin yang sudah dipasangi aturan Referer

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || msg.flush !== 'offscreen') return;

  if (msg.type === 'FLUSH_HLS_FETCH') {
    (async () => {
      try { sendResponse({ ok: true, ...(await fetchAndAssemble(msg)) }); }
      catch (e) { sendResponse({ ok: false, error: String((e && e.message) || e) }); }
    })();
    return true; // async
  }

  if (msg.type === 'FLUSH_BLOB_FETCH') {
    (async () => {
      try {
        let r = null, lastErr = '';
        // Sebagian CDN (Bilibili DASH) menolak GET tanpa Range: permintaan
        // pertama 403, tetapi 206 begitu ada header Range.
        const tries = [
          { credentials: 'omit' },
          { credentials: 'include' },
          { credentials: 'omit', headers: { Range: 'bytes=0-' } },
          { credentials: 'include', headers: { Range: 'bytes=0-' } },
        ];
        for (const opt of tries) {
          const resp = await fetch(msg.url, { cache: 'no-store', ...opt });
          if (resp.ok) { r = resp; break; }
          lastErr = 'HTTP ' + resp.status;
          if (!/^HTTP 40[13]$/.test(lastErr)) break;
        }
        if (!r) throw new Error(lastErr || 'gagal mengambil file');
        const ctype = (r.headers.get('content-type') || '').toLowerCase().split(';')[0].trim();
        if (/^(text\/html|application\/json|text\/plain)/.test(ctype)) {
          throw new Error('sumber membalas ' + (ctype || 'tanpa content-type') + ' (bukan video)');
        }
        const len = Number(r.headers.get('content-length') || 0);
        if (len > MAX_SINGLE_BYTES) throw new Error(`file ${(len / 1048576).toFixed(0)} MB > batas ${MAX_SINGLE_BYTES / 1048576} MB`);
        const blob = await r.blob();
        if (!blob.size) throw new Error('isi kosong');
        const name = safeName(msg.filename || 'video.mp4');
        const blobUrl = URL.createObjectURL(blob);
        BLOBS.set(blobUrl, Date.now());
        saveBlob(blobUrl, name);
        sendResponse({ ok: true, blobUrl, size: blob.size, type: blob.type, filename: name });
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  if (msg.type === 'FLUSH_BLOB_REVOKE') {
    if (msg.blobUrl) {
      try { URL.revokeObjectURL(msg.blobUrl); } catch (_) {}
      BLOBS.delete(msg.blobUrl);
    }
    return;
  }
});

function progress(tabId, phase, done, total, extra) {
  try {
    chrome.runtime.sendMessage({
      flush: 'background', type: 'FLUSH_HLS_PROGRESS', tabId,
      phase, done: done ?? null, total: total ?? null, ...(extra || {}),
    }).catch(() => {});
  } catch (_) {}
}

function safeName(n) {
  let t = String(n || 'video').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, ' ').replace(/\s+/g, ' ').trim();
  t = t.replace(/[. ]+$/g, '');
  return (t || 'video').slice(0, 140);
}

/** Picu unduhan dari dokumen ini: anchor + download. */
function saveBlob(blobUrl, name) {
  const a = document.createElement('a');
  a.href = blobUrl;
  a.download = name;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** Pasang aturan DNR Referer untuk sebuah origin (sekali per origin). */
async function refererFor(url, referer) {
  if (!referer) return;
  let origin;
  try { origin = new URL(url).origin; } catch { return; }
  if (!origin || origin === 'null' || REFERED_ORIGINS.has(origin)) return;
  REFERED_ORIGINS.add(origin);
  try {
    await chrome.runtime.sendMessage({ flush: 'background', type: 'FLUSH_DNR_REFERER', origin, referer, ttlMs: 900000 });
  } catch (_) { /* DNR opsional: banyak CDN tidak butuh Referer */ }
}

async function fetchText(url, referer) {
  await refererFor(url, referer);
  for (const cred of ['include', 'omit']) {
    try {
      const r = await fetch(url, { cache: 'no-store', credentials: cred });
      if (r.ok) return await r.text();
      if (r.status !== 401 && r.status !== 403) throw new Error('Playlist HTTP ' + r.status);
    } catch (e) {
      if (/Playlist HTTP/.test(String(e.message))) throw e;
    }
  }
  throw new Error('Playlist ditolak CDN (403) — mungkin butuh cookie/login');
}

async function fetchBin(url, referer, what) {
  await refererFor(url, referer);
  for (const cred of ['include', 'omit']) {
    const r = await fetch(url, { cache: 'no-store', credentials: cred });
    if (r.ok) return new Uint8Array(await r.arrayBuffer());
    if (r.status !== 401 && r.status !== 403) throw new Error(`${what} HTTP ${r.status}`);
  }
  throw new Error(`${what} ditolak CDN (403)`);
}

/** Unduh berurutan-terbatas, hasil tetap urut sesuai playlist. */
async function fetchAll(urls, referer, tabId, totalPlan) {
  const out = new Array(urls.length);
  let next = 0, doneCount = 0, bytes = 0;
  const worker = async () => {
    for (;;) {
      const i = next++;
      if (i >= urls.length) return;
      out[i] = await fetchBin(urls[i], referer, `Segmen ${i + 1}/${urls.length}`);
      bytes += out[i].byteLength;
      doneCount++;
      progress(tabId, 'segments', doneCount, urls.length);
      if (bytes + totalPlan > MAX_TOTAL_BYTES) {
        throw new Error(`Total > ${Math.round(MAX_TOTAL_BYTES / 1048576)} MB — batas rakitan di memori`);
      }
    }
  };
  await Promise.all(Array.from({ length: Math.min(SEG_CONCURRENCY, urls.length) }, worker));
  return out;
}

async function fetchAndAssemble({ tabId, variantUrl, title, label, referer, filename }) {
  let url = variantUrl;
  progress(tabId, 'manifest', 0, 0);

  // 1) master playlist -> ambil varian bitrate/resolusi tertinggi (= sumber)
  let text = await fetchText(url, referer);
  if (/#EXT-X-STREAM-INF/i.test(text)) {
    const variants = FLUSH.parseHlsMaster(text, url);
    if (!variants.length) throw new Error('Master playlist tanpa varian yang bisa dibaca');
    const best = variants[0];
    label = label && label !== 'auto' ? label : best.label;
    url = best.url;
    text = await fetchText(url, referer);
    if (/#EXT-X-STREAM-INF/i.test(text)) throw new Error('Master playlist bersarang tidak didukung');
  }
  if (!/#EXTM3U/i.test(text)) throw new Error('Bukan playlist HLS valid');

  const pl = FLUSH.parseMediaPlaylist(text, url);
  if (!pl.segments.length) throw new Error('Playlist tidak berisi segmen');
  if (pl.key && pl.key.method && pl.key.method !== 'AES-128') {
    throw new Error(`Segmen terenkripsi ${pl.key.method} (DRM) — tidak bisa dirakit di browser`);
  }

  // 2) init segment (fMP4) + kunci AES
  let initBytes = null;
  if (pl.initMap) {
    progress(tabId, 'init', 0, 0);
    initBytes = await fetchBin(pl.initMap, referer, 'Init segment');
  }
  let keyBytes = null;
  if (pl.key) {
    if (!pl.key.url) throw new Error('Segmen terenkripsi tapi URL kunci tidak ada');
    keyBytes = await fetchBin(pl.key.url, referer, 'Kunci AES');
  }

  // 3) segmen (paralel terbatas, urutan dijaga)
  const est = (initBytes ? initBytes.byteLength : 0) + pl.segments.length * 512 * 1024;
  const segs = await fetchAll(pl.segments, referer, tabId, est);

  // 4) dekripsi bila AES-128
  if (keyBytes) {
    for (let i = 0; i < segs.length; i++) {
      const iv = FLUSH.segmentIv(pl.key, pl.mediaSequence, i);
      try { segs[i] = await FLUSH.aes128CbcDecrypt(keyBytes, iv, segs[i]); }
      catch (e) { throw new Error(`Dekripsi AES segmen ${i + 1} gagal: ${(e && e.message) || e}`); }
    }
  }

  // 5) rakit + picu unduhan DARI dokumen ini
  progress(tabId, 'assemble', segs.length, segs.length);
  const mime = pl.initMap ? 'video/mp4' : 'video/mp2t';
  const ext = pl.initMap ? 'mp4' : 'ts';
  const parts = initBytes ? [initBytes, ...segs] : segs;
  const blob = new Blob(parts, { type: mime });
  if (!blob.size) throw new Error('Hasil rakitan kosong');
  if (blob.size > MAX_TOTAL_BYTES) throw new Error('Hasil rakitan melebihi batas memori');

  const name = safeName(
    filename ? String(filename).replace(/\.[A-Za-z0-9]{2,4}$/, '') + '.' + ext
             : `${title || 'video'}${label && label !== 'auto' ? ' [' + label + ']' : ''}.${ext}`
  );
  const blobUrl = URL.createObjectURL(blob);
  BLOBS.set(blobUrl, Date.now());
  saveBlob(blobUrl, name);
  progress(tabId, 'done', segs.length, segs.length, { size: blob.size });
  return { blobUrl, size: blob.size, segments: segs.length, filename: name, label };
}
