# FLUSH Video Downloader

![FLUSH Video Downloader — banner](extension/docs/flush-banner.png)

> **Deteksi & unduh video (MP4/WebM/HLS/DASH) dari hampir semua situs. Tanpa batas.**

Satu repo, dua produk yang saling melengkapi:

| Folder | Produk | Teknologi |
|---|---|---|
| [`extension/`](extension/) | Ekstensi Chrome/Edge — deteksi media di halaman | Manifest V3, serverless |
| [`desktop/`](desktop/) | App desktop — eksekusi unduh (file/HLS/DASH + ffmpeg) | Python 3.13, PySide6, wreq |

Ekstensi menangkap sumber media dari halaman yang kamu buka; app desktop yang
menjalankan unduhannya (multi-koneksi, resume, HLS/DASH via N_m3u8DL-RE + ffmpeg).
Keduanya terhubung lewat **bridge WebSocket** lokal (`ws://127.0.0.1:6801`, pairing token).

- 📦 **Instalasi**: [GitHub Releases](https://github.com/lutherrio25-svg/flush-video-downloader/releases) → unduh `flush-<versi>-setup.exe` → install sekali, update berikutnya otomatis dari dalam app.
- 🧩 **Ekstensi**: load unpacked dari folder `extension/` (lihat [`extension/README.md`](extension/README.md)).
- 🖥 **App desktop**: lihat [`desktop/README.md`](desktop/README.md) — CLI, serve/RPC/GUI, arsitektur modul.

---

## Tags, Releases & Packages

Rilis diberi tag **`app-v<semver>`** (contoh: `app-v0.6.0`) — push tag → GitHub Actions
([`build-installer.yml`](.github/workflows/build-installer.yml)) menjalankan test wajib
hijau → PyInstaller → Inno Setup → **Release otomatis** dengan aset installer.

### Tags

![Daftar tag](docs/shot-tags.png)

| Skema tag | Arti |
|---|---|
| `app-v<semver>` | Rilis app desktop — memicu build installer + GitHub Release |
| `v<semver>` (tanpa `app-`) | Tidak dipakai — jangan dikira rilis app |

### Releases

![Halaman GitHub Releases](docs/shot-releases.png)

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
│   ├── packaging/      #   flush.spec (PyInstaller) + flush.iss (Inno Setup)
│   └── tests/          #   suite unittest (wajib hijau sebelum rilis)
└── .github/workflows/  # CI build installer (trigger: tag app-v*)
```

## Lisensi

- App desktop (`desktop/`): **MIT** — kode ditulis sendiri; lihat [`desktop/THIRD-PARTY-NOTICES.md`](desktop/THIRD-PARTY-NOTICES.md) untuk komponen pihak ketiga.
- Ekstensi (`extension/`): lihat [`extension/README.md`](extension/README.md).
