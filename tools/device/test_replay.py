"""Run via replay.sh. All fixtures are fictional, including the stage names on wire."""

import os
import subprocess
import unittest

from ramlog import STAGES, chronological, observed

RUN = b"00000002"
UEFI = b"\nD0 00000002 1 UEFI\n"
DARWIN = b"\nD0 00000002 2 DarwinBoot\n"
XNU = b"\nD0 00000002 3 XNU\n"
FULL = UEFI + DARWIN + XNU
OLD = FULL.replace(RUN, b"00000001")


def snapshot(trace, flags="00", *, before_init=False):
    args = [os.environ["D0_WRITER"] + "-" + flags]
    if before_init:
        args.append("--before-init")
    return subprocess.run(args, input=trace, capture_output=True,
                          check=True, timeout=5).stdout


class Replay(unittest.TestCase):
    def test_disabled_writer_preserves_buffer(self):
        # Empty input still runs SerialPortInitialize. Write reports the byte
        # count even when disabled, so compare all bytes, not the return code.
        initial = b"\xa5" + bytes(139)
        for trace, early in ((b"", False), (FULL * 5, False), (FULL, True)):
            self.assertNotEqual(snapshot(trace, before_init=early), initial)
            for flags in ("01", "10", "11"):
                with self.subTest(flags=flags, length=len(trace), early=early):
                    self.assertEqual(snapshot(trace, flags, before_init=early), initial)

    def test_ring_boundaries(self):
        for length in (0, 1, 127, 128, 129, 255, 256, 257, 513):
            with self.subTest(length=length):
                data = bytes(i % 251 for i in range(length))
                self.assertEqual(chronological(snapshot(data)), data[-128:])

    def test_no_signal(self):
        self.assertEqual(observed(snapshot(b"unrelated debug text"), RUN), ())

    def test_old_success_cannot_complete_new_attempt(self):
        self.assertEqual(observed(snapshot(OLD), RUN), ())
        self.assertEqual(observed(snapshot(OLD + UEFI + DARWIN), RUN), STAGES[:2])

    def test_complete_across_wrap(self):
        self.assertEqual(observed(snapshot(b"x" * 240 + FULL), RUN), STAGES)

    def test_every_truncated_tail(self):
        for end in range(len(FULL) + 1):
            count = sum(end >= n for n in (len(UEFI), len(UEFI + DARWIN), len(FULL)))
            self.assertEqual(observed(snapshot(FULL[:end]), RUN), STAGES[:count])

    def test_repeated_delivery(self):
        for trace in (UEFI * 2 + DARWIN + XNU, UEFI + DARWIN * 2 + XNU, FULL + XNU):
            self.assertEqual(observed(snapshot(trace), RUN), STAGES)

    def test_attempt_id_required(self):
        for attempt in (b"", b"2", b"0000000g"):
            with self.assertRaises(ValueError):
                observed(snapshot(FULL), attempt)

    def test_reject_discontinuous_or_ambiguous(self):
        for trace in (UEFI + XNU, XNU, DARWIN + UEFI, UEFI + OLD + DARWIN,
                      FULL + UEFI, UEFI + DARWIN.replace(b" 2 ", b" 3 "),
                      FULL + b"x" * 70, UEFI + b"\nD0 invalid\n"):
            with self.subTest(trace=trace):
                with self.assertRaises(ValueError):
                    observed(snapshot(trace), RUN)

    def test_reject_corrupt_header(self):
        good = snapshot(FULL)
        for offset in (0, 4, 8):
            with self.assertRaises(ValueError):
                chronological(good[:offset] + b"\xff" * 4 + good[offset + 4:])
        with self.assertRaises(ValueError):
            chronological(good[:12])
        with self.assertRaises(ValueError):
            chronological(good[:4] + bytes(4) + good[8:])


if __name__ == "__main__":
    unittest.main()
