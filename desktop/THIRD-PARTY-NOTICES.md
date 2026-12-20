# Third-Party Notices — Flush Video Downloader

Build Windows (folder `dist-exe/flush/` dan installer) adalah distribusi: setiap
biner di dalamnya ikut disertakan di sini beserta lisensinya. Daftar diambil dari
artefak build, bukan dari ingatan.

| Komponen | Versi | Lisensi | Sumber |
|---|---|---|---|
| CPython (interpreter bawaan) | 3.13.x | PSF-2.0 | https://www.python.org/ |
| PySide6 (Qt for Python) | 6.12.x | LGPL-3.0 (dynamic linking) | https://doc.qt.io/qtforpython/ |
| Qt 6 libraries | 6.x | LGPL-3.0 | https://www.qt.io/ |
| PySide6-Fluent-Widgets | 1.11.3 | **GPL-3.0** | https://github.com/zhiyiYo/PyQt-Fluent-Widgets |
| wreq | 0.13.0 | Apache-2.0 | https://github.com/0x676e67/wreq |
| loguru | 0.8.0 | MIT | https://github.com/Delgan/loguru |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| N_m3u8DL-RE | 0.6.0-beta | MIT | https://github.com/nilaoda/N_m3u8DL-RE |
| ffmpeg + ffprobe (shared build) | master lgpl | LGPL-3.0 | https://github.com/FFmpeg-Builds/FFmpeg-Builds (ffmpeg dijalankan sebagai proses terpisah) |
| PyInstaller (bootloader build) | 6.22 | GPL-2.0 **dengan bootloader exception** | https://pyinstaller.org/ |

## Catatan lisensi penting

- **Kode proyek ini sendiri MIT** (`LICENSE`).
- **PySide6-Fluent-Widgets berlisensi GPL-3.0.** Membundelnya ke dalam build yang
  didistribusikan membuat karya gabungan tunduk pada **GPL-3.0** untuk penerima
  binernya (pemakaian internal di mesin sendiri tidak terpengaruh). Opsi bila suatu
  saat produk didistribusikan: (a) rilis sebagai GPL-3.0, (b) ganti skin Fluent
  dengan QSS polos (PySide6 LGPL tetap aman), atau (c) beli lisensi komersial
  dari pembuat PyQt-Fluent-Widgets.
- PyInstaller menyertakan **bootloader exception** — itu satu-satunya alasan
  mem-freeze aplikasi lisensi permisif diperbolehkan.
- ffmpeg dipanggil via subprocess dan binernya dikirim terpisah dari kode aplikasi;
  kewajiban LGPL-nya dipenuhi dengan menyertakan teks lisensi build ffmpeg
  (`licenses/`) dan menautkan sumbernya.

## licenses/

Teks lisensi verbatim dikirim di folder `licenses/` di dalam build dan di
`{app}\licenses\` hasil instalasi (MIT milik proyek + LGPL ffmpeg + PSF CPython).
File ditandai `-text` di `.gitattributes` supaya `core.autocrlf` tidak merusak hash.
