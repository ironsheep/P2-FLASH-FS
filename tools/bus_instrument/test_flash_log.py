#!/usr/bin/env python3
"""Tests of flash_log.py over two real run logs in testdata/:

  rt_bus_log_tests.log               RegresssionTests/RT_bus_log_tests.spin2's three logger logs:
                                     a block program, raw_clear_bits() then raw_read_longs(), and
                                     the block programmed erased then read
  rt_bus_journal_tests_capture2.log  RegresssionTests/RT_bus_journal_tests.spin2's ring capture
                                     of raw_clear_bits() then raw_read_longs(), cut down to its
                                     session header and that capture

Each check that can fail is shown failing on a copy of the logs changed in memory.

Run:  python3 -I -m unittest            (from tools/bus_instrument)
      python3 -I tools/bus_instrument/test_flash_log.py
"""

import contextlib
import io
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import flash_log  # noqa: E402
import rec_extract  # noqa: E402

LOGGER_LOG = os.path.join(HERE, "testdata", "rt_bus_log_tests.log")
RING_LOG = os.path.join(HERE, "testdata", "rt_bus_journal_tests_capture2.log")

RE_ROW_BYTES = re.compile(r"\$[0-9A-Fa-f]{2}(?=,|\s*$)")
CTL_RECORDS_BYTE = (flash_log.META_NOTE_LONGS + flash_log.CTL_RECORDS) * 4
CTL_LAYOUT_TAG_BYTE = (flash_log.META_NOTE_LONGS + flash_log.CTL_LAYOUT) * 4 + 3


def load(path):
    with open(path, "r", errors="replace") as handle:
        return handle.readlines()


def block_rows(lines, seq, heading):
    """Index of the heading line of block `heading` of log `seq`, and of each of its rows."""
    start = next(i for i, line in enumerate(lines) if "LOG CAPTURE seq=%d " % seq in line)
    head = next(i for i in range(start, len(lines)) if "** %s" % heading in lines[i])
    rows = []
    for i in range(head + 1, len(lines)):
        if not rec_extract.RE_ROW.search(lines[i]):
            break
        rows.append(i)
    return head, rows


def set_byte(lines, seq, heading, offset, value):
    """A copy of the transcript with byte `offset` of block `heading` of log `seq` set to `value`."""
    lines = list(lines)
    _head, rows = block_rows(lines, seq, heading)
    row = rows[offset // 16]
    matches = list(RE_ROW_BYTES.finditer(lines[row]))
    hit = matches[offset % 16]
    lines[row] = lines[row][:hit.start()] + "$%02X" % value + lines[row][hit.end():]
    return lines


def set_field(lines, seq, line_kind, name, value):
    """A copy with `name=` of the LOG <line_kind> line of log `seq` set to `value`."""
    lines = list(lines)
    for i, line in enumerate(lines):
        if "LOG %s seq=%d " % (line_kind, seq) in line:
            lines[i] = re.sub(r"\b%s=[0-9_]+" % name, "%s=%d" % (name, value), line)
    return lines


def remove_record(lines, seq, index):
    """A copy of the transcript whose log `seq` holds one record fewer, consistently: the row is
    gone, the rows after it move up, and the reading, the heading and the control block's record
    count all say one fewer."""
    captures = flash_log.read_captures(lines)
    cap = next(c for c in captures if c.label and c.label.get("seq") == seq)
    count = cap.reading["records"] - 1
    data = bytes(cap.records.data)
    data = data[:index * 16] + data[(index + 1) * 16:]
    head, rows = block_rows(lines, seq, flash_log.HEAD_RECORDS)
    prefix = lines[head][:lines[head].index("Cog")]
    new_block = [line + "\n" for line in rec_extract.render_dump(
        "%s #$%04X_%04X" % (flash_log.HEAD_RECORDS, (count * 16) >> 16, (count * 16) & 0xFFFF),
        data, prefix=prefix)]
    lines = lines[:head] + new_block + lines[rows[-1] + 1:]
    lines = set_field(lines, seq, "READING", "records", count)
    return set_byte(lines, seq, flash_log.HEAD_META, CTL_RECORDS_BYTE, count)


def synthetic_log(records_word=0, reads=0, polls=0, ids=0, runts=0):
    """A one-log transcript with no record, its counters as given, its notes and control block
    taken from the real log 2."""
    cap = next(c for c in flash_log.read_captures(load(LOGGER_LOG)) if c.label.get("seq") == 2)
    meta = bytearray(cap.meta.data)
    for index, value in ((flash_log.CTL_RECORDS, records_word), (flash_log.CTL_RUNTS, runts),
                         (flash_log.CTL_FL_READS, reads), (flash_log.CTL_FL_POLLS, polls),
                         (flash_log.CTL_FL_IDS, ids)):
        lo = (flash_log.META_NOTE_LONGS + index) * 4
        meta[lo:lo + 4] = value.to_bytes(4, "little")
    prefix = "[2026-01-01T00:00:00.000] "
    lines = [prefix + "Cog0  LOG CAPTURE seq=1 clk=320_000_000 proto=FLASH rx=57 data=59 clkpad=60 "
                      "cs=61 rxmiso=-1 depth=2_048",
             prefix + "Cog0  LOG READING seq=1 records=%d overflow=0 runts=%d losts=0 stage=10 done=1 "
                      "frozen_by=caller epoch=0" % (records_word, runts),
             prefix + "Cog0  LOG COUNTS seq=1 reads=%d polls=%d ids=%d" % (reads, polls, ids)]
    lines += rec_extract.render_dump("%s #$0000_0094" % flash_log.HEAD_META, bytes(meta), prefix=prefix)
    lines += rec_extract.render_dump("%s #$0000_0000" % flash_log.HEAD_RECORDS, b"", prefix=prefix)
    return [line + "\n" for line in lines]


class TestFold(unittest.TestCase):

    def test_known_folds(self):
        self.assertEqual(flash_log.fold_of(bytes(range(256))), 0x0D00)
        self.assertEqual(flash_log.fold_of(b"\xff" * 256), 0x8003)
        self.assertEqual(flash_log.fold_of(b"\xfe"), 0x00FE)

    def test_a_changed_byte_changes_the_fold(self):
        page = bytearray(range(256))
        page[100] ^= 0x01
        self.assertNotEqual(flash_log.fold_of(bytes(page)), 0x0D00)


class TestDecodeRealLog(unittest.TestCase):

    def setUp(self):
        self.results = [flash_log.decode_capture(cap) for cap in flash_log.read_captures(load(LOGGER_LOG))]

    def test_three_logs_records_and_counters(self):
        self.assertEqual([r["label"]["seq"] for r in self.results], [1, 2, 3])
        self.assertEqual([len(r["records"]) for r in self.results], [34, 2, 34])
        self.assertEqual([r["figures"]["reads"] for r in self.results], [0, 1, 1])
        self.assertEqual([r["figures"]["polls"] for r in self.results], [6_904, 4, 6_380])
        self.assertEqual([r["figures"]["ids"] for r in self.results], [0, 0, 0])
        for result in self.results:
            self.assertEqual(result["problems"], [])
            self.assertEqual(result["holes"], 0)

    def test_the_page_program_folds(self):
        def program_folds(result):
            return [r.fold for r in result["records"] if r.op == flash_log.OP_PROGRAM]
        self.assertEqual(program_folds(self.results[0]), [0x0D00] * 16)
        self.assertEqual(program_folds(self.results[2]), [0x8003] * 16)
        self.assertEqual(program_folds(self.results[1]), [0x00FE])

    def test_block_programs_are_in_order(self):
        for result in (self.results[0], self.results[2]):
            records = result["records"]
            self.assertEqual(records[1].key(), (flash_log.OP_ERASE, 0xFFF000, 0, 0))
            programs = [r.address for r in records if r.op == flash_log.OP_PROGRAM]
            self.assertEqual(programs, [0xFFF000 + 0x100 * page for page in range(16)])
            self.assertEqual([r.op for r in records[0::2]], [flash_log.OP_WREN] * 17)
            self.assertEqual(flash_log.block_of(records[1].address), 3967)

    def test_decode_exit_clean(self):
        rc, out = flash_log.decode_lines(load(LOGGER_LOG))
        self.assertEqual(rc, 0)
        self.assertEqual(sum(1 for line in out if line == "CLEAN"), 3)


class TestDecodeFailures(unittest.TestCase):

    def test_flagged_record_is_not_clean(self):
        lines = set_byte(load(LOGGER_LOG), 2, flash_log.HEAD_RECORDS, 16 + 5, flash_log.F_UNKNOWN)
        rc, out = flash_log.decode_lines(lines)
        self.assertEqual(rc, 1)
        self.assertTrue(any("flagged record(s): #1" in line for line in out), out)

    def test_lost_record_is_not_clean(self):
        lines = set_byte(load(LOGGER_LOG), 2, flash_log.HEAD_RECORDS, 16 + 7, 0x31)
        rc, out = flash_log.decode_lines(lines)
        self.assertEqual(rc, 1)
        self.assertTrue(any("LOST records=1" in line for line in out), out)

    def test_another_layout_is_refused(self):
        lines = set_byte(load(LOGGER_LOG), 2, flash_log.HEAD_META, CTL_LAYOUT_TAG_BYTE, 0xB2)
        rc, out = flash_log.decode_lines(lines)
        self.assertEqual(rc, 2)
        self.assertTrue(any("REFUSED" in line and "$B2" in line for line in out), out)

    def test_counters_that_disagree_are_not_clean(self):
        lines = set_field(load(LOGGER_LOG), 2, "COUNTS", "polls", 5)
        rc, out = flash_log.decode_lines(lines)
        self.assertEqual(rc, 1)
        self.assertTrue(any("polls: the printed line says 5, the control block 4" in line for line in out), out)


class TestEmptyLog(unittest.TestCase):

    def test_empty_log_with_no_counter_is_no_traffic(self):
        rc, out = flash_log.decode_lines(synthetic_log())
        self.assertEqual(rc, 1)
        self.assertTrue(any("NO TRAFFIC SEEN" in line for line in out), out)

    def test_empty_log_with_polls_is_clean(self):
        rc, out = flash_log.decode_lines(synthetic_log(polls=3))
        self.assertEqual(rc, 0, out)
        self.assertIn("CLEAN", out)

    def test_empty_log_with_a_read_is_clean(self):
        rc, out = flash_log.decode_lines(synthetic_log(reads=1))
        self.assertEqual(rc, 0, out)


class TestCompare(unittest.TestCase):

    def setUp(self):
        self.ring = load(RING_LOG)
        self.log = load(LOGGER_LOG)

    def compare(self, log_lines=None, ring_lines=None):
        return flash_log.compare_lines(ring_lines or self.ring, log_lines or self.log)

    def assertDiffers(self, rc, out, text):
        self.assertEqual(rc, 1, out)
        self.assertIn("DIFFER", out)
        self.assertTrue(any(text in line for line in out), "%r not in %r" % (text, out))

    def test_real_logs_agree(self):
        rc, out = self.compare()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out[-1], "AGREE")
        self.assertTrue(any("$02 PAGE_PROGRAM addr=$FFF0FF x1 fold=$00FE  agree" in line for line in out), out)
        self.assertTrue(any("polls: 4  agree" in line for line in out), out)

    def test_ring_reads_as_expected(self):
        kept, counts, _notes = flash_log.ring_commands(self.ring, 2)
        self.assertEqual(kept, [(flash_log.OP_WREN, 0, 0, 0), (flash_log.OP_PROGRAM, 0xFFF0FF, 1, 0x00FE)])
        self.assertEqual(counts, {"reads": 1, "polls": 4, "ids": 0})

    def test_changed_fold_differs(self):
        rc, out = self.compare(set_byte(self.log, 2, flash_log.HEAD_RECORDS, 16 + 14, 0xFF))
        self.assertDiffers(rc, out, "command 1: the ring holds $02 PAGE_PROGRAM addr=$FFF0FF x1 fold=$00FE, "
                                    "the logger's log $02 PAGE_PROGRAM addr=$FFF0FF x1 fold=$00FF (fold differ)")

    def test_changed_address_differs(self):
        rc, out = self.compare(set_byte(self.log, 2, flash_log.HEAD_RECORDS, 16 + 8, 0xFE))
        self.assertDiffers(rc, out, "(address differ)")

    def test_changed_count_differs(self):
        rc, out = self.compare(set_byte(self.log, 2, flash_log.HEAD_RECORDS, 16 + 12, 0x02))
        self.assertDiffers(rc, out, "(byte count differ)")

    def test_removed_record_differs(self):
        lines = remove_record(self.log, 2, 0)
        result = flash_log.decode_capture(flash_log.read_captures(lines)[1])
        self.assertEqual(result["problems"], [])           # the copy is a consistent log of one record
        rc, out = self.compare(lines)
        self.assertDiffers(rc, out, "the ring holds 2 kept command(s), the logger's log 1")
        self.assertDiffers(rc, out, "command 1: only the ring holds $02 PAGE_PROGRAM addr=$FFF0FF x1 fold=$00FE")

    def test_removed_last_record_differs(self):
        rc, out = self.compare(remove_record(self.log, 2, 1))
        self.assertDiffers(rc, out, "command 1: only the ring holds $02 PAGE_PROGRAM")

    def test_lost_row_differs(self):
        _head, rows = block_rows(self.log, 2, flash_log.HEAD_RECORDS)
        lines = self.log[:rows[1]] + self.log[rows[1] + 1:]
        rc, out = self.compare(lines)
        self.assertDiffers(rc, out, "1 record(s) missing")

    def test_poll_count_differs(self):
        lines = set_field(self.log, 2, "COUNTS", "polls", 5)
        lines = set_byte(lines, 2, flash_log.HEAD_META, (flash_log.META_NOTE_LONGS + flash_log.CTL_FL_POLLS) * 4, 5)
        rc, out = self.compare(lines)
        self.assertDiffers(rc, out, "polls: the ring holds 4, the logger's log 5")

    def test_read_count_differs(self):
        lines = set_field(self.log, 2, "COUNTS", "reads", 0)
        lines = set_byte(lines, 2, flash_log.HEAD_META, (flash_log.META_NOTE_LONGS + flash_log.CTL_FL_READS) * 4, 0)
        rc, out = self.compare(lines)
        self.assertDiffers(rc, out, "reads: the ring holds 1, the logger's log 0")

    def test_other_log_differs(self):
        rc, out = flash_log.compare_lines(self.ring, self.log, ring_seq=2, log_seq=1)
        self.assertDiffers(rc, out, "the ring holds 2 kept command(s), the logger's log 34")

    def test_wrapped_ring_is_refused(self):
        ring = [re.sub(r"wrapped=0", "wrapped=1", line) if "REC READING seq=2" in line else line
                for line in self.ring]
        rc, out = self.compare(ring_lines=ring)
        self.assertEqual(rc, 2, out)
        self.assertTrue(any("wrapped" in line for line in out), out)

    def test_missing_capture_is_refused(self):
        rc, out = flash_log.compare_lines(self.ring, self.log, ring_seq=1, log_seq=2)
        self.assertEqual(rc, 2, out)


class TestMain(unittest.TestCase):

    def run_main(self, argv):
        with contextlib.redirect_stdout(io.StringIO()) as sink:
            rc = flash_log.main(argv)
        return rc, sink.getvalue()

    def test_decode_exit_zero(self):
        rc, text = self.run_main([LOGGER_LOG])
        self.assertEqual(rc, 0, text)

    def test_compare_exit_zero(self):
        rc, text = self.run_main(["--compare", RING_LOG, LOGGER_LOG])
        self.assertEqual(rc, 0, text)
        self.assertIn("AGREE", text)

    def test_compare_other_log_exit_one(self):
        rc, text = self.run_main(["--compare", RING_LOG, LOGGER_LOG, "--log-seq", "3"])
        self.assertEqual(rc, 1, text)


if __name__ == "__main__":
    unittest.main()
