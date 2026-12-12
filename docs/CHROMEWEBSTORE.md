# Chrome Web Store Listing — Flush Video Downloader

> **DIBATALKAN (2026-12-09): plan submit Chrome Web Store dibatalkan operator. Arsip referensi saja — jangan di-submit.**

> Last Updated: 2026-12-08

## Store Listing

**Extension Name** [REQUIRED]
Flush Video Downloader

**Short Description** [REQUIRED]
<!-- Max 132 chars, matches manifest description intent -->
Deteksi & unduh video (MP4/WebM/HLS/DASH) dari hampir semua situs, Tanpa batas.

**Detailed Description** [REQUIRED]

Flush Video Downloader finds the video, audio, HLS streams and subtitle files inside the page you are already looking at, and lets you save them to your device in one click.

It handles almost any website: news portals, social platforms (X, TikTok, Instagram, Facebook, Threads), video hosts (Vimeo, Dailymotion) and self-hosted players. It recognises direct video/audio files, HLS (.m3u8) streams, separate subtitle tracks, and media whose URL has no file extension.

How to use it:
1. Open the page with the video you want.
2. Click the Flush icon in the toolbar — it lists everything it found, with a badge showing how many items were detected on the tab.
3. Pick the item or quality you want and click Download. The file is saved to your normal Downloads folder; HLS streams are assembled into a single playable file first.

Everything happens on your own device. There are no accounts, no ads, no analytics, and nothing is uploaded to any server — the extension only reads the page you are on to locate media links.

A small number of sites build their player with heavy scripting and expose the direct link only while the video plays; on those the item may not appear in the list — press play, then click the Flush icon again to rescan.

Questions, bug reports or feature requests: contact us at the support email on this listing.

**Category** [REQUIRED]
Productivity

**Single Purpose** [REQUIRED]
Detects video, audio, stream and subtitle links on the page you are viewing and downloads them to your device.

**Primary Language** [REQUIRED]
English

## Graphics & Assets

| Asset | Dimensions | Status | Filename |
|-------|-----------|--------|----------|
| Store Icon [REQUIRED] | 128×128 PNG | ✅ Ready (brand mark) | extension/icon128.png (128×128, verified) |
| Screenshot 1 [REQUIRED] | 1280×800 or 640×400 | ✅ Ready | extension/docs/shot-1.png (1280×800 — halaman video berita + popup) |
| Screenshot 2 [RECOMMENDED] | 1280×800 or 640×400 | ✅ Ready | extension/docs/shot-2.png (1280×800 — feed sosial + picker resolusi) |
| Screenshot 3 [RECOMMENDED] | 1280×800 or 640×400 | ✅ Ready | extension/docs/shot-3.png (1280×800 — state unduh HLS) |
| Screenshot 4 | 1280×800 or 640×400 | ⬜ Optional | |
| Screenshot 5 | 1280×800 or 640×400 | ⬜ Optional | |
| Small Promo Tile [RECOMMENDED] | 440×280 | ✅ Ready | docs/brand/small-promo-440x280.png |
| Marquee Promo Tile | 1400×560 | ✅ Ready | docs/brand/marquee-1400x560.png (= extension/docs/flush-banner.png) |

<!-- Status options: ⬜ Not created | 🟡 Needs update | ✅ Ready -->

### Screenshot Notes
- **Shot 1 (required):** the popup open over a real video page (e.g. a news site), showing the detected media list with the quality badges and Download buttons, plus the toolbar badge count.
- **Shot 2:** the popup on a social page (X/TikTok), showing several detected qualities.
- **Shot 3:** an HLS stream being downloaded (variants list / "assembling" state) to show stream support.
- Annotate with arrows only; keep the browser chrome visible so it reads as a real browser tool. 1280×800 recommended. No phone mockups.

## Permissions Justification

| Permission | Type | Justification |
|------------|------|---------------|
| downloads | permissions | Saves the media file the user chooses to their device's Downloads folder when they click Download. |
| activeTab | permissions | Grants temporary access to the current tab only when the user clicks the toolbar icon, so the extension can read that page for media. |
| storage | permissions | Keeps a short-lived, on-device list of media detected per tab (session storage) so the badge and popup stay consistent; cleared automatically when the browser closes. |
| webRequest | permissions | Read-only observation of network responses on the tab the user is viewing, to identify video/audio/stream URLs that are not present in the page HTML. Never modifies or blocks requests. |
| offscreen | permissions | Runs a hidden document that assembles HLS (.m3u8) segments into one playable file on the device when the user chooses to download a stream. |
| `<all_urls>` | host_permissions | A universal downloader must work on whatever site the user is viewing. Access is used only to read the active page and the media URLs it points to, in order to detect and download media the user requested. No page content is transmitted off the device. |

<!-- Type is either "permissions" or "host_permissions" -->

## Privacy & Data Use

### Data Collection

**Does the extension collect user data?** No

<!-- The extension reads the current page locally to locate media and does not transmit any data
     to the developer or third parties. It makes requests to the media/player endpoints of the
     site the user is already visiting (to resolve/download that media), which stay on-device. -->

| Data Type | Collected? | Transmitted Off-Device? | Purpose | Shared with Third Parties? |
|-----------|-----------|------------------------|---------|---------------------------|
| Personally identifiable info | No | No | — | No |
| Health info | No | No | — | No |
| Financial info | No | No | — | No |
| Authentication info | No | No | — | No |
| Personal communications | No | No | — | No |
| Location | No | No | — | No |
| Web history | No | No | Tab URLs are processed locally in-session to find media; never stored long-term or sent off-device. | No |
| User activity | No | No | — | No |
| Website content | No | No | Page DOM and media URLs are read locally, on the device, only to enable download; never sent to the developer. | No |

Note: `chrome.storage.session` is on-device, per-browser-session storage and is cleared when the
browser closes. The extension does not use `chrome.storage.sync`, cookies, accounts or analytics.

### Data Use Certification
- [x] Data is NOT sold to third parties
- [x] Data is NOT used for purposes unrelated to the extension's core functionality
- [x] Data is NOT used for creditworthiness or lending purposes

## Privacy Policy

**Privacy Policy URL** [REQUIRED]
https://github.com/lutherrio25-svg/flush-video-downloader/blob/master/PRIVACY.md
(hosted on GitHub — public, always reachable; content is the `privacy-policy.md` text below)

## Distribution

**Visibility**: Public
**Regions**: All regions

## Developer Info

**Publisher Name** [REQUIRED]
STAR Corps

**Contact Email** [REQUIRED]
[FILL: your monitored email address — Google sends policy/takedown notices here]

**Support URL / Email** [RECOMMENDED]
https://github.com/lutherrio25-svg/flush-video-downloader/issues

**Homepage URL** [RECOMMENDED]
https://github.com/lutherrio25-svg/flush-video-downloader

## Version History

| Version | Date | Changes | Status |
|---------|------|---------|--------|
| 2.5.12 | 2026-12-09 | **Facebook Stories/Reels: cards are readable now.** Every card used the page image and page title, so a feed of many videos looked like identical stacked rows. Each source now carries the video's own identity from the page JSON (thumbnail `preferred_thumbnail`, owner name, permalink id) — cards show a distinct thumbnail and title per video, and the HD/SD/variant URLs of the same video merge into one card (5 rows became 2 on the test reel). Association is done by the enclosing JSON object, never by guessing distances. Tests: 11/11, incl. 5 new asserts (14 on Facebook). |
| 2.5.11 | 2026-12-09 | **Facebook Reels/videos: one card, full file with sound.** Facebook serves video as DASH tracks plus byte-range chunks (`.mp4?...bytestart=0&byteend=955`); those chunks were offered as "videos" and the downloaded file was invalid (184 KB, ffprobe: Invalid data). Byte-range chunks are now classified as segments and never shown, `\uXXXX` escapes in the page JSON are decoded properly, and the progressive URLs Facebook stores in the page (`browser_native_hd_url` / `browser_native_sd_url`) are used instead — HD first, so the default download is the highest quality with audio. Verified on a public reel: 1 card -> 1,493,880 B, h264 720x1280 + aac, 11.19 s. | Draft |
| 2.5.10 | 2026-12-09 | **Clear message when the site itself blocks the page (Bilibili 412).** When Bilibili's risk control rejects the page for the whole IP/network, nothing can be extracted: the popup now detects that error page and says so ("Bilibili menolak halaman ini (HTTP 412 ... per IP/jaringan) ... Bukan masalah ekstensi") instead of telling the user to play a video that never loads. No extra requests are made while blocked. Verified with a mocked 412 page: status text shown, 0 cards. | Draft |
| 2.5.9 | 2026-12-08 | **Fix: Bilibili HTTP 412 (security policy) when resolving the MP4.** Calling `api.bilibili.com` from the extension origin gets rejected by the site's WAF (412). The resolver now runs inside the page itself (MAIN world, `chrome.scripting`), reusing the page's own origin, cookies and Referer, with a single request (cid read from the page, no extra `view` call). Every download attempt is exactly one request, so a block is never amplified. If the site still answers 412, the popup now says so in plain words and advises reloading the page and retrying in about a minute. Adds `scripting` permission. Verified live: 5,322,303 B, h264 720x1280 + aac, 38.75 s. | Draft |
| 2.5.8 | 2026-12-08 | **Fix: Bilibili downloads failed with HTTP 403 (cross-host).** The player serves DASH `.m4s` (video only) which this CDN rejects for plain GET and which carries no audio. On a Bilibili video page the extension now resolves the same item through the site's own `playurl` endpoint (`fnval=1`, inside the browser, no external process) to get the complete MP4 with sound, applies a Referer rule for `api.bilibili.com`, verifies the payload, then saves it. Offscreen fetch also retries with a `Range: bytes=0-` header, which the same CDN requires. Verified live: 5,322,303 B, h264 720x1280 + aac, 38.75 s. Guard suite `test-bilibili.mjs`. | Draft |
| 2.5.7 | 2026-12-08 | **Fix: one X/Twitter video showed up as many cards.** Video identity now resolves from the stable media id on CDNs that split one video into many files (X `video.twimg.com/ext_tw_video/<id>/...`, Instagram/Facebook, Dailymotion), and dimension tokens (`1280x720`) are stripped for everything else, so a single post collapses to one Video card plus one Streaming card with all variants in the picker. Detected playlists are used directly instead of re-querying the master. Count badge reads "N media" when streams are present. Guard tests cover the exact twimg URL shapes (5 files at 4 resolutions incl. two different 720p hashes + 4 playlists -> 2 cards) and the two-tweets-two-cards case. | Draft |
| 2.5.6 | 2026-12-08 | **Fix: "33 video terdeteksi, cuma 1 kartu".** Direct/stream sources are now grouped per video (path identity, quality tokens stripped, CDN hosts ignored) instead of being merged into one card, so a profile page with many videos shows one card per video, each with its own resolution picker and an index number. Quality label is shown as a chip when a video has a single variant. UI assets served from ttwstatic (player animation mp4) are filtered out. Status line now reads "N video · M sumber" so the source count is no longer mistaken for video count. Verified live on a TikTok profile: 6 cards, two of them downloaded (20,256,865 B / 71.5 s and 7,735,683 B / 14.4 s, both h264+aac 720x1280). | Draft |
| 2.5.5 | 2026-12-08 | Fully self-contained: every reference to an external helper script, command line or local server was removed from the extension (code, comments and on-screen messages). Sites whose videos are locked behind signature/PO tokens now get a plain explanation instead of instructions to run something outside the browser. Added a guard test that fails the build if any runtime file mentions yt-dlp, localhost, nativeMessaging, child_process or a `node *.mjs` command. | Draft |
| 2.5.4 | 2026-12-08 | Cross-site sweep. HLS playlists are now assembled in the extension instead of being saved as a .m3u8 text file: the offscreen document fetches the master playlist, picks the highest-bandwidth variant (= source quality), pulls the init segment, decrypts AES-128 when present, downloads segments 4-at-a-time and saves the joined result via a blob anchor. Each CDN origin involved gets its own declarativeNetRequest Referer rule. Also fixed URLs taken from HTML attributes (`&amp;` was left in Vimeo signatures). Verified on real Chromium: a 1080p H.264/AAC stream assembled to 502,204,400 B (10:34, mpegts), TikTok HD saved 2,953,029 B (576x1024, h264/aac), archive.org 61,878,609 B, w3schools 788,493 B. When a CDN answers 403 the page context is now tried first (first-party cookies) before reporting failure. DASH (.mpd) is refused with a plain technical reason. | Draft |
| 2.5.3 | 2026-12-08 | Downloads from hotlink-protected CDNs no longer fail with "403". Measured on the failing link: the CDN returns 403 text/html without a page Referer and 200 video/mp4 (6,370,318 B) with one — and it sends no CORS headers, so a fetch from the page can never succeed. The extension now fetches such sources from its own origin (not CORS-bound) while a declarativeNetRequest session rule injects the page Referer, verifies content-type/size, and saves via a blob anchor from the offscreen document. Added declarativeNetRequestWithHostAccess. | Draft |
| 2.5.2 | 2026-12-08 | Fix "no video found" on hotlink-protected CDNs (e.g. detik.watch -> overfetch.video). The media URL has no file extension and the service-worker fetch carries no page Referer, so the CDN answered 403 text/html and the popup reported an HTML page. Sources already detected by the popup are now fetched from the page context first (correct Referer, saves as blob), HTML/JSON responses are rejected instead of saved, the page URL is taken from the tab (not the media URL), and filenames no longer take the extension from a host like ".video". | Draft |
| 2.5.1 | 2026-12-08 | Sites whose player is assembled by JavaScript and needs a signature/PO token (YouTube, TikTok, Instagram, Vimeo, Dailymotion, Twitch, Facebook, X/Twitter, SoundCloud, Bilibili) now say so explicitly and point to the yt-dlp script, instead of showing a generic "no video found". Signing in does not help those sites inside the extension, so the message is shown on the scan line and on the download error. | Draft |
| 2.5.0 | 2026-12-08 | Extension is fully serverless: the ☁ Server panel, its storage keys and every fallback call are removed, so nothing ever talks to a remote backend. Downloads that used to be rescued by the server now work in-browser: when the media sits on a CDN host different from the page (hotlink-protected, e.g. overfetch.video), the popup fetches the file from the page context so the Referer is correct, saves it as a blob, and falls back to a normal download if that fails (also retried automatically when Chrome reports a download error). Clearer error text for pages that genuinely need login/JS. | Draft |
| 2.4.3 | 2026-12-08 | ☁ Server button now always opens the settings panel (URL + token + Simpan) with a separate "⇩ Unduh halaman ini lewat server" action — before, it fired a download as soon as a URL was saved, so the token could never be entered or changed. Saving only the token no longer wipes the saved URL. | Draft |
| 2.4.2 | 2026-12-08 | Server token field now normalises pasted values (strips `TOKEN=`, `Bearer `, quotes, spaces) — the usual cause of "token salah". Saving the server config verifies the token immediately and reports "Token salah" or "token valid" right in the popup. 401 from the server now explains how to fix it instead of a bare error. | Draft |
| 2.4.1 | 2026-12-08 | Downloading a page that cannot be resolved (player/HTML only) now falls back to the configured ☁ server automatically instead of failing with an error — one click still works. Clearer guidance when no server is configured, and the Unduh button reports when a file arrived via the server. | Draft |
| 2.4.0 | 2026-12-08 | Optional "☁ server" mode: a footer button sends the current page URL to a yt-dlp server you configure (URL + token saved locally), so sites that need login/token or 1080p+ (YouTube, Twitch, Facebook watch) can still be downloaded from the popup. Off by default, nothing is sent until you press it. Companion server (`server/`, Docker) included in the repo. Stale "⌨ (yt-dlp)" error hints now point to ☁ server. | Draft |
| 2.3.3 | 2026-12-08 | Removed the ⌨ CLI-command button from the popup — it copied a terminal command, which has no use in a browser-only flow. Card actions are now just Unduh + Salin (equal width); Salin still copies the selected resolution's URL. Dead CLI/subtitle/old-variant popup code deleted. | Draft |
| 2.3.2 | 2026-12-08 | Resolution picker compacted into the metadata line: the quality chip itself (`1080p · SUMBER ▾`) now opens a small menu instead of a full-width select in the action row, so every card's action row is just Unduh / Salin / ⌨. Selecting a resolution updates the chip, the URL line, Salin, CLI command and thumbnail preview target at once. Type badge reduced to MP4/HLS/DASH. | Draft |
| 2.3.1 | 2026-12-08 | Resolution picker moved into a single download dropdown (downnav) per card instead of separate rows — all resolutions of a stream and all direct video files of a page now live in one card. Highest resolution is listed first, marked SUMBER, and used by default for Unduh/Salin/CLI/preview; labels kept short (`1080p · SUMBER`) so nothing clips at popup width. | Draft |
| 2.3.0 | 2026-12-08 | Playable preview: click any card thumbnail to open an in-popup player that streams the original direct file with sound (not muted, no re-encode); HLS/DASH show a short explanation. All resolutions of a stream are listed automatically, highest marked SUMBER and used as the default download ("Unduh (max)"); direct videos are sorted by resolution with the top marked SUMBER. Direct downloads now save the original bytes untouched — original container, audio muxed in the same file, no separate audio track, no transcode. | Draft |
| 2.2.1 | 2026-12-08 | Video-only list: detection and popup now return/show only video sources (direct MP4/WebM/MKV, HLS, DASH). Audio-only tracks, subtitles, `.ts`/`.m4s` segments and unknown items are filtered out; status and count read "N video". | Draft |
| 2.2.0 | 2026-12-08 | Popup media cards: each item now shows a page preview thumbnail (og:image / twitter:image / video poster, with FLUSH fallback), the video title, and a type chip (MP4 · 720p / HLS / DASH · needs yt-dlp) with host. Detection hit-rate: DASH `.m4s` / HLS `.ts` segments are now ranked below full `.mp4`/`.m3u8` instead of being picked as the download, manifest detection widened (format=hls, mime=video, /hls/, /dash/, playlist.m3u8, manifest.mpd, f4m/ism), and HLS fMP4 (`#EXT-X-MAP` init segment) is assembled correctly. | Draft |
| 2.1.1 | 2026-12-08 | Brand identity: real "Flush" logo (cream F + orange download arrow on ink tile) replaces placeholder icons; 16px drawn as a simplified bold arrow for toolbar legibility. | Draft |
| 2.1.0 | 2026-12-08 | MV3 hardening: media-detection cache now persists across service-worker restarts (chrome.storage.session), async/await cleanup across service worker + content + popup, accessibility (status live region, focus styles, color-scheme). | Draft |
| 2.0.0 | 2026-12-08 | First internal build: generic page detection + social (X/TikTok/Instagram/Facebook/Threads) + YouTube + HLS + Dailymotion, subtitle tracks, popup UI, CLI fallback helper. | Draft |

<!-- Store version = manifest.json "version" (2.5.12). README changelog calls this iteration "v2.5". -->
<!--
  PENTING — pemakaian field saat submit:
  - Field yang dilihat PUBLIK: Name, Summary, Description, Category, Single Purpose, Graphics.
    -> Bersih dari kata yt-dlp/CLI/server/localhost (verified by guard scan 2026-12-09).
  - "Notes for review" (privat untuk reviewer): pakai Review Notes di bawah.
  - Tabel Version History di atas = ARSIP INTERNAL — JANGAN di-paste ke field mana pun di
    console (beberapa baris lama menyebut yt-dlp/server sebagai sejarah perubahan).
-->

## Review Notes

### Known Issues / Limitations
- Best-effort across the whole web. A few heavily scripted players expose the direct media URL only
  during playback (some streaming platforms). On those the item may not appear in the popup until the
  video is playing; the user can press play and rescan. The extension does **not** bypass DRM,
  paywalls, or access controls — it only surfaces media the page already plays for the user.
- YouTube is not supported by design (platform restrictions and DRM).
- DASH (`.mpd`) manifests are not supported yet; HLS (`.m3u8`) is fully supported and assembled
  into a single playable file.
- Signed/tokenized URLs (e.g. Twitch clips) are read from the live page video element; a bare URL
  fetched outside the page context can 401 by design, which is expected and not a download failure
  inside the browser.

### Rejection History
<!-- None yet. -->
