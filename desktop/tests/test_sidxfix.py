"""Test core.sidxfix — buang kotak sidx tingkat-atas dari fMP4 (pure stdlib)."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from core.sidxfix import strip_sidx


def box(typ: bytes, payload: bytes = b"", *, large: bool = False) -> bytes:
    if large:  # 64-bit extended size
        return struct.pack(">I4sQ", 1, typ, 16 + len(payload)) + payload
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


def chain(*boxes: bytes) -> bytes:
    return b"".join(boxes)


class TestStripSidx(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _write(self, name: str, data: bytes) -> Path:
        p = self.dir / name
        p.write_bytes(data)
        return p

    def test_strips_top_level_sidx_from_fmp4(self):
        ftyp, moov = box(b"ftyp", b"isom"), box(b"moov", b"\x00" * 40)
        sidx1 = box(b"sidx", b"\x00" * 20 + struct.pack(">HI", 1, 0x80000001))
        sidx2 = box(b"sidx", b"\x00" * 20 + struct.pack(">HI", 1, 0x80000002))
        moof1, mdat1 = box(b"moof", b"\x00" * 8), box(b"mdat", b"AAAA")
        moof2, mdat2 = box(b"moof", b"\x00" * 8), box(b"mdat", b"BBBB")
        src = chain(ftyp, moov, sidx1, moof1, mdat1, sidx2, moof2, mdat2)
        p = self._write("a.mp4", src)

        removed = strip_sidx(p)

        self.assertEqual(removed, len(sidx1) + len(sidx2))
        self.assertEqual(
            p.read_bytes(), chain(ftyp, moov, moof1, mdat1, moof2, mdat2)
        )
        # idempoten
        self.assertEqual(strip_sidx(p), 0)

    def test_large_size_and_zero_size_boxes(self):
        ftyp, moov = box(b"ftyp"), box(b"moov")
        sidx_large = box(b"sidx", b"\x00" * 4, large=True)
        moof, mdat = box(b"moof"), box(b"mdat", b"XX")
        # kotak sidx dengan size=0 = "menelan" seluruh sisa file sampai EOF
        sidx_tail = struct.pack(">I4s", 0, b"sidx") + b"\x00" * 4 + b"tail-ekor"
        src = chain(ftyp, moov, sidx_large, moof, mdat) + sidx_tail
        p = self._write("b.mp4", src)

        removed = strip_sidx(p)

        self.assertEqual(removed, len(sidx_large) + len(sidx_tail))
        self.assertEqual(p.read_bytes(), chain(ftyp, moov, moof, mdat))

    def test_progressive_mp4_untouched(self):
        src = chain(box(b"ftyp"), box(b"moov", b"\x00" * 10),
                    box(b"sidx", b"\x00" * 4), box(b"mdat", b"data"))
        p = self._write("c.mp4", src)  # tanpa moof → progressive
        self.assertEqual(strip_sidx(p), 0)
        self.assertEqual(p.read_bytes(), src)

    def test_fmp4_without_sidx_untouched(self):
        src = chain(box(b"ftyp"), box(b"moov"), box(b"moof"), box(b"mdat", b"Z"))
        p = self._write("d.mp4", src)
        self.assertEqual(strip_sidx(p), 0)
        self.assertEqual(p.read_bytes(), src)

    def test_kept_ranges_byte_identical(self):
        # payload dengan pola acak agar salah potong ketahuan
        ftyp = box(b"ftyp", bytes(range(256)))
        moov = box(b"moov", b"m" * 5000)
        sidx = box(b"sidx", b"s" * 300)
        moof = box(b"moof", b"f" * 700)
        mdat = box(b"mdat", bytes((i * 7) % 256 for i in range(10000)))
        p = self._write("e.mp4", chain(ftyp, moov, sidx, moof, mdat))
        strip_sidx(p)
        self.assertEqual(p.read_bytes(), chain(ftyp, moov, moof, mdat))


if __name__ == "__main__":
    unittest.main()
