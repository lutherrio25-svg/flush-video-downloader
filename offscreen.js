/**
 * offscreen.js — dokumen offscreen (reason: BLOBS).
 * Tugas: unduh semua segmen HLS, dekripsi AES-128 bila perlu, rakit jadi satu
 * Blob, buat object URL -> dikirim balik ke background untuk chrome.downloads.
 *
 * Kenapa di sini? URL.createObjectURL TIDAK tersedia di service worker MV3.
 * Fetch di halaman ekstensi = origin ekstensi + host_permissions -> bebas CORS.
 */
const MAX_TOTAL_BYTES = 900 * 1024 * 1024; // guard: 900 MB

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || msg.flush !== 'offscreen') return;

  if (msg.type === 'FLUSH_HLS_FETCH') {
    (async () => {
      try { sendResponse({ ok: true, ...(await fetchAndAssemble(msg)) }); }
      catch (e) { sendResponse({ ok: false, error: String((e && e.message) || e) }); }
    })();
    return true; // async
  }
});

function progress(tabId, phase, done, total, extra) {
  try {
    chrome.runtime.sendMessage({
      flush: 'background',
      type: 'FLUSH_HLS_PROGRESS',
      tabId,
      phase,
      done: done ?? null,
      total: total ?? null,
      ...(extra || {}),
    }).catch(() => {});
  } catch (_) {}
}

async function fetchAndAssemble({ tabId, variantUrl, title, label }) {
  progress(tabId, 'manifest', 0, 0);

  // 1. ambil playlist; kalau master, error (popup harus memilih variant)
  const resp = await fetch(variantUrl, { credentials: 'include' });
  if (!resp.ok) throw new Error('Playlist HTTP ' + resp.status);
  const text = await resp.text();
  if (/#EXT-X-STREAM-INF/i.test(text)) throw new Error('URL adalah master playlist — pilih kualitas dulu');
  if (!/#EXTM3U/i.test(text)) throw new Error('Bukan playlist HLS valid');

  const pl = FLUSH.parseMediaPlaylist(text, variantUrl);
  if (!pl.segments.length) throw new Error('Playlist tidak berisi segmen');

  // 2. kunci AES bila terenkripsi
  let keyBytes = null;
  if (pl.key) {
    if (!pl.key.url) throw new Error('Segmen terenkripsi tapi URL kunci tidak ditemukan');
    const kr = await fetch(pl.key.url, { credentials: 'include' });
    if (!kr.ok) throw new Error('Gagal ambil kunci AES: HTTP ' + kr.status);
    keyBytes = new Uint8Array(await kr.arrayBuffer());
  }

  // 3. unduh + dekripsi segmen berurutan
  const chunks = [];
  let totalBytes = 0;
  // init segment (fMP4 HLS: #EXT-X-MAP) — paling depan, tidak terenkripsi
  if (pl.initMap) {
    progress(tabId, 'init', 0, 0);
    const ir = await fetch(pl.initMap, { credentials: 'include' });
    if (!ir.ok) throw new Error('Init segment HTTP ' + ir.status);
    const initBytes = new Uint8Array(await ir.arrayBuffer());
    totalBytes += initBytes.byteLength;
    chunks.push(initBytes);
  }
  for (let i = 0; i < pl.segments.length; i++) {
    progress(tabId, 'segments', i, pl.segments.length);
    const sr = await fetch(pl.segments[i], { credentials: 'include' });
    if (!sr.ok) throw new Error(`Segmen ${i + 1}/${pl.segments.length} HTTP ${sr.status}`);
    let data = new Uint8Array(await sr.arrayBuffer());

    if (keyBytes) {
      const iv = FLUSH.segmentIv(pl.key, pl.mediaSequence, i);
      try {
        data = await FLUSH.aes128CbcDecrypt(keyBytes, iv, data);
      } catch (e) {
        throw new Error(`Dekripsi AES segmen ${i + 1} gagal: ${e.message || e}`);
      }
    }

    totalBytes += data.byteLength;
    if (totalBytes > MAX_TOTAL_BYTES) {
      throw new Error(`Total > ${Math.round(MAX_TOTAL_BYTES / 1048576)} MB — batas rakitan in-memory. Pakai vidgrab.mjs (yt-dlp) untuk file sebesar ini.`);
    }
    chunks.push(data);
  }

  // 4. rakit blob -> object URL
  progress(tabId, 'assemble', pl.segments.length, pl.segments.length);
  const mime = pl.initMap ? 'video/mp4' : 'video/mp2t';
  const blob = new Blob(chunks, { type: mime });
  const blobUrl = URL.createObjectURL(blob);
  progress(tabId, 'done', pl.segments.length, pl.segments.length, { size: blob.size });
  return { blobUrl, size: blob.size, segments: pl.segments.length };
}
