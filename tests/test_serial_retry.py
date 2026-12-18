import struct
import unittest
from unittest.mock import patch

from r3pcomms._r3pcomms import R3PComms


REQUEST = "de2d00000000ffff220201016602"


def response(sequence):
    data = (
        struct.pack("<HH", 0x03AA, 0)
        + b"\x39\x2f"
        + struct.pack("<I", sequence)
        + b"\0" * 8
    )
    return data + struct.pack("<H", R3PComms.crc16(data))


class FakeSerial:
    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.writes = []

    def write(self, data):
        self.writes.append(data)
        return len(data)

    def read(self, size):
        chunk = next(self.chunks)
        if len(chunk) > size:
            raise AssertionError("Unexpected read size")
        return chunk


def chunks_for(sequence):
    frame = response(sequence)
    return [frame[:4], frame[4:-2], frame[-2:]]


class SerialRetryTests(unittest.TestCase):
    def comms(self, chunks):
        comms = R3PComms()
        comms.s = FakeSerial(chunks)
        return comms

    def test_freebsd_retries_empty_header_once(self):
        comms = self.comms([b"", *chunks_for(1)])
        with patch("r3pcomms._r3pcomms.sys.platform", "freebsd14"):
            result = comms.query(REQUEST, retry_on_no_response=True)
        self.assertEqual(result, response(1)[:-2])
        self.assertEqual(len(comms.s.writes), 2)
        self.assertEqual(
            [R3PComms.get_sequencenum(w) for w in comms.s.writes], [0, 1]
        )

    def test_read_only_methods_enable_retry(self):
        for method in ("get_serial", "ser_get"):
            with self.subTest(method=method):
                comms = self.comms([b"", *chunks_for(1)])
                with patch("r3pcomms._r3pcomms.sys.platform", "freebsd14"):
                    getattr(comms, method)()
                self.assertEqual(len(comms.s.writes), 2)

    def test_successful_request_is_not_retried(self):
        comms = self.comms(chunks_for(0))
        with patch("r3pcomms._r3pcomms.sys.platform", "freebsd14"):
            result = comms.query(REQUEST, retry_on_no_response=True)
        self.assertEqual(result, response(0)[:-2])
        self.assertEqual(len(comms.s.writes), 1)

    def test_retry_rejects_late_response(self):
        comms = self.comms([b"", *chunks_for(0)])
        with patch("r3pcomms._r3pcomms.sys.platform", "freebsd14"):
            with self.assertRaisesRegex(RuntimeError, "sequence"):
                comms.query(REQUEST, retry_on_no_response=True)
        self.assertEqual(len(comms.s.writes), 2)

    def test_incomplete_frame_is_not_retried(self):
        frame = response(0)
        for chunks in (
            [b"\xaa"],
            [frame[:4], b"\x39"],
            [frame[:4], frame[4:-2], b"\x00"],
            [b"", b""],
        ):
            with self.subTest(chunks=chunks):
                comms = self.comms(chunks)
                with patch("r3pcomms._r3pcomms.sys.platform", "freebsd14"):
                    with self.assertRaises(TimeoutError):
                        comms.query(REQUEST, retry_on_no_response=True)
                self.assertEqual(len(comms.s.writes), 2 if chunks == [b"", b""] else 1)

    def test_no_retry_without_opt_in_or_on_other_platforms(self):
        for platform, retry in (("freebsd14", False), ("linux", True)):
            with self.subTest(platform=platform, retry=retry):
                comms = self.comms([b""])
                with patch("r3pcomms._r3pcomms.sys.platform", platform):
                    with self.assertRaises(TimeoutError):
                        comms.query(REQUEST, retry_on_no_response=retry)
                self.assertEqual(len(comms.s.writes), 1)


if __name__ == "__main__":
    unittest.main()
