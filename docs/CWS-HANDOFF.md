# CWS-HANDOFF — Persiapan Chrome Web Store: FLUSH Video Downloader
Tanggal simpan: 2026-12-09 | Status: **DIBATALKAN oleh operator (2026-12-09, "batalkan plan CWS") — JANGAN pernah submit ke Chrome Web Store.** Dokumen ini + CHROMEWEBSTORE.md disimpan sebagai arsip referensi saja. Ekstensi tetap parkir (trigger "lanjut extension" hanya untuk pengembangan, BUKAN untuk CWS).

Aturan dari operator: semua perubahan terkait Chrome Web Store disimpan lokal dulu.
`extension/PRIVACY.md` JANGAN di-commit/push. File `CHROMEWEBSTORE.md` di root juga lokal.
**Pengecualian (instruksi 2026-12-09):** screenshot + banner brand BOLEH di-push ke README
(sudah dilakukan, commit `392c6b0`).

## Yang SUDAH selesai (lokal)

1. **CHROMEWEBSTORE.md** (root vidgrab):
   - Detailed Description: kalimat "companion command-line helper is included" DIHAPUS
     (melanggar aturan serverless/scriptless CWS), diganti saran "press play, rescan".
   - Known Issues/Limitations: dua referensi CLI helper dihapus; "YouTube: standard qualities
     offered" diganti "YouTube is not supported by design (platform restrictions and DRM)".
   - Privacy Policy URL diisi: https://github.com/lutherrio25-svg/flush-video-downloader/blob/master/PRIVACY.md
   - Support URL diisi: https://github.com/lutherrio25-svg/flush-video-downloader/issues
   - Homepage URL diisi: https://github.com/lutherrio25-svg/flush-video-downloader
2. **extension/PRIVACY.md** (BARU, untracked): privacy policy lengkap, publisher "STAR Corps Bks",
   efektif 2026-12-09. Isi sesuai fakta: tanpa data collection, tanpa server, semua on-device.
3. Repo GitHub (push SEBELUM instruksi parkir, commit c58997a — bagian tugas lisensi):
   LICENSE MIT © 2026 STAR Corps Bks + header copyright di 6 script + README lisensi.

## Yang BELUM (jalankan saat kata "lanjut CWS")

1. **Contact Email** di CHROMEWEBSTORE.md masih `[FILL]` — WAJIB dari operator
   (email yang dimonitor untuk notice kebijakan Google).
2. **Screenshots 1280×800** ✅ SELESAI (2026-12-09): 3 shot di `extension/docs/shot-{1,2,3}.png`,
   masuk README bagian "Tampilan" + banner brand `docs/flush-banner.png` (marquee 1400×560).
   Popup di screenshot = UI ASLI (CDP renderAll seeded, state HLS asli renderProgress
   "Mengunduh segmen HLS: 168/250"). Generator: `vidgrab/tmp-cws-shots.mjs` (jalan via
   `node tmp-cws-shots.mjs`, output `cws-assets/`, raw popup di `cws-raw/`) — bisa dipakai
   ulang kalau UI berubah. Sudah vision-check: tanpa glitch. SHOT INI JUGA DIPAKAI UNTUK
   UPLOAD STORE (1280×800 sesuai syarat CWS).
3. **Reviewer notes final check** ✅ SELESAI (2026-12-09): guard scan field publik
   (Name/Summary/Description/Single Purpose) = BERSIH (0 temuan; "nothing is uploaded to
   any server" sengaja dibiarkan — menenangkan reviewer). Catatan pemakaian field
   (jangan paste Version History ke console) sudah ditambahkan di CHROMEWEBSTORE.md.
   Tabel Graphics juga sudah di-update: semua aset ✅ (screenshot, promo tile, marquee).
4. **Developer account** Chrome Web Store: $5 one-time — pembayaran + login operator
   (https://chrome.google.com/webstore/devconsole). Upload zip `vidgrab-2.5.12.zip`
   (atau rebuild saat submit). Isi form pakai CHROMEWEBSTORE.md (Permissions Justification,
   Privacy & Data Use, Single Purpose sudah siap copy-paste).
5. Submit review (biasanya 1-3 hari kerja).

## Catatan teknis (dari percobaan yang terputus)

- Skema seeding popup: popup.js pakai `PAGE = { title, href, sources, subs }` via
  messaging `chrome.runtime.sendMessage` ke content script; fallback cache `flush_net_*`
  di `chrome.storage.session` (lihat `test-net-cache.mjs`, `background.js` recordNet).
  Untuk capture UI, seed item berformat `sources` (fields: url, type, quality, host,
  title, thumb, variants) lalu render.
- Puppeteer executablePath Edge: `C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`.
- Semua test suite (11/11) PASS di commit terakhir; tidak ada perubahan kode sejak itu.

## Verifikasi saat melanjutkan

- `cd extension && for t in test-*.mjs; do node $t; done` → 11/11 PASS
- `git status` → pastikan masih untracked-only, jangan push tanpa perintah.
