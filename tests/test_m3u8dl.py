"""Test wrapper N_m3u8DL-RE (core/m3u8dl.py) — build_command, find_binary, run."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.m3u8dl import (
    M3U8DLError,
    M3U8DLResult,
    build_command,
    build_mux_command,
    find_binary,
    find_ffmpeg,
    find_output,
    repair_output,
    run,
    verify_playable,
)
from core.sidxfix import _iter_top_boxes


class TestBuildCommand(unittest.TestCase):
    def test_full_flags(self):
        cmd = build_command(
            "N_m3u8DL-RE.exe", "https://x/v.m3u8",
            out_dir="C:/out", name="film",
            mux_format="mkv", ffmpeg_path="C:/ff/ffmpeg.exe",
            headers={"Cookie": "a=1", "User-Agent": "UA"},
            threads=16, retry_count=5, custom_range="1-3",
            max_speed="10M", live=True,
        )
        s = " ".join(cmd)
        self.assertEqual(cmd[0], "N_m3u8DL-RE.exe")
        self.assertEqual(cmd[1], "https://x/v.m3u8")
        self.assertIn("--save-dir C:/out", s)
        self.assertIn("--save-name film", s)
        self.assertIn("--thread-count 16", s)
        self.assertIn("--download-retry-count 5", s)
        self.assertIn("--select-video for=best", s)
        self.assertIn("--select-audio for=all", s)
        self.assertIn("--drop-subtitle for=all", s)
        self.assertIn("--mux-after-done format=mkv:muxer=ffmpeg", s)
        self.assertIn("--ffmpeg-binary-path C:/ff/ffmpeg.exe", s)
        self.assertIn("--header Cookie: a=1", s)
        self.assertIn("--header User-Agent: UA", s)
        self.assertIn("--custom-range 1-3", s)
        self.assertIn("--max-speed 10M", s)
        self.assertIn("--live-real-time-merge", s)

    def test_no_mux_no_subtitle_drop(self):
        cmd = build_command(
            "b", "u", out_dir="o", mux_format=None, drop_subtitle=False,
            select_video=None, select_audio=None,
        )
        s = " ".join(cmd)
        self.assertNotIn("--mux-after-done", s)
        self.assertNotIn("--drop-subtitle", s)
        self.assertNotIn("--select-video", s)
        self.assertNotIn("--select-audio", s)
        self.assertNotIn("--ffmpeg-binary-path", s)

    def test_extra_passthrough(self):
        cmd = build_command("b", "u", out_dir="o", extra=("--no-log", "--binary-merge"))
        self.assertIn("--no-log", cmd)
        self.assertIn("--binary-merge", cmd)


class TestFindBinary(unittest.TestCase):
    def test_explicit_ok_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "N_m3u8DL-RE.exe"
            f.write_bytes(b"stub")
            self.assertEqual(find_binary(f), f.resolve())
        with self.assertRaises(M3U8DLError):
            find_binary("C:/tidak/ada.exe")

    def test_env_var_wins(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "N_m3u8DL-RE.exe"
            f.write_bytes(b"stub")
            with mock.patch.dict(os.environ, {"DC_M3U8DL": str(f)}):
                self.assertEqual(find_binary(), f.resolve())

    def test_extra_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "N_m3u8DL-RE"  # nama tanpa .exe (fallback)
            f.write_bytes(b"stub")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DC_M3U8DL", None)
                found = find_binary(extra_dirs=(d,))
                self.assertEqual(found, f.resolve())

    def test_tools_dir_default(self):
        """Biner asli yang kita install di tools/ harus ketemu tanpa argumen."""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DC_M3U8DL", None)
            p = find_binary()
        self.assertTrue(p.name.lower().startswith("n_m3u8dl-re"))
        self.assertTrue(p.is_file())

    def test_find_ffmpeg(self):
        # eksplisit = pass-through apa adanya; None = cari di PATH
        self.assertEqual(find_ffmpeg("C:/ff/ffmpeg.exe"), "C:/ff/ffmpeg.exe")


class TestRun(unittest.TestCase):
    def test_run_ok(self):
        r = asyncio.run(run([sys.executable, "-c", "print('halo dunia')"]))
        self.assertIsInstance(r, M3U8DLResult)
        self.assertTrue(r.ok)
        self.assertIn("halo dunia", r.stdout)

    def test_run_nonzero(self):
        r = asyncio.run(run([sys.executable, "-c", "import sys; sys.exit(3)"]))
        self.assertFalse(r.ok)
        self.assertEqual(r.returncode, 3)

    def test_run_missing_binary(self):
        with self.assertRaises(M3U8DLError):
            asyncio.run(run(["C:/tidak/ada/exe.exe", "x"]))

    def test_run_timeout(self):
        with self.assertRaises(M3U8DLError):
            asyncio.run(
                run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)
            )


class TestFindOutput(unittest.TestCase):
    def test_find_output_priority(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "film.mkv").write_bytes(b"x")
            (Path(d) / "film.mp4").write_bytes(b"x")
            out = find_output(d, "film")
            self.assertEqual(out.name, "film.mp4")  # mp4 lebih dulu

    def test_find_output_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(find_output(d, "film"))


class TestBuildMuxCommand(unittest.TestCase):
    def test_maps_all_audios_and_faststart(self):
        cmd = build_mux_command(
            "ffmpeg", "v.mp4", [Path("a.en.m4a"), Path("a.jp.m4a")], "o.mp4"
        )
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertEqual(cmd.count("-map"), 3)  # 0:v:0 + 2 audio
        self.assertIn("2:a:0", cmd)
        self.assertIn("+faststart", cmd)
        self.assertEqual(cmd[-1], "o.mp4")

    def test_no_faststart_for_mkv(self):
        cmd = build_mux_command("ffmpeg", "v.mkv", [Path("a.m4a")], "o.mkv")
        self.assertNotIn("+faststart", cmd)


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"), "butuh ffmpeg+ffprobe"
)
class TestRepairE2E(unittest.TestCase):
    """E2E dengan media nyata: kasus bug 'sidx hierarkis + mux gagal'."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _run_ffmpeg(self, *args: str) -> None:
        proc = subprocess.run(
            [shutil.which("ffmpeg"), "-y", "-v", "error", *args],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def _make_src(self) -> Path:
        src = self.dir / "src.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "color=black:s=64x64:d=0.5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
            "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(src),
        )
        return src

    def test_sidecar_audio_muxed_and_verified(self):
        src = self._make_src()
        self._run_ffmpeg("-i", str(src), "-an", "-c", "copy",
                         str(self.dir / "name.mp4"))
        self._run_ffmpeg("-i", str(src), "-vn", "-c", "copy",
                         str(self.dir / "name.en.m4a"))

        rep = repair_output(self.dir, "name")

        self.assertTrue(rep.muxed)
        self.assertEqual(rep.path, self.dir / "name.mp4")
        # hasil kini punya video + audio
        proc = subprocess.run(
            [shutil.which("ffprobe"), "-v", "error", "-show_entries",
             "stream=codec_type", "-of", "csv=p=0", str(rep.path)],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(
            {s.strip() for s in proc.stdout.splitlines()}, {"video", "audio"}
        )

    def test_sidx_stripped_then_verified(self):
        # fMP4 nyata + kotak sidx reference_type=1 ASLI (diekstrak dari vektor
        # uji DASH-264 yang memicu bug) disisipkan sebelum moof seperti aslinya
        src = self.dir / "name.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "color=black:s=64x64:d=0.5",
            "-c:v", "mpeg4", "-movflags", "frag_keyframe+empty_moov", str(src),
        )
        real_sidx = bytes.fromhex(
            "0000006473696478010000000000000100005dc0000000000000000000000000"
            "00000000000000580000208002c60009000000080000208002c6000900000000"
            "80000208002c60009000000080000208002c600090000000800001f000292400"
            "90000000"
        )
        self.assertEqual(real_sidx[4:8], b"sidx")
        data = src.read_bytes()
        # sisipkan tepat sebelum kotak moof pertama (posisi di file asli)
        moof_off = next(off for off, _, typ in _iter_top_boxes(open(src, "rb"), len(data))
                        if typ == b"moof")
        src.write_bytes(data[:moof_off] + real_sidx + data[moof_off:])
        self.assertIsNotNone(verify_playable(src))  # ffmpeg menolaknya dulu

        rep = repair_output(self.dir, "name", mux_format=None)

        self.assertEqual(rep.stripped_sidx, len(real_sidx))
        self.assertIsNone(verify_playable(rep.path))  # kini terbaca

    def test_unplayable_output_raises(self):
        (self.dir / "name.mp4").write_bytes(b"ini bukan mp4 sama sekali")
        with self.assertRaises(M3U8DLError):
            repair_output(self.dir, "name", mux_format=None)

    def test_missing_output_raises(self):
        with self.assertRaises(M3U8DLError):
            repair_output(self.dir, "tak-ada", mux_format=None)


if __name__ == "__main__":
    unittest.main()
