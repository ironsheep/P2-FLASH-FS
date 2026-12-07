#!/usr/bin/env python3
"""Decode the bus instrument's flash logger from a run log: one line per record, and compare a
logger log with a ring-recorder capture of the same calls.

WHAT THIS READS
---------------
A program built with the instrument's logger on the flash's bus (BUS_LOGGER and BUS_LOG_FLASH,
RegresssionTests/RT_bus_log_tests.spin2) prints each log, once it is finished, as:

    LOG CAPTURE seq=<n> clk=<clkfreq> proto=FLASH rx=.. data=.. clkpad=.. cs=.. rxmiso=.. depth=..
                <the caller's words>
    LOG READING seq=<n> records=<n> overflow=<n> runts=<n> losts=<n> stage=<n> done=<0|1>
                frozen_by=<caller|watcher|end|none> epoch=<n>
    LOG COUNTS seq=<n> reads=<n> polls=<n> ids=<n>
    ** LOG META #$len:        the 16 notes and the 21-long control block, 16 bytes a row
    ** LOG RECORDS #$len:     records * 16 bytes, 16 bytes a row

The rows are the format the instrument prints and rec_extract.parse_dumps reads. Everything that
depends on the printed form is in read_captures(); the rest of the tool sees a Capture.

THE RECORD (four little-endian longs)
-------------------------------------
    long 0         CT[31:0] at the transaction's opcode (TIME: the CT of the record after it)
    long 1  31:28  type: 1 CMD, 2 NOTE, 3 LOST, 4 TIME
            27:24  end: 1 CS_RISE (the next fall of CS closed it, or CS was high at the
                   freeze), 5 FREEZE (CS was still low at the freeze)
            23:16  the address bytes received, 0..3
            15:8   flags: 1 UNKNOWN (none of the six opcodes), 2 SHORT (fewer bytes than the
                   opcode needs), 4 EXTRA (more than it takes); a SHORT or EXTRA one is LOST
            7:0    the opcode
    long 2         CMD and LOST: the address bytes received, the first in [23:16] of a whole
                   address. NOTE: the tag. TIME: the epoch of the records that follow it
    long 3  31:16  the fold of a page program's data bytes (0 for every other opcode)
            15:0   the bytes after the address, saturating at $FFFF

The fold: a 32-bit f, from 0, takes f := (f ROL 1) + byte for each data byte, and the fold is
((f >> 16) XOR f) in 16 bits. Kept as records: write enable ($06), sector erase ($20), page
program ($02) and any opcode that is none of the six. Counted and not kept: read ($03, reads),
read status ($05, polls) and read unique ID ($4B, ids).

THE CONTROL BLOCK
-----------------
LOG META is the 16 notes (note 0 the LOG1 magic, note 4 LOG_PROTOCOL, note 14 the bytes of a
record) then the control block's 21 longs: 12 records, 13 overflow, 14 runts, 15 losts, 16 the
epoch, 17 the layout word ([31:24] the tag $F1 of the flash decoder, [23:16] LOG_PROTOCOL 2,
[15:0] the bytes of a record), 18 reads, 19 polls, 20 ids. A log whose layout word is another
is refused.

WHAT IT REPORTS
---------------
Each log: its records, one line each, with the file-system block of each address (the flash
address over 4,096, less the first block $080), then its counters and a verdict. A log is clean
when it was finished, every record row arrived, nothing overflowed, it holds no LOST record and
no flagged one, and the transcript's two copies of the counters agree. A log with no record is
clean only when its counters show the decoder saw the bus (a read, a poll, an ID read or a runt):
otherwise it says NO TRAFFIC SEEN, the mark of a receiver on the wrong pin.

COMPARE
-------
--compare RING_LOG decodes one capture of a ring-recorder log of the flash's bus (flash_lanes.py
reads its transactions from the samples) and one log of the logger log, chosen by their seq
(both 2 by default: raw_clear_bits() then raw_read_longs(), which both hold whole), and checks
that the commands the logger keeps, in order, agree with the ring's: opcode, address, byte count
and the fold of the DI bytes; and that the ring's $03, $05 and $4B transactions number the
logger's reads, polls and ids. The two are separate runs of the same calls, so the poll counts
agree only where the flash's waits did. A ring capture that wrapped (its REC READING line says
wrapped=1), or with a segment not read, or a transaction cut part-way through a byte or still
open at the segment's end, is refused.

Run:  python3 -I tools/bus_instrument/flash_log.py <logger log>
      python3 -I tools/bus_instrument/flash_log.py --compare <ring log> <logger log>
            [--ring-seq N] [--log-seq N]

Exit: 0 clean, or the two agree | 1 a log not clean, or a difference | 2 refused
"""

import argparse
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import flash_lanes  # noqa: E402
import rec_extract  # noqa: E402

HEAD_META = "LOG META"
HEAD_RECORDS = "LOG RECORDS"
LOG_MAGIC = 0x3147_4F4C                         # "LOG1" in hub byte order
RECORD_BYTES = 16
META_NOTE_LONGS = 16
META_CTL_LONGS = 21
NOTE_MAGIC = 0
CTL_RECORDS, CTL_OVERFLOW, CTL_RUNTS, CTL_LOSTS = 12, 13, 14, 15
CTL_LAYOUT = 17
CTL_FL_READS, CTL_FL_POLLS, CTL_FL_IDS = 18, 19, 20
LAYOUT_TAG = 0xF1
PROTOCOL_FLASH = 2

T_CMD, T_NOTE, T_LOST, T_TIME = 1, 2, 3, 4
TYPE_NAMES = {T_CMD: "CMD", T_NOTE: "NOTE", T_LOST: "LOST", T_TIME: "TIME"}
END_CS_RISE, END_FREEZE = 1, 5
END_NAMES = {END_CS_RISE: "CS_RISE", END_FREEZE: "FREEZE"}
F_UNKNOWN, F_SHORT, F_EXTRA = 1, 2, 4
FLAG_WORDS = ((F_UNKNOWN, "unknown-opcode"), (F_SHORT, "short"), (F_EXTRA, "extra"))

OP_PROGRAM, OP_READ, OP_STATUS, OP_WREN, OP_ERASE, OP_UID = 0x02, 0x03, 0x05, 0x06, 0x20, 0x4B
OP_NAMES = {OP_PROGRAM: "PAGE_PROGRAM", OP_READ: "READ", OP_STATUS: "READ_STATUS",
            OP_WREN: "WRITE_ENABLE", OP_ERASE: "SECTOR_ERASE", OP_UID: "UNIQUE_ID"}
NO_ADDRESS_OPS = (OP_STATUS, OP_WREN)           # every other opcode, an unknown one too, takes an address
COUNTED = {OP_READ: "reads", OP_STATUS: "polls", OP_UID: "ids"}   # counted, not kept
ADDRESS_BYTES = 3
COUNTER_NAMES = ("reads", "polls", "ids")

BLOCK_BYTES = 4096
FIRST_BLOCK = 0x080                             # the file system's first block on the flash


class LogError(Exception):
    """The transcript cannot be read as a flash logger log, or a capture cannot be compared."""


# --------------------------------------------------------------------------------------
# The fold
# --------------------------------------------------------------------------------------

def fold_of(data):
    """The logger's fold of a page program's data bytes."""
    f = 0
    for byte in data:
        f = ((((f << 1) | (f >> 31)) & 0xFFFF_FFFF) + byte) & 0xFFFF_FFFF
    return ((f >> 16) ^ f) & 0xFFFF


# --------------------------------------------------------------------------------------
# The printed form (everything that depends on the instrument's text is here)
# --------------------------------------------------------------------------------------

RE_CAPTURE = re.compile(r"Cog(?P<cog>\d)\s+LOG CAPTURE\s+(?P<fields>.*?)\s*$")
RE_READING = re.compile(r"Cog(?P<cog>\d)\s+LOG READING\s+(?P<fields>.*?)\s*$")
RE_COUNTS = re.compile(r"Cog(?P<cog>\d)\s+LOG COUNTS\s+(?P<fields>.*?)\s*$")
RE_REC_READING = re.compile(r"Cog(?P<cog>\d)\s+REC READING\s+(?P<fields>.*?)\s*$")    # a ring capture's reading


class Capture(object):
    """One log as printed: its label, reading and counts fields (each a dict or None) and its
    two dump blocks (rec_extract.Dump or None)."""

    def __init__(self, label):
        self.label = label
        self.reading = None
        self.counts = None
        self.lines = []
        self.meta = None
        self.records = None


def read_captures(lines):
    """[Capture] for every log in a transcript. The LOG READING and LOG COUNTS lines and the two
    blocks that follow a LOG CAPTURE line belong to it. Lines before the first label belong to
    no log; a transcript with no label is one log whose label is None."""
    captures = []
    current = None
    for raw in lines:
        match = RE_CAPTURE.search(raw)
        if match:
            current = Capture(rec_extract.parse_label(match.group("fields")))
            captures.append(current)
            continue
        if current is None:
            current = Capture(None)
            captures.append(current)
        current.lines.append(raw)
    if len(captures) > 1 and captures[0].label is None:
        captures.pop(0)
    for cap in captures:
        for raw in cap.lines:
            match = RE_READING.search(raw)
            if match:
                cap.reading = rec_extract.parse_label(match.group("fields"))
            match = RE_COUNTS.search(raw)
            if match:
                cap.counts = rec_extract.parse_label(match.group("fields"))
        dumps = rec_extract.parse_dumps(cap.lines)
        cap.meta = dumps.get(HEAD_META)
        cap.records = dumps.get(HEAD_RECORDS)
    return captures


# --------------------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------------------

class Record(object):
    """One 16-byte record, decoded. `missing` is true for a record whose rows never arrived."""

    def __init__(self, index, raw=None):
        self.index = index
        self.missing = raw is None
        self.type = 0
        self.epoch = 0
        if raw is None:
            return
        self.l0, self.l1, self.l2, self.l3 = struct.unpack("<4I", bytes(raw))
        self.ct = self.l0
        self.abs_ct = self.l0
        self.type = self.l1 >> 28
        self.end = (self.l1 >> 24) & 0xF
        self.addr_bytes = (self.l1 >> 16) & 0xFF
        self.flags = (self.l1 >> 8) & 0xFF
        self.op = self.l1 & 0xFF
        self.address = self.l2
        self.fold = self.l3 >> 16
        self.count = self.l3 & 0xFFFF

    def is_command(self):
        """A record of a kept transaction: CMD or LOST."""
        return not self.missing and self.type in (T_CMD, T_LOST)

    def key(self):
        """What a compare checks: (opcode, address, byte count, fold)."""
        return (self.op, self.address, self.count, self.fold)


def meta_long(capture, index):
    """Long `index` of the LOG META block, or None when those bytes did not arrive."""
    meta = capture.meta
    lo = index * 4
    if meta is None or len(meta.data) < lo + 4 or not meta.all_known(lo, lo + 4):
        return None
    return struct.unpack_from("<I", bytes(meta.data), lo)[0]


def ctl_long(capture, index):
    return meta_long(capture, META_NOTE_LONGS + index)


def check_layout(capture):
    """Refuse a log that is not the flash decoder's: the LOG1 magic and the layout word."""
    magic = meta_long(capture, NOTE_MAGIC)
    if magic is not None and magic != LOG_MAGIC:
        raise LogError("LOG META's long 0 is $%08X, not the LOG1 magic $%08X" % (magic, LOG_MAGIC))
    layout = ctl_long(capture, CTL_LAYOUT)
    if layout is None:
        raise LogError("LOG META's layout word (control block long %d) did not arrive" % CTL_LAYOUT)
    if layout >> 24 != LAYOUT_TAG:
        raise LogError("LOG META's layout word is $%08X: its tag is $%02X, not the flash decoder's $%02X"
                       % (layout, layout >> 24, LAYOUT_TAG))
    if (layout >> 16) & 0xFF != PROTOCOL_FLASH:
        raise LogError("LOG META's protocol is %d, not %d (FLASH)" % ((layout >> 16) & 0xFF, PROTOCOL_FLASH))
    if layout & 0xFFFF != RECORD_BYTES:
        raise LogError("LOG META's record is %d bytes, not %d" % (layout & 0xFFFF, RECORD_BYTES))


def numbers(fields, name):
    value = (fields or {}).get(name)
    return value if isinstance(value, int) else None


def decode_capture(capture):
    """Everything one log yields, as a dict: records, counters, problems and verdict. Raises
    LogError when the log is refused."""
    check_layout(capture)
    problems = []
    reading = capture.reading or {}
    # each counter as the printed line says, checked against the control block's copy
    figures = {}
    for name, fields, index in (("records", reading, CTL_RECORDS), ("overflow", reading, CTL_OVERFLOW),
                                ("runts", reading, CTL_RUNTS), ("losts", reading, CTL_LOSTS),
                                ("reads", capture.counts, CTL_FL_READS), ("polls", capture.counts, CTL_FL_POLLS),
                                ("ids", capture.counts, CTL_FL_IDS)):
        printed = numbers(fields, name)
        stored = ctl_long(capture, index)
        if printed is not None and stored is not None and printed != stored:
            problems.append("%s: the printed line says %d, the control block %d" % (name, printed, stored))
        figures[name] = printed if printed is not None else stored
    for name in ("records",) + COUNTER_NAMES:
        if figures[name] is None:
            raise LogError("the log's %s count is neither printed nor in LOG META" % name)
    if numbers(reading, "done") != 1:
        problems.append("the log was not finished (done=%s)" % reading.get("done"))

    count = figures["records"]
    dump = capture.records
    records = []
    holes = 0
    if count and dump is None:
        raise LogError("the log says %d records but there is no '** %s:' block" % (count, HEAD_RECORDS))
    if dump is not None:
        if dump.declared is not None and dump.declared != count * RECORD_BYTES:
            problems.append("'** %s' declares %d bytes for %d records" % (HEAD_RECORDS, dump.declared, count))
        dump.finish(count * RECORD_BYTES)
        for i in range(count):
            lo = i * RECORD_BYTES
            if dump.all_known(lo, lo + RECORD_BYTES):
                records.append(Record(i, dump.data[lo:lo + RECORD_BYTES]))
            else:
                records.append(Record(i))
                holes += 1
    epoch = 0
    for rec in records:
        if rec.missing:
            continue
        if rec.type == T_TIME:
            epoch = rec.l2
        rec.epoch = epoch
        rec.abs_ct = (epoch << 32) | rec.ct

    if holes:
        problems.append("%d record(s) missing: their rows did not arrive" % holes)
    if figures["overflow"]:
        problems.append("overflow=%d: records decoded after the memory was full were not written" % figures["overflow"])
    lost_seen = sum(1 for r in records if not r.missing and r.type == T_LOST)
    if figures["losts"] or lost_seen:
        problems.append("losts=%d, LOST records=%d" % (figures["losts"] or 0, lost_seen))
    flagged = [r.index for r in records if not r.missing and r.type == T_CMD and r.flags]
    if flagged:
        problems.append("flagged record(s): %s" % ", ".join("#%d" % i for i in flagged))
    no_traffic = (count == 0 and not figures["runts"]
                  and not any(figures[name] for name in COUNTER_NAMES))
    if no_traffic:
        problems.append("NO TRAFFIC SEEN: no record, and no read, poll, ID read or runt counted: "
                        "check the receiver pin and the clock pad")
    return {"label": capture.label, "reading": capture.reading, "figures": figures,
            "records": records, "holes": holes, "problems": problems, "no_traffic": no_traffic}


# --------------------------------------------------------------------------------------
# One line per record
# --------------------------------------------------------------------------------------

def block_of(address):
    """The file-system block of a flash address, or None outside the file system."""
    block = address // BLOCK_BYTES - FIRST_BLOCK
    return block if block >= 0 else None


def op_text(op):
    return "$%02X %s" % (op, OP_NAMES.get(op, "UNKNOWN"))


def record_line(rec, origin, clk):
    if rec.missing:
        return "#%d MISSING (transcript rows lost)" % rec.index
    delta = rec.abs_ct - origin
    when = ("+%.6fms" % (delta * 1000.0 / clk)) if clk else ("+%dclk" % delta)
    head = "#%d t=%s " % (rec.index, when)
    if rec.type in (T_CMD, T_LOST):
        parts = ["LOST"] if rec.type == T_LOST else []
        parts.append(op_text(rec.op))
        if rec.op not in NO_ADDRESS_OPS:
            parts.append("addr=$%06X" % rec.address)
            block = block_of(rec.address)
            parts.append("block=%s" % (block if block is not None else "below-fs"))
            if rec.addr_bytes != ADDRESS_BYTES:
                parts.append("addr-bytes=%d" % rec.addr_bytes)
        if rec.count or rec.op == OP_PROGRAM:
            parts.append("x%d" % rec.count)
        if rec.op == OP_PROGRAM:
            parts.append("fold=$%04X" % rec.fold)
        elif rec.fold:
            parts.append("fold=$%04X?" % rec.fold)
        if rec.end != END_CS_RISE:
            parts.append("end=%s" % END_NAMES.get(rec.end, str(rec.end)))
        parts.extend(word for bit, word in FLAG_WORDS if rec.flags & bit)
        return head + " ".join(parts)
    if rec.type == T_TIME:
        return head + "TIME epoch=%d" % rec.l2
    if rec.type == T_NOTE:
        return head + "NOTE tag=%d" % rec.l2
    return head + "UNKNOWN type=%d long1=$%08X long2=$%08X long3=$%08X" % (rec.type, rec.l1, rec.l2, rec.l3)


def report_lines(result):
    lines = []
    if result["label"] is not None:
        lines.append("=== log %s" % " ".join("%s=%s" % kv for kv in result["label"].items()))
    clk = numbers(result["label"], "clk")
    readable = [r for r in result["records"] if not r.missing]
    origin = readable[0].abs_ct if readable else 0
    lines.extend(record_line(r, origin, clk) for r in result["records"])
    if not result["records"]:
        lines.append("(no records)")
    figures = result["figures"]
    lines.append("counts: records=%d overflow=%s runts=%s losts=%s reads=%d polls=%d ids=%d"
                 % (figures["records"], figures["overflow"], figures["runts"], figures["losts"],
                    figures["reads"], figures["polls"], figures["ids"]))
    if result["problems"]:
        lines.append("NOT CLEAN")
        lines.extend("  " + text for text in result["problems"])
    else:
        lines.append("CLEAN")
    return lines


def decode_lines(lines):
    """(rc, output lines) for every log in a transcript."""
    rc = 0
    out = []
    captures = read_captures(lines)
    if not captures or all(cap.meta is None and cap.label is None for cap in captures):
        return 2, ["REFUSED: no logger log in the transcript"]
    for cap in captures:
        try:
            result = decode_capture(cap)
        except LogError as exc:
            out.append("=== log %s: REFUSED: %s" % (" ".join("%s=%s" % kv for kv in (cap.label or {}).items()), exc))
            rc = 2
            continue
        out.extend(report_lines(result))
        out.append("")
        if result["problems"] and rc == 0:
            rc = 1
    return rc, out


# --------------------------------------------------------------------------------------
# Compare with a ring capture
# --------------------------------------------------------------------------------------

def find_by_seq(items, seq, what):
    """The one item whose label's seq is `seq`."""
    found = [item for item in items if numbers(item[0], "seq") == seq]
    if len(found) != 1:
        raise LogError("the %s holds %d captures with seq=%d, not one" % (what, len(found), seq))
    return found[0]


def ring_commands(ring_lines, seq):
    """(kept, counts, notes) from ring capture `seq`: the kept transactions as (op, address,
    count, fold) in order, the counted ones by counter name, and notes on the capture."""
    _label, lines = find_by_seq(rec_extract.split_captures(ring_lines), seq, "ring log")
    for raw in lines:
        match = RE_REC_READING.search(raw)
        if match and numbers(rec_extract.parse_label(match.group("fields")), "wrapped"):
            raise LogError("ring capture seq=%d wrapped: its ring was overwritten, so it does not hold "
                           "the calls whole" % seq)
    try:
        meta, _ring, segs, _frontier = rec_extract.build(rec_extract.parse_dumps(lines))
        layout = rec_extract.layout_for(meta)
    except rec_extract.RecError as exc:
        raise LogError("ring capture seq=%d: %s" % (seq, exc))
    kept = []
    counts = dict((name, 0) for name in COUNTER_NAMES)
    notes = []
    for seg in segs:
        if seg.samples is None:
            raise LogError("ring capture seq=%d: segment %d was not read (%s)" % (seq, seg.index, seg.status))
        txns, _edges = flash_lanes.decode_segment(seg.samples, layout)
        for txn in txns:
            where = txn.fall if txn.fall is not None else -1
            if len(txn.rises) % 8:
                raise LogError("ring capture seq=%d: the transaction at sample %d holds %d rising edges, "
                               "not whole bytes" % (seq, where, len(txn.rises)))
            if txn.rise is None:
                raise LogError("ring capture seq=%d: the transaction at sample %d is still open at the "
                               "segment's end" % (seq, where))
            out = txn.bytes_of(txn.di_bits)
            if not out:
                continue                        # a fall of CS with no byte: the logger's runt
            if txn.fall is None:
                notes.append("the first transaction began before the segment; its %d byte(s) are whole" % len(out))
            op = out[0]
            addr_bytes = 0 if op in NO_ADDRESS_OPS else min(ADDRESS_BYTES, len(out) - 1)
            address = 0
            for byte in out[1:1 + addr_bytes]:
                address = (address << 8) | byte
            data = out[1 + addr_bytes:]
            if op in COUNTED:
                counts[COUNTED[op]] += 1
            else:
                fold = fold_of(data) if op == OP_PROGRAM else 0
                kept.append((op, address, min(len(data), 0xFFFF), fold))
    return kept, counts, notes


def key_text(key):
    op, address, count, fold = key
    text = op_text(op)
    if op not in NO_ADDRESS_OPS:
        text += " addr=$%06X" % address
    text += " x%d" % count
    if op == OP_PROGRAM:
        text += " fold=$%04X" % fold
    return text


def compare_lines(ring_lines, log_lines, ring_seq=2, log_seq=2):
    """(rc, output lines): 0 when the logger's log agrees with the ring capture, 1 with every
    difference named, 2 when either is refused."""
    out = ["=== compare ring capture seq=%d with logger log seq=%d" % (ring_seq, log_seq)]
    try:
        kept, ring_counts, notes = ring_commands(ring_lines, ring_seq)
        captures = [(cap.label, cap) for cap in read_captures(log_lines)]
        _label, cap = find_by_seq(captures, log_seq, "logger log")
        result = decode_capture(cap)
    except LogError as exc:
        return 2, out + ["REFUSED: %s" % exc]
    out.extend("note: " + text for text in notes)
    logged = [rec.key() for rec in result["records"] if rec.is_command()]
    differences = []
    for problem in result["problems"]:
        differences.append("the logger's log is not clean: %s" % problem)
    if len(kept) != len(logged):
        differences.append("the ring holds %d kept command(s), the logger's log %d" % (len(kept), len(logged)))
    fields = ("opcode", "address", "byte count", "fold")
    for i in range(max(len(kept), len(logged))):
        ring_key = kept[i] if i < len(kept) else None
        log_key = logged[i] if i < len(logged) else None
        if ring_key == log_key:
            out.append("  command %d: %s  agree" % (i, key_text(ring_key)))
            continue
        if ring_key is None:
            differences.append("command %d: only the logger's log holds %s" % (i, key_text(log_key)))
        elif log_key is None:
            differences.append("command %d: only the ring holds %s" % (i, key_text(ring_key)))
        else:
            which = ", ".join(name for name, a, b in zip(fields, ring_key, log_key) if a != b)
            differences.append("command %d: the ring holds %s, the logger's log %s (%s differ)"
                               % (i, key_text(ring_key), key_text(log_key), which))
    for name in COUNTER_NAMES:
        logged_count = result["figures"][name]
        if ring_counts[name] == logged_count:
            out.append("  %s: %d  agree" % (name, logged_count))
        else:
            differences.append("%s: the ring holds %d, the logger's log %d" % (name, ring_counts[name], logged_count))
    if differences:
        out.append("DIFFER")
        out.extend("  " + text for text in differences)
        return 1, out
    out.append("AGREE")
    return 0, out


# --------------------------------------------------------------------------------------
# The tool
# --------------------------------------------------------------------------------------

def read_lines(path):
    with open(path, "r", errors="replace") as handle:
        return handle.readlines()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Decode the flash logger's logs from a run log, or compare one with a ring capture.")
    parser.add_argument("transcript", help="the logger's run log")
    parser.add_argument("--compare", metavar="RING_LOG", help="a ring-recorder run log of the same calls")
    parser.add_argument("--ring-seq", type=int, default=2, help="the ring capture compared (default 2)")
    parser.add_argument("--log-seq", type=int, default=2, help="the logger log compared (default 2)")
    args = parser.parse_args(argv)
    try:
        log_lines = read_lines(args.transcript)
        ring_lines = read_lines(args.compare) if args.compare else None
    except OSError as exc:
        print("REFUSED: %s" % exc)
        return 2
    if ring_lines is None:
        rc, out = decode_lines(log_lines)
    else:
        rc, out = compare_lines(ring_lines, log_lines, args.ring_seq, args.log_seq)
    for line in out:
        print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main())
