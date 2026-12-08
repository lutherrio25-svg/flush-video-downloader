/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * pagehook.js — MAIN world (halaman asli, bukan isolated).
 * Intercept fetch/XHR + scan performance resources untuk menangkap URL media
 * yang lewat JS (termasuk request .m3u8/.ts yang dibuat player MSE).
 * Hasil dipancar via window.postMessage -> content.js -> background/popup.
 */
(() => {
  if (window.__FLUSH_HOOKED) return;
  window.__FLUSH_HOOKED = true;

  const MEDIA_RE = /\.(mp4|m4v|webm|mkv|mov|flv|mp3|m4a|aac|ogg|opus|wav|flac|m3u8|mpd|f4m|ism|smil|ts|m4s|vtt|srt)(?:\/|[?#]|$)/i;
  // URL media TANPA ekstensi (YouTube googlevideo/videoplayback, KVS get_file, mime=, format=)
  const HINT_RE = /\/videoplayback\b|\/get_file\/|\/video\/tos\/|[?&](?:mime|type)=(?:video|audio)|[?&]format=(?:mp4|hls|m3u8|dash|mpd)\b|\/manifest\/(?:dash|hls)\b|\/(?:hls|dash)\/|(?:playlist|master|index)\.m3u8\b|\/manifest\.mpd\b/i;
  const seen = new Set();
  window.__FLUSH_FOUND = []; // untuk inspeksi/tes

  function cap(u) {
    try {
      if (!u || typeof u !== 'string') return;
      if (u.startsWith('blob:') || u.startsWith('data:')) return; // blob MSE tidak bisa diunduh langsung
      if (!MEDIA_RE.test(u) && !HINT_RE.test(u)) return;
      const clean = u.split('#')[0];
      if (seen.has(clean)) return;
      seen.add(clean);
      window.__FLUSH_FOUND.push(clean);
      if (window.__FLUSH_FOUND.length > 500) window.__FLUSH_FOUND.shift();
      window.postMessage({ __flush: 1, type: 'FLUSH_PAGE_MEDIA', urls: [clean] }, '*');
    } catch (_) { /* jangan ganggu halaman */ }
  }

  // 1. hook fetch
  const origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      try { cap(typeof input === 'string' ? input : (input && input.url) || ''); } catch (_) {}
      return origFetch.apply(this, arguments);
    };
  }

  // 2. hook XHR
  try {
    const origOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
      try { cap(typeof url === 'string' ? url : ''); } catch (_) {}
      return origOpen.apply(this, arguments);
    };
  } catch (_) {}

  // 3. scan performance resource (cover <video src> load, segment MSE, beacon)
  const scan = () => {
    try {
      for (const e of performance.getEntriesByType('resource')) cap(e.name);
    } catch (_) {}
  };
  setInterval(scan, 1500);
  window.addEventListener('load', () => { setTimeout(scan, 500); setTimeout(scan, 3000); });
})();
