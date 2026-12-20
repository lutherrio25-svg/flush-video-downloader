# FLUSH Video Downloader

![FLUSH Video Downloader — banner](extension/docs/flush-banner.png)

> **Deteksi & unduh video (MP4/WebM/HLS/DASH) dari hampir semua situs. Tanpa batas.**

Satu repo, dua produk yang saling melengkapi:

| Folder | Produk | Teknologi |
|---|---|---|
| [`extension/`](extension/) | Ekstensi Chrome/Edge — deteksi media di halaman | Manifest V3, serverless |
| [`desktop/`](desktop/) | App desktop — eksekusi unduh (file/HLS/DASH + ffmpeg) | Python 3.13, PySide6, wreq |
| [`docs/`](docs/) | Dokumen kerja: panduan Chrome Web Store + aset brand | termasuk `docs/brand/` |
| `devtools/` | Alat lokal pengembangan (probe/test `.mjs`, skrip paket) | lokal, tidak ikut git |

Ekstensi menangkap sumber media dari halaman yang kamu buka; app desktop yang
menjalankan unduhannya (multi-koneksi, resume, HLS/DASH via N_m3u8DL-RE + ffmpeg).
Keduanya terhubung lewat **bridge WebSocket** lokal (`ws://127.0.0.1:6801`, pairing token).

- 📦 **Instalasi**: [GitHub Releases](https://github.com/lutherrio25-svg/flush-video-downloader/releases) → unduh `flush-<versi>-setup.exe` → install sekali, update berikutnya otomatis dari dalam app.
- 🧩 **Ekstensi**: load unpacked dari folder `extension/` — folder yang berisi `manifest.json` (lihat [`extension/README.md`](extension/README.md)).
- 🖥 **App desktop**: lihat [`desktop/README.md`](desktop/README.md) — CLI, serve/RPC/GUI, arsitektur modul.

---

## Tampilan app desktop

**Jendela utama — daftar unduhan dengan status & progres per file:**

![App desktop FLUSH — jendela utama Unduhan](desktop/docs/gui-main.png)

**Tambah unduhan — URL file biasa maupun stream HLS/DASH:**

![App desktop FLUSH — dialog tambah URL](desktop/docs/gui-add-dialog.png)

---

## Tags, Releases & Packages

**Update Des 2026** — rilis terbaru **`app-v0.7.2`**: aset `flush-0.7.2-setup.exe`
(installer Windows) live di
[GitHub Releases](https://github.com/lutherrio25-svg/flush-video-downloader/releases).
Isi 0.7.2: **unduh YouTube tanpa popup terminal** — spawn yt-dlp tersembunyi penuh
(`CREATE_NO_WINDOW`, konsisten dengan downloader lain).
Isi 0.7.1: **pemilih sumber "on point"** — kandidat sampah (`other`/meta/deep-scan) & URL
duplikat dibuang otomatis; kalau tinggal 1 kandidat jelas, langsung diunduh tanpa dialog;
dialog "Pilih Sumber" hanya muncul saat benar-benar ada beda kualitas (baris "720p · video",
best-match otomatis terpilih).
Isi 0.7.0: **folder unduhan otomatis ikut settingan Chrome** — semua hasil unduhan
masuk folder khusus `<folder unduhan Chrome>\Flush` (mis. Chrome `D:\Downloads` →
`D:\Downloads\Flush`); pilihan folder dihapus (tab folder & field Folder dibongkar).
Isi 0.6.1–0.6.9: hapus massal log (Ctrl/Shift+klik) + identitas versi per-exe (VERSIONINFO) + perbaharuan dependensi & aksi CI + cek update tahan kuota API + ekstensi Chrome ikut terbundel + startup lebih mantap (splash penyiapan 2 dtk, buka app lagi menampilkan jendela) + gerbang media (respons non-media ditolak — tidak ada lagi "video" palsu di bawah 100 KB) + semua paket terbaru (ffmpeg N-130314, bundling lebih ramping) + **YouTube otomatis via yt-dlp** (URL halaman & stream kedaluwarsa dipulihkan dari Referer; butuh `yt-dlp` di PATH). Ekstensi dipasang dari menu app **Info → Pasang Ekstensi Chrome** (3 langkah, tanpa Chrome Web Store).
Tag aktif: `app-v0.4.0` … `app-v0.7.2` — tiap rilis punya installer sendiri (build CI, test hijau).

Rilis diberi tag **`app-v<semver>`** (contoh: `app-v0.7.2`) — push tag → GitHub Actions
([`build-installer.yml`](.github/workflows/build-installer.yml)) menjalankan test wajib
hijau → PyInstaller → Inno Setup → **Release otomatis** dengan aset installer.

### Tags

| Skema tag | Arti |
|---|---|
| `app-v<semver>` | Rilis app desktop — memicu build installer + GitHub Release |
| `v<semver>` (tanpa `app-`) | Tidak dipakai — jangan dikira rilis app |

### Releases

Tiap rilis `app-v*` memuat:

| Aset | Isi |
|---|---|
| `flush-<versi>-setup.exe` | Installer Windows (Inno Setup) — satu paket lengkap |
| `Source code (zip/tar.gz)` | Arsip otomatis GitHub |

Checksum SHA-256 tiap aset ditampilkan di halaman rilis.

### Packages (isi installer)

| Komponen | Keterangan |
|---|---|
| `flush.exe` | CLI unduh (tanpa konsol) + mode `--serve` (RPC aria2-compatible + bridge) |
| `flush-window.exe` | Wrapper GUI (PySide6, splash, system tray) |
| `ffmpeg` + `ffprobe` | Mux/remux HLS-DASH → MP4/MKV (LGPL shared build) |
| `N_m3u8DL-RE` | Downloader HLS/DASH (MIT) |
| `licenses/` | Lisensi semua komponen (MIT app + THIRD-PARTY-NOTICES) |

Verifikasi build lokal yang setara CI:

```bash
cd desktop
uv sync --dev
uv run python -m unittest discover -s tests -t .   # test wajib hijau
uv run pyinstaller --noconfirm --clean --distpath dist-exe --workpath build packaging/flush.spec
# installer (butuh Inno Setup 6):
ISCC.exe /DAppVersion=$(uv run python -c "import core.version as v; print(v.__version__)") packaging/flush.iss
```

---

## Struktur repo

```
flush-video-downloader/
├── extension/          # ekstensi browser (manifest.json, background.js, docs/ screenshot)
├── desktop/            # app desktop (core/, gui/, tests/, packaging/, main.py)
│   ├── core/           #   mesin unduh: probe, chunker, writer, resume, engine, m3u8
│   ├── gui/            #   shell PySide6 (splash, window, dialog update)
│   ├── docs/           #   screenshot app desktop (dipakai README ini)
│   ├── packaging/      #   flush.spec (PyInstaller) + flush.iss (Inno Setup)
│   └── tests/          #   suite unittest (wajib hijau sebelum rilis)
└── .github/workflows/  # CI build installer (trigger: tag app-v*)
```

## Lisensi

- App desktop (`desktop/`): **MIT** — kode ditulis sendiri; lihat [`desktop/THIRD-PARTY-NOTICES.md`](desktop/THIRD-PARTY-NOTICES.md) untuk komponen pihak ketiga.
- Ekstensi (`extension/`): lihat [`extension/README.md`](extension/README.md).
