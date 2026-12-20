# Flush Video Downloader — core desktop (downloader-core)

Brand **FLUSH** (sama dengan ekstensi Chrome Flush Video Downloader). Downloader desktop
multi-protokol (Python 3.13 + PySide6 + `wreq`): unduh file biasa + stream HLS/DASH,
multithread, resume, auto-update. Lisensi **MIT © 2026 STAR Corps Bks**.

## Status build
| Fase | Isi | Status |
|---|---|---|
| 1a | `core/guard.py` — validasi Content-Range RFC 9110, status permanen, cf-mitigated, IO fatal | ✅ |
| 1b | `core/probe.py` — probe `Range: bytes=1-1` (+fallback `0-0`), ukuran file, nama file (disposition/RFC 5987/URL) | ✅ **30/30 test** |
| 1c | `core/writer.py` — tulis-posisi batch + backpressure + FIFO (tanpa merge) | ✅ **41/41 test** |
| 1d | `core/chunker.py` + `core/resume.py` — plan/splitSlowest/absorb-empty-right + record resume `.dcr` atomik | ✅ **74/74 test** |
| 1e | `core/client.py` — TLS fingerprint `wreq` (emulasi 10 keluarga × 140 profil, UA auto-pick) + `core/autoaccel.py` | ✅ **101/101 test** (E2E lokal) |
| 1f | `core/engine.py` — orkestrator: probe → plan → subworker streaming per-range → resume → autoaccel (mesin unduh utuh) | ✅ **109/109 test** (E2E wreq lokal) |
| 1g | `main.py` — CLI `dc`: unduh, resume, probe, guard timpa, progress bar | ✅ **116/116 test** + unduh internet nyata 11,9 MB (SHA-256 + zip valid) |
| 1h | Fase 2 stream: `core/m3u8.py` (parser HLS) + `core/m3u8dl.py` (wrapper N_m3u8DL-RE) + routing CLI | ✅ **148/148 test** + stream nyata → mp4 h264 1080p+AAC 30 dtk |
| 3 | Shell PySide6 + tray + bridge FLUSH extension + RPC aria2-compatible | ✅ **180/180 test** + smoke live RPC/bridge (file SHA-256 cocok) |
| 3b | poles: skin Fluent + single-instance (QLocalSocket) + preview render | ✅ **183/183 test** |
| 3c | poles GUI (context menu, drag-drop URL, nav expand) + repair stream (sidx hierarkis → strip + mux ulang + **verifikasi hasil**) | ✅ **195/195 test** + smoke DASH E2E terverifikasi (h264 854×480 + AAC, 597 dtk) |
| 4 | Packaging Windows "jadi software": PyInstaller one-folder (`flush.exe` + `flush-window.exe`, ffmpeg shared + N_m3u8DL-RE bundled) + Inno Setup installer — software di Program Files, unduhan default ke Downloads user, state ke `%LOCALAPPDATA%\flush` | ✅ **203/203 test** + smoke exe beku (PATH kosong, SHA-256 identik) + installer `flush-0.3.0-setup.exe` |
| 5 | Splash startup gaya AVC (progress = persiapan nyata: muat riwayat, cek alat, RPC, UI) + dialog update modal + **update otomatis** (unduh installer → sha256 → setup silent in-place → relaunch) + Info footer (versi, © STAR Corps Bks, Cek Update) | ✅ **240/240 test** + smoke GUI live (splash, dialog update, tanpa sidebar nav) + installer `flush-0.4.0-setup.exe` |
| 6 | Ekstraktor halaman webhost: URL halaman → deteksi sumber media (parser flashvars KVS, config player, JSON social, og:meta, YouTube) + telusuri embed & endpoint API → unduh otomatis (CLI `dc <url>`, GUI "Tambah URL" dengan dialog pilihan sumber) | ✅ **300/300 test** (port pustaka ekstraksi ekstensi, token X divalidasi lawan node.js) |
| 7 | **Multiple-select delete**: pilih banyak baris (Ctrl/Shift + klik, ExtendedSelection) → tombol **Hapus** massal + toast jumlah; entri selesai/gagal kini bisa dihapus (`remove()` pop-based + tombstone dibersihkan) | ✅ **322/322 test** + verifikasi hapus nyata via UI |
| 8 | **Identitas versi per-exe (VERSIONINFO)**: FileDescription/OriginalFilename/InternalName jujur per binary (`flush.exe` vs `flush-window.exe`) + direktif `VersionInfo*` installer ("Flush Video Downloader Installer") | ✅ read-back 3 exe + installer 0.6.2 terpasang di Program Files |
| 9 | **Perbaharuan proyek (0.6.3)**: dependensi `wreq` 0.13.1 (semua dependensi mutakhir) + aksi CI ke mayor terkini (checkout v7, setup-uv v10.4.2, upload-artifact v7, gh-release v3) | ✅ **322/322 test** + pipeline diverifikasi hijau via workflow_dispatch (3m25s, semua step sukses) |
| 10 | **Cek update tahan kuota API (0.6.4)**: sumber baru feed Atom GitHub (`/releases.atom` — tanpa kuota api.github.com) + perbaikan path raw ke layout mono-repo (sumber 404) | ✅ **325/325 test** (3 baru) + bukti live: API 403 → update tetap ditemukan via `atom` |
| 11 | **Ekstensi terbundel (0.6.5)**: folder ekstensi ikut terpasang di `{app}\extension` + menu Info → "Pasang Ekstensi Chrome" (buka `chrome://extensions` + folder, 3 langkah) + notifikasi sekali untuk user baru — jalur distribusi independen tanpa Chrome Web Store | ✅ **332/332 test** (7 baru) + installer 0.6.5 terpasang, folder ekstensi terverifikasi di Program Files |
| 12 | **Startup lebih mantap (0.6.6)**: splash penyiapan tampil minimal 2 dtk (dulu 0,9 dtk — praktis kedip) + buka app saat sudah berjalan kini menampilkan jendela utama (dulu diam tanpa apa-apa) | ✅ **334/334 test** (2 baru) + verifikasi live: minimize → buka app lagi → jendela ke-restore |
| 13 | **Gerbang media (0.6.7)**: respons non-media (HTML/JSON/JS/XML) ditolak di probe — cegah "video" palsu <100 KB dari halaman error/stub; `text/plain`, `octet-stream`, manifest HLS/DASH tetap lolos | ✅ **339/339 test** (5 baru) |
| 14 | **Semua paket terbaru + bundling ramping (0.6.8)**: Python 0 ketinggalan, ffmpeg N-130314 (19 Des 2026) *shared*+DLL, N_m3u8DL-RE 0.6.0 (rilis terbaru) — installer turun ±43 MB | ✅ **339/339 test** + verifikasi terpasang |

## Rilis

Installer Windows siap pakai ada di **[Releases GitHub](https://github.com/lutherrio25-svg/flush-video-downloader/releases)** (tag `app-v*`).

- Terbaru: **`app-v0.6.8`** — `flush-0.6.8-setup.exe` (~98 MB, ffmpeg N-130314 + N_m3u8DL-RE sudah ikut di dalam installer, **ekstensi Chrome ikut terbundel**, semua paket terbaru).
- Install sekali; update berikutnya **otomatis dari dalam app** (notifikasi hanya muncul saat ada versi baru, klik **Update Sekarang** → silent upgrade in-place + relaunch, tanpa install ulang manual).

## Tampilan

| Splash startup | Jendela utama |
|---|---|
| ![Splash](docs/gui-splash.png) | ![Jendela utama](docs/gui-main.png) |

| Dialog update (hanya saat ada update nyata) | Menu Info (footer) |
|---|---|
| ![Dialog update](docs/gui-update-dialog.png) | ![Menu Info](docs/gui-info-menu.png) |

- Splash **menyiapkan app sungguhan** (bukan hiasan): muat riwayat unduhan → periksa
  N_m3u8DL-RE/ffmpeg/ffprobe → nyalakan RPC → bangun antarmuka; progress bar = milestone kerja.
- Notifikasi update **hanya muncul saat ada versi lebih baru** — auto-check 3 dtk setelah
  start + ulang 24 jam, senyap penuh saat tidak ada update/gagal. Tombol **Update Sekarang**
  mengunduh + memasang sendiri (silent upgrade in-place + relaunch, tanpa install ulang manual;
  UAC sekali klik bila terpasang di Program Files).
- Sidebar nav dibuang (isinya cuma "Unduhan"); **Cek Update + © 2026 STAR Corps Bks** ada di
  menu **Info** footer.

## Pakai CLI
```bash
cd desktop
.venv/Scripts/python.exe main.py <url> -o . -w 8          # unduh file biasa (resume otomatis)
.venv/Scripts/python.exe main.py <url> --probe             # info file / playlist dulu
.venv/Scripts/python.exe main.py <url> -H "Cookie: a=1"    # header tambahan
# HLS/DASH otomatis terdeteksi dari .m3u8/.mpd (atau --stream):
.venv/Scripts/python.exe main.py https://…/master.m3u8 -o . -n film --mux-format mp4
.venv/Scripts/python.exe main.py https://…/master.m3u8 --probe          # daftar kualitas
.venv/Scripts/python.exe main.py https://…/master.m3u8 --quality 'res="720*":for=best'
.venv/Scripts/python.exe main.py https://…/x.m3u8 --extra=--custom-range --extra=1-3
# URL halaman webhost (halaman tonton/embed) → otomatis dicari sumber media aslinya:
.venv/Scripts/python.exe main.py https://situs.tld/nonton/abc -o .
.venv/Scripts/python.exe main.py https://situs.tld/nonton/abc --no-resolve   # tanpa resolusi
# gagal di tengah → jalankan perintah yang sama = lanjut dari progres
# exit code: 0 ok · 1 gagal (progres tersimpan) · 2 usage/probe · 3 file ada (--force)
```

## Serve / RPC / GUI (Fase 3)

```
# headless: RPC aria2-compatible + bridge ekstensi di 127.0.0.1
python main.py --serve --rpc-port 6800 --secret <token>

# shell desktop (PySide6 + system tray) — RPC/bridge ikut aktif
python main.py --gui
```

| Endpoint | Fungsi |
|----------|--------|
| `POST /jsonrpc` (juga `/rpc`) | JSON-RPC 2.0 aria2-compatible, single + batch + `system.multicall`, auth `token:<secret>` |
| `POST /bridge/add` | bridge ekstensi FLUSH sekali-kirim: `{"url", "name?", "dir?", "kind?"}` → `{"gid"}` (CORS terbuka) |
| `GET /ping` | deteksi app hidup |

Method aria2 yang didukung: `getVersion` `getGlobalOption` `getSessionInfo` `addUri`
`tellStatus` `tellActive` `tellWaiting` `tellStopped` `pause` `unpause` `remove` `getGlobalStat`
(sepakat nilai string seperti aria2; `out` anti path-traversal; status job persist di `dc-jobs.json`).

```
curl -X POST http://127.0.0.1:6800/jsonrpc \
  -d '{"id":1,"jsonrpc":"2.0","method":"aria2.addUri","params":[["https://contoh/file.zip"],{"out":"file.zip"}]}'
```

### Bridge ekstensi (WebSocket persisten + pairing)

Ekstensi Chrome **Flush Video Downloader** bekerja sebagai lapisan **penangkapan**
(deteksi sumber media di halaman + deep-resolve halaman webhost), lalu mengirim
hasilnya ke app sebagai tugas unduh — eksekusi unduhan (file/HLS/DASH, ffmpeg,
N_m3u8DL-RE) dijalankan app.

- Koneksi **WebSocket persisten** di `ws://127.0.0.1:6801` (`--ws-port` untuk serve;
  GUI otomatis menjalankannya) — auto-heal (alarm 30 dtk) karena service worker
  MV3 bisa tidur.
- **Pairing token** per-PC: salin dari menu **Info** app → *Salin Token Bridge*,
  tempel sekali di popup ekstensi (*Hubungkan*). Tanpa token valid, koneksi ditolak.
- Protokol JSON: `hello`/`hello_ok`/`hello_err` → `add_task`/`task_added`/`task_err`.
  `add_task` mendukung flag `resolve: true` untuk URL halaman webhost (app yang
  menyelesaikannya lewat extractor halaman, lalu memilih sumber terbaik).

Sisa poles: skin `PySide6-Fluent-Widgets`, single-instance + forward (QLocalSocket), WebSocket RPC (aria2 JSON-RPC over WS).

## Dependensi stream (Fase 2)
- `tools/N_m3u8DL-RE/N_m3u8DL-RE.exe` v0.6.0-beta (MIT, sudah terpasang; override: env `DC_M3U8DL`)
- `ffmpeg` di PATH (winget) untuk mux → `--mux-format mp4|mkv|ts|none`

## Jalankan test
```bash
cd desktop
python -m unittest discover -s tests -t . -v
# (pakai .venv/Scripts/python.exe — butuh wreq untuk test client; jalankan
#  `uv sync` dulu dengan Python 3.13 managed bila .venv belum ada)
```

## Struktur modul
| Modul | Fungsi |
|---|---|
| `core/guard.py` | validasi Content-Range RFC 9110, status permanen, IO fatal |
| `core/probe.py` | probe ukuran & nama file (`Range: bytes=1-1` + fallback) |
| `core/writer.py` | tulis-posisi batch + backpressure + FIFO |
| `core/chunker.py` | plan pembagian range → subworker + serap range kosong |
| `core/resume.py` | record resume `.dcr` atomik (progres tidak pernah hilang) |
| `core/client.py` | TLS fingerprint `wreq` (emulasi profil browser, H2) |
| `core/autoaccel.py` | penyesuaian jumlah koneksi otomatis (state machine) |
| `core/engine.py` | orkestrator unduh: probe → plan → streaming per-range → resume |
| `core/m3u8.py` | parser playlist HLS |
| `core/m3u8dl.py` | wrapper N_m3u8DL-RE + ffmpeg untuk stream HLS/DASH |
| `core/extract.py` | ekstraktor sumber media dari halaman web (flashvars KVS, config player, JSON social, og:meta, YouTube, deep-scan embed + endpoint API, parser HLS master/media playlist) |
| `core/resolve.py` | fetch adapter + API resolve: URL halaman → daftar sumber media |
| `main.py` | entry CLI `dc` (argparse) + mode `--serve` / `--gui` |

## Keputusan terkunci (2026-12-09)
- Lisensi MIT. Jangan fork kode berlisensi GPL — karya gabungannya ikut wajib GPL.
- Tanpa server — lokal penuh.
