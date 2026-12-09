"""Test guard — jalankan dari root downloader-core:
    python -m unittest tests.test_guard -v
"""

from __future__ import annotations

import errno
import unittest

from core.guard import (
    ContentRangeError,
    is_fatal_errno,
    is_permanent_failure,
    validate_content_range,
)


class TestValidateContentRange(unittest.TestCase):
    def test_valid_exact(self):
        self.assertEqual(validate_content_range("bytes 1-499/500", 1, 499), (1, 499, 500))

    def test_valid_bytes_input(self):
        self.assertEqual(validate_content_range(b"bytes 0-0/1024", 0, 0), (0, 0, 1024))

    def test_valid_unknown_total(self):
        first, last, total = validate_content_range("bytes 1-499/*", 1, 499)
        self.assertEqual((first, last, total), (1, 499, None))

    def test_mismatched_first(self):
        with self.assertRaises(ContentRangeError) as ctx:
            validate_content_range("bytes 2-499/500", 1, 499)
        self.assertIn("tidak cocok", ctx.exception.reason)

    def test_mismatched_last(self):
        with self.assertRaises(ContentRangeError):
            validate_content_range("bytes 1-500/500", 1, 499)

    def test_unsatisfied(self):
        with self.assertRaises(ContentRangeError) as ctx:
            validate_content_range("bytes */500", 1, 499)
        self.assertIn("unsatisfied", ctx.exception.reason)

    def test_garbage(self):
        for bad in ("", "   ", "items 1-2/3", "bytes", "bytes a-b/c", "bytes 5-1/10"):
            with self.assertRaises(ContentRangeError):
                validate_content_range(bad, 1, 499)

    def test_last_ge_total(self):
        with self.assertRaises(ContentRangeError):
            validate_content_range("bytes 1-500/500", 1, 500)


class TestPermanentFailure(unittest.TestCase):
    def test_permanent_statuses(self):
        for code in (400, 401, 403, 404, 405, 410, 451):
            self.assertTrue(is_permanent_failure(code))

    def test_retryable(self):
        for code in (200, 206, 416, 429, 500, 502, 503):
            self.assertFalse(is_permanent_failure(code))

    def test_cf_mitigated(self):
        self.assertTrue(is_permanent_failure(200, {"cf-mitigated": "challenge"}))
        self.assertTrue(is_permanent_failure(200, {"CF-Mitigated": "challenge"}))
        self.assertFalse(is_permanent_failure(200, {"cf-mitigated": "  "}))
        self.assertFalse(is_permanent_failure(200, {}))
        self.assertFalse(is_permanent_failure(200, None))


class TestFatalErrno(unittest.TestCase):
    def test_fatal(self):
        for code in (errno.ENOSPC, errno.EROFS, errno.EIO):
            self.assertTrue(is_fatal_errno(OSError(code, "x")))

    def test_not_fatal(self):
        for code in (errno.ECONNRESET, errno.ETIMEDOUT, errno.EACCES, None):
            self.assertFalse(is_fatal_errno(OSError(code or 0, "x")))


if __name__ == "__main__":
    unittest.main()
