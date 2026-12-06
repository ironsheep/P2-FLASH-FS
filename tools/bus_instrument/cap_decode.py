#!/usr/bin/env python3
"""Decode a .cap bus capture into SPI bytes and SD protocol frames.

WHAT THIS IS
------------
A four-wire capture carries CS, SCK, MOSI and MISO on one timebase. That is
exactly the set needed to reconstruct every byte in both directions, so this is
a protocol decoder rather than a signal viewer: it recovers the command frame,
the responses, the data token, the payload, both checksums, the data-response
token and the busy stretch, and it says where in the sample stream each of them
sits.

It reads .cap files and nothing else. A .cap is immutable and carries its own
verified digest, so this tool re-verifies on load and refuses a file whose bytes
no longer match what the instrument sent.

THE FOUR LAYERS, EACH USABLE ON ITS OWN
---------------------------------------
1. `transitions()`      -- samples reduced to the instants anything changed.
2. `cs_envelopes()`     -- the CS framing, plus any clocks issued deselected.
3. `clocked_bytes()`    -- MOSI and MISO sampled on SCK rises, grouped into
                           bytes on 8-clock boundaries counted FROM CS.
4. `frame_protocol()`   -- command, response, tokens, payload, CRCs, busy.

Byte framing is counted from the CS assertion because that is how the card
frames it: it counts clocks from CS and treats every eighth as a byte boundary.
A decode that finds a boundary off a multiple of 8 from CS is therefore an
index-error detector, and it is false-negative-only -- a decoder that cannot
parse says so, and cannot invent a clean transaction.

⛔ THE DISCRIMINATION RULE, STATED BEFORE THE FIRST DISAGREEMENT
---------------------------------------------------------------
This decoder and the driver will disagree. When they do:

    The driver knows what it INTENDED to send. The wire shows what ARRIVED.
    A genuine difference between them is a finding, not a bug in this tool.

    A DECODER DEFECT is one that ALSO fails against content known by
    construction -- a synthesized capture whose every byte and every edge index
    was computed before the decoder ran.

So the order of investigation is fixed, and it is fixed here rather than
negotiated in the moment: run the synthetic fixtures first. If they pass and the
real capture still disagrees with the driver, the disagreement is about the
hardware and belongs in the record as a result.

CRC-7 ON REAL CAPTURES DEPENDS ON THE DRIVER THAT TOOK THEM. An older driver sent a
fixed CRC byte -- CMD8's -- on every command but CMD0, so every CMD17 and CMD24
frame in a capture from such a driver decodes with `crc7_ok=False`. That is the wire,
not a decoder defect. The current driver computes each frame's own CRC-7, so on a
capture taken with it, `crc7_ok=False` on a command frame is a REAL finding: either
a bit went wrong between the P2 and the card, or the decoder is wrong. Do not
wave it through. The card still ignores the field in SPI mode, so a mismatch
costs nothing at the card and everything as evidence.

Run:  python3 tools/cap_decode.py capture.cap
      python3 tools/cap_decode.py capture.cap --json
      python3 tools/cap_decode.py capture.cap --bytes      # every decoded byte
"""

import argparse
import binascii
import bisect
import struct
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cap_synth import crc7_command, crc16_ccitt_zero  # noqa: E402

SECTOR_SIZE = 512
XFRQ_FULL_RATE = 0x8000_0000

TOKEN_START_BLOCK = 0xFE
TOKEN_START_MULTI = 0xFC
TOKEN_STOP_TRAN = 0xFD

DATA_RESPONSE_NAMES = {
    0x05: "accepted",
    0x0B: "rejected: CRC error",
    0x0D: "rejected: write error",
}

READ_COMMANDS = (17, 18)
WRITE_COMMANDS = (24, 25)
# Commands whose response carries extra bytes after R1, in SPI mode.
RESPONSE_EXTRA = {8: 4, 58: 4, 13: 1}

DISCRIMINATION_RULE = (
    "The driver knows what it intended to send; the wire shows what arrived. A "
    "decoder defect is one that ALSO fails against content known by "
    "construction -- run the synthetic fixtures before calling a disagreement a "
    "tool bug."
)


class DecodeError(Exception):
    """The file cannot be read as a capture at all. Distinct from a parse
    failure, which is a capture this decoder read and could not frame."""


# ---------------------------------------------------------------------------
# Layer 0 -- the file
# ---------------------------------------------------------------------------
class ChannelMap(object):
    """Which sample bit carries which signal, taken from the file.

    Never inferred from a build symbol or a base pin. A capture whose channel
    assignment has to be reconstructed from the arm that took it is a capture
    whose meaning lives outside the file, and this reader will not guess.
    """

    def __init__(self, miso, mosi, cs, sck):
        self.miso = miso
        self.mosi = mosi
        self.cs = cs
        self.sck = sck
        self.mask = (1 << miso) | (1 << mosi) | (1 << cs) | (1 << sck)

    SIGNALS = ("MISO", "MOSI", "CS", "SCK")

    @classmethod
    def parse(cls, text, width=8):
        """`chanmap=b2=MISO,b3=MOSI,b4=CS,b5=SCK` -- the vehicle's own form.

        The map must name EXACTLY ONE lane each for MOSI, MISO, CS and SCK, on distinct
        bits inside the sample width. Anything else is refused here, before a single
        sample is read: a signal named twice, a bit carrying two signals, a signal that
        is not one of the four, a bit outside the sample byte, or a signal missing.
        Whether the map is also TRUE of the samples is a separate question, answered by
        `verify_lane_evidence`.
        """
        wanted = {}
        used_bits = {}
        for token in text.split(","):
            token = token.strip()
            if not token.startswith("b") or "=" not in token:
                raise DecodeError("chanmap entry %r is not of the form bN=SIGNAL"
                                  % token)
            index, _, name = token.partition("=")
            name = name.strip().upper()
            try:
                bit = int(index[1:])
            except ValueError:
                raise DecodeError("chanmap entry %r has a non-numeric bit" % token)
            if name not in cls.SIGNALS:
                raise DecodeError("chanmap entry %r names %r, which is not one of "
                                  "MOSI, MISO, CS, SCK" % (token, name))
            if not 0 <= bit < width:
                raise DecodeError("chanmap entry %r names bit %d, outside the %d-bit "
                                  "sample" % (token, bit, width))
            if name in wanted:
                raise DecodeError("chanmap names %s twice (b%d and b%d)"
                                  % (name, wanted[name], bit))
            if bit in used_bits:
                raise DecodeError("chanmap puts both %s and %s on b%d"
                                  % (used_bits[bit], name, bit))
            wanted[name] = bit
            used_bits[bit] = name
        missing = set(cls.SIGNALS) - set(wanted)
        if missing:
            raise DecodeError("chanmap names no bit for %s"
                              % ", ".join(sorted(missing)))
        return cls(wanted["MISO"], wanted["MOSI"], wanted["CS"], wanted["SCK"])

    def as_dict(self):
        return {"miso": self.miso, "mosi": self.mosi, "cs": self.cs,
                "sck": self.sck, "mask": self.mask}


class Capture(object):
    """A loaded, re-verified .cap."""

    def __init__(self, path, header, samples):
        self.path = path
        self.header = header
        self.samples = samples
        try:
            width = int(header.get("width", "8") or 8)
        except ValueError:
            raise DecodeError("%s declares width=%s, which is not a number"
                              % (path, header.get("width")))
        # Taken from the file's own chanmap, never from a constant or a base pin.
        # A sample is one byte here, so no lane can sit above bit 7 whatever width says.
        self.chan = ChannelMap.parse(header["chanmap"], min(width, 8))
        self.sysclk = int(header.get("sysclk", "0") or 0)
        self.hp = int(header.get("hp", "0") or 0)
        self.notes = []

        # The map is written against chanbase. A capture whose window base is
        # not the base the map describes did NOT observe the window the map
        # describes -- which is precisely the deliberate wrong-base arm, and it
        # must be visible here rather than silently decoded as something else.
        base = header.get("base")
        chanbase = header.get("chanbase")
        if base is not None and chanbase is not None and base != chanbase:
            self.notes.append(
                "base=%s but the channel map is keyed to chanbase=%s -- this "
                "capture did not observe the window its map describes" % (base, chanbase))

        # Sysclks per sample. 1 at full rate; an exact divisor of the full-rate word (the
        # recorder's $4000_0000 is 2) scales `hp`, which is in sysclks, into samples for the
        # two places below that compare it with sample indices. Any other word leaves the
        # scale at 1 and says so in the note.
        self.sample_sysclks = 1
        xfrq = header.get("xfrq")
        if xfrq:
            try:
                value = int(xfrq, 16)
            except ValueError:
                value = None
            if value is not None and value != XFRQ_FULL_RATE:
                exact = bool(value) and XFRQ_FULL_RATE % value == 0
                if exact:
                    self.sample_sysclks = XFRQ_FULL_RATE // value
                # Sample index equals sysclk count only at full rate. Anything
                # else rescales every interval this tool reports, and a
                # variable-rate capture rescales them PART WAY THROUGH.
                self.notes.append(
                    "xfrq=%s is not the full-rate word %08X; sample indices are "
                    "NOT sysclks and every interval below is in samples only%s"
                    % (xfrq, XFRQ_FULL_RATE,
                       " (one sample is %d sysclks)" % self.sample_sysclks if exact else ""))
        self.hp_samples = (self.hp / float(self.sample_sysclks)
                           if self.sample_sysclks != 1 else self.hp)

        # Samples the recorder dropped from the front of this segment because later segments
        # overwrote them (rec_extract writes it; any other capture says nothing and reads 0).
        # Non-zero means an envelope open at sample 0 lost its start for certain, not merely
        # because arming on the CS fall puts that edge a few sysclks ahead of sample 0.
        try:
            self.valid_from = int(header.get("rec_valid_from_sample", "0") or 0)
        except ValueError:
            self.valid_from = 0

    @staticmethod
    def expand_events(payload, n_samples):
        """Rebuild the sample stream from the instrument's reduced transition list.

        The P2's reducer emits one long per transition, packed
        (sampleIdx << EVENT_IDX_SHIFT) | maskedState, walking the buffer once. It primes
        its comparison with an IMPOSSIBLE nibble, so event 0 is always at sample index 0
        and the initial state is carried rather than assumed -- which is what makes this
        expansion exact rather than a reconstruction with a guess at the front.

        LOSSLESS FOR EVERY DECLARED CHANNEL, AND ONLY THOSE. The reducer masks to CH_MASK
        before comparing, so the undriven pins outside the channel map expand as 0 instead
        of whatever they read. Nothing in this decoder looks at a bit outside the chanmap,
        and a reader that wants those bits must ask for a samples payload.
        """
        if len(payload) % 4:
            raise DecodeError("events payload is %d bytes, not a whole number of longs"
                              % len(payload))
        count = len(payload) // 4
        if count == 0:
            raise DecodeError("events payload carries no events; an events capture always "
                              "has at least the one at sample 0")
        events = struct.unpack("<%dI" % count, bytes(payload))
        first_index = events[0] >> EVENT_IDX_SHIFT
        if first_index != 0:
            # Without an event at 0 the state before it is unknown, and filling it with
            # anything at all invents bus activity that was never observed.
            raise DecodeError("first event is at sample %d, not 0; the initial state is "
                              "not carried and cannot be invented" % first_index)
        samples = bytearray(n_samples)
        prev_index = 0
        prev_state = events[0] & EVENT_STATE_MASK
        for packed in events[1:]:
            index = packed >> EVENT_IDX_SHIFT
            if index <= prev_index:
                raise DecodeError("events are not strictly ascending (%d after %d); this "
                                  "is not a transition list" % (index, prev_index))
            if index > n_samples:
                raise DecodeError("event at sample %d is past the declared window of %d"
                                  % (index, n_samples))
            for i in range(prev_index, index):
                samples[i] = prev_state
            prev_index = index
            prev_state = packed & EVENT_STATE_MASK
        for i in range(prev_index, n_samples):
            samples[i] = prev_state
        return bytes(samples)

    @classmethod
    def load(cls, path):
        with open(path, "rb") as handle:
            blob = handle.read()
        split = blob.find(b"\n\n")
        if split < 0:
            raise DecodeError("%s has no header/payload separator" % path)
        head = blob[:split].decode("ascii", "replace")
        samples = blob[split + 2:]

        header = {}
        for line in head.splitlines():
            key, _, value = line.partition("=")
            if key:
                header[key.strip()] = value.strip()

        if "chanmap" not in header:
            raise DecodeError("%s carries no chanmap; refusing to guess which "
                              "bit is which signal" % path)

        # Rule 4 of the format pays off here: the digest lives IN the file, so
        # trust is a property of the artifact rather than of "somebody ran the
        # extractor". Re-verifying costs milliseconds and is worth doing every
        # single time.
        want = header.get("verified_crc32")
        if want:
            got = binascii.crc32(samples) & 0xFFFFFFFF
            if got != int(want, 16):
                raise DecodeError(
                    "%s no longer matches its own digest: header says %s, the "
                    "payload computes %08X" % (path, want, got))
        want_bytes = header.get("verified_bytes")
        if want_bytes and int(want_bytes) != len(samples):
            raise DecodeError("%s says %s payload bytes, carries %d"
                              % (path, want_bytes, len(samples)))

        # *** INTEGRITY FIRST, THEN MEANING. *** The digest and the byte count are over the
        # bytes AS DELIVERED, so they are checked above, against the payload the instrument
        # actually sent. Only then is that payload interpreted. An events capture is expanded
        # here so every measurement below sees one shape and no measurement has to know which
        # payload it came from.
        payload_kind = header.get("payload", "samples")
        if payload_kind == "events":
            declared = header.get("samples")
            if declared is None:
                raise DecodeError("%s carries an events payload but no samples= field; the "
                                  "window length is not recoverable from a transition list"
                                  % path)
            samples = cls.expand_events(samples, int(declared))
        elif payload_kind != "samples":
            raise DecodeError("%s declares payload=%s, which this reader does not know"
                              % (path, payload_kind))
        return cls(path, header, samples)

    def ns(self, samples):
        """Sysclk count to nanoseconds, when the header says what a sysclk is."""
        if not self.sysclk:
            return None
        return samples * self.sample_sysclks * 1e9 / self.sysclk


# ---------------------------------------------------------------------------
# Layer 1 -- reduce to transitions
# ---------------------------------------------------------------------------
def transitions(samples, mask):
    """Every instant at which any masked channel changed.

    Returns [(index, state)], where `index` is the first sample carrying the new
    state. Reduction happens here, on the host, because it is a tested function
    rather than instrument code -- the P2 ships raw samples on purpose.
    """
    out = []
    if not samples:
        return out
    prev = samples[0] & mask
    for i in range(1, len(samples)):
        cur = samples[i] & mask
        if cur != prev:
            out.append((i, cur))
            prev = cur
    return out


# The instrument's event packing, mirrored from SD_bus_capture's EVENT_IDX_SHIFT and
# EVENT_STATE_MASK. Duplicated deliberately and named so, because the file cannot carry a
# reader for its own packing: a .cap is bytes, and a decoder that guessed this would be
# guessing the one thing an events payload cannot survive being wrong about.
EVENT_IDX_SHIFT = 8
EVENT_STATE_MASK = 0xFF


def signal_edges(samples, bit):
    """(rises, falls) for one channel, as sample indices."""
    rises, falls = [], []
    if not samples:
        return rises, falls
    prev = (samples[0] >> bit) & 1
    for i in range(1, len(samples)):
        cur = (samples[i] >> bit) & 1
        if cur != prev:
            (rises if cur else falls).append(i)
            prev = cur
    return rises, falls


# ---------------------------------------------------------------------------
# Layer 2 -- the CS envelope
# ---------------------------------------------------------------------------
class Envelope(object):
    """One CS-asserted window. CS is active LOW."""

    def __init__(self, index, cs_fall, cs_rise, complete, start_cut=None):
        self.index = index
        self.cs_fall = cs_fall
        self.cs_rise = cs_rise
        self.complete = complete
        # CS was already low at sample 0, so the envelope's start is not in the capture.
        # `complete` is also False for an envelope still open at the END, which has its
        # start; the two are different conditions and only this one makes the first bytes
        # of the envelope untrustworthy as a command frame.
        self.start_cut = (not complete and cs_rise is not None) if start_cut is None \
            else start_cut

    def contains(self, index):
        if index < self.cs_fall:
            return False
        return self.cs_rise is None or index < self.cs_rise


def cs_envelopes(capture):
    """Every CS-asserted window, plus a flag for the partial ones.

    A capture that opens with CS already low, or ends with it still low, has a
    partial envelope. Those are reported rather than dropped: a truncated
    envelope is a real observation about where the capture window landed, and it
    is exactly the case in which silently discarding data would hide a
    depth-short capture.
    """
    samples = capture.samples
    bit = capture.chan.cs
    rises, falls = signal_edges(samples, bit)
    out = []
    events = sorted([(i, 0) for i in falls] + [(i, 1) for i in rises])

    open_at = 0 if samples and not ((samples[0] >> bit) & 1) else None
    opened_partial = open_at is not None
    for index, level in events:
        if level == 0 and open_at is None:
            open_at = index
            opened_partial = False
        elif level == 1 and open_at is not None:
            out.append(Envelope(len(out), open_at, index, not opened_partial,
                                start_cut=opened_partial))
            open_at = None
            opened_partial = False
    if open_at is not None:
        out.append(Envelope(len(out), open_at, None, False, start_cut=opened_partial))
    return out


# ---------------------------------------------------------------------------
# Layer 3 -- bytes, sampled on SCK rises, framed from CS
# ---------------------------------------------------------------------------
class ClockedByte(object):
    __slots__ = ("ordinal", "rises", "mosi", "miso", "gap_before", "marginal")

    def __init__(self, ordinal, rises, mosi, miso, gap_before, marginal):
        self.ordinal = ordinal          # byte index within the envelope
        self.rises = rises              # the eight SCK rise sample indices
        self.mosi = mosi
        self.miso = miso
        self.gap_before = gap_before    # idle samples before this byte's first rise
        self.marginal = marginal        # data edges landing ON a sampling rise

    @property
    def first_rise(self):
        return self.rises[0]

    @property
    def last_rise(self):
        return self.rises[-1]

    @property
    def regime(self):
        """A byte clocked with no idle before it came from the streamer; one
        with idle before it was issued a byte at a time by the interpreter."""
        return "streamer" if self.gap_before <= 0 else "smartpin"

    def as_dict(self):
        return {"ordinal": self.ordinal, "first_rise": self.first_rise,
                "last_rise": self.last_rise, "mosi": self.mosi,
                "miso": self.miso, "gap_before": self.gap_before,
                "regime": self.regime, "marginal": self.marginal}


def clocked_bytes(capture, envelope, rises=None):
    """Sample MOSI and MISO on every SCK rise inside `envelope`, group by eight.

    Returns (bytes, leftover_clocks). `leftover_clocks` is the clock count that
    did not complete a byte -- a non-zero value means the envelope's clock total
    is not a multiple of 8, which is the framing residue that convicts an index
    error.

    `rises` is the whole capture's SCK rise list, and the caller passes it in so it is
    computed ONCE. Finding it here meant re-walking all 229_376 samples for every envelope,
    which is invisible on a real capture -- a handful of envelopes -- and quadratic on a
    buffer that is not a bus capture at all. See deselected_clock_runs for the same fix and
    the capture that exposed both.
    """
    samples = capture.samples
    chan = capture.chan
    if rises is None:
        rises, _ = signal_edges(samples, chan.sck)
    lo = bisect.bisect_left(rises, envelope.cs_fall)
    if envelope.cs_rise is None:
        hi = len(rises)
    else:
        hi = bisect.bisect_left(rises, envelope.cs_rise)
    inside = rises[lo:hi]

    hp = capture.hp_samples or 0                # the half period in samples, not sysclks
    out = []
    for start in range(0, len(inside) - 7, 8):
        group = inside[start:start + 8]
        mosi = miso = 0
        marginal = 0
        for rise in group:
            mosi = (mosi << 1) | ((samples[rise] >> chan.mosi) & 1)
            miso = (miso << 1) | ((samples[rise] >> chan.miso) & 1)
            if rise > 0:
                changed = samples[rise] ^ samples[rise - 1]
                if changed & ((1 << chan.mosi) | (1 << chan.miso)):
                    # A data edge landing on the very sample the clock rises is
                    # a coin toss at this resolution. Counted, never hidden.
                    marginal += 1
        if out:
            gap = (group[0] - out[-1].last_rise - int(round(2 * hp)) if hp
                   else group[0] - out[-1].last_rise)
        else:
            gap = group[0] - envelope.cs_fall
        out.append(ClockedByte(len(out), group, mosi, miso, gap, marginal))
    return out, len(inside) % 8


def deselected_clock_runs(capture, envelopes, rises=None):
    """SCK rises that happened while CS was HIGH.

    These are real and this driver issues them deliberately -- a priming byte
    before CS falls, and recovery clocks after it rises. A decoder that folded
    them into a transaction would mis-frame every byte after them, so they are
    counted separately and named.
    """
    if rises is None:
        rises, _ = signal_edges(capture.samples, capture.chan.sck)
    # LINEAR, NOT QUADRATIC. This was `any(e.contains(r) for e in envelopes)` per rise,
    # which is fine on a real capture -- a handful of CS windows -- and pathological on a
    # buffer that is not a bus capture at all. The CERT_EXPORT arm exports a synthetic LCG
    # buffer, so every bit looks like noise: tens of thousands of "SCK rises" against tens
    # of thousands of "CS windows", and the product ran past 90 s. That is what made
    # SD_bus_capture_260831-222538 read as UNMEASURABLE. CS windows are non-overlapping and
    # already in sample order, so the enclosing one can be found by bisection instead.
    ordered = sorted(envelopes, key=lambda e: e.cs_fall)
    falls = [e.cs_fall for e in ordered]
    outside = []
    for rise in rises:
        pos = bisect.bisect_right(falls, rise) - 1
        if pos < 0 or not ordered[pos].contains(rise):
            outside.append(rise)
    runs = []
    for rise in outside:
        if runs and rise - runs[-1][-1] <= 4 * (capture.hp_samples or 1):
            runs[-1].append(rise)
        else:
            runs.append([rise])
    return runs


# ---------------------------------------------------------------------------
# Layer 4 -- the protocol
# ---------------------------------------------------------------------------
class Phase(object):
    """A named run of bytes within one envelope."""

    def __init__(self, name, direction, first, last, detail=None):
        self.name = name
        self.direction = direction      # "host" | "card" | "both"
        self.first = first              # byte ordinal, inclusive
        self.last = last                # byte ordinal, inclusive
        self.detail = detail or {}

    def as_dict(self):
        return {"name": self.name, "direction": self.direction,
                "first_byte": self.first, "last_byte": self.last,
                "detail": self.detail}


class ParseFailure(object):
    """Said out loud, never worked around.

    A decoder that cannot parse must say so. It must never emit a plausible
    transaction, because a plausible transaction is indistinguishable from a
    real one the moment it leaves this process.
    """

    def __init__(self, reason, at_byte=None, at_sample=None):
        self.reason = reason
        self.at_byte = at_byte
        self.at_sample = at_sample

    def __str__(self):
        where = []
        if self.at_byte is not None:
            where.append("byte %d" % self.at_byte)
        if self.at_sample is not None:
            where.append("sample %d" % self.at_sample)
        return "%s%s" % (self.reason, (" at " + ", ".join(where)) if where else "")

    def as_dict(self):
        return {"reason": self.reason, "at_byte": self.at_byte,
                "at_sample": self.at_sample}


def _envelope_intact_despite_open_start(transaction):
    """Did this transaction lose data, or only its opening CS edge?

    Intact means the block itself is verifiable: a payload of exactly 512 bytes whose data
    CRC validates. That check is indifferent to where the window opened, which is precisely
    why it can answer a question the envelope bounds cannot.
    """
    payload = transaction.phase("payload")
    crc = transaction.phase("data-crc")
    if payload is None or crc is None:
        return False
    if payload.detail.get("length") != SECTOR_SIZE:
        return False
    return bool(crc.detail.get("crc_ok"))


class Transaction(object):
    def __init__(self, envelope, byte_list, leftover):
        self.envelope = envelope
        self.bytes = byte_list
        self.leftover_clocks = leftover
        self.phases = []
        self.notes = []
        self.failures = []
        self.partial_start = False      # the envelope's start was cut and no whole command found
        self.command = None             # command index, once framed
        self.kind = "unknown"           # "read" | "write" | "other"
        self.payload = None             # the 512 block bytes, once framed

    @property
    def ok(self):
        return not self.failures

    def phase(self, name):
        for item in self.phases:
            if item.name == name:
                return item
        return None

    def as_dict(self):
        return {"cs_fall": self.envelope.cs_fall, "cs_rise": self.envelope.cs_rise,
                "complete_envelope": self.envelope.complete,
                "clocks": len(self.bytes) * 8 + self.leftover_clocks,
                "leftover_clocks": self.leftover_clocks,
                "command": self.command, "kind": self.kind,
                "phases": [p.as_dict() for p in self.phases],
                "failures": [f.as_dict() for f in self.failures]}


def _skip_while(byte_list, start, which, value):
    index = start
    while index < len(byte_list) and getattr(byte_list[index], which) == value:
        index += 1
    return index


def frame_protocol(capture, transaction):
    """Walk one envelope's bytes and name every phase, or say why it cannot."""
    byte_list = transaction.bytes
    if not byte_list:
        transaction.failures.append(
            ParseFailure("envelope carries no complete byte",
                         at_sample=transaction.envelope.cs_fall))
        return transaction

    if transaction.leftover_clocks:
        # False-negative-only by construction: this cannot invent a fault, it
        # can only notice that the clock total is not a whole number of bytes.
        transaction.failures.append(
            ParseFailure("envelope clock count is not a multiple of 8 "
                         "(%d clock(s) left over) -- byte framing counted from "
                         "CS does not close" % transaction.leftover_clocks,
                         at_sample=transaction.envelope.cs_rise))

    # --- the command frame ------------------------------------------------
    index = _skip_while(byte_list, 0, "mosi", 0xFF)
    if index + 6 > len(byte_list):
        transaction.failures.append(
            ParseFailure("no command frame: MOSI never leaves idle $FF",
                         at_byte=index))
        return transaction
    first = byte_list[index].mosi
    if (first & 0xC0) != 0x40:
        transaction.failures.append(
            ParseFailure("byte $%02X is not a command frame start (expected "
                         "bits 7:6 = %%01)" % first, at_byte=index,
                         at_sample=byte_list[index].first_rise))
        return transaction

    frame = bytes(b.mosi for b in byte_list[index:index + 6])
    if transaction.envelope.start_cut and capture.valid_from > 0 and \
            not _frame_crc7_valid(frame):
        # The recorder overwrote the front of this envelope, so the first byte that is not
        # $FF is wherever the surviving ring happens to begin: the tail of a data block, its
        # CRC-16, a response. Bits 7:6 = %01 on such a byte is a one-in-four coincidence, not
        # a command. Out of context the only evidence a frame is real is that it is whole and
        # its CRC-7 validates -- this driver always sends a correct CRC-7, whether or not the
        # card checks it. Anything less is a partial envelope, not a command.
        transaction.partial_start = True
        transaction.failures.append(
            ParseFailure("CS envelope is partial -- the capture window cut it off, and the "
                         "first non-idle byte ($%02X) is not a whole command frame with a "
                         "valid CRC-7, so no command is named" % first,
                         at_byte=index, at_sample=byte_list[index].first_rise))
        return transaction
    command = frame[0] & 0x3F
    arg = int.from_bytes(frame[1:5], "big")
    want_crc = (crc7_command(frame[:5]) << 1) | 1
    transaction.command = command
    transaction.phases.append(Phase(
        "command", "host", index, index + 5,
        {"index": command, "arg": arg, "frame": frame.hex(),
         "crc7_seen": frame[5], "crc7_expected": want_crc,
         "crc7_ok": frame[5] == want_crc}))
    cursor = index + 6

    # --- R1, and whatever follows it for this command ----------------------
    scan = cursor
    while scan < len(byte_list) and (byte_list[scan].miso & 0x80):
        scan += 1
    if scan >= len(byte_list):
        transaction.failures.append(
            ParseFailure("no R1: MISO never presented a byte with bit 7 clear",
                         at_byte=cursor))
        return transaction
    extra = RESPONSE_EXTRA.get(command, 0)
    if scan + extra >= len(byte_list):
        transaction.failures.append(
            ParseFailure("response truncated: CMD%d needs %d byte(s) after R1"
                         % (command, extra), at_byte=scan))
        return transaction
    transaction.phases.append(Phase(
        "response", "card", scan, scan + extra,
        {"r1": byte_list[scan].miso,
         "ncr_bytes": scan - cursor,
         "extra": [byte_list[scan + k + 1].miso for k in range(extra)]}))
    cursor = scan + extra + 1

    if command in READ_COMMANDS:
        transaction.kind = "read"
        return _frame_read(transaction, cursor)
    if command in WRITE_COMMANDS:
        transaction.kind = "write"
        return _frame_write(transaction, cursor)
    transaction.kind = "other"
    return transaction


def _frame_read(transaction, cursor):
    byte_list = transaction.bytes
    poll_first = cursor
    scan = _skip_while(byte_list, cursor, "miso", 0xFF)
    if scan >= len(byte_list):
        transaction.failures.append(
            ParseFailure("no data token: MISO stayed $FF to the end of the "
                         "envelope", at_byte=poll_first))
        return transaction
    token = byte_list[scan].miso
    if token != TOKEN_START_BLOCK:
        # A single or multiple block READ (CMD17, CMD18) starts every data block with $FE and
        # only $FE. $FC is the start token of a multiple block WRITE, and a start token that
        # arrives a bit late reads as $FC or $FD, so accepting either here would decode a
        # shifted $FE as a block.
        if (token & 0xF0) == 0 and (token & 0x0F) != 0:
            # A data error token is 0000_xxxx. Requiring at least one of the four low bits to be
            # set is OUR rule, not the text of Physical Layer 7.3.3.3: it keeps $00 (a stuck-low
            # byte) from being named an error token with no error bit. A real card answer, not a
            # parse failure -- the card is saying why it could not deliver. Named, and the phase
            # walk stops because there is no payload to walk.
            if scan > poll_first:
                transaction.phases.append(Phase(
                    "token-poll", "card", poll_first, scan - 1,
                    {"poll_bytes": scan - poll_first}))
            transaction.phases.append(Phase(
                "data-error-token", "card", scan, scan,
                {"token": token,
                 "error": token & 1, "cc_error": (token >> 1) & 1,
                 "ecc_failed": (token >> 2) & 1, "out_of_range": (token >> 3) & 1}))
            return transaction
        # Not a start token and not an error token: a start token shifted by a bit ($7F for $FE),
        # $FC/$FD, $00, or a byte nothing defines. It is labelled and recorded as a failure. If a
        # $FE follows later in the envelope the block behind it is still decoded, so a stray byte
        # does not hide a good block; both are kept.
        if scan > poll_first:
            transaction.phases.append(Phase(
                "token-poll", "card", poll_first, scan - 1,
                {"poll_bytes": scan - poll_first}))
        transaction.phases.append(Phase("misframed-token", "card", scan, scan,
                                        {"token": token}))
        transaction.failures.append(
            ParseFailure("misframed or unknown byte $%02X where the start token was "
                         "awaited" % token, at_byte=scan,
                         at_sample=byte_list[scan].first_rise))
        later = _skip_while(byte_list, scan + 1, "miso", 0xFF)
        if later >= len(byte_list) or byte_list[later].miso != TOKEN_START_BLOCK:
            return transaction
        poll_first = scan + 1
        scan = later
        token = TOKEN_START_BLOCK
    if scan > poll_first:
        transaction.phases.append(Phase(
            "token-poll", "card", poll_first, scan - 1,
            {"poll_bytes": scan - poll_first}))
    transaction.phases.append(Phase("data-token", "card", scan, scan,
                                    {"token": token}))
    cursor = scan + 1

    if cursor + SECTOR_SIZE + 2 > len(byte_list):
        transaction.failures.append(
            ParseFailure("payload truncated: %d byte(s) of block plus CRC "
                         "remain in the envelope, %d needed"
                         % (len(byte_list) - cursor, SECTOR_SIZE + 2),
                         at_byte=cursor))
        return transaction

    payload = bytes(b.miso for b in byte_list[cursor:cursor + SECTOR_SIZE])
    crc_bytes = byte_list[cursor + SECTOR_SIZE:cursor + SECTOR_SIZE + 2]
    seen = (crc_bytes[0].miso << 8) | crc_bytes[1].miso
    want = crc16_ccitt_zero(payload)
    transaction.phases.append(Phase(
        "payload", "card", cursor, cursor + SECTOR_SIZE - 1,
        # NOT a digest -- the first eight bytes only, so it is named "head_hex" (as on the write
        # path) and not "sha_hex". Read as a hash it invites the conclusion that two payloads
        # AGREE when only eight bytes were compared. Whole-payload agreement is the DATA
        # CRC, which covers all 512 bytes and is reported separately.
        {"length": SECTOR_SIZE, "head_hex": payload[:8].hex()}))
    transaction.phases.append(Phase(
        "data-crc", "card", cursor + SECTOR_SIZE, cursor + SECTOR_SIZE + 1,
        {"crc_seen": seen, "crc_expected": want, "crc_ok": seen == want}))
    transaction.payload = payload
    cursor += SECTOR_SIZE + 2
    if cursor < len(byte_list):
        transaction.phases.append(Phase("trailing", "both", cursor,
                                        len(byte_list) - 1,
                                        {"bytes": len(byte_list) - cursor}))
    return transaction


def _frame_write(transaction, cursor):
    byte_list = transaction.bytes
    scan = _skip_while(byte_list, cursor, "mosi", 0xFF)
    if scan >= len(byte_list):
        transaction.failures.append(
            ParseFailure("no start token: MOSI stayed $FF after R1",
                         at_byte=cursor))
        return transaction
    token = byte_list[scan].mosi
    if token not in (TOKEN_START_BLOCK, TOKEN_START_MULTI, TOKEN_STOP_TRAN):
        transaction.failures.append(
            ParseFailure("expected a start token on MOSI, saw $%02X" % token,
                         at_byte=scan, at_sample=byte_list[scan].first_rise))
        return transaction
    transaction.phases.append(Phase("start-token", "host", scan, scan,
                                    {"token": token}))
    cursor = scan + 1

    if cursor + SECTOR_SIZE + 2 > len(byte_list):
        transaction.failures.append(
            ParseFailure("payload truncated: %d byte(s) remain, %d needed"
                         % (len(byte_list) - cursor, SECTOR_SIZE + 2),
                         at_byte=cursor))
        return transaction
    payload = bytes(b.mosi for b in byte_list[cursor:cursor + SECTOR_SIZE])
    crc_bytes = byte_list[cursor + SECTOR_SIZE:cursor + SECTOR_SIZE + 2]
    seen = (crc_bytes[0].mosi << 8) | crc_bytes[1].mosi
    want = crc16_ccitt_zero(payload)
    transaction.phases.append(Phase(
        "payload", "host", cursor, cursor + SECTOR_SIZE - 1,
        {"length": SECTOR_SIZE, "head_hex": payload[:8].hex()}))
    transaction.phases.append(Phase(
        "data-crc", "host", cursor + SECTOR_SIZE, cursor + SECTOR_SIZE + 1,
        {"crc_seen": seen, "crc_expected": want, "crc_ok": seen == want}))
    transaction.payload = payload
    cursor += SECTOR_SIZE + 2

    # --- the data-response token -----------------------------------------
    scan = cursor
    while scan < len(byte_list) and (byte_list[scan].miso & 0x11) != 0x01:
        scan += 1
    if scan >= len(byte_list):
        transaction.failures.append(
            ParseFailure("no data-response token after the CRC", at_byte=cursor))
        return transaction
    status = byte_list[scan].miso & 0x1F
    transaction.phases.append(Phase(
        "data-response", "card", scan, scan,
        {"raw": byte_list[scan].miso, "status": status,
         "meaning": DATA_RESPONSE_NAMES.get(status, "unknown status"),
         "accepted": status == 0x05}))
    cursor = scan + 1

    # --- busy ---------------------------------------------------------------
    busy_first = cursor
    while cursor < len(byte_list) and byte_list[cursor].miso == 0x00:
        cursor += 1
    if cursor > busy_first:
        transaction.phases.append(Phase(
            "busy", "card", busy_first, cursor - 1,
            {"whole_busy_bytes": cursor - busy_first}))
    if cursor < len(byte_list):
        transaction.phases.append(Phase(
            "trailing", "both", cursor, len(byte_list) - 1,
            {"bytes": len(byte_list) - cursor}))
    return transaction


# ---------------------------------------------------------------------------
# Top level
# ---------------------------------------------------------------------------
class DecodeResult(object):
    def __init__(self, capture):
        self.capture = capture
        self.transactions = []
        self.deselected_runs = []
        self.notes = list(capture.notes)
        self.cs_close_tail = False              # only the CS rise closing a previous envelope
        self.cs_close_rise_sample = None        # its sample index in this capture
        self.cs_hold_sysclks = None             # set by the caller that knows the time axis

    @property
    def ok(self):
        return all(t.ok for t in self.transactions) and (
            bool(self.transactions) or self.cs_close_tail)

    def read_transactions(self):
        return [t for t in self.transactions if t.kind == "read"]

    def write_transactions(self):
        return [t for t in self.transactions if t.kind == "write"]

    def as_dict(self):
        return {"path": self.capture.path,
                "sysclk": self.capture.sysclk, "hp": self.capture.hp,
                "samples": len(self.capture.samples),
                "channels": self.capture.chan.as_dict(),
                "notes": self.notes,
                "deselected_clock_runs": [len(r) for r in self.deselected_runs],
                "transactions": [t.as_dict() for t in self.transactions]}


def _first_frame(byte_list, lane):
    """The six bytes starting at the first non-$FF byte on `lane`, or None.

    This is where frame_protocol looks for a command, on MOSI. Asking the same question of
    the MISO lane is how a swapped map is caught.
    """
    values = [getattr(b, lane) for b in byte_list]
    index = 0
    while index < len(values) and values[index] == 0xFF:
        index += 1
    if index + 6 > len(values):
        return None
    return bytes(values[index:index + 6])


def _frame_is_command(frame):
    """Start bit 0, transmission bit 1 (first byte %01xxxxxx) and end bit 1 (SD Physical
    Layer v9.10 section 7.3.1.1). Says nothing about the CRC-7."""
    return frame is not None and (frame[0] & 0xC0) == 0x40 and bool(frame[5] & 1)


def _frame_crc7_valid(frame):
    return _frame_is_command(frame) and frame[5] == (crc7_command(frame[:5]) << 1) | 1


def verify_lane_evidence(capture, envelopes, sck_rises, framed):
    """Is the chanmap TRUE of the samples? Raises DecodeError if the capture contradicts it.

    A chanmap that parses is only self-consistent, and a self-consistent map cannot reveal
    a swap. So the evidence is taken from the samples, each rule being a thing the lane
    named must do:

      1. SCK must toggle: the lane called SCK needs at least one rise.
      2. SCK must be the busiest lane: it carries two edges per bit, a data lane at most
         one, and CS two per transfer. A lane called SCK with fewer edges than CS or than
         either data lane is not the clock.
      3. MOSI must carry the command: in a CS window where the lane called MISO shows a
         command frame whose start bits, end bit and CRC-7 all validate and the lane
         called MOSI shows none, the two are swapped.

    These refuse; they never repair. Rule 3 is positive evidence only, so a capture with no
    command on either lane (idle bus, truncated window) still decodes and reports its own
    parse failure. CS framing is carried by rule 2 (a lane called CS busier than SCK is
    not a chip select) and by rule 3 running per CS window. NOT caught here: a swap that
    leaves every rule satisfied, such as MOSI and MISO swapped on a capture whose command
    carries a bad CRC-7 (it then decodes with a parse failure, never as a transaction).
    """
    chan = capture.chan
    if not sck_rises:
        raise DecodeError(
            "%s: the lane the chanmap calls SCK (b%d) never rises; it is not a clock, or "
            "no transfer was captured -- refusing to decode" % (capture.path, chan.sck))

    def edge_count(bit):
        rises, falls = signal_edges(capture.samples, bit)
        return len(rises) + len(falls)

    sck_edges = edge_count(chan.sck)
    for name, bit in (("CS", chan.cs), ("MOSI", chan.mosi), ("MISO", chan.miso)):
        other = edge_count(bit)
        if other > sck_edges:
            raise DecodeError(
                "%s: the lane the chanmap calls SCK (b%d, %d edges) is quieter than the "
                "lane it calls %s (b%d, %d edges); SCK is the busiest lane on an SPI bus, "
                "so the map does not describe these samples -- refusing to decode"
                % (capture.path, chan.sck, sck_edges, name, bit, other))

    for envelope, byte_list, _ in framed:
        on_mosi = _first_frame(byte_list, "mosi")
        on_miso = _first_frame(byte_list, "miso")
        if _frame_crc7_valid(on_miso) and not _frame_is_command(on_mosi):
            raise DecodeError(
                "%s: in the CS window at sample %d the command frame (start bits %%01, "
                "end bit 1, valid CRC-7: %s) is on the lane the chanmap calls MISO (b%d) "
                "and none is on the lane it calls MOSI (b%d); MOSI and MISO are swapped "
                "in the map -- refusing to decode"
                % (capture.path, envelope.cs_fall, on_miso.hex(), chan.miso, chan.mosi))


def cs_close_tail(capture):
    """Is this capture only the CS rise that closes an envelope opened before it?

    Returns the sample index of the CS rise (0 when CS already reads high at sample 0, which is
    how a segment opened by that very edge begins), or None when the capture is anything else.
    The driver legitimately holds CS low with SCK silent after a register block, because it
    computes the register CRC before deselecting; a recorder whose quiet period is shorter
    closes the segment inside that hold, and the CS rise then opens a segment of its own.

    Strict on purpose, because the zero-SCK refusal in verify_lane_evidence exists to catch a
    wrong channel map. Accepted only when SCK never moves at all, MOSI and MISO never move,
    CS never falls, CS rises at most once, and CS ends high. Anything else is not a tail.
    """
    samples = capture.samples
    chan = capture.chan
    if not samples:
        return None
    for bit in (chan.sck, chan.mosi, chan.miso):
        rises, falls = signal_edges(samples, bit)
        if rises or falls:
            return None
    cs_rises, cs_falls = signal_edges(samples, chan.cs)
    if cs_falls or len(cs_rises) > 1:
        return None
    if not (samples[-1] >> chan.cs) & 1:
        return None
    return cs_rises[0] if cs_rises else 0


def decode(capture, follows_open_envelope=False):
    """Decode one capture. `follows_open_envelope` is the caller's statement that the capture
    before this one ended with CS still low, which is what makes a zero-SCK capture a
    continuation (see cs_close_tail) rather than a capture that contradicts its channel map."""
    envelopes = cs_envelopes(capture)
    result = DecodeResult(capture)
    sck_rises, _ = signal_edges(capture.samples, capture.chan.sck)
    if not sck_rises and follows_open_envelope:
        rise_at = cs_close_tail(capture)
        if rise_at is not None:
            result.cs_close_tail = True
            result.cs_close_rise_sample = rise_at
            result.notes.append(
                "no SCK edge: the CS rise that closes an envelope the previous segment left "
                "open (CS rises at sample %d)" % rise_at)
            return result
    result.deselected_runs = deselected_clock_runs(capture, envelopes, sck_rises)
    result.deselected_runs = deselected_clock_runs(capture, envelopes, sck_rises)
    if not envelopes:
        result.notes.append("CS never asserted anywhere in this capture")
    framed = [(envelope,) + clocked_bytes(capture, envelope, sck_rises)
              for envelope in envelopes]
    verify_lane_evidence(capture, envelopes, sck_rises, framed)
    for envelope, byte_list, leftover in framed:
        transaction = Transaction(envelope, byte_list, leftover)
        # *** FRAME FIRST, THEN JUDGE. ***
        #
        # "The envelope opened before sample 0" and "the window cut data off" must not be the
        # same verdict, because they are not the same condition. Arming on the CS FALL
        # puts that edge a few sysclks ahead of sample 0 BY CONSTRUCTION -- the instrument's own
        # arming comment says so -- and every capture taken that way is born "partial" while
        # losing nothing at all.
        #
        # The discriminator is objective and already in the data: a data CRC that validates over
        # exactly 512 bytes. A window that truncated the block cannot produce one. So this is a
        # STRONGER test than the edge check it replaces, not a weaker one -- it interrogates the
        # payload instead of the frame around it, and a genuinely truncated capture still fails.
        frame_protocol(capture, transaction)
        if not envelope.complete and not transaction.partial_start:
            if _envelope_intact_despite_open_start(transaction):
                transaction.notes.append(
                    "CS envelope opened before sample 0 (arming on the CS fall); every field "
                    "decoded and the data CRC validates over 512 bytes, so no data was lost")
            else:
                transaction.failures.append(
                    ParseFailure("CS envelope is partial -- the capture window cut "
                                 "it off", at_sample=envelope.cs_fall))
        result.transactions.append(transaction)
    return result


def decode_file(path):
    return decode(Capture.load(path))


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def report(result, show_bytes=False, stream=sys.stdout):
    cap = result.capture
    print("capture   %s" % cap.path, file=stream)
    print("          %d samples, sysclk %s, hp %s, channels MISO=b%d MOSI=b%d "
          "CS=b%d SCK=b%d"
          % (len(cap.samples), cap.sysclk or "?", cap.hp or "?",
             cap.chan.miso, cap.chan.mosi, cap.chan.cs, cap.chan.sck),
          file=stream)
    for note in result.notes:
        print("  NOTE    %s" % note, file=stream)
    for run in result.deselected_runs:
        print("  deselected clocks: %d, sample %d..%d"
              % (len(run), run[0], run[-1]), file=stream)

    for txn in result.transactions:
        print("", file=stream)
        print("  envelope CS %d..%s  %d clocks  kind=%s"
              % (txn.envelope.cs_fall,
                 txn.envelope.cs_rise if txn.envelope.cs_rise is not None else "(open)",
                 len(txn.bytes) * 8 + txn.leftover_clocks, txn.kind), file=stream)
        for failure in txn.failures:
            print("    PARSE FAILURE: %s" % failure, file=stream)
        for note in getattr(txn, "notes", []):
            print("    note: %s" % note, file=stream)
        for phase in txn.phases:
            detail = ", ".join("%s=%s" % (k, _fmt(v))
                               for k, v in sorted(phase.detail.items()))
            span = txn.bytes[phase.first]
            print("    %-16s bytes %4d..%-4d  sample %8d  %s"
                  % (phase.name, phase.first, phase.last, span.first_rise, detail),
                  file=stream)
        if show_bytes:
            for item in txn.bytes:
                print("      #%-5d rise %8d  MOSI %02X  MISO %02X  gap %6d %s"
                      % (item.ordinal, item.first_rise, item.mosi, item.miso,
                         item.gap_before,
                         "MARGINAL x%d" % item.marginal if item.marginal else ""),
                      file=stream)
    if not result.transactions:
        print("  nothing decoded -- no CS envelope in this capture", file=stream)


def _fmt(value):
    if isinstance(value, bool):
        return "yes" if value else "NO"
    if isinstance(value, int) and value > 9:
        return "%d ($%02X)" % (value, value) if value < 256 else str(value)
    return str(value)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Decode a .cap four-wire bus capture into SPI bytes and SD "
                    "protocol frames.")
    parser.add_argument("capture", nargs="?", help="a verified .cap file")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--bytes", action="store_true", dest="show_bytes",
                        help="list every decoded byte")
    parser.add_argument("--rule", action="store_true",
                        help="print the decoder-vs-driver discrimination rule and exit")
    args = parser.parse_args(argv)

    if args.rule:
        print(DISCRIMINATION_RULE)
        return 0
    if not args.capture:
        parser.error("a capture is required unless --rule is given")

    try:
        result = decode_file(args.capture)
    except DecodeError as exc:
        print("  REFUSED: %s" % exc, file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        report(result, show_bytes=args.show_bytes)
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
