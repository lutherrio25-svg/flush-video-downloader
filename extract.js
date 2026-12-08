/* FLUSH Video Downloader © 2026 STAR Corps Bks */
/**
 * extract.js — pustaka murni deteksi & parsing media (dipakai content script,
 * popup, offscreen, background SW, dan test Node).
 *
 * PITFALL (KVS/x1hub dkk): URL file video punya token berputar per request.
 * Selalu parse dari HTML SEGAR, jangan hardcode URL lama (404).
 *
 * PITFALL (YouTube / detik.watch dkk): URL media sering TANPA ekstensi
 * (googlevideo.com/videoplayback?…, mp4-14.overfetch.video/s/…/a/…) dan
 * tersembunyi di halaman player bertingkat. Jangan filter mentah-mentah
 * dengan regex ekstensi — parse <source>/config player + telusuri embed.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.FLUSH = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  // ---------- regex dasar (trailing slash didukung: pola KVS get_file .../x.mp4/) ----------
  const HLS_RE = /\.m3u8(?:\/|[?#]|$)/i;
  const DASH_RE = /\.(?:mpd|f4m|ism)(?:\/|[?#]|$)/i;
  const SEG_RE = /\.(?:ts|m4s)(?:\/|[?#]|$)/i; // segmen HLS/DASH — BUKAN file utuh
  const AUDIO_RE = /\.(mp3|m4a|aac|ogg|opus|wav|flac)(?:\/|[?#]|$)/i;
  const VIDEO_RE = /\.(mp4|m4v|webm|mkv|mov|flv|smil)(?:\/|[?#]|$)/i;
  const SUB_RE = /\.(vtt|srt|ass|ssa|ttml)(?:\/|[?#]|$)/i;
  const THUMB_RE = /\.jpe?g(?:\/|[?#]|$)|\\.png(?:\/|[?#]|$)|\\.gif(?:\/|[?#]|$)|\\.webp(?:\/|[?#]|$)|\\.svg(?:\/|[?#]|$)|\\.mp4\\.jpg|preview\\.mp4\\.jpg/i;
  const MEDIA_ANY_RE = /\.(mp4|m4v|webm|mkv|mov|flv|mp3|m4a|aac|ogg|opus|wav|flac|m3u8|mpd|f4m|ism|smil|ts|m4s)(?:\/|[?#]|$)/i;
  // asset statis yang bukan media & bukan halaman player
  const ASSET_RE = /\.(js|mjs|css|json|woff2?|ttf|eot|ico|xml|txt)(?:\/|[?#]|$)/i;
  // URL media tanpa ekstensi: YouTube googlevideo, KVS get_file, TikTok /video/tos/,
  // pola mime=/type=, format=mp4|hls|dash, path /hls|/dash, playlist.m3u8, manifest.mpd
  const MEDIA_HINT_RE = /\/videoplayback\b|\/get_file\/|\/video\/tos\/|[?&](?:mime|type)=(?:video|audio)|[?&]format=(?:mp4|hls|m3u8|dash|mpd)\b|\/manifest\/(?:dash|hls)\b|\/(?:hls|dash)\/|(?:playlist|master|index)\.m3u8\b|\/manifest\.mpd\b/i;

  /** Batal-escape JSON inline (\u0026 -> &, \/ -> /) supaya regex tidak terpotong. */
  function unescapeJson(s) {
    // Satu aturan generik: \uXXXX -> karakter aslinya. Penting untuk Facebook,
    // yang menulis '%' sebagai \u0025 dan '&' sebagai \u0026 — dengan aturan
    // lama URL-nya rusak sehingga tidak pernah masuk daftar sumber.
    return String(s || '')
      .replace(/\\u([0-9a-f]{4})/gi, (_m, h) => String.fromCharCode(parseInt(h, 16)))
      .replace(/\\\//g, '/');
  }

  /** Rapikan URL: buang prefix KVS 'function/N/', absolut, buang thumbnail. */
  function normalizeUrl(u, base) {
    if (!u) return null;
    u = unescapeJson(String(u).trim().replace(/^['"]+|['"]+$/g, ''));
    // Atribut HTML sering membawa entitas: "...?loc=external&amp;sig=..." —
    // kalau tidak di-decode, query string rusak dan CDN menolak (403/signature salah).
    if (u.includes('&amp;') || u.includes('&#38;') || u.includes('&#x26;')) {
      u = u.replace(/&amp;/g, '&').replace(/&#38;|&#x26;/gi, '&');
    }
    const m = u.match(/^(?:function\/\d+\/)?(https?:\/\/.*)$/i);
    if (m) u = m[1];
    else if (u.startsWith('//')) u = 'https:' + u;
    else if (/^[/?]/.test(u) && base) { try { u = new URL(u, base).href; } catch (_) { return null; } }
    else if (!/^https?:\/\//i.test(u)) { try { u = new URL(u, base).href; } catch (_) { return null; } }
    if (!/^https?:\/\//i.test(u)) return null;
    if (THUMB_RE.test(u) || ASSET_RE.test(u)) return null;
    return u;
  }

  /** Kategori: video | audio | hls | dash | sub | other — sadar mime=/videoplayback tanpa ekstensi. */
  function kindOf(u) {
    // Facebook memecah satu video jadi potongan byte-range (.mp4?bytestart=0&byteend=955).
    // Itu fragmen DASH, bukan file utuh — jangan pernah ditawari sebagai video.
    if (/[?&]byte(?:start|end)=/i.test(u) && /fbcdn\.net/i.test(u)) return 'seg';
    if (HLS_RE.test(u)) return 'hls';
    if (DASH_RE.test(u)) return 'dash';
    if (SEG_RE.test(u)) return 'seg';
    if (AUDIO_RE.test(u)) return 'audio';
    if (SUB_RE.test(u)) return 'sub';
    if (VIDEO_RE.test(u)) return 'video';
    // URL tanpa ekstensi: pakai petunjuk query/path
    const mime = /[?&]mime=(video|audio)/i.exec(u);
    if (mime) return mime[1].toLowerCase();
    if (MEDIA_HINT_RE.test(u)) return 'video';
    return 'other';
  }

  /** Tebak label: ..._720p.mp4 -> '720p'; quality_label=hd720 / itag YouTube -> '720p'. */
  const ITAG_LABEL = {
    160: '144p', 133: '240p', 134: '360p', 18: '360p', 59: '480p',
    135: '480p', 136: '720p', 22: '720p', 137: '1080p', 248: '1080p',
    271: '1440p', 313: '2160p',
  };
  function labelFromUrl(u) {
    const m = u.match(/[_/-](\d{3,4})p(?:[_/-]|\.|$)/i);
    if (m) return m[1] + 'p';
    const q = /[?&](?:quality_label|quality)=(?:[a-z]{2})?(\d{3,4})/i.exec(u);
    if (q) return q[1] + 'p';
    const itag = /[?&]itag=(\d+)/i.exec(u);
    if (itag && ITAG_LABEL[+itag[1]]) return ITAG_LABEL[+itag[1]];
    // dimensi ala X/Twitter: .../vid/avc1/720x1280/xxx.mp4 -> sisi terpendek
    const dim = /(?:^|[/_-])(\d{3,4})x(\d{3,4})(?:[/_-]|$)/.exec(u);
    if (dim) return Math.min(+dim[1], +dim[2]) + 'p';
    return null;
  }

  // ---------- parser sumber halaman ----------
  /** KVS flashvars: video_url:'function/0/https://…', video_url_text:'480p', video_alt_url:… */
  function parseFlashvars(html, base) {
    const items = {};
    const re = /\b(video(?:_alt)?_url(?:_\d+)?(?:_text)?)\s*:\s*['"]([^'"]*)['"]/g;
    let m;
    const s = unescapeJson(html);
    while ((m = re.exec(s))) items[m[1]] = m[2];
    const out = [];
    for (const key of Object.keys(items)) {
      if (/_text$/.test(key)) continue;
      const url = normalizeUrl(items[key], base);
      if (!url) continue;
      const label = items[key + '_text'] || labelFromUrl(url) || (/preview/i.test(url) ? 'preview' : 'auto');
      out.push({ url, label, kind: kindOf(url), from: 'flashvars' });
    }
    return out;
  }

  /** <video>/<source>/<audio> live di DOM. */
  function parseVideoTags(doc) {
    if (!doc || !doc.querySelectorAll) return [];
    const out = [];
    const seen = new Set();
    const push = (u, label) => {
      const url = normalizeUrl(u, doc.baseURI || undefined);
      if (url && !seen.has(url)) {
        seen.add(url);
        out.push({ url, label: label || labelFromUrl(url) || 'auto', kind: kindOf(url), from: 'video-tag' });
      }
    };
    doc.querySelectorAll('video').forEach(v => {
      push(v.currentSrc, null); push(v.src, null); push(v.getAttribute('data-src'), null);
      v.querySelectorAll('source').forEach(s => push(s.src || s.getAttribute('src'), s.getAttribute('label') || s.getAttribute('res')));
    });
    doc.querySelectorAll('audio').forEach(a => { push(a.currentSrc, null); push(a.src, null); });
    return out;
  }

  /**
   * <source src="…"> + config player (file:'…', src:'…') dari HTML MENTAH —
   * inilah yang menangkap URL TANPA ekstensi (kasus detik.watch: <source
   * src="https://mp4-14.overfetch.video/s/…/a/…"> tanpa .mp4).
   */
  function parseSourceTags(html, base) {
    const out = [];
    const seen = new Set();
    const s = unescapeJson(html);
    const add = (u, kindHint) => {
      const url = normalizeUrl(u, base);
      if (!url || seen.has(url)) return;
      seen.add(url);
      const kind = kindOf(url) !== 'other' ? kindOf(url) : (kindHint || 'video');
      out.push({ url, label: labelFromUrl(url) || 'auto', kind, from: 'source-tag' });
    };
    let m;
    const srcRe = /<source\b[^>]*?\bsrc\s*=\s*['"]([^'"]+)['"]/gi;
    while ((m = srcRe.exec(s))) add(m[1], 'video');
    const dataSrcRe = /<video\b[^>]*?\bdata-src\s*=\s*['"]([^'"]+)['"]/gi;
    while ((m = dataSrcRe.exec(s))) add(m[1], 'video');
    // config player umum: file: '…', src: '…' / "file":"…"
    // HANYA yang benar-benar media (kindOf != other ATAU ada hint kuat) —
    // halaman player (stream.php?id=, /e/, src='/ip129jk?…') jangan ikut,
    // nanti malah diunduh jadi HTML (itu bug "download hanya jadi html").
    const cfgRe = /\b(?:file|src|source|video_url|contentUrl)\s*[:=]\s*['"]([^'"]+)['"]/gi;
    while ((m = cfgRe.exec(s))) {
      const probe = unescapeJson(m[1]);
      if (MEDIA_ANY_RE.test(probe) || MEDIA_HINT_RE.test(probe) || HLS_RE.test(probe) || DASH_RE.test(probe)) {
        add(m[1], null);
      }
    }
    return out;
  }

  /** meta og:video, itemprop contentUrl, JSON-LD contentUrl. */
  function parseMeta(html, base) {
    const out = [];
    const s = unescapeJson(html);
    const add = u => {
      const url = normalizeUrl(u, base);
      if (url) out.push({ url, label: labelFromUrl(url) || 'auto', kind: kindOf(url), from: 'meta' });
    };
    let m;
    const ogRe = /<meta[^>]+(?:property|name)=["'](?:og:video(?::url)?|twitter:player:stream)["'][^>]+content=["']([^"']+)["']/gi;
    while ((m = ogRe.exec(s))) add(m[1]);
    const ogRe2 = /<meta[^>]+content=["']([^"']+)["'][^>]+(?:property|name)=["'](?:og:video(?::url)?)["']/gi;
    while ((m = ogRe2.exec(s))) add(m[1]);
    const itemRe = /<(?:link|meta)[^>]+itemprop=["']contentUrl["'][^>]+(?:href|content)=["']([^"']+)["']/gi;
    while ((m = itemRe.exec(s))) add(m[1]);
    const jsonLd = /"contentUrl"\s*:\s*"(https?:[^"]+)"/gi;
    while ((m = jsonLd.exec(s))) add(m[1]);
    return out;
  }

  /** Scan mentah URL media di HTML (cadangan; kini sadar hint tanpa ekstensi). */
  function parseDirect(html, base) {
    const out = [];
    const s = unescapeJson(html);
    const re = /https?:\/\/[^'"<>\s\\]+?\.?(?:mp4|m4v|webm|mkv|mov|mp3|m4a|aac|ogg|opus|m3u8|mpd)[^'"<>\s\\]*/gi;
    const seen = new Set();
    let m;
    while ((m = re.exec(s))) {
      const url = normalizeUrl(m[0], base);
      if (url && !seen.has(url) && MEDIA_ANY_RE.test(url)) {
        seen.add(url);
        out.push({ url, label: labelFromUrl(url) || (/preview/i.test(url) ? 'preview' : 'auto'), kind: kindOf(url), from: 'direct' });
      }
    }
    // tambahan: URL tanpa ekstensi dengan petunjuk kuat (videoplayback, get_file, mime=)
    const hintRe = /https?:\/\/[^'"<>\s\\]+/gi;
    while ((m = hintRe.exec(s))) {
      const url = normalizeUrl(m[0], base);
      if (url && !seen.has(url) && MEDIA_HINT_RE.test(url)) {
        seen.add(url);
        out.push({ url, label: labelFromUrl(url) || 'auto', kind: kindOf(url), from: 'direct' });
      }
    }
    return out;
  }

  /** Ekstrak objek JSON string-aware dari posisi '{'. */
  function extractJsonObject(s, start) {
    let depth = 0, inStr = false, esc = false;
    for (let i = start; i < s.length; i++) {
      const c = s[i];
      if (inStr) {
        if (esc) esc = false;
        else if (c === '\\') esc = true;
        else if (c === '"') inStr = false;
        continue;
      }
      if (c === '"') inStr = true;
      else if (c === '{') depth++;
      else if (c === '}') { depth--; if (depth === 0) return s.slice(start, i + 1); }
    }
    return null;
  }

  /**
   * YouTube: parse ytInitialPlayerResponse -> streamingData.formats (progresif,
   * video+audio, bisa langsung diunduh) + adaptiveFormats (url langsung bila ada)
   * + hlsManifestUrl. Item berbasis signatureCipher dilewati karena butuh
   * decipher milik player (tidak tersedia di ekstensi).
   */
  function parseYoutube(html, base) {
    const out = [];
    const s = unescapeJson(html);
    const m = /ytInitialPlayerResponse\s*=\s*\{/.exec(s);
    if (!m) return out;
    const jsonText = extractJsonObject(s, m.index + m[0].length - 1);
    if (!jsonText) return out;
    let data;
    try { data = JSON.parse(jsonText); } catch (_) { return out; }
    const sd = (data && data.streamingData) || {};
    const add = (u, label, kind) => {
      const url = normalizeUrl(u, base);
      if (url) out.push({ url, label: label || labelFromUrl(url) || 'auto', kind: kind || kindOf(url), from: 'youtube' });
    };
    for (const f of [].concat(sd.formats || [], sd.adaptiveFormats || [])) {
      if (f && f.url) {
        const kind = /^audio\//i.test(f.mimeType || '') ? 'audio' : 'video';
        add(f.url, f.qualityLabel || null, kind);
      }
    }
    if (sd.hlsManifestUrl) add(sd.hlsManifestUrl, 'auto', 'hls');
    if (sd.dashManifestUrl) add(sd.dashManifestUrl, 'auto', 'dash');
    return out;
  }

  /**
   * Social media (X/Twitter, TikTok, Instagram, Facebook, Threads): URL media ada
   * di JSON inline dengan key khusus, sering ter-escape (\/ \u0026) — unescapeJson
   * dulu. TikTok playAddr/downloadAddr TANPA ekstensi (/video/tos/…) -> hint regex.
   */
  // NOTE: regex /g dibuat per-panggilan — regex module-level dengan flag /g
  // punya lastIndex yang bocor antar pemanggilan (pitfall klasik).
  const SOCIAL_KEY_RE_SRC = /"(playAddrH265|playAddr|downloadAddr|video_url|playback_url|playbackUrl|browser_native_hd_url|browser_native_sd_url|playable_url_quality_hd|playable_url)"\s*:\s*"([^"]+)"/g.source;
  const SOCIAL_KEY_LABEL = {
    playAddrH265: 'h265', playAddr: 'hd', downloadAddr: 'wm',
    browser_native_hd_url: 'hd', browser_native_sd_url: 'sd',
    playable_url_quality_hd: 'hd', playable_url: 'sd',
  };
  const SOCIAL_CDN_RE = /(?:video\.twimg\.com|twimg\.com|fbcdn\.net|cdninstagram\.com|tiktokcdn|\.tiktokv\.com|tiktok\.com\/video\/tos|dmcdn\.net|dailymotion\.com)/i;

  /** Rentang semua objek/array JSON di teks (sudah unescape). Satu pindai
   *  sadar-string (\" dan \\), supaya tahu objek mana yang MEMBUNGKUS posisi
   *  URL media — identitas video cukup dicari di dalam objek itu, tidak mungkin
   *  bocor ke entry video sebelah. */
  function objectRanges(s) {
    const stack = [], ranges = [];
    let inStr = false;
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (inStr) {
        if (ch === '\\') i++;
        else if (ch === '"') inStr = false;
        continue;
      }
      if (ch === '"') inStr = true;
      else if (ch === '{' || ch === '[') stack.push(i);
      else if (ch === '}' || ch === ']') { const st = stack.pop(); if (st != null) ranges.push([st, i]); }
    }
    return ranges;
  }

  /** Identitas video (videoId, poster, judul) untuk sumber pada posisi pos.
   *  Naik rantai objek pembungkus dari yang terkecil sampai identitas ketemu:
   *  URL media biasanya ada di objek anak (videoDeliveryLegacyFields, dst.),
   *  sedangkan permalink_url / preferred_thumbnail / video_owner ada di objek
   *  video induknya. */
  function metaAt(s, pos, ranges) {
    const enc = ranges.filter(r => r[0] < pos && pos < r[1]).sort((a, b) => (a[1] - a[0]) - (b[1] - b[0]));
    const meta = {};
    for (const [a, b] of enc) {
      const win = s.slice(a, b + 1);
      const off = a;
      const nearest = (re) => {
        let best = null, bestD = Infinity, m;
        re.lastIndex = 0;
        while ((m = re.exec(win))) {
          const d = Math.abs((off + m.index) - pos);
          if (d < bestD) { bestD = d; best = m; }
        }
        return best;
      };
      if (!meta.videoId) {
        const per = nearest(/"permalink_url"\s*:\s*"([^"]+)"/g);
        if (per) {
          const idm = /(?:reel|videos?)\/(\d{6,25})|story_fbid=(\d{6,25})|\/(?:p|reel|reels|tv)\/([A-Za-z0-9_-]{5,24})|\/(?:status|statuses)\/(\d{6,25})/.exec(per[1]);
          if (idm) meta.videoId = idm.slice(1).find(Boolean) || null;
        }
        if (!meta.videoId) {
          const idm = nearest(/"(?:video_id|fetch_story_id|broadcast_id)"\s*:\s*"?(\d{6,25})"?/g)
            || nearest(/"id"\s*:\s*"?(\d{6,25})"?/g);
          if (idm) meta.videoId = idm[1];
        }
      }
      if (!meta.poster) {
        const th = nearest(/"(?:preferred_thumbnail|thumbnailImage|image|poster)"\s*:\s*\{[^{}]{0,400}?"(?:uri|url)"\s*:\s*"(https?:[^"]+?\.(?:jpe?g|png|webp)[^"]*)"/gi)
          || nearest(/"(?:uri|url)"\s*:\s*"(https?:\/\/[^"]*scontent[^"]*?\.(?:jpe?g|png|webp)[^"]*)"/gi);
        if (th) meta.poster = th[1];
      }
      if (!meta.title) {
        const nm = nearest(/"video_owner"\s*:\s*\{[^{}]{0,300}?"name"\s*:\s*"([^"]{2,80})"/g);
        if (nm) meta.title = nm[1];
      }
      if (meta.videoId && meta.poster && meta.title) break;
    }
    return meta;
  }

  function parseSocial(html, base) {
    const out = [];
    const seen = new Set();
    const s = unescapeJson(html);
    const ranges = objectRanges(s);
    const add = (u, label, pos) => {
      const url = normalizeUrl(u, base);
      if (!url || seen.has(url)) return;
      if (!MEDIA_ANY_RE.test(url) && !MEDIA_HINT_RE.test(url)) return;
      seen.add(url);
      const meta = (pos == null) ? {} : metaAt(s, pos, ranges);
      out.push({ url, label: label || labelFromUrl(url) || 'auto', kind: kindOf(url), from: 'social', ...meta });
    };
    let m;
    // key JSON per platform (sudah di-unescape, jadi https://… utuh)
    const keyRe = new RegExp(SOCIAL_KEY_RE_SRC, 'g');
    while ((m = keyRe.exec(s))) add(m[2], SOCIAL_KEY_LABEL[m[1]] || null, m.index);
    // variants X: {"bitrate":…,"content_type":"video/mp4","url":"…"}
    const varRe = /"content_type"\s*:\s*"(?:video|application)[^"]*"\s*,\s*"url"\s*:\s*"([^"]+)"/g;
    while ((m = varRe.exec(s))) add(m[1], null, m.index);
    // scan CDN yang dikenal (X, FB, IG/Threads, TikTok)
    const urlRe = /https?:\/\/[^'"<>\s\\]+/gi;
    while ((m = urlRe.exec(s))) {
      if (!SOCIAL_CDN_RE.test(m[0])) continue;
      add(m[0], null, m.index);
    }
    // Versi progresif HD dulu (bersuara, resolusi tertinggi), baru SD, baru sisanya —
    // supaya unduhan default tidak jatuh ke file kecil.
    const prio = s => (s.label === 'hd' ? 0 : s.label === 'sd' ? 1 : 2);
    out.sort((a, b) => prio(a) - prio(b));
    return out;
  }

  /**
   * Endpoint JSON tambahan untuk halaman social (deep scan) — dipakai saat HTML
   * halaman tidak memuat URL media langsung (SPA / login wall ringan).
   */
  function socialResolve(url) {
    const out = [];
    try {
      const u = new URL(url);
      const host = u.host.replace(/^www\./, '');
      let m;
      if (host === 'x.com' || host === 'twitter.com') {
        m = /\/status\/(\d+)/.exec(u.pathname);
        if (m) {
          const id = m[1];
          const token = ((Number(id) / 1e15) * Math.PI).toString(36).replace(/(0+|\.)/g, '');
          out.push('https://cdn.syndication.twimg.com/tweet-result?id=' + id + '&token=' + token);
        }
      } else if (host === 'tiktok.com') {
        m = /\/video\/(\d+)/.exec(u.pathname);
        if (m) out.push('https://www.tiktok.com/embed/v2/' + m[1]);
      } else if (host === 'instagram.com') {
        m = /\/(?:p|reel|reels|tv)\/([A-Za-z0-9_-]+)/.exec(u.pathname);
        if (m) out.push('https://www.instagram.com/p/' + m[1] + '/embed/captioned/');
      } else if (host === 'dailymotion.com') {
        m = /\/video\/([A-Za-z0-9]+)/.exec(u.pathname) || /\/embed\/video\/([A-Za-z0-9]+)/.exec(u.pathname);
        if (m) out.push('https://www.dailymotion.com/player/metadata/video/' + m[1]);
      } else if (host === 'dai.ly') {
        m = /^\/([A-Za-z0-9]+)/.exec(u.pathname);
        if (m) out.push('https://www.dailymotion.com/player/metadata/video/' + m[1]);
      }
    } catch (_) {}
    return out;
  }

  /**
   * Kandidat halaman player untuk ditelusuri (deep scan): iframe src,
   * var SRC='…', dan URL absolut yang "mirip halaman player" (stream.php,
   * /e/, /d/, /embed, ?id=). Hanya same-host ATAU dari iframe (boleh lintas host).
   */
  function resolveEmbed(html, base) {
    const out = [];
    const seen = new Set();
    const s = unescapeJson(html);
    let baseHost = null;
    try { baseHost = new URL(base).host; } catch (_) {}
    const push = (u, crossHostOk) => {
      try {
        const abs = new URL(u, base);
        if (!/^https?:$/.test(abs.protocol)) return;
        if (!crossHostOk && baseHost && abs.host !== baseHost) return;
        const href = abs.href;
        if (seen.has(href)) return;
        if (MEDIA_ANY_RE.test(href) || THUMB_RE.test(href) || ASSET_RE.test(href)) return;
        seen.add(href);
        out.push(href);
      } catch (_) {}
    };
    let m;
    const iframeRe = /<iframe\b[^>]*?\bsrc\s*=\s*['"]([^'"]+)['"]/gi;
    while ((m = iframeRe.exec(s))) push(m[1], true);
    const varSrcRe = /\b(?:SRC|src|file|embedUrl|playerUrl)\s*=\s*['"]([^'"]+)['"]/gi;
    while ((m = varSrcRe.exec(s))) push(m[1], false);
    // URL absolut "mirip halaman player" yang same-host
    const absRe = /https?:\/\/[^'"<>\s\\]+/gi;
    while ((m = absRe.exec(s))) {
      const u = m[0];
      if (!/(?:\/(?:e|d|embed|play|player|stream|video)\b|(?:stream|player|embed)\.(?:php|html?)\b|[?&](?:id|vid|v|video_id)=)/i.test(u)) continue;
      push(u, false);
    }
    return out;
  }

  /** <track kind=subtitle> + URL .vtt/.srt di HTML. */
  function parseSubtitles(html, doc, base) {
    const out = [];
    const seen = new Set();
    const add = (u, label) => {
      const url = normalizeUrl(u, base);
      if (url && !seen.has(url)) {
        seen.add(url);
        out.push({ url, label: label || 'subtitle', kind: 'sub', from: 'track' });
      }
    };
    if (doc && doc.querySelectorAll) {
      doc.querySelectorAll('track').forEach(t => add(t.src || t.getAttribute('src'), t.srclang || t.label || 'subtitle'));
    }
    const re = /https?:\/\/[^'"<>\s\\]+?\.?(?:vtt|srt|ass|ssa|ttml)[^'"<>\s\\]*/gi;
    let m;
    const s = unescapeJson(html);
    if (s) while ((m = re.exec(s))) {
      const url = normalizeUrl(m[0], base);
      if (url && SUB_RE.test(url)) add(url, 'subtitle');
    }
    return out;
  }

  /** Kumpulkan semua, dedupe per URL, prioritas: flashvars > source-tag > youtube > video-tag > meta > direct > network. */
  function gather(html, doc, base, extra) {
    const pools = [
      parseFlashvars(html || '', base),
      parseSourceTags(html || '', base),
      parseYoutube(html || '', base),
      parseSocial(html || '', base),
      parseVideoTags(doc),
      parseMeta(html || '', base),
      parseDirect(html || '', base),
    ];
    if (Array.isArray(extra)) pools.push(extra);
    const byUrl = new Map();
    const FROM_RANK = { flashvars: 0, 'source-tag': 1, youtube: 2, social: 2, 'video-tag': 3, meta: 4, network: 5, pagehook: 5, direct: 6 };
    for (const pool of pools) {
      for (const s of pool) {
        const prev = byUrl.get(s.url);
        if (!prev) byUrl.set(s.url, s);
        else if ((FROM_RANK[s.from] ?? 9) < (FROM_RANK[prev.from] ?? 9)) byUrl.set(s.url, s);
      }
    }
    const arr = [...byUrl.values()];
    const rank = s => ({ video: 0, audio: 1, hls: 2, dash: 3, sub: 4, seg: 5, other: 6 })[s.kind] ?? 7;
    // dalam kelompok video: HD (progresif, bersuara) di atas SD, baru sisanya
    const lprio = s => (s.label === 'hd' ? 0 : s.label === 'sd' ? 1 : 2);
    arr.sort((a, b) => rank(a) - rank(b) || lprio(a) - lprio(b));
    return arr;
  }

  /** Pilih kandidat media terbaik dari hasil scan (untuk auto-resolve unduhan). */
  function pickBestMedia(items) {
    const usable = (items || []).filter(s => s.kind !== 'sub' && s.label !== 'preview' && !/preview/i.test(s.url));
    const score = s => {
      let x = ({ video: 300, hls: 200, dash: 150, audio: 100, seg: 5, other: 0 })[s.kind] ?? 0;
      const q = /(\d{3,4})p/.exec(s.label || '');
      if (q) x += Math.min(+q[1], 2160) / 10;
      return x;
    };
    usable.sort((a, b) => score(b) - score(a));
    return usable[0] || null;
  }

  // ---------- deep scan ----------
  /**
   * Telusuri rantai halaman player (embed) sampai ketemu media nyata.
   * fetchImpl di-inject supaya bisa diuji di Node dan dipakai background SW.
   * @returns [{url,label,kind,from}] — hasil digabung dari semua halaman.
   */
  async function scanHtmlDeep(fetchImpl, startUrl, opts) {
    const o = opts || {};
    const maxFetch = o.maxFetch ?? 8;
    const timeoutMs = o.timeoutMs ?? 6000;
    const queue = [startUrl];
    const seen = new Set();
    const byUrl = new Map();
    let fetches = 0;
    while (queue.length && fetches < maxFetch) {
      const url = queue.shift();
      if (seen.has(url)) continue;
      seen.add(url);
      let html = null;
      let pageUrl = url;
      // seedHtml: HTML halaman awal sudah di tangan (hemat 1 fetch)
      if (o.seedHtml && url === startUrl) {
        html = String(o.seedHtml);
      } else {
        fetches++;
        let r;
        try {
          const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
          const timer = ctrl && setTimeout(() => ctrl.abort(), timeoutMs);
          r = await fetchImpl(url, { signal: ctrl ? ctrl.signal : undefined, credentials: 'include' });
          if (timer) clearTimeout(timer);
        } catch (_) { continue; }
        const ct = ((r.headers && r.headers.get && r.headers.get('content-type')) || '').toLowerCase();
        // respons media langsung (mis. URL redirect ke file) -> catat & beres
        if (/^(video|audio)\//.test(ct) || /mpegurl|dash\+xml/.test(ct)) {
          const kind = /mpegurl|\.m3u8/i.test(ct + url) ? 'hls' : /dash\+xml|\.mpd/i.test(ct + url) ? 'dash' : /^audio\//.test(ct) ? 'audio' : 'video';
          if (!byUrl.has(url)) byUrl.set(url, { url, label: labelFromUrl(url) || 'auto', kind, from: 'deep' });
          continue;
        }
        if (ct && !/^(text\/|application\/(json|xhtml\+xml|xml|javascript))/.test(ct)) continue; // body non-teks -> jangan dibaca
        try {
          html = await r.text();
          if (html.length > 1500000) html = html.slice(0, 1500000);
          pageUrl = r.url || url; // base relatif = URL final halaman embed
        } catch (_) { continue; }
      }
      for (const it of gather(html, null, pageUrl)) {
        if (!byUrl.has(it.url)) byUrl.set(it.url, { ...it, from: it.from + '+deep' });
      }
      for (const emb of resolveEmbed(html, pageUrl)) {
        if (!seen.has(emb) && queue.length < maxFetch * 2) queue.push(emb);
      }
      // endpoint JSON social (X syndication / TikTok embed / IG embed) — untuk
      // halaman SPA yang tidak memuat URL media di HTML awal
      for (const api of socialResolve(pageUrl)) {
        if (!seen.has(api) && queue.length < maxFetch * 2) queue.push(api);
      }
    }
    return [...byUrl.values()];
  }

  // ---------- HLS ----------
  /**
   * Parse master playlist (#EXT-X-STREAM-INF) -> daftar variant.
   * @returns [{url, bandwidth, resolution, label}]
   */
  function parseHlsMaster(text, base) {
    const lines = String(text || '').split(/\r?\n/);
    const out = [];
    let pending = null;
    for (const raw of lines) {
      const line = raw.trim();
      if (!line) continue;
      if (line.startsWith('#EXT-X-STREAM-INF:')) {
        const attrs = line.slice('#EXT-X-STREAM-INF:'.length);
        const bw = /BANDWIDTH=(\d+)/i.exec(attrs);
        const res = /RESOLUTION=(\d+x\d+)/i.exec(attrs);
        pending = {
          bandwidth: bw ? Number(bw[1]) : 0,
          resolution: res ? res[1] : '',
          label: res ? res[1].split('x')[1] + 'p' : '',
        };
      } else if (!line.startsWith('#') && pending) {
        const url = normalizeUrl(line, base);
        if (url) out.push({ url, ...pending, label: pending.label || labelFromUrl(url) || 'auto', kind: 'hls' });
        pending = null;
      }
    }
    out.sort((a, b) => b.bandwidth - a.bandwidth); // kualitas tertinggi dulu
    return out;
  }

  /**
   * Parse media playlist -> segments + info enkripsi.
   * @returns {segments:[url], mediaSequence, targetDuration, key:{url,ivHex}|null, isEndlist}
   */
  function parseMediaPlaylist(text, base) {
    const lines = String(text || '').split(/\r?\n/);
    const segments = [];
    let mediaSequence = 0, targetDuration = 0, key = null, isEndlist = false, seqSeen = false, initMap = null;

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) continue;
      if (line.startsWith('#EXT-X-MEDIA-SEQUENCE:')) {
        mediaSequence = Number(line.split(':')[1]) || 0;
        seqSeen = true;
      } else if (line.startsWith('#EXT-X-TARGETDURATION:')) {
        targetDuration = Number(line.split(':')[1]) || 0;
      } else if (line.startsWith('#EXT-X-MAP:')) {
        // fMP4 HLS: init segment (moov) yang harus didahulukan sebelum segmen .m4s
        const uri = /URI="([^"]+)"/i.exec(line);
        if (uri) initMap = normalizeUrl(uri[1], base);
      } else if (line.startsWith('#EXT-X-KEY:')) {
        const uri = /URI="([^"]+)"/i.exec(line);
        const ivHex = /IV=0x([0-9a-fA-F]+)/.exec(line);
        const method = /METHOD=([A-Z0-9-]+)/i.exec(line);
        key = {
          method: method ? method[1] : 'NONE',
          url: uri ? normalizeUrl(uri[1], base) : null,
          ivHex: ivHex ? ivHex[1] : null,
        };
      } else if (line.startsWith('#EXT-X-ENDLIST')) {
        isEndlist = true;
      } else if (!line.startsWith('#')) {
        const url = normalizeUrl(line, base);
        if (url) segments.push(url);
      }
    }
    return {
      segments,
      mediaSequence: seqSeen ? mediaSequence : 0,
      targetDuration,
      key: key && key.method === 'AES-128' ? key : null,
      isEndlist,
      initMap,
      isFmp4: !!initMap,
    };
  }

  /** IV untuk segmen ke-i: pakai IV eksplisit, atau big-endian (mediaSequence + i) 16 byte. */
  function segmentIv(keyInfo, mediaSequence, i) {
    const iv = new Uint8Array(16);
    if (keyInfo && keyInfo.ivHex) {
      const hex = keyInfo.ivHex.padStart(32, '0').slice(0, 32);
      for (let k = 0; k < 16; k++) iv[k] = parseInt(hex.slice(k * 2, k * 2 + 2), 16);
      return iv;
    }
    const seq = (mediaSequence + i) >>> 0;
    new DataView(iv.buffer).setUint32(12, seq, false);
    return iv;
  }

  /** Dekripsi AES-128-CBC (WebCrypto; auto-unpad PKCS#7 sesuai spesifikasi HLS). */
  async function aes128CbcDecrypt(keyBytes, ivBytes, data) {
    const cryptoKey = await crypto.subtle.importKey('raw', keyBytes, 'AES-CBC', false, ['decrypt']);
    const plain = await crypto.subtle.decrypt({ name: 'AES-CBC', iv: ivBytes }, cryptoKey, data);
    return new Uint8Array(plain);
  }

  // ---------- util ----------
  /** Nama file aman Windows dari pola "[title] [label].ext". */
  function safeFilename(title, label, ext) {
    let t = String(title || 'video').replace(/[<>:"/\\|?*\u0000-\u001f]/g, ' ').replace(/\s+/g, ' ').trim();
    t = t.replace(/[. ]+$/g, '');
    if (!t) t = 'video';
    if (t.length > 140) t = t.slice(0, 140).trim();
    const q = label && label !== 'auto' ? ` [${label}]` : '';
    return `${t}${q}.${ext || 'mp4'}`;
  }

  /** Ekstensi dari URL (trailing slash aman). Fallback: mime query -> mp4. */
  function extOf(u) {
    // hanya ekstensi media yang dikenal — host seperti "*.video/x" jangan sampai
    // dianggap ekstensi (dulu menghasilkan nama file ".video")
    const m = /\.(mp4|m4v|webm|mkv|mov|avi|flv|ts|mp3|m4a|aac|ogg|oga|opus|wav|flac|m3u8|mpd|vtt)(?:[/?#]|$)/i.exec(String(u || ''));
    if (m) return m[1].toLowerCase();
    if (/[?&]mime=audio/i.test(String(u || ''))) return 'm4a';
    return 'mp4';
  }

  return {
    MEDIA_ANY_RE, MEDIA_HINT_RE, unescapeJson, normalizeUrl, kindOf, labelFromUrl, extOf, safeFilename,
    parseFlashvars, parseVideoTags, parseSourceTags, parseMeta, parseDirect, parseSubtitles,
    parseYoutube, parseSocial, socialResolve, resolveEmbed, gather, pickBestMedia, scanHtmlDeep,
    parseHlsMaster, parseMediaPlaylist, segmentIv, aes128CbcDecrypt,
  };
});
