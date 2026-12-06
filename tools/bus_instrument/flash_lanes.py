#!/usr/bin/env python3
"""Read a ring-recorder capture of the flash's SPI bus and report its transactions and timing.

WHAT THIS READS
---------------
A run log of a program built with the bus instrument's ring recorder (BUS_INSTRUMENT) on the
flash's pins: RegresssionTests/RT_bus_journal_tests.spin2 records the P2 Edge's flash (DO P58,
DI P59, CLK P60, CS P61) through observers P57, P56 and P63, CS read directly. rec_extract.py
(the instrument's own tool, beside this file) rebuilds each capture's segments from the log; the
lane map in the recording says which sample bit is which signal, so no wiring is named here. The
recorder's names are the SD ones: MOSI is the flash's DI, MISO its DO, SCK its CLK.

WHAT IT DECODES
---------------
SPI mode 3, as the driver runs the chip: CLK idles high, a byte is 8 rising edges with CS low,
most significant bit first. DI and DO are read at the last sample before CLK is seen high: the
driver changes DI about two sysclks after a rising edge, so at one sample per two sysclks the
first high sample can already hold the next bit. A
transaction is one CS-low period. Its first byte is the opcode; $02, $03, $20 and $4B carry three
address bytes after it.

WHAT IT REPORTS
---------------
Per capture: every transaction (opcode, address, bytes out on DI, bytes in on DO, its length) and
the figures the flash decoder of the logger rests on, each as min/max over the capture, in
sysclks (one sample is meta.sample_sysclks sysclks, 2 at the recorder's rate):
  cs_high      the CS-high time between two transactions inside one segment
  fall_to_clk  a CS fall to the first CLK edge after it
  byte_time    the first rising edge of one byte to the first of the next, within a transaction
  bit_time     one rising edge to the next, within a byte
  last_to_rise the last rising edge of a transaction to its CS rise
  clk_high_cs  CLK edges seen while CS is high (any is a hazard for a receiver left running)
A transaction whose rising-edge count is not a multiple of 8 is reported as PARTIAL. Exit 0 when
every capture was read, 1 when a segment could not be read (a hole or an overwritten start), 2
when a capture is refused.

Run:  python3 -I tools/bus_instrument/flash_lanes.py <log> [--bytes]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rec_extract  # noqa: E402

ADDRESSED = {0x02: "PAGE_PROGRAM", 0x03: "READ", 0x20: "SECTOR_ERASE", 0x4B: "UNIQUE_ID"}
NAMES = {0x05: "READ_STATUS", 0x06: "WRITE_ENABLE"}
NAMES.update(ADDRESSED)


class Txn(object):
    def __init__(self, fall):
        self.fall = fall            # sample index of the CS fall, or None when before the segment
        self.rise = None            # sample index of the CS rise, or None when after it
        self.rises = []             # sample index of each CLK rising edge
        self.first_edge = None      # sample index of the first CLK edge of either direction
        self.di_bits = []
        self.do_bits = []

    def bytes_of(self, bits):
        out = []
        for i in range(0, len(bits) - len(bits) % 8, 8):
            value = 0
            for bit in bits[i:i + 8]:
                value = (value << 1) | bit
            out.append(value)
        return out


class Span(object):
    def __init__(self):
        self.values = []

    def add(self, value):
        self.values.append(value)

    def text(self, clocks):
        if not self.values:
            return "none"
        lo, hi = min(self.values), max(self.values)
        return "%d..%d sysclks (n=%d)" % (lo * clocks, hi * clocks, len(self.values))


def decode_segment(samples, layout):
    """[Txn] of one segment, and the count of CLK edges seen with CS high."""
    cs_bit, sck_bit = layout.bits["CS"], layout.bits["SCK"]
    di_bit, do_bit = layout.bits["MOSI"], layout.bits["MISO"]
    txns = []
    edges_cs_high = 0
    prev_cs = (samples[0] >> cs_bit) & 1
    prev_sck = (samples[0] >> sck_bit) & 1
    prev_s = samples[0]
    current = None if prev_cs else Txn(None)
    for k in range(1, len(samples)):
        s = samples[k]
        cs = (s >> cs_bit) & 1
        sck = (s >> sck_bit) & 1
        if prev_cs and not cs:
            current = Txn(k)
        elif cs and not prev_cs and current is not None:
            current.rise = k
            txns.append(current)
            current = None
        if sck != prev_sck:
            if cs and prev_cs:
                edges_cs_high += 1
            elif current is not None:
                if current.first_edge is None:
                    current.first_edge = k
                if sck:
                    current.rises.append(k)
                    current.di_bits.append((prev_s >> di_bit) & 1)
                    current.do_bits.append((prev_s >> do_bit) & 1)
        prev_cs, prev_sck, prev_s = cs, sck, s
    if current is not None:
        txns.append(current)
    return txns, edges_cs_high


def describe(txn, show_bytes):
    out_bytes = txn.bytes_of(txn.di_bits)
    in_bytes = txn.bytes_of(txn.do_bits)
    op = out_bytes[0] if out_bytes else None
    words = []
    if txn.fall is None:
        words.append("(began before the segment)")
    if op is None:
        words.append("no whole byte")
    else:
        words.append("$%02X %s" % (op, NAMES.get(op, "UNKNOWN")))
        if op in ADDRESSED and len(out_bytes) >= 4:
            words.append("addr=$%06X" % ((out_bytes[1] << 16) | (out_bytes[2] << 8) | out_bytes[3]))
    words.append("out=%d" % len(out_bytes))
    words.append("in=%d" % len(in_bytes))
    if len(txn.rises) % 8:
        words.append("PARTIAL(%d rising edges)" % len(txn.rises))
    if txn.rise is None:
        words.append("(ends after the segment)")
    if show_bytes:
        words.append("DI=" + " ".join("%02X" % b for b in out_bytes))
        words.append("DO=" + " ".join("%02X" % b for b in in_bytes))
    elif op == 0x05 and len(in_bytes) >= 2:
        words.append("status=$%02X" % in_bytes[1])     # the chip drives DO from the byte after the opcode
    return " ".join(words)


def report_capture(label, meta, segs, layout, show_bytes):
    clocks = meta.sample_sysclks
    cs_high, fall_to_clk, byte_time, bit_time, last_to_rise = Span(), Span(), Span(), Span(), Span()
    partial = 0
    edges_high = 0
    unreadable = 0
    print("=== capture %s" % " ".join("%s=%s" % kv for kv in (label or {}).items()))
    for seg in segs:
        if seg.samples is None:
            unreadable += 1
            print("  segment %d: not read (%s)" % (seg.index, seg.status))
            continue
        txns, seg_edges = decode_segment(seg.samples, layout)
        edges_high += seg_edges
        print("  segment %d: %d samples, %d transactions, %d CLK edges with CS high"
              % (seg.index, len(seg.samples), len(txns), seg_edges))
        prev = None
        for txn in txns:
            print("    @%d %s" % (txn.fall if txn.fall is not None else -1, describe(txn, show_bytes)))
            if len(txn.rises) % 8:
                partial += 1
            if prev is not None and prev.rise is not None and txn.fall is not None:
                cs_high.add(txn.fall - prev.rise)
            if txn.fall is not None and txn.first_edge is not None:
                fall_to_clk.add(txn.first_edge - txn.fall)
            whole = len(txn.rises) - len(txn.rises) % 8
            for b in range(8, whole, 8):
                byte_time.add(txn.rises[b] - txn.rises[b - 8])
            for b in range(0, whole, 8):
                for i in range(b + 1, b + 8):
                    bit_time.add(txn.rises[i] - txn.rises[i - 1])
            if txn.rise is not None and txn.rises:
                last_to_rise.add(txn.rise - txn.rises[-1])
            prev = txn
    print("  cs_high      %s" % cs_high.text(clocks))
    print("  fall_to_clk  %s" % fall_to_clk.text(clocks))
    print("  byte_time    %s" % byte_time.text(clocks))
    print("  bit_time     %s" % bit_time.text(clocks))
    print("  last_to_rise %s" % last_to_rise.text(clocks))
    print("  clk_high_cs  %d edges" % edges_high)
    print("  partial      %d transactions" % partial)
    return unreadable


def main(argv=None):
    parser = argparse.ArgumentParser(description="Decode a ring-recorder capture of the flash's SPI bus.")
    parser.add_argument("transcript", help="the run log")
    parser.add_argument("--bytes", action="store_true", dest="show_bytes", help="list every byte")
    args = parser.parse_args(argv)
    with open(args.transcript, "r", errors="replace") as handle:
        captures = rec_extract.split_captures(handle.readlines())
    rc = 0
    for label, lines in captures:
        try:
            meta, _ring, segs, _frontier = rec_extract.build(rec_extract.parse_dumps(lines))
            layout = rec_extract.layout_for(meta)
        except rec_extract.RecError as exc:
            print("=== capture %s: REFUSED: %s" % (label, exc))
            rc = 2
            continue
        if report_capture(label, meta, segs, layout, args.show_bytes) and rc == 0:
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
