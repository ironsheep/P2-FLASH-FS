#!/usr/bin/env python3
"""Rebuild a bus flight-recorder dump from a PNut-Term transcript, unroll it, decode it.

WHAT THIS READS
---------------
A program built with `-D BUS_INSTRUMENT` compiles isp_bus_monitor's instrument (that
file's THE INSTRUMENT section), which runs the monitor's capture cog as a flight recorder
(THE RECORDER) into its own memory and, once frozen, prints the recording through the
output method the program gave it. A program that drives the recorder itself keeps the
same notes and prints the same blocks through isp_rt_utilities.dbgMemDump(). Either way
the transcript carries up to three blocks, 16 bytes a row:

    ** REC META:   the notes, the recorder's control block, its segment table
    ** REC RING:   the ring the streamer wrote, one byte per sample, 1 sample per 2 sysclks
    ** REC HUB:    hub from $00000 up through cog 0's stack

Each row reads `$xxxx_xxxx: $hh, $hh, ...`; the long is the row's offset from its block's
start, so a lost row shows up as a jump in the offsets. This tool never repairs one: a row
that is missing is a HOLE, holes are reported, and a segment that touches a hole is not
decoded.

WHAT IT PRODUCES
----------------
1. The blocks as bytes (`-o DIR`: <stem>.meta.bin, <stem>.ring.bin, <stem>.hub.bin, and
   <stem>.rec.json describing them).
2. The ring unrolled into time-ordered segments, older segments the ring has since
   overwritten discarded, each with its start time, the gap before it and its length.
3. Each segment as a .cap (`-o DIR`: <stem>.rec.NNNN.cap) in the shape cap_decode.py reads,
   and decoded here with cap_decode into SD commands, responses and data tokens.

HOW THE RING IS UNROLLED
------------------------
A table entry is {startPtr, startCT, lastPtr, lastCT}: the ring address the segment opened
at, GETCT just after its XINIT, and the ring address and GETCT at its last edge. Every
pointer the recorder publishes is an address inside the ring (it tracks positions from
GETPTR differences, because GETPTR itself does not follow the FBLOCK wrap). The
segment's data runs from startPtr to lastPtr + margin, wrapping at the ring's end. Its true
length can exceed the ring, so the number of whole wraps is taken from the CT span (one
sample per sample_sysclks sysclks) and the pointer supplies the remainder. Positions are
then laid on one absolute axis; a byte of a segment at absolute position p survives only if
nothing was written at p + ring size afterwards, i.e. if p >= W + margin - ring size, where
W is the furthest position the streamer wrote up to from that segment's opening on.
Everything older is gone.

W is not simply where the streamer last stopped. A segment that closes on silence has run
on through the quiet period first, writing quiet / sample_sysclks bytes of idle past its
last edge (80,000 at the recorder's defaults), and the next segment opens only one margin
past that edge, inside the idle. Until the next segment has written as much as that tail,
the tail's far end is the furthest write, and it has overwritten the oldest bytes of the
ring. So for a segment W is the largest, over that segment and every later one in the
table, of where each one's streamer stopped: the newest segment's stop is published
(CTL_STOPPTR / CTL_STOPCT); an older segment's is not, and is bounded from above by its
last edge plus the tail plus one margin (furthest_writes()). The bound withholds at most
the 128-byte margin and one 64-byte block of bytes that did survive, and only when an
older segment's tail is the furthest write. The newest segment was written after every
older tail, so only its own stop counts against it. With a ring no longer than the tail,
every close on silence overwrites the whole ring: only the newest segment is returned, and
that only when the freeze closed it.

CT is the low 32 bits of the system counter and wraps every 2^32 sysclks (13.4 s at
320 MHz); every time this tool reports is modulo that.

WHICH BIT OF A SAMPLE IS WHICH SIGNAL
-------------------------------------
Bit k of a sample is pin base + k, where the base is the group of 8 pins the mode word
selects (CTL_MODE D[22:20] * 8). The lanes come from the lane-map word the instrument
writes into control long 14 (CTL_LAYOUT; isp_bus_monitor's LANE_MAP):

    bits  4:0   MISO's lane          bits 19:15  SCK's lane
    bits  9:5   MOSI's lane          bits 23:20  width code, 0: a sample is 8 pins
    bits 14:10  CS's lane            bits 31:24  the tag $A5

A word that is not 0 must be a whole, valid map: the tag, width code 0, four lanes in
0..7 and no two alike; anything else is refused. A word of 0 is a recording whose program
did not write one, as is a control block the notes end before long 14; both are read with
the two arrangements known by their base, P48 (lanes 2..5: MISO, MOSI, CS, SCK) and P56
(MOSI 0, MISO 1, CS 4, SCK 7), and any other base is refused.

SEVERAL CAPTURES IN ONE TRANSCRIPT
----------------------------------
A program that arms, freezes and dumps the recorder many times
(diagnostic-tests/SD_bus_transaction_audit.spin2) opens each capture with one label line,
and the blocks that follow it, up to the next label, are that capture's:

    REC CAPTURE seq=7 id=R1 row=R1 arm=DEFAULT clk=320_000_000 hp=7 ... rep=1 win=FULL ...

The fields are `key=value` words. A value of digits and underscores is a number (the
underscores are digit grouping); anything else is kept as text. Each capture is rebuilt,
unrolled and decoded on its own, exactly as a whole transcript is. A transcript with no
label line is one capture, read as before. Two fields change how a capture is read:
`hp`, when present, is the SPI half-period written into each segment's .cap header (it
is otherwise derived from the clock, as the driver derives it for 25 MHz); every other
field is carried into the report and the JSON unchanged.

A block heading may declare how many bytes were dumped: `** REC RING #$0001_2340:`. The
block is then REC RING, its rows are offsets from 0 as always, and only bytes below the
declared length are expected. A row missing inside that length is a hole; the bytes
past it were not dumped, are never reported as holes, and a segment that reaches them is
not decoded. The vehicle dumps only what its segments wrote this way, and a META block
with only the table entries of the segments that closed.

Run:  python3 tools/rec_extract.py transcript.log
      python3 tools/rec_extract.py transcript.log -o out/ --bytes
      python3 tools/rec_extract.py transcript.log --json
"""

import argparse
import binascii
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cap_decode  # noqa: E402
import cap_synth  # noqa: E402

HEAD_META = "REC META"
HEAD_RING = "REC RING"
HEAD_HUB = "REC HUB"

# The NOTE_* indices: the 16 longs that open REC META (isp_bus_monitor.spin2, the
# instrument's notes; a program that drives the recorder itself declares the same sixteen).
NOTE_LONGS = 16
NOTE_MAGIC, NOTE_SELF, NOTE_CTL, NOTE_SEGS, NOTE_SEG_MAX, NOTE_RING, NOTE_RING_BYTES, \
    NOTE_HUB_BYTES, NOTE_ANCHOR_DAT, NOTE_ANCHOR_STK, NOTE_CLKFREQ, NOTE_SUITE_DONE, \
    NOTE_FROZEN, NOTE_QUIET, NOTE_MARGIN, NOTE_XFRQ = range(NOTE_LONGS)
REC_MAGIC = 0x3143_4552                         # "REC1" in hub byte order

# isp_bus_monitor's CTL_* indices under BUS_RECORDER.
CTL_LONGS = 16
CTL_TRIGGER, CTL_DONE, CTL_STAGE, CTL_T0, CTL_T1 = 0, 1, 2, 3, 4
CTL_MODE, CTL_FREEZE, CTL_SEGS, CTL_STOPPTR, CTL_STOPCT = 7, 9, 10, 11, 12
CTL_LAYOUT = 14                                 # the instrument's lane-map word, or 0
SEG_LONGS = 4
STAGE_NAMES = {0: "idle (never triggered)", 1: "triggered", 8: "quiet", 9: "segment open",
               10: "frozen"}

XFRQ_FULL_RATE = 0x8000_0000
CT_MOD = 1 << 32

# A heading line, and a row line, anywhere in a transcript line (the harness prefixes a
# timestamp and "CogN  "). Rows are attributed to the cog that printed the heading.
RE_HEAD = re.compile(r"Cog(?P<cog>\d)\s+\*\* (?P<head>.+?):\s*$")
RE_ROW = re.compile(r"Cog(?P<cog>\d)\s+\$(?P<off>[0-9A-Fa-f]{4}_?[0-9A-Fa-f]{4}):\s*"
                    r"(?P<bytes>\$[0-9A-Fa-f]{2}(?:[\s,]+\$[0-9A-Fa-f]{2})*)\s*$")
RE_BYTE = re.compile(r"\$([0-9A-Fa-f]{2})")
# A heading that declares the bytes dumped, and a capture's label line.
RE_DECLARED = re.compile(r"^(?P<name>.+?)\s+#\$(?P<len>[0-9A-Fa-f_]+)$")
RE_LABEL = re.compile(r"Cog(?P<cog>\d)\s+REC CAPTURE\s+(?P<fields>.*?)\s*$")
RE_NUMBER = re.compile(r"^-?[0-9][0-9_]*$")

SPI_TARGET_HZ = 25_000_000
HP_FLOOR = 4                                    # the driver never runs SCK below 4 sysclks a half


def driver_hp(clkfreq, target_hz=SPI_TARGET_HZ):
    """The half-period the driver's applySPISpeed() sets for a target: the ceiling of
    clkfreq / (2 * target), never below 4 (7 at 320 MHz for 25 MHz, 5 at 250 MHz)."""
    return max(HP_FLOOR, -(-clkfreq // (2 * target_hz)))


def render_dump(heading, data, cog=0, prefix="[2026-01-01T00:00:00.000] "):
    """The transcript lines dbgMemDump() produces for `data`: the heading, then one row per
    16 bytes, `$oooo_oooo: $hh, $hh, ...` after the debugger's `CogN  ` prefix. The
    producer's side of the format, so a test can speak it without hardware."""
    lines = [prefix + "Cog%d  ** %s:" % (cog, heading)]
    for off in range(0, len(data), 16):
        row = data[off:off + 16]
        lines.append(prefix + "Cog%d   $%04X_%04X: %s"
                     % (cog, off >> 16, off & 0xFFFF, ", ".join("$%02X" % b for b in row)))
    return lines


class RecError(Exception):
    """The transcript cannot be read as a recorder dump."""


class Dump(object):
    """One dbgMemDump block: bytes by offset, plus the holes where rows never arrived."""

    def __init__(self, heading, cog, declared=None):
        self.heading = heading
        self.cog = cog
        self.declared = declared                # bytes the heading says were dumped, or None
        self.data = bytearray()
        self.known = bytearray()                # 1 per byte that arrived
        self.rows = 0
        self.disorder = []                      # offsets that arrived out of order

    def add_row(self, offset, values):
        if offset < len(self.data):
            self.disorder.append(offset)
            return
        if offset > len(self.data):
            pad = offset - len(self.data)
            self.data.extend(b"\x00" * pad)
            self.known.extend(b"\x00" * pad)
        self.data.extend(values)
        self.known.extend(b"\x01" * len(values))
        self.rows += 1

    def finish(self, expected_len=None):
        if expected_len is not None and expected_len > len(self.data):
            pad = expected_len - len(self.data)
            self.data.extend(b"\x00" * pad)
            self.known.extend(b"\x00" * pad)

    def holes(self):
        """[(offset, length)] of bytes that never arrived, inside the declared length when
        the heading declared one."""
        out = []
        start = None
        known = self.known
        if self.declared is not None:
            known = known[:self.declared] + b"\x00" * max(0, self.declared - len(known))
        for i, flag in enumerate(known):
            if not flag and start is None:
                start = i
            elif flag and start is not None:
                out.append((start, i - start))
                start = None
        if start is not None:
            out.append((start, len(known) - start))
        return out

    def all_known(self, lo, hi):
        return all(self.known[lo:hi])

    def beyond_declared(self, offset):
        """TRUE when the heading declared a length and offset lies past it: not dumped."""
        return self.declared is not None and offset >= self.declared


def parse_dumps(lines):
    """Every dbgMemDump block in a transcript, by heading. A heading seen twice keeps the
    last; rows from a cog other than the heading's are ignored. A heading of the form
    `NAME #$len` is block NAME with `len` bytes declared dumped (see the module header)."""
    dumps = {}
    current = None
    for raw in lines:
        match = RE_HEAD.search(raw)
        if match:
            head = match.group("head").strip()
            declared = None
            sized = RE_DECLARED.match(head)
            if sized:
                head = sized.group("name").strip()
                declared = int(sized.group("len").replace("_", ""), 16)
            current = Dump(head, match.group("cog"), declared)
            dumps[current.heading] = current
            continue
        if current is None:
            continue
        match = RE_ROW.search(raw)
        if match and match.group("cog") == current.cog:
            offset = int(match.group("off").replace("_", ""), 16)
            values = bytes(int(h, 16) for h in RE_BYTE.findall(match.group("bytes")))
            current.add_row(offset, values)
    return dumps


def longs(blob, offset, count):
    return list(struct.unpack_from("<%dI" % count, bytes(blob), offset))


class Meta(object):
    """The notes, the control block and the segment table, read out of REC META."""

    def __init__(self, dump, hp=None):
        if len(dump.data) < NOTE_LONGS * 4 or not dump.all_known(0, NOTE_LONGS * 4):
            raise RecError("REC META does not carry its %d note longs" % NOTE_LONGS)
        self.note = longs(dump.data, 0, NOTE_LONGS)
        if self.note[NOTE_MAGIC] != REC_MAGIC:
            raise RecError("REC META's first long is $%08X, not the REC1 magic $%08X"
                           % (self.note[NOTE_MAGIC], REC_MAGIC))
        self.base = self.note[NOTE_SELF]
        ctl_off = self.note[NOTE_CTL] - self.base
        seg_off = self.note[NOTE_SEGS] - self.base
        self.seg_max = self.note[NOTE_SEG_MAX]
        need = seg_off + self.seg_max * SEG_LONGS * 4
        dump.finish(need)
        if not dump.all_known(ctl_off, ctl_off + CTL_LONGS * 4):
            raise RecError("REC META is missing rows of the control block")
        self.ctl = longs(dump.data, ctl_off, CTL_LONGS)
        # The control block ends where the segment table begins, when the table follows it.
        span = seg_off - ctl_off
        self.ctl_longs = min(CTL_LONGS, span // 4) if span > 0 else CTL_LONGS
        self.seg_off = seg_off
        self.dump = dump
        self.ring = self.note[NOTE_RING]
        self.ring_bytes = self.note[NOTE_RING_BYTES]
        self.margin = self.note[NOTE_MARGIN]
        self.quiet = self.note[NOTE_QUIET]
        self.clkfreq = self.note[NOTE_CLKFREQ] or 320_000_000
        xfrq = self.note[NOTE_XFRQ] or XFRQ_FULL_RATE
        self.xfrq = xfrq
        self.sample_sysclks = XFRQ_FULL_RATE // xfrq if XFRQ_FULL_RATE % xfrq == 0 else 1
        self.segs_closed = self.ctl[CTL_SEGS]
        self.hp = hp if hp else driver_hp(self.clkfreq)

    def entry(self, index):
        """Table entry for closed segment `index`, or None if its row never arrived."""
        off = self.seg_off + (index % self.seg_max) * SEG_LONGS * 4
        if not self.dump.all_known(off, off + SEG_LONGS * 4):
            return None
        return longs(self.dump.data, off, SEG_LONGS)

    def channel_base(self):
        """The window base the mode word selected: D[22:20] * 8."""
        return ((self.ctl[CTL_MODE] >> 20) & 7) * 8

    def lane_word(self):
        """The lane-map word in control long CTL_LAYOUT; 0 when the program wrote none, or
        when the control block ends before that long and the bytes there are the table's."""
        if self.ctl_longs <= CTL_LAYOUT:
            return 0
        return self.ctl[CTL_LAYOUT]

    def summary(self):
        note, ctl = self.note, self.ctl
        return {
            "meta_base": "$%05X" % self.base,
            "ring": "$%05X..$%05X" % (self.ring, self.ring + self.ring_bytes - 1),
            "ring_bytes": self.ring_bytes,
            "seg_max": self.seg_max,
            "segments_closed": self.segs_closed,
            "frozen": bool(note[NOTE_FROZEN]),
            "suite_finished": bool(note[NOTE_SUITE_DONE]),
            "done": ctl[CTL_DONE],
            "stage": STAGE_NAMES.get(ctl[CTL_STAGE], str(ctl[CTL_STAGE])),
            "trigger_ct": ctl[CTL_T0],
            "freeze_ct": ctl[CTL_T1],
            "stop_ptr": "$%05X" % ctl[CTL_STOPPTR],
            "stop_ct": ctl[CTL_STOPCT],
            "clkfreq": self.clkfreq,
            "sample_sysclks": self.sample_sysclks,
            "quiet_sysclks": self.quiet,
            "margin_bytes": self.margin,
            "hub_bytes": note[NOTE_HUB_BYTES],
            "anchor_suite_stack": "$%05X" % note[NOTE_ANCHOR_DAT],
            "anchor_cog0_frame": "$%05X" % note[NOTE_ANCHOR_STK],
        }


class Segment(object):
    def __init__(self, index, start_ptr, start_ct, last_ptr, last_ct):
        self.index = index
        self.start_ptr = start_ptr
        self.start_ct = start_ct
        self.last_ptr = last_ptr
        self.last_ct = last_ct
        self.abs_start = None
        self.abs_last = None
        self.abs_end = None
        self.valid_from = None
        self.samples = None
        self.status = "ok"
        self.notes = []
        self.gap_before = None                  # sysclks from the previous segment's last edge
        self.since_trigger = None               # sysclks from the trigger to this segment
        self.decoded = None
        self.decode_error = None


def _span(meta, from_ptr, from_ct, to_ptr, to_ct):
    """Bytes the streamer wrote between two (pointer, CT) readings, wraps included."""
    size = meta.ring_bytes
    mod_len = (to_ptr - from_ptr) % size
    expect = ((to_ct - from_ct) % CT_MOD) // meta.sample_sysclks
    wraps = max(0, int(round((expect - mod_len) / float(size))))
    return mod_len + wraps * size


def idle_tail(meta):
    """Bytes of idle the streamer writes past a segment's last edge before a close on silence
    stops it: the quiet period, one sample per sample_sysclks."""
    return meta.quiet // meta.sample_sysclks


def furthest_writes(meta, live, frontier):
    """For each segment of `live`, in its order: the furthest absolute position the streamer
    wrote up to from that segment's opening on, by that segment or any later one (see the
    module header, HOW THE RING IS UNROLLED). Writes made before a segment opened cannot have
    overwritten it, so the newest segment's is `frontier` alone, which the recorder publishes.
    An older segment's stop is not published, so it is bounded from above, twice over:

      its own entry      its last edge, plus the idle tail, plus one margin for the passes of
                         the recorder's loop between the quiet period ending and the stop
      its successor      a segment that is not the recording's first opened one margin or more
                         past the last edge of the segment before it, so that one's streamer
                         stopped no further than this segment's start plus the idle tail. This
                         holds when the table no longer has the earlier segment's entry

    A bound that is too high withholds bytes that survived; it never presents one that did
    not."""
    tail = idle_tail(meta)
    reaches = [frontier] * len(live)
    reach = frontier
    for k in range(len(live) - 1, -1, -1):
        seg = live[k]
        if k < len(live) - 1:
            reach = max(reach, seg.abs_last + tail + meta.margin)
        reaches[k] = reach
        if seg.index > 0:
            reach = max(reach, seg.abs_start + tail)    # the stop of the segment before this one
    return reaches


def unroll(meta, ring):
    """The segments still in the ring, oldest first, with their samples cut out."""
    size = meta.ring_bytes
    first = max(0, meta.segs_closed - meta.seg_max)
    segs = []
    for index in range(first, meta.segs_closed):
        entry = meta.entry(index)
        if entry is None:
            seg = Segment(index, 0, 0, 0, 0)
            seg.status = "table row lost"
            segs.append(seg)
            continue
        segs.append(Segment(index, *entry))
    live = [s for s in segs if s.status == "ok"]
    if not live:
        return segs, None

    # One absolute axis: abs mod size is the ring offset.
    prev = None
    for seg in live:
        off = (seg.start_ptr - meta.ring) % size
        if prev is None:
            seg.abs_start = off
        else:
            want = -(-(prev.abs_last + meta.margin) // 64) * 64
            seg.abs_start = want
            if want % size != off:
                # The device derives each start from the previous last edge; a mismatch
                # means a segment between them is missing from the table.
                seg.notes.append("start $%05X is not where the previous segment's end puts "
                                 "it; a segment between them is missing"
                                 % seg.start_ptr)
                seg.abs_start = want + ((off - want) % size)
        seg.abs_last = seg.abs_start + _span(meta, seg.start_ptr, seg.start_ct,
                                             seg.last_ptr, seg.last_ct)
        prev = seg

    last = live[-1]
    stop_ptr, stop_ct = meta.ctl[CTL_STOPPTR], meta.ctl[CTL_STOPCT]
    frontier = last.abs_start + _span(meta, last.start_ptr, last.start_ct, stop_ptr, stop_ct)
    reaches = furthest_writes(meta, live, frontier)

    t0 = meta.ctl[CTL_T0]
    for k, seg in enumerate(live):
        seg.abs_end = min(seg.abs_last + meta.margin, frontier)
        if k + 1 < len(live):
            seg.abs_end = min(seg.abs_end, live[k + 1].abs_start)
        seg.valid_from = max(seg.abs_start, reaches[k] + meta.margin - size)
        seg.since_trigger = (seg.start_ct - t0) % CT_MOD
        if k:
            seg.gap_before = (seg.start_ct - live[k - 1].last_ct) % CT_MOD
        if seg.valid_from >= seg.abs_end:
            seg.status = "overwritten"
            continue
        if seg.valid_from > seg.abs_start:
            seg.notes.append("first %d bytes overwritten by later segments"
                             % (seg.valid_from - seg.abs_start))
        lo = seg.valid_from % size
        n = seg.abs_end - seg.valid_from
        idx = [(lo + i) % size for i in range(n)]
        if not all(ring.known[i] for i in idx):
            if any(ring.beyond_declared(i) for i in idx):
                seg.status = "beyond the dumped range"
            else:
                seg.status = "ring rows lost"
            continue
        seg.samples = bytes(ring.data[i] for i in idx)
    return segs, frontier


def segment_header(meta, seg, layout):
    """The .cap header for one segment, in the fields cap_decode.py reads."""
    hp = meta.hp
    return {
        "capver": "1",
        "capseq": str(seg.index),
        "chanmap": layout.chanmap_text(),
        "base": str(layout.base),
        "chanbase": str(layout.base),
        "width": "8",
        "samples": str(len(seg.samples)),
        "sysclk": str(meta.clkfreq),
        "hp": str(hp),
        "xfrq": "%08X" % meta.xfrq,
        "arm": "BUS_RECORDER",
        "rec_segment": str(seg.index),
        "rec_start_ct": str(seg.start_ct),
        "rec_valid_from_sample": str(seg.valid_from - seg.abs_start),
        "verified_bytes": str(len(seg.samples)),
        "verified_crc32": "%08X" % (binascii.crc32(seg.samples) & 0xFFFFFFFF),
    }


def layout_from_word(word, base):
    """The layout a lane-map word describes at capture base `base`; RecError when the word
    or the base is not valid (cap_synth.Layout.from_lane_word states the rules)."""
    try:
        return cap_synth.Layout.from_lane_word(word, base)
    except cap_synth.LaneMapError as exc:
        if isinstance(word, int):
            raise RecError("the control block's lane-map word $%08X is refused: %s"
                           % (word & 0xFFFF_FFFF, exc))
        raise RecError("the control block's lane-map word is refused: %s" % exc)


def layout_for(meta):
    """Which sample bit carries which signal, and the pin that bit 0 is. A recording with a
    lane-map word is read by that word alone; one without is looked up by its base among
    the layouts cap_synth names (see the module header)."""
    base = meta.channel_base()
    word = meta.lane_word()
    if word:
        return layout_from_word(word, base)
    for layout in cap_synth.LAYOUTS.values():
        if layout.base == base:
            return layout
    raise RecError("the mode word selects base P%d, for which no channel map is known" % base)


def _ends_open(seg):
    """Did this segment decode and end with a CS envelope still low?"""
    if seg is None or seg.decoded is None or not seg.decoded.transactions:
        return False
    return seg.decoded.transactions[-1].envelope.cs_rise is None


def decode_segments(meta, segs, layout, out_dir=None, stem="rec"):
    """Decode every segment that has samples. A segment carrying no SCK edge is refused, as
    cap_decode refuses it, unless the segment right before it ended with CS still low: the
    driver holds CS low with SCK silent after a register block for longer than the recorder's
    quiet period, so the recorder closes the segment inside the hold and the CS rise that ends
    it opens a segment of its own. That segment is the envelope's close; its decode result
    carries cs_close_tail and cs_hold_sysclks, the time from the previous segment's last edge
    to the CS rise."""
    prev = None
    for seg in segs:
        previous, prev = prev, seg
        if seg.samples is None:
            continue
        header = segment_header(meta, seg, layout)
        if out_dir:
            path = os.path.join(out_dir, "%s.rec.%04d.cap" % (stem, seg.index))
            with open(path, "wb") as handle:
                for key in sorted(header):
                    handle.write(("%s=%s\n" % (key, header[key])).encode("ascii"))
                handle.write(b"\n")
                handle.write(seg.samples)
        capture = cap_decode.Capture("segment %d" % seg.index, header, seg.samples)
        follows_open = (previous is not None and previous.index == seg.index - 1
                        and _ends_open(previous))
        try:
            seg.decoded = cap_decode.decode(capture, follows_open_envelope=follows_open)
        except cap_decode.DecodeError as exc:
            seg.decode_error = str(exc)
            continue
        if seg.decoded.cs_close_tail and seg.gap_before is not None:
            seg.decoded.cs_hold_sysclks = (
                seg.gap_before + seg.decoded.cs_close_rise_sample * capture.sample_sysclks)


def _us(sysclks, meta):
    return sysclks * 1e6 / meta.clkfreq


def describe_transaction(txn):
    parts = []
    cmd = txn.phase("command")
    if cmd:
        parts.append("CMD%d arg=$%08X%s" % (txn.command, cmd.detail["arg"],
                                            "" if cmd.detail["crc7_ok"] else " CRC7-BAD"))
    rsp = txn.phase("response")
    if rsp:
        text = "R1=$%02X" % rsp.detail["r1"]
        if rsp.detail["extra"]:
            text += "+" + "".join("%02X" % b for b in rsp.detail["extra"])
        parts.append(text)
    for name in ("data-token", "start-token"):
        tok = txn.phase(name)
        if tok:
            parts.append("%s=$%02X" % (name, tok.detail["token"]))
    err = txn.phase("data-error-token")
    if err:
        parts.append("data-error-token=$%02X" % err.detail["token"])
    pay = txn.phase("payload")
    if pay:
        parts.append("payload %d head=%s" % (pay.detail["length"], pay.detail["head_hex"]))
    crc = txn.phase("data-crc")
    if crc:
        parts.append("crc16 %s" % ("ok" if crc.detail["crc_ok"] else "BAD"))
    resp = txn.phase("data-response")
    if resp:
        parts.append("data-response=$%02X %s" % (resp.detail["raw"], resp.detail["meaning"]))
    busy = txn.phase("busy")
    if busy:
        parts.append("busy %d bytes" % busy.detail["whole_busy_bytes"])
    if not parts:
        parts.append("no command frame")
    return ", ".join(parts)


def report(meta, segs, dumps, show_bytes=False, stream=None):
    stream = stream or sys.stdout
    info = meta.summary()
    print("recorder  stage=%s done=%s frozen=%s suite_finished=%s"
          % (info["stage"], info["done"], info["frozen"], info["suite_finished"]),
          file=stream)
    print("          ring %s (%d bytes), %d segments closed, table of %d, "
          "1 sample / %d sysclks, quiet %d sysclks, margin %d bytes"
          % (info["ring"], info["ring_bytes"], info["segments_closed"], info["seg_max"],
             info["sample_sysclks"], info["quiet_sysclks"], info["margin_bytes"]),
          file=stream)
    print("          trigger->freeze %.3f ms (mod 2^32 sysclks)"
          % (_us((meta.ctl[CTL_T1] - meta.ctl[CTL_T0]) % CT_MOD, meta) / 1000.0), file=stream)
    for head in (HEAD_META, HEAD_RING, HEAD_HUB):
        dump = dumps.get(head)
        if dump is None and head == HEAD_HUB and meta.note[NOTE_HUB_BYTES] == 0:
            print("  block %-9s not dumped (the notes declare none)" % head, file=stream)
            continue
        if dump is None:
            print("  BLOCK %-9s MISSING from the transcript" % head, file=stream)
            continue
        holes = dump.holes()
        print("  block %-9s %7d bytes, %5d rows%s%s"
              % (head, len(dump.data), dump.rows,
                 ", HOLES %s" % ", ".join("$%05X+%d" % h for h in holes[:8]) if holes else "",
                 ", %d rows out of order" % len(dump.disorder) if dump.disorder else ""),
              file=stream)

    kept = [s for s in segs if s.samples is not None]
    print("", file=stream)
    print("segments: %d indexed, %d still in the ring" % (len(segs), len(kept)), file=stream)
    for seg in segs:
        if seg.samples is None:
            print("  #%-5d %s" % (seg.index, seg.status), file=stream)
            continue
        gap = "" if seg.gap_before is None else "gap %10.3f us" % _us(seg.gap_before, meta)
        print("  #%-5d t=%12.3f us  %-17s  %7d samples (%9.3f us)  ring $%05X"
              % (seg.index, _us(seg.since_trigger, meta), gap, len(seg.samples),
                 _us(len(seg.samples) * meta.sample_sysclks, meta),
                 meta.ring + seg.valid_from % meta.ring_bytes), file=stream)
        for note in seg.notes:
            print("         note: %s" % note, file=stream)
        if seg.decode_error:
            print("         not decoded: %s" % seg.decode_error, file=stream)
            continue
        result = seg.decoded
        if result.cs_close_tail:
            hold = ("" if result.cs_hold_sysclks is None
                    else ", CS held low %.3f us from the previous segment's last edge"
                    % _us(result.cs_hold_sysclks, meta))
            print("         CS rise closing the previous segment's open envelope%s" % hold,
                  file=stream)
        for run in result.deselected_runs:
            print("         deselected clocks: %d" % len(run), file=stream)
        for txn in result.transactions:
            print("         CS %s..%s  %s"
                  % (txn.envelope.cs_fall,
                     txn.envelope.cs_rise if txn.envelope.cs_rise is not None else "open",
                     describe_transaction(txn)), file=stream)
            for failure in txn.failures:
                print("           PARSE FAILURE: %s" % failure, file=stream)
            if show_bytes:
                for item in txn.bytes:
                    print("           #%-4d MOSI %02X  MISO %02X"
                          % (item.ordinal, item.mosi, item.miso), file=stream)


def as_json(meta, segs):
    out = {"recorder": meta.summary(), "segments": []}
    for seg in segs:
        item = {"index": seg.index, "status": seg.status, "notes": seg.notes,
                "start_ptr": seg.start_ptr, "start_ct": seg.start_ct,
                "last_ptr": seg.last_ptr, "last_ct": seg.last_ct,
                "since_trigger_sysclks": seg.since_trigger,
                "gap_before_sysclks": seg.gap_before}
        if seg.samples is not None:
            item["samples"] = len(seg.samples)
            if seg.decode_error:
                item["decode_error"] = seg.decode_error
            elif seg.decoded is not None:
                item["transactions"] = [t.as_dict() for t in seg.decoded.transactions]
                if seg.decoded.cs_close_tail:
                    item["cs_close_tail"] = {
                        "rise_sample": seg.decoded.cs_close_rise_sample,
                        "cs_hold_sysclks": seg.decoded.cs_hold_sysclks}
        out["segments"].append(item)
    return out


def load(transcript_path):
    with open(transcript_path, "r", errors="replace") as handle:
        return parse_dumps(handle.readlines())


def parse_label(text):
    """The `key=value` words of a label line, numbers as ints (see the module header)."""
    fields = {}
    for word in text.split():
        if "=" not in word:
            continue
        key, value = word.split("=", 1)
        fields[key] = int(value.replace("_", "")) if RE_NUMBER.match(value) else value
    return fields


def split_captures(lines):
    """[(label, lines)] for every capture in a transcript. A transcript with no label line
    is one capture whose label is None. Lines before the first label belong to no capture."""
    out = []
    current = None
    for raw in lines:
        match = RE_LABEL.search(raw)
        if match:
            current = (parse_label(match.group("fields")), [])
            out.append(current)
            continue
        if current is not None:
            current[1].append(raw)
    if not out:
        return [(None, list(lines))]
    return out


def capture_stem(stem, label, ordinal):
    """A file stem for one labelled capture: <stem>.<seq>.<id>.r<rep>.<win>."""
    if label is None:
        return stem
    parts = [str(label.get("seq", ordinal)), str(label.get("id", "cap")),
             "r%s" % label.get("rep", 0), str(label.get("win", "FULL"))]
    return "%s.%s" % (stem, ".".join(re.sub(r"[^A-Za-z0-9_-]", "_", p) for p in parts))


def build(dumps, hp=None):
    """(meta, ring_dump, segments, frontier) from parsed dumps; hp, when given, is the
    half-period written into each segment's .cap header."""
    if HEAD_META not in dumps:
        raise RecError("no '** %s:' block in the transcript" % HEAD_META)
    meta = Meta(dumps[HEAD_META], hp)
    ring = dumps.get(HEAD_RING)
    if ring is None:
        raise RecError("no '** %s:' block in the transcript" % HEAD_RING)
    ring.finish(meta.ring_bytes)
    hub = dumps.get(HEAD_HUB)
    if hub is not None:
        hub.finish(meta.note[NOTE_HUB_BYTES])
    segs, frontier = unroll(meta, ring)
    return meta, ring, segs, frontier


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Rebuild, unroll and decode a BUS_RECORDER dump from a transcript.")
    parser.add_argument("transcript", help="PNut-Term transcript (tools/logs/*.log)")
    parser.add_argument("-o", "--out-dir", help="write the blocks and one .cap per segment here")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--bytes", action="store_true", dest="show_bytes",
                        help="list every decoded byte")
    args = parser.parse_args(argv)

    with open(args.transcript, "r", errors="replace") as handle:
        captures = split_captures(handle.readlines())
    base_stem = os.path.splitext(os.path.basename(args.transcript))[0]
    if args.out_dir:
        os.makedirs(args.out_dir, exist_ok=True)

    refused = False
    holes = False
    results = []
    for ordinal, (label, lines) in enumerate(captures):
        dumps = parse_dumps(lines)
        stem = capture_stem(base_stem, label, ordinal)
        if label is not None and not args.json:
            print("=== capture %s" % " ".join("%s=%s" % kv for kv in label.items()))
        try:
            meta, ring, segs, _ = build(dumps, label.get("hp") if label else None)
            layout = layout_for(meta)
        except RecError as exc:
            print("  REFUSED: %s" % exc, file=sys.stderr)
            if label is None:
                return 2
            if not args.json:
                print("  REFUSED: %s" % exc)
            refused = True
            results.append({"label": label, "refused": str(exc)})
            continue
        if args.out_dir:
            for head, name in ((HEAD_META, "meta"), (HEAD_RING, "ring"), (HEAD_HUB, "hub")):
                if head in dumps:
                    with open(os.path.join(args.out_dir, "%s.%s.bin" % (stem, name)), "wb") as fh:
                        fh.write(bytes(dumps[head].data))
        decode_segments(meta, segs, layout, args.out_dir, stem)
        result = as_json(meta, segs)
        if label is not None:
            result["label"] = label
        results.append(result)
        if not args.json:
            report(meta, segs, dumps, show_bytes=args.show_bytes)
            if label is not None:
                print("")
        if args.out_dir:
            with open(os.path.join(args.out_dir, "%s.rec.json" % stem), "w") as fh:
                json.dump(result, fh, indent=2)
        holes = holes or any(d.holes() for d in dumps.values()
                             if d.heading in (HEAD_META, HEAD_RING, HEAD_HUB))

    if args.json:
        if len(captures) == 1 and captures[0][0] is None:
            print(json.dumps(results[0], indent=2))
        else:
            print(json.dumps({"captures": results}, indent=2))
    if refused:
        return 2
    return 1 if holes else 0


if __name__ == "__main__":
    sys.exit(main())
