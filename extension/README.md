# FLUSH Video Downloader

![FLUSH Video Downloader — banner](docs/flush-banner.png)

> **Deteksi & unduh video (MP4/WebM/HLS/DASH) dari hampir semua situs, Tanpa batas.**

Ekstensi Chrome/Edge (Manifest V3) yang **100% berjalan di browser** — tanpa server, tanpa akun, tanpa analytics. Ia membaca halaman yang sedang kamu buka, menemukan media di dalamnya (video, audio, HLS, subtitle), lalu menyimpannya ke folder Downloads-mu.

- 🧩 **Serverless & scriptless** — semua proses terjadi lokal di browser.
- 🎞 **MP4 / WebM / HLS (.m3u8) / audio / subtitle** — plus media tanpa ekstensi file.
- 📺 **Preview player** — putar video + cek suara sebelum unduh (tidak di-mute).
- 🎯 **Satu kartu per video** — HD/SD/varian satu video tergabung; thumbnail & judul per video (Facebook Stories/Reels, IG, TikTok, X, dll).
- 🏆 **Kualitas asli** — resolusi maksimum = sumbernya; pilih resolusi dari kartu.
- 📦 **HLS dirakit otomatis** — stream .m3u8 disatukan jadi satu file yang bisa diputar.

---

## Tampilan

**Halaman video berita — deteksi otomatis, badge kualitas, tombol Unduh:**

![FLUSH di halaman video berita](docs/shot-1.png)

**Halaman sosial — satu kartu per video, pilih resolusi per kartu:**

![FLUSH di halaman sosial](docs/shot-2.png)

**Stream HLS sedang diunduh — segmen dirakit jadi satu file:**

![FLUSH mengunduh stream HLS](docs/shot-3.png)

---

## Install

**Chrome / Edge (unpacked):**
1. Download repo ini (Code → Download ZIP) atau clone.
2. Buka `chrome://extensions` (atau `edge://extensions`).
3. Aktifkan **Developer mode** → **Load unpacked** → pilih folder `extension/` (root repo ini).
4. Pin ikon FLUSH ke toolbar.

> Catatan: Chrome 137+ (branded) menonaktifkan flag `--load-extension` untuk development via command line — pakai **Load unpacked** lewat halaman ekstensi seperti langkah di atas.

---

## Help — Cara Pakai

1. **Buka halaman** yang berisi video yang mau diunduh.
2. **Klik ikon FLUSH** di toolbar — badge menunjukkan jumlah media yang terdeteksi di tab itu.
3. Popup menampilkan **kartu per video** (thumbnail, judul, jumlah sumber).
4. Klik **▶ thumbnail** untuk **preview** — pastikan videonya benar dan suaranya ada sebelum unduh.
5. Klik chip resolusi (mis. `720p`) untuk memilih kualitas — **maksimum = sumber asli**, tidak ada resolusi karangan.
6. Klik **Unduh** — file tersimpan di folder Downloads biasa.

### Resolusi picker
Kartu dengan banyak sumber menampilkan menu resolusi (▾). Item `hd` / `sd` dipakai otomatis lebih dulu; varian lain (`auto`) tersedia bila perlu.

### Tombol
| Tombol | Fungsi |
|--------|--------|
| ▶ thumbnail | Preview player (video + suara, tidak di-mute) |
| ⬇ Unduh | Simpan file ke Downloads |
| ↻ Pindai ulang | Scan ulang halaman aktif |

---

## Struktur Source

Repo ini = **isi folder ekstensi** (yang di-zip untuk store juga persis file ini):

| File | Peran |
|------|-------|
| `manifest.json` | Manifest V3: permissions, content scripts, action popup |
| `background.js` | Service worker: koordinasi deteksi, unduhan, perakitan HLS, badge |
| `content.js` | Content script (ISOLATED world): membaca DOM + HTML halaman, kumpulkan kandidat media |
| `extract.js` | Otak parser: normalisasi URL, klasifikasi (`video`/`audio`/`m3u8`/`seg`), parser sosial (Facebook/IG/TikTok/X), identitas per-video (`videoId`/`poster`/`title`) dari objek JSON pembungkus |
| `pagehook.js` | Hook MAIN world (`document_start`): menangkap URL media yang muncul lewat runtime player |
| `popup.html` / `popup.css` / `popup.js` | UI popup: kartu per video, preview player, resolusi picker, aksi unduh |
| `offscreen.html` / `offscreen.js` | Dokumen offscreen: pekerjaan berat (rakit HLS, tulis file) di luar service worker |
| `icon16/48/128.png` | Ikon brand FLUSH |

Alur data: `pagehook.js` + `content.js` menemukan kandidat → `extract.js` bersihkan, kelompokkan per video (`videoId`) → `popup.js` tampilkan kartu → `background.js` + `offscreen.js` eksekusi unduhan.

---

## Tools (development)

Kebutuhan untuk mengembangkan/menguji sendiri:

| Tools | Kegunaan |
|-------|----------|
| **Node.js** (v20+) | Menjalankan test suite lokal (`node test-*.mjs`) |
| **Chrome / Edge** | Load unpacked + uji render popup |
| **zip** (opsional) | `package-extension.sh` membangun ZIP store (13 file runtime) |
| **git** | Versioning; repo ini hanya berisi file ekstensi |

Catatan: hasil uji/debug (`test-*.mjs`, probe, dsb.) **sengaja tidak ikut repo** — hanya file ekstensi yang di-push. Jalankan test lokal dari salinan pengembangan.

---

## Batasan yang diketahui

- **YouTube** — sengaja tidak didukung (DRM/pembatasan platform).
- **DASH (.mpd)** — belum didukung; HLS (.m3u8) didukung penuh.
- Beberapa situs mengekspos URL media hanya saat video diputar — tekan ▶ lalu pindai ulang.
- Situs dengan proteksi login/bot wall (mis. X tanpa login) mungkin tidak menampilkan sumber.

---

## Privasi

Tidak ada akun, iklan, analytics, atau upload ke server mana pun. Ekstensi hanya membaca halaman yang sedang kamu buka untuk menemukan tautan media. Semua terjadi di perangkatmu.

## Lisensi

MIT — © 2026 **STAR Corps Bks**. Lihat file [LICENSE](LICENSE).

Silakan pakai, ubah, dan sebarkan — sertakan pemberitahuan hak cipta.
