#!/usr/bin/env python3
"""Synthesize a .cap bus capture for a known, parameterised SPI transaction.

WHY THIS EXISTS, AND WHY IT IS A GENERATOR RATHER THAN A FILE
-------------------------------------------------------------
A decoder and a set of edge measurements written against captures you already
hold is fitting, not measuring. Every interval this instrument reports has to be
proven against content whose answer was computed BEFORE the decoder ran -- and
that means the fixture must be a rule, not an archive.

So this module builds a sample stream for a transaction whose every edge sits at
an index it computed. It hands back the samples, a LEDGER of those indices, and
an EXPECT table giving the correct answer for each measurement the transaction
exercises. A measurement that disagrees with the expect table is wrong, and the
disagreement is not open to interpretation.

It also makes the negative limbs reachable. Card launch delay, the streamer's
phase offsets, the pre-burst hold and the payload's whole-bit rotation are all
parameters, so a capture carrying a DELIBERATE one-bit slip, or a deliberate
phase offset, can be generated on demand and the measurement shown to detect it.
A measurement that has only ever been shown healthy input has not been tested.

WHAT IT IS NOT
--------------
It is not a card model and not a timing simulator. It reproduces the SHAPE of an
SPI transaction -- CS envelope, clock grid, byte framing, the protocol tokens,
and the launch relationships between them. Absolute realism is neither claimed
nor needed: the decoder's job is to recover structure and intervals from a
sample stream, and structure and intervals are exactly what this places.

THE TIMEBASE
------------
One sample is one sysclk. The instrument runs its streamer at one sample per
sysclk, which is its ceiling, so sample index and sysclk count are the same
number and no scaling is ever applied. Nanoseconds are a presentation detail
derived from the header's sysclk field.

THE CHANNEL MAP
---------------
Bit k of a sample is capture-base + k. The mirror harness lands the four bus
signals on pads whose channel indices are 2, 3, 4 and 5, and channels 0, 1, 6
and 7 are undriven. The bit origin is the CAPTURE BASE, never the lowest pad --
a map keyed to the lowest pad happens to agree with the window only when the
lowest pad IS the base, and a map that agrees by coincidence is a map that
breaks silently the day the harness moves.

That is the LANDED-PAD layout (base 48, the default). `Config(layout=LAYOUT_BASE56)`
emits the nearest-neighbour layout instead: base 56, b0=MOSI b1=MISO b4=CS b7=SCK,
the other four lanes undriven. Either way the header's chanmap and chanbase are
written from the layout, so the file states which one it is.

Any other wiring is a layout too: `Layout.from_lane_word(word, base)` builds one from a
lane-map word, the form in which isp_bus_monitor's instrument states its lanes, and
`Layout.lane_word()` gives a layout's word back.

Run: python3 tools/cap_synth.py --selftest
      python3 tools/cap_synth.py --kind read  --out /tmp/read.cap
      python3 tools/cap_synth.py --kind write --out /tmp/write.cap --slip-bits 1
"""

import argparse
import base64
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cap_extract  # noqa: E402  -- for the two named checksums and the grammar version

# ---------------------------------------------------------------------------
# The channel map, as the harness lands it.
# ---------------------------------------------------------------------------
CH_MISO = 2
CH_MOSI = 3
CH_CS = 4
CH_SCK = 5
CH_MASK = 0x3C
CAP_BASE = 48

CHAN_BITS = {"MISO": CH_MISO, "MOSI": CH_MOSI, "CS": CH_CS, "SCK": CH_SCK}

# The lane-map word: a layout's four lanes as one 32-bit value, the form isp_bus_monitor's
# LANE_MAP constant has and its instrument stores in the recorder's control block. Each
# signal's lane is a 5-bit field at the shift below; bits 23:20 are the width code (0: the
# sample is one byte, a group of 8 pins, the only width this module renders) and bits 31:24
# the tag. The word does not carry the capture base.
LANE_WORD_TAG = 0xA5
LANE_WORD_TAG_SHIFT = 24
LANE_WORD_WIDTH_SHIFT = 20
LANE_WORD_FIELDS = (("MISO", 0), ("MOSI", 5), ("CS", 10), ("SCK", 15))
LANE_WORD_LANES = 8                             # lanes in a sample of width code 0
BASE_STEP = 8                                   # a capture base is the first pin of a group of 8
BASE_MAX = 56


class LaneMapError(ValueError):
    """A lane-map word, or the base it is paired with, does not describe a layout."""


class Layout(object):
    """One capture pin layout: the capture base and which sample bit is which lane.

    The header states it as `chanmap=` (the lanes) and `chanbase=` (the pin that bit 0
    is). See DOCs/Research/SD-CAP-FORMAT.md, "The channel map".
    """

    def __init__(self, name, base, bits):
        self.name = name
        self.base = base
        self.bits = dict(bits)
        self.mask = 0
        for bit in self.bits.values():
            self.mask |= 1 << bit

    @classmethod
    def from_lane_word(cls, word, base, name=None):
        """The layout a lane-map word describes at capture base `base`.

        Raises LaneMapError for a word without the tag, with a width code other than 0,
        with a lane outside the sample's 8 bits or with two signals on one lane, and for a
        base that is not the first pin of a group of 8 in P0..P63.
        """
        if not isinstance(word, int) or not 0 <= word <= 0xFFFF_FFFF:
            raise LaneMapError("a lane-map word is 32 bits; got %r" % (word,))
        tag = word >> LANE_WORD_TAG_SHIFT
        if tag != LANE_WORD_TAG:
            raise LaneMapError("bits 31:24 are $%02X, not the lane-map tag $%02X"
                               % (tag, LANE_WORD_TAG))
        width_code = (word >> LANE_WORD_WIDTH_SHIFT) & 0xF
        if width_code:
            raise LaneMapError("the width code in bits 23:20 is %d; only 0, a group of 8 "
                               "pins, is known" % width_code)
        bits = {}
        owner = {}
        for signal, shift in LANE_WORD_FIELDS:
            lane = (word >> shift) & 0x1F
            if lane >= LANE_WORD_LANES:
                raise LaneMapError("%s is on lane %d, outside the sample's lanes 0..%d"
                                   % (signal, lane, LANE_WORD_LANES - 1))
            if lane in owner:
                raise LaneMapError("%s and %s are both on lane %d"
                                   % (owner[lane], signal, lane))
            owner[lane] = signal
            bits[signal] = lane
        if not isinstance(base, int) or base % BASE_STEP or not 0 <= base <= BASE_MAX:
            raise LaneMapError("the capture base P%s is not a multiple of %d in 0..%d"
                               % (base, BASE_STEP, BASE_MAX))
        return cls(name or "lane-map-%08X-base-%d" % (word, base), base, bits)

    def lane_word(self):
        """This layout's lanes as a lane-map word (the base is not part of the word)."""
        word = LANE_WORD_TAG << LANE_WORD_TAG_SHIFT
        for signal, shift in LANE_WORD_FIELDS:
            word |= (self.bits[signal] & 0x1F) << shift
        return word

    def chanmap_text(self):
        """Lanes in ascending bit order: `b0=MOSI,b1=MISO,b4=CS,b7=SCK`."""
        return ",".join("b%d=%s" % (bit, sig)
                        for sig, bit in sorted(self.bits.items(), key=lambda kv: kv[1]))


# The mirror harness's landed pads: base P48, lanes 2..5. Header text is
# `b2=MISO,b3=MOSI,b4=CS,b5=SCK`.
LAYOUT_LANDED_PAD = Layout("landed-pad", CAP_BASE, CHAN_BITS)

# The nearest-neighbour form: base P56. MOSI (P59) is routed to P56, MISO (P58) to
# P57, CS (P60) is read directly, SCK (P61) is routed to P63. Lanes 2, 3, 5 and 6 are
# not SD lanes.
LAYOUT_BASE56 = Layout("base-56", 56, {"MOSI": 0, "MISO": 1, "CS": 4, "SCK": 7})

LAYOUTS = {LAYOUT_LANDED_PAD.name: LAYOUT_LANDED_PAD, LAYOUT_BASE56.name: LAYOUT_BASE56}

# The capture's streamer NCO word for one sample per sysclk. A capture taken at
# any other rate has a different sample-to-sysclk scale, and every interval this
# module states in sysclks would be wrong by that scale.
XFRQ_FULL_RATE = 0x8000_0000

SECTOR_SIZE = 512

# Command bytes, as they appear on MOSI.
CMD17_READ_SINGLE = 17
CMD24_WRITE_SINGLE = 24

TOKEN_START_BLOCK = 0xFE
DATA_ACCEPTED = 0x05
DATA_CRC_ERROR = 0x0B
DATA_WRITE_ERROR = 0x0D


# ---------------------------------------------------------------------------
# CRCs. Both are the named standards; neither is this project's invention.
# ---------------------------------------------------------------------------
def crc7_command(five_bytes):
    """CRC-7 over the command's first five bytes: poly x^7+x^3+1 (0x09), init 0.

    The wire byte is this value shifted left one and OR'd with the stop bit, so
    a command frame's last byte is (crc7 << 1) | 1.
    """
    crc = 0
    for byte in five_bytes:
        for shift in range(7, -1, -1):
            top = (crc >> 6) & 1
            crc = (crc << 1) & 0x7F
            if top ^ ((byte >> shift) & 1):
                crc ^= 0x09
    return crc


def crc16_ccitt_zero(data):
    """CRC-16/CCITT with init 0x0000 -- the SD data-block CRC (a.k.a. XMODEM).

    Poly 0x1021, MSB-first, no reflection, no final XOR. Its standard check
    value over "123456789" is 0x31C3, which the tests assert.

    This is NOT the CRC-16/CCITT-FALSE that the .cap transfer envelope uses for
    its per-line checksum: that one inits 0xFFFF. Two different standards, one
    polynomial, and confusing them produces a decoder that reports every card in
    the drawer as returning bad data.
    """
    crc = 0x0000
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


# ---------------------------------------------------------------------------
# Waveform construction
# ---------------------------------------------------------------------------
class Waveform:
    """An event list rendered into samples, so every edge lands where placed.

    An edge scheduled at index i means samples[i] is the FIRST sample carrying
    the new level. That is the same convention the decoder's transition finder
    uses, so a placed index and a decoded index are directly comparable with no
    off-by-one to reason about at either end.
    """

    def __init__(self, initial_levels, layout=None):
        self.layout = layout or LAYOUT_LANDED_PAD
        self.levels = dict(initial_levels)
        self.events = []

    def set(self, index, name, level):
        if index < 0:
            raise ValueError("edge on %s scheduled before the capture opens (index %d)"
                             % (name, index))
        self.events.append((index, name, 1 if level else 0))

    def render(self, length):
        state = 0
        for name, level in self.levels.items():
            if level:
                state |= 1 << self.layout.bits[name]
        buf = bytearray(length)
        events = sorted(self.events, key=lambda e: e[0])
        pos = 0
        k = 0
        while k < len(events):
            index = events[k][0]
            if index >= length:
                raise ValueError("edge at %d falls outside the %d-sample capture"
                                 % (index, length))
            for j in range(pos, index):
                buf[j] = state
            while k < len(events) and events[k][0] == index:
                _, name, level = events[k]
                bit = 1 << self.layout.bits[name]
                state = (state | bit) if level else (state & ~bit & 0xFF)
                k += 1
            pos = index
        for j in range(pos, length):
            buf[j] = state
        return bytes(buf)


def _bits_of(data):
    """MSB-first bit stream, which is the order every SPI byte travels in."""
    out = []
    for byte in data:
        for shift in range(7, -1, -1):
            out.append((byte >> shift) & 1)
    return out


class Config(object):
    """Every knob, with the default that reproduces a healthy transaction.

    Defaults are chosen to be legible rather than to imitate one card: hp=7 is
    the driver's production half-period at 320 MHz, and a 3-sysclk card launch
    reproduces the one loop delay this project has actually measured (10 sysclks
    from SCK rise at hp=7).
    """

    def __init__(self, **kw):
        # --- timebase and clock grid -------------------------------------
        self.sysclk = 320_000_000
        self.hp = 7                      # SCK half period, in samples

        # --- CS envelope ---------------------------------------------------
        self.pre_idle = 64               # quiet samples before anything happens
        self.deselected_clocks = 8       # priming byte the driver clocks CS-HIGH
        self.cs_setup = 120              # CS fall -> first SCK rise
        self.cs_hold = 90                # last SCK rise -> CS rise
        self.reselect = 400              # CS rise -> next CS fall
        self.trailer_idle = 64

        # --- launch relationships ------------------------------------------
        # Offsets are measured from the SCK FALL that launches the bit, because
        # that is where an SPI mode-0 endpoint shifts. A measurement quoted from
        # the preceding RISE therefore reads hp + offset.
        self.launch = 3                  # card MISO launch, smart-pin regime
        self.burst_launch = 3            # card MISO launch, streamer regime
        self.tx_offset = 0               # host MOSI launch, smart-pin regime
        self.burst_tx_offset = 0         # host MOSI launch, streamer regime
        # Per-run override of the smart-pin card launch, keyed by the builder's run name
        # ("r1", "token-poll", "crc", ...). A run named here launches its MISO bits `launch`
        # sysclks after the SCK fall, so the setup to the sampling rise is hp - that value.
        self.phase_launch = {}
        # Per-bit extra launch delay on the streamer burst: a callable taking the bit index
        # (0..4095) and returning sysclks added to burst_launch, or None for none. It is what
        # gives a capture a known, non-zero bit-to-bit spread of transition times.
        self.burst_jitter = None

        # --- driver-side gaps ------------------------------------------------
        self.byte_gap = 1500             # extra idle between smart-pin bytes
        self.t_entry = 400               # last poll SCK rise -> first burst SCK
        self.t_exit = 640                # last burst SCK rise -> first CRC SCK

        # --- protocol content -------------------------------------------------
        self.command = CMD17_READ_SINGLE
        self.arg = 0x0000_0F14
        self.command_crc = None          # None = the correct CRC-7 for this frame
        self.r1_wait_bytes = 1           # $FF bytes before R1 arrives
        self.r1 = 0x00
        self.poll_bytes = 2              # $FF bytes before the $FE start token
        self.payload = None              # None = the built-in position stamp
        self.payload_crc = None          # None = the correct CRC-16
        self.data_response = DATA_ACCEPTED
        self.busy_bytes = 3
        self.busy_release_bit = 3        # which bit of the release byte frees MISO
        self.trailing_bytes = 1          # whole bytes clocked after busy release
        self.omit_trailing_clocks = False  # drop CS straight after the response

        # --- deliberate faults, so the negative limb is reachable ------------
        self.slip_bits = 0               # rotate the WIRE payload vs the reference
        self.first_bit_late = None       # write: drive burst bit 0 N samples LATE
        self.rebuild_clocks = 0          # emit SCK edges inside the rebuild gap

        # --- header -------------------------------------------------------
        self.arm = "EXPORT_CAP+CAPTURE"
        self.header_extra = {}
        self.layout = LAYOUT_LANDED_PAD  # LAYOUT_BASE56 for the neighbour form

        for key, value in kw.items():
            if not hasattr(self, key):
                raise TypeError("unknown synthesizer knob %r" % key)
            setattr(self, key, value)


def position_stamped_sector(seed=0x0F14):
    """A sector whose every byte encodes its own offset.

    An alternating pattern is identical to its own one-bit rotation, so a
    fixture built from one cannot show a bit slip -- which is the single defect
    a write capture exists to look for. This content differs from every rotation
    of itself, and its first bit is 1 so the burst's opening MOSI edge is a real
    transition rather than a level the pre-burst hold already established.
    """
    out = bytearray(SECTOR_SIZE)
    for i in range(SECTOR_SIZE):
        out[i] = (0x80 | ((i * 7 + (seed & 0xFF)) & 0x7F)) & 0xFF
    return bytes(out)


def rotate_bits(data, amount):
    """Rotate a byte string left by `amount` WHOLE BITS, wrapping at the end.

    This is what a one-bit index error does to a captured block, and generating
    it here is what lets a measurement's slip detector be proven rather than
    assumed.
    """
    if amount == 0:
        return bytes(data)
    bits = _bits_of(data)
    n = len(bits)
    amount %= n
    bits = bits[amount:] + bits[:amount]
    out = bytearray(len(data))
    for i in range(len(data)):
        value = 0
        for j in range(8):
            value = (value << 1) | bits[i * 8 + j]
        out[i] = value
    return bytes(out)


class SynthCapture(object):
    """Samples, the header that describes them, and what the answers are."""

    def __init__(self, kind, header, samples, ledger, expect, reference):
        self.kind = kind
        self.header = header
        self.samples = samples
        self.ledger = ledger
        self.expect = expect
        self.reference = reference


class _Builder(object):
    """Places the clock grid and records where it put every edge."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.wf = Waveform({"MISO": 1, "MOSI": 1, "CS": 1, "SCK": 0}, cfg.layout)
        self.phases = []
        self.sck_rises = []
        self.notes = {}

    def clock_run(self, name, regime, first_rise, mosi, miso,
                  gap=0, mosi_first_at=None, miso_first_at=None,
                  drive_mosi=True, drive_miso=True):
        """Clock len(mosi) bytes. `gap` is extra idle between bytes, in samples.

        Returns (rises, next_free_rise). A byte's eight rises are 2*hp apart;
        `gap` widens only the boundary between bytes, which is where this
        driver's Spin2 interpretation cost actually lands.
        """
        cfg = self.cfg
        hp = cfg.hp
        mosi_bits = _bits_of(mosi) if mosi is not None else None
        miso_bits = _bits_of(miso) if miso is not None else None
        count = len(mosi_bits if mosi_bits is not None else miso_bits)
        rises = []
        rise = first_rise
        for i in range(count):
            if i and i % 8 == 0:
                rise += gap
            rises.append(rise)
            self.wf.set(rise, "SCK", 1)
            self.wf.set(rise + hp, "SCK", 0)
            if drive_mosi and mosi_bits is not None:
                when = rise - hp + cfg.tx_offset if regime == "smartpin" \
                    else rise - hp + cfg.burst_tx_offset
                if i == 0 and mosi_first_at is not None:
                    when = mosi_first_at
                self.wf.set(when, "MOSI", mosi_bits[i])
            if drive_miso and miso_bits is not None:
                if regime == "smartpin":
                    when = rise - hp + cfg.phase_launch.get(name, cfg.launch)
                else:
                    when = rise - hp + cfg.burst_launch
                    if cfg.burst_jitter is not None:
                        when += cfg.burst_jitter(i)
                if i == 0 and miso_first_at is not None:
                    when = miso_first_at
                self.wf.set(when, "MISO", miso_bits[i])
            rise += 2 * hp
        self.sck_rises.extend(rises)
        self.phases.append({
            "name": name,
            "regime": regime,
            "first_rise": rises[0],
            "last_rise": rises[-1],
            "rises": rises,
            "mosi": bytes(mosi) if mosi is not None else None,
            "miso": bytes(miso) if miso is not None else None,
        })
        return rises, rise - 2 * hp + 16 * hp   # next byte's first rise, no gap


def _command_frame(cfg):
    frame = bytearray()
    frame.append(0x40 | cfg.command)
    frame.append((cfg.arg >> 24) & 0xFF)
    frame.append((cfg.arg >> 16) & 0xFF)
    frame.append((cfg.arg >> 8) & 0xFF)
    frame.append(cfg.arg & 0xFF)
    if cfg.command_crc is None:
        frame.append((crc7_command(frame) << 1) | 1)
    else:
        frame.append(cfg.command_crc & 0xFF)
    return bytes(frame)


def _header(cfg, kind, nsamples):
    header = {
        "capver": str(cap_extract.CAP_GRAMMAR_VERSION),
        "capseq": "0",
        "chanmap": cfg.layout.chanmap_text(),
        "base": str(cfg.layout.base),
        "chanbase": str(cfg.layout.base),
        "width": "8",
        "samples": str(nsamples),
        "sysclk": str(cfg.sysclk),
        "hp": str(cfg.hp),
        "cellgap": str(cfg.hp * 2),
        "spihz": str(cfg.sysclk // (2 * cfg.hp)),
        "xfrq": "%08X" % XFRQ_FULL_RATE,
        "arm": cfg.arm,
        "fixture": "synthetic-transaction",
        "synth_kind": kind,
        "synth_slip_bits": str(cfg.slip_bits),
    }
    header.update(cfg.header_extra)
    return header


def _append_cmd13(b, cfg, cs_fall):
    """Clock a CMD13 (SEND_STATUS) inside an already-asserted envelope.

    CMD13's SPI response is R2: R1 followed by one more status byte. It is the
    only two-byte response this driver issues, so putting a real one in every
    fixture keeps that path exercised rather than assumed.
    """
    hp = cfg.hp
    rise = cs_fall + cfg.cs_setup
    b.clock_run("reselect-prime", "smartpin", rise, b"\xFF", b"\xFF",
                gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap
    frame = bytearray([0x40 | 13, 0, 0, 0, 0])
    frame.append((crc7_command(bytes(frame)) << 1) | 1)
    b.clock_run("cmd13", "smartpin", rise, bytes(frame), b"\xFF" * 6,
                gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap
    b.clock_run("cmd13-r2", "smartpin", rise, b"\xFF" * 3, b"\xFF\x00\x00",
                gap=cfg.byte_gap)
    return b.phases[-1]["last_rise"] + hp + cfg.cs_hold


def synth_read(cfg=None):
    """A CMD17 single-block read, end to end.

    Order on the wire, which is the driver's order: a priming byte clocked with
    CS still HIGH, CS asserted, a second priming byte, the six-byte command, the
    R1 wait and R1 itself, the token poll, the $FE start token, the 512-byte
    streamer burst, two CRC bytes, then CS released and reselected.
    """
    cfg = cfg or Config()
    hp = cfg.hp
    b = _Builder(cfg)
    reference = cfg.payload if cfg.payload is not None else position_stamped_sector()
    wire_payload = rotate_bits(reference, cfg.slip_bits)
    payload_crc = cfg.payload_crc
    if payload_crc is None:
        payload_crc = crc16_ccitt_zero(wire_payload)
    crc_bytes = bytes([(payload_crc >> 8) & 0xFF, payload_crc & 0xFF])

    ledger = {}

    # --- clocks while deselected. Real, and the decoder must not mistake them
    # --- for part of the transaction.
    t = cfg.pre_idle
    if cfg.deselected_clocks:
        b.clock_run("deselected-prime", "smartpin", t, b"\xFF", b"\xFF")
        t = b.phases[-1]["last_rise"] + 2 * hp
        b.phases.pop()            # not part of any envelope; keep it out of the ledger

    cs_fall = t + 4 * hp
    b.wf.set(cs_fall, "CS", 0)
    ledger["cs_fall"] = cs_fall

    rise = cs_fall + cfg.cs_setup
    b.clock_run("prime", "smartpin", rise, b"\xFF", b"\xFF", gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap

    frame = _command_frame(cfg)
    b.clock_run("command", "smartpin", rise, frame, b"\xFF" * 6, gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap

    wait = b"\xFF" * cfg.r1_wait_bytes + bytes([cfg.r1])
    b.clock_run("r1", "smartpin", rise, b"\xFF" * len(wait), wait, gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap

    poll = b"\xFF" * cfg.poll_bytes + bytes([TOKEN_START_BLOCK])
    b.clock_run("token-poll", "smartpin", rise, b"\xFF" * len(poll), poll,
                gap=cfg.byte_gap)
    token_phase = b.phases[-1]
    ledger["token_last_rise"] = token_phase["last_rise"]

    # $FE differs from $FF in its LAST bit only, so the MISO edge that announces
    # the start token is the fall launched ahead of the token byte's eighth rise.
    ledger["token_miso_fall"] = token_phase["rises"][-1] - hp + cfg.launch

    burst_first = token_phase["last_rise"] + 2 * hp + cfg.t_entry
    b.clock_run("burst", "streamer", burst_first, None, wire_payload,
                drive_mosi=False)
    burst = b.phases[-1]

    crc_first = burst["last_rise"] + 2 * hp + cfg.t_exit
    for k in range(cfg.rebuild_clocks):
        # A rebuild happening under a live clock is a real hazard the inventory
        # flags. Emitting it on demand is how the check that looks for it gets
        # a negative limb.
        mark = burst["last_rise"] + 2 * hp + (k + 1) * (cfg.t_exit // (cfg.rebuild_clocks + 1))
        b.wf.set(mark, "SCK", 1)
        b.wf.set(mark + hp, "SCK", 0)
        b.sck_rises.append(mark)
    b.clock_run("crc", "smartpin", crc_first, b"\xFF" * 2, crc_bytes,
                gap=cfg.byte_gap)
    crc_phase = b.phases[-1]

    cs_rise = crc_phase["last_rise"] + cfg.cs_hold
    b.wf.set(cs_rise, "CS", 1)
    ledger["cs_rise"] = cs_rise

    # The reselect envelope is a real CMD13 rather than a stub. The driver
    # follows every transfer with one, so a fixture that ended at CS-rise would
    # never exercise the two-byte R2 response -- and the reselect interval this
    # section exists to make measurable would have nothing on the far side of it.
    next_fall = cs_rise + cfg.reselect
    b.wf.set(next_fall, "CS", 0)
    ledger["next_cs_fall"] = next_fall
    tail = _append_cmd13(b, cfg, next_fall)
    b.wf.set(tail, "CS", 1)
    ledger["next_cs_rise"] = tail

    length = tail + cfg.trailer_idle
    samples = b.wf.render(length)

    ledger["phases"] = b.phases
    ledger["sck_rises"] = sorted(b.sck_rises)
    ledger["burst_first_rise"] = burst["first_rise"]
    ledger["burst_last_rise"] = burst["last_rise"]

    expect = {
        "R1": cfg.cs_setup,
        "R2": hp + cfg.tx_offset,
        "R3": hp + cfg.launch,
        "R4": cfg.byte_gap,
        "R5": burst["first_rise"] - ledger["token_miso_fall"],
        "R6": burst["first_rise"] - token_phase["last_rise"] - 2 * hp,
        "R9_frame_residue": 0,
        "R9_payload_slip": cfg.slip_bits,
        "R10": hp + cfg.burst_launch,
        "R11": hp - cfg.burst_launch,
        "R12": crc_phase["first_rise"] - burst["last_rise"] - 2 * hp,
        "R13": cfg.rebuild_clocks,
        "R14": cs_rise - crc_phase["last_rise"],
        "R14_clocks": 16,
        "R15": cfg.reselect,
    }

    header = _header(cfg, "read", length)
    return SynthCapture("read", header, samples, ledger, expect, reference)


def synth_write(cfg=None):
    """A CMD24 single-block write, end to end.

    Order on the wire: the same command preamble, then the $FE start token sent
    by the host, MOSI pulled LOW while the smart pin is torn down, the 512-byte
    streamer burst, two CRC bytes, the card's data-response token, the busy
    stretch with MISO held low, its release, trailing clocks, and CS.

    The busy stretch here is a handful of bytes rather than milliseconds. A real
    write's programming time does not fit in hub RAM at full rate, and the two
    edges that bound it are measured by a driver-side cycle counter instead of
    by this instrument -- so a realistic busy length would add nothing to what
    the decoder is asked to recover.
    """
    cfg = cfg or Config(command=CMD24_WRITE_SINGLE)
    if cfg.command == CMD17_READ_SINGLE:
        cfg.command = CMD24_WRITE_SINGLE
    hp = cfg.hp
    b = _Builder(cfg)
    reference = cfg.payload if cfg.payload is not None else position_stamped_sector()
    wire_payload = rotate_bits(reference, cfg.slip_bits)
    payload_crc = cfg.payload_crc
    if payload_crc is None:
        payload_crc = crc16_ccitt_zero(wire_payload)
    crc_bytes = bytes([(payload_crc >> 8) & 0xFF, payload_crc & 0xFF])

    ledger = {}
    t = cfg.pre_idle
    if cfg.deselected_clocks:
        b.clock_run("deselected-prime", "smartpin", t, b"\xFF", b"\xFF")
        t = b.phases[-1]["last_rise"] + 2 * hp
        b.phases.pop()

    cs_fall = t + 4 * hp
    b.wf.set(cs_fall, "CS", 0)
    ledger["cs_fall"] = cs_fall

    rise = cs_fall + cfg.cs_setup
    b.clock_run("prime", "smartpin", rise, b"\xFF", b"\xFF", gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap

    frame = _command_frame(cfg)
    b.clock_run("command", "smartpin", rise, frame, b"\xFF" * 6, gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap

    wait = b"\xFF" * cfg.r1_wait_bytes + bytes([cfg.r1])
    b.clock_run("r1", "smartpin", rise, b"\xFF" * len(wait), wait, gap=cfg.byte_gap)
    rise = b.phases[-1]["last_rise"] + 2 * hp + cfg.byte_gap

    b.clock_run("start-token", "smartpin", rise, bytes([TOKEN_START_BLOCK]),
                b"\xFF", gap=cfg.byte_gap)
    token_phase = b.phases[-1]

    # pinclear/pinl pulls MOSI LOW and HOLDS it across the teardown. Note the
    # trap: the start token $FE ends in a zero bit, so MOSI is ALREADY low when
    # pinl runs and the instruction leaves no edge on the wire at all. The
    # pinclear instant is therefore not observable, and W4's window has to be
    # anchored on the last pre-burst clock instead -- which it is.
    mosi_low_at = token_phase["last_rise"] + hp + max(2, cfg.t_entry // 4)
    b.wf.set(mosi_low_at, "MOSI", 0)
    ledger["mosi_pinl"] = mosi_low_at

    burst_first = token_phase["last_rise"] + 2 * hp + cfg.t_entry
    mosi_first_at = None
    if cfg.first_bit_late is not None:
        mosi_first_at = burst_first + cfg.first_bit_late
    b.clock_run("burst", "streamer", burst_first, wire_payload, None,
                drive_miso=False, mosi_first_at=mosi_first_at)
    burst = b.phases[-1]

    crc_first = burst["last_rise"] + 2 * hp + cfg.t_exit
    b.clock_run("crc", "smartpin", crc_first, crc_bytes, b"\xFF" * 2,
                gap=cfg.byte_gap)
    crc_phase = b.phases[-1]

    rise = crc_phase["last_rise"] + 2 * hp + cfg.byte_gap
    b.clock_run("data-response", "smartpin", rise, b"\xFF",
                bytes([0xE0 | (cfg.data_response & 0x1F)]), gap=cfg.byte_gap)
    resp_phase = b.phases[-1]

    if cfg.omit_trailing_clocks:
        # The negative limb for the specification's eight-clock requirement: a
        # host that releases CS the instant the status token lands. Real enough
        # to be worth generating, since this driver has never been verified to
        # provide those clocks.
        cs_rise = resp_phase["last_rise"] + cfg.cs_hold
        b.wf.set(cs_rise, "CS", 1)
        ledger["cs_rise"] = cs_rise
        ledger["busy_onset"] = None
        ledger["busy_release"] = None
        next_fall = cs_rise + cfg.reselect
        b.wf.set(next_fall, "CS", 0)
        ledger["next_cs_fall"] = next_fall
        tail = _append_cmd13(b, cfg, next_fall)
        b.wf.set(tail, "CS", 1)
        ledger["next_cs_rise"] = tail
        length = tail + cfg.trailer_idle
        samples = b.wf.render(length)
        ledger["phases"] = b.phases
        ledger["sck_rises"] = sorted(b.sck_rises)
        ledger["burst_first_rise"] = burst["first_rise"]
        ledger["burst_last_rise"] = burst["last_rise"]
        expect = {"W9_token": cfg.data_response,
                  "W12_clocks_after_response": 0}
        return SynthCapture("write", _header(cfg, "write", length), samples,
                            ledger, expect, reference)

    # Busy: MISO held low from just after the response token until release.
    busy_first = resp_phase["last_rise"] + 2 * hp + cfg.byte_gap
    busy_len = cfg.busy_bytes + 1
    b.clock_run("busy", "smartpin", busy_first, b"\xFF" * busy_len, None,
                drive_miso=False, gap=cfg.byte_gap)
    busy_phase = b.phases[-1]
    busy_onset = resp_phase["last_rise"] + hp + cfg.launch
    b.wf.set(busy_onset, "MISO", 0)
    release_rise = busy_phase["rises"][cfg.busy_bytes * 8 + cfg.busy_release_bit]
    busy_release = release_rise - hp + cfg.launch
    b.wf.set(busy_release, "MISO", 1)
    ledger["busy_onset"] = busy_onset
    ledger["busy_release"] = busy_release

    rise = busy_phase["last_rise"] + 2 * hp + cfg.byte_gap
    trailing = max(1, cfg.trailing_bytes)
    b.clock_run("trailing", "smartpin", rise, b"\xFF" * trailing,
                b"\xFF" * trailing, gap=cfg.byte_gap)
    trail_phase = b.phases[-1]

    cs_rise = trail_phase["last_rise"] + cfg.cs_hold
    b.wf.set(cs_rise, "CS", 1)
    ledger["cs_rise"] = cs_rise
    # The reselect envelope is a real CMD13 rather than a stub. The driver
    # follows every transfer with one, so a fixture that ended at CS-rise would
    # never exercise the two-byte R2 response -- and the reselect interval this
    # section exists to make measurable would have nothing on the far side of it.
    next_fall = cs_rise + cfg.reselect
    b.wf.set(next_fall, "CS", 0)
    ledger["next_cs_fall"] = next_fall
    tail = _append_cmd13(b, cfg, next_fall)
    b.wf.set(tail, "CS", 1)
    ledger["next_cs_rise"] = tail

    length = tail + cfg.trailer_idle
    samples = b.wf.render(length)

    ledger["phases"] = b.phases
    ledger["sck_rises"] = sorted(b.sck_rises)
    ledger["burst_first_rise"] = burst["first_rise"]
    ledger["burst_last_rise"] = burst["last_rise"]

    # W5's sign convention: measured from the first burst MOSI transition to
    # the clock that should have sampled BIT 0. Positive means MOSI was driven
    # before that clock; negative means the card clocked a bit we had not sent.
    if cfg.first_bit_late is None:
        w5 = hp - cfg.burst_tx_offset
    else:
        w5 = -cfg.first_bit_late
    expect = {
        "W1": cfg.cs_setup,
        "W2": hp + cfg.launch,
        "W2_ncr_bytes": cfg.r1_wait_bytes,
        "W3": hp + cfg.tx_offset,
        "W4": burst["first_rise"] - token_phase["last_rise"],
        "W5": w5,
        "W5_payload_slip": cfg.slip_bits,
        "W6": hp + cfg.burst_tx_offset,
        "W8": crc_phase["first_rise"] - burst["last_rise"] - 2 * hp,
        "W9_token": cfg.data_response,
        "W12_clocks_after_response": (len(busy_phase["rises"])
                                      + len(trail_phase["rises"])),
        "W13": cfg.reselect,
    }

    header = _header(cfg, "write", length)
    return SynthCapture("write", header, samples, ledger, expect, reference)


# ---------------------------------------------------------------------------
# Emitting what the rest of the toolchain reads
# ---------------------------------------------------------------------------
def write_cap(path, cap):
    """Write a .cap in the extractor's own on-disk shape, digest included."""
    header = dict(cap.header)
    header["verified_bytes"] = str(len(cap.samples))
    header["verified_crc32"] = "%08X" % cap_extract.crc32_iso_hdlc(cap.samples)
    cap_extract.write_cap(path, header, cap.samples)
    return path


def build_transcript(cap, prefix=""):
    """Emit the transcript lines the P2 would have printed for this capture.

    Having the synthesizer speak the transfer envelope as well as the sample
    stream means the whole host path -- extractor, decoder, measurements -- can
    be exercised end to end without hardware.
    """
    lines = [prefix + "[[CAP-BEGIN]]"]
    header = dict(cap.header)
    items = sorted(header.items())
    for start in range(0, len(items), 6):
        chunk = items[start:start + 6]
        lines.append(prefix + "[[CAP-H]] " + " ".join("%s=%s" % kv for kv in chunk))
    seq = 0
    payload = cap.samples
    for off in range(0, len(payload), 96):
        chunk = payload[off:off + 96]
        b64 = base64.b64encode(chunk).decode("ascii")
        crc = cap_extract.crc16_ccitt_false(seq.to_bytes(4, "big") + chunk)
        lines.append(prefix + "[[CAP-D]] %06X %s %04X" % (seq, b64, crc))
        seq += 1
    lines.append(prefix + "[[CAP-END]] lines=%d bytes=%d crc32=%08X"
                 % (seq, len(payload), cap_extract.crc32_iso_hdlc(payload)))
    return lines


# ---------------------------------------------------------------------------
# Self-tests: the synthesizer checking itself, before anything trusts it
# ---------------------------------------------------------------------------
def _transitions(samples, bit):
    out = []
    prev = (samples[0] >> bit) & 1
    for i in range(1, len(samples)):
        cur = (samples[i] >> bit) & 1
        if cur != prev:
            out.append((i, cur))
            prev = cur
    return out


def selftest():
    """Invariants of the generator itself. All are false-negative-only: a
    healthy generator cannot fail one, and a broken one cannot pass by luck."""
    passed, failed = [], []

    def check(name, condition, detail=""):
        (passed if condition else failed).append((name, detail))

    for layout, kind, fn in [(lay, k, f) for lay in LAYOUTS.values()
                             for k, f in (("read", synth_read), ("write", synth_write))]:
        cap = fn(Config(command=CMD17_READ_SINGLE if kind == "read"
                        else CMD24_WRITE_SINGLE, layout=layout))
        samples = cap.samples
        kind = "%s/%s" % (layout.name, kind)

        undriven = 0
        for byte in samples:
            undriven |= byte & ~layout.mask & 0xFF
        check("%s: undriven channels stay at zero" % kind, undriven == 0,
              "saw bits %02X outside the mask" % undriven)

        rises = [i for i, level in _transitions(samples, layout.bits["SCK"]) if level]
        check("%s: every scheduled SCK rise is rendered" % kind,
              rises == cap.ledger["sck_rises"],
              "rendered %d, scheduled %d" % (len(rises), len(cap.ledger["sck_rises"])))

        check("%s: the header chanmap and chanbase state the layout" % kind,
              cap.header["chanmap"] == layout.chanmap_text()
              and cap.header["chanbase"] == str(layout.base))

        cs_edges = _transitions(samples, layout.bits["CS"])
        falls = [i for i, level in cs_edges if not level]
        check("%s: CS falls where the ledger says" % kind,
              falls and falls[0] == cap.ledger["cs_fall"],
              "first fall %r vs ledger %r" % (falls[:1], cap.ledger["cs_fall"]))

        burst = [p for p in cap.ledger["phases"] if p["name"] == "burst"][0]
        check("%s: the burst carries 4096 clocks" % kind,
              len(burst["rises"]) == SECTOR_SIZE * 8,
              "saw %d" % len(burst["rises"]))

        gaps = set()
        for i in range(1, len(burst["rises"])):
            gaps.add(burst["rises"][i] - burst["rises"][i - 1])
        check("%s: the burst clock grid is uniform" % kind,
              gaps == {2 * Config().hp}, "gaps seen: %s" % sorted(gaps))

    # A deliberate slip must actually change the wire content, or the fixture
    # cannot prove a slip detector works.
    clean = synth_read(Config())
    slipped = synth_read(Config(slip_bits=1))
    check("a one-bit slip changes the samples",
          clean.samples != slipped.samples)
    check("a one-bit slip leaves the reference alone",
          clean.reference == slipped.reference)
    check("the position stamp differs from its own rotation",
          position_stamped_sector() != rotate_bits(position_stamped_sector(), 1))

    check("CRC-16/CCITT (init 0) matches its check vector",
          crc16_ccitt_zero(b"123456789") == 0x31C3,
          "got %04X" % crc16_ccitt_zero(b"123456789"))
    # Six independent vectors, and none of them is ours: five are the constants
    # the driver itself carries for CMD0/8/9/10/12/55, and the CMD0 frame
    # 40 00 00 00 00 95 is published in every SD reference there is.
    crc7_vectors = [
        (bytes([0x40, 0, 0, 0, 0]), 0x95),
        (bytes([0x48, 0, 0, 0x01, 0xAA]), 0x87),
        (bytes([0x49, 0, 0, 0, 0]), 0xAF),
        (bytes([0x4A, 0, 0, 0, 0]), 0x1B),
        (bytes([0x4C, 0, 0, 0, 0]), 0x61),
        (bytes([0x77, 0, 0, 0, 0]), 0x65),
    ]
    bad = ["%02X!=%02X" % ((crc7_command(f) << 1) | 1, want)
           for f, want in crc7_vectors if ((crc7_command(f) << 1) | 1) != want]
    check("CRC-7 reproduces all six published command frame bytes",
          not bad, ", ".join(bad))

    for name, _ in passed:
        print("  PASS  %s" % name)
    for name, detail in failed:
        print("  FAIL  %s -- %s" % (name, detail))
    print("\n%d passed, %d failed" % (len(passed), len(failed)))
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Synthesize a .cap capture whose every edge index is known "
                    "before any decoder runs.")
    parser.add_argument("--kind", choices=("read", "write"), default="read")
    parser.add_argument("--out", help="write a .cap here")
    parser.add_argument("--transcript", help="write the P2-side transcript here")
    parser.add_argument("--hp", type=int, default=7, help="SCK half period, samples")
    parser.add_argument("--sysclk", type=int, default=320_000_000)
    parser.add_argument("--launch", type=int, default=3,
                        help="card MISO launch after the SCK fall, samples")
    parser.add_argument("--slip-bits", type=int, default=0,
                        help="rotate the wire payload by N whole bits")
    parser.add_argument("--first-bit-late", type=int, default=None,
                        help="write only: drive burst bit 0 N samples LATE")
    parser.add_argument("--layout", choices=sorted(LAYOUTS), default=LAYOUT_LANDED_PAD.name,
                        help="capture pin layout; its chanmap is written into the header")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    cfg = Config(hp=args.hp, sysclk=args.sysclk, launch=args.launch,
                 burst_launch=args.launch, slip_bits=args.slip_bits,
                 first_bit_late=args.first_bit_late, layout=LAYOUTS[args.layout],
                 command=CMD17_READ_SINGLE if args.kind == "read"
                 else CMD24_WRITE_SINGLE)
    cap = synth_read(cfg) if args.kind == "read" else synth_write(cfg)

    if args.out:
        write_cap(args.out, cap)
        print("  wrote %s  (%d samples)" % (args.out, len(cap.samples)))
    if args.transcript:
        with open(args.transcript, "w") as handle:
            handle.write("\n".join(build_transcript(cap)) + "\n")
        print("  wrote %s" % args.transcript)
    if not args.out and not args.transcript:
        print("  %s capture: %d samples, %d SCK rises, CS fall at %d"
              % (cap.kind, len(cap.samples), len(cap.ledger["sck_rises"]),
                 cap.ledger["cs_fall"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
