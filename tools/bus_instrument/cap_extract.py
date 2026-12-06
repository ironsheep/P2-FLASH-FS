#!/usr/bin/env python3
"""Extract verified .cap bus captures from a PNut-Term transcript.

Implements DOCs/Research/SD-CAP-FORMAT.md.

The guarantee this tool exists to provide: a .cap file that exists is
byte-identical to what the P2 captured. Verification happens here, at the
boundary, and the verified digest is written INTO the file -- so trust is a
property of the artifact and not of "somebody ran the extractor".

On any failure the .cap is NOT written. There is no quarantine state and no
caveated capture: either the file exists and is trusted, or it does not exist.
A partial file written with a warning becomes an analysis input the moment the
warning scrolls off.

The transcript is never modified. Payload is copied out of it, not moved.
"""

import argparse
import base64
import binascii
import datetime
import os
import re
import subprocess
import sys

CAP_GRAMMAR_VERSION = 1
# Grammar 2 adds ONE field, `payload=`, and it changes what the bytes MEAN: `samples` is
# the raw sample stream every capture has carried, `events` is the instrument's own reduced
# transition list, which is a lossless run-length encoding of the four declared channels and
# is ~180x smaller on a short window. A grammar-1 reader must NOT accept a grammar-2 events
# file -- it would decode transition longs as samples and report confident nonsense -- which
# is exactly what the version gate is for. A grammar-1 file has no `payload` field and means
# `samples`; a grammar-2 file must say which it is.
CAP_GRAMMAR_VERSIONS = (1, 2)
CAP_PAYLOAD_SAMPLES = "samples"
CAP_PAYLOAD_EVENTS = "events"

# Structure markers. Base64 spends only [A-Za-z0-9+/=], so a line carrying '[['
# is unambiguously structure and never payload. We anchor on the token wherever
# it appears in the line, which keeps us independent of whatever prefix the
# terminal harness prepends (timestamps, "Cog0", and so on).
RE_BEGIN = re.compile(r"\[\[CAP-BEGIN\]\]")
RE_HDR = re.compile(r"\[\[CAP-H\]\]\s*(?P<kv>.*?)\s*$")
RE_DATA = re.compile(
    r"\[\[CAP-D\]\]\s+(?P<seq>[0-9A-Fa-f]{6})\s+(?P<b64>[A-Za-z0-9+/=]+)\s+(?P<crc>[0-9A-Fa-f]{4})\s*$"
)
# *** THE PRODUCER'S RUNTIME ALPHABET WARNING, AND IT MUST REFUSE RATHER THAN BE SKIPPED. ***
# scan() ignores any line it does not recognise, which is right for forward
# compatibility and wrong for this one: an unrecognised warning is a discovery
# failure that renders as a clean extraction. The producer only emits this when
# capB64Alpha disagreed with the fingerprint taken at the moment the self-test
# certified it -- so every [[CAP-D]] line after that sequence was spelled with a
# table nothing vouches for, and the per-line CRC-16 cannot see it, because
# crc16Line() checksums the RAW bytes the encoder read, never the characters it
# emitted.
RE_B64BAD = re.compile(r"\[\[CAP-B64BAD\]\]\s+seq=(?P<seq>[0-9A-Fa-f]{6})")

RE_END = re.compile(
    r"\[\[CAP-END\]\]\s+lines=(?P<lines>\d+)\s+bytes=(?P<bytes>\d+)\s+crc32=(?P<crc32>[0-9A-Fa-f]{8})"
)


class CapError(Exception):
    """A verification failure. Carries the sequence number where it was seen."""

    def __init__(self, message, seq=None):
        super().__init__(message)
        self.seq = seq


def crc16_ccitt_false(data):
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection, no xorout.

    The format names a standard algorithm rather than a mechanism. The P2's
    GETCRC engine does NOT return this directly -- the driver's own SD CRC-16
    needs an XOR against a length-specific base and a bit reversal to get a
    standard value -- so a producer must compensate, or compute in software.
    That is the producer's problem, by design: a published format has to be
    implementable by someone who does not own a Propeller 2.
    """
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def crc32_iso_hdlc(data):
    """CRC-32/ISO-HDLC -- the zlib/PNG convention. Named so the host side is
    not a bespoke implementation anyone has to trust."""
    return binascii.crc32(data) & 0xFFFFFFFF


def parse_header_line(text):
    """A header line is whitespace-separated key=value pairs. Unknown keys are
    preserved, never dropped: a reader that discards what it does not recognise
    silently destroys provenance written by a newer producer."""
    fields = {}
    for token in text.split():
        if "=" not in token:
            continue
        key, _, value = token.partition("=")
        if key:
            fields[key] = value
    return fields


def git_provenance(repo_root):
    """Host-owned header fields -- the things the P2 cannot know.

    Recorded as 'unknown' rather than omitted when git is unavailable: an
    absent field and an unknowable one are different states, and only one of
    them means the tool was run outside a checkout.
    """
    def run(args):
        try:
            out = subprocess.run(
                args, cwd=repo_root, capture_output=True, text=True, timeout=10
            )
            return out.stdout.strip() if out.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    sha = run(["git", "rev-parse", "--short", "HEAD"]) or "unknown"
    status = run(["git", "status", "--porcelain"])
    if status is None:
        clean = "unknown"
    else:
        clean = "yes" if status == "" else "no"
    return {"host_tree": sha, "host_tree_clean": clean}


def verify_block(block):
    """Verify one BEGIN..END block and return its reassembled bytes.

    Raises CapError naming the sequence number at which verification failed.
    Every check here is a gate, never a warning.
    """
    header = block["header"]

    capver = header.get("capver")
    if capver is None:
        raise CapError("header carries no capver; refusing to guess the grammar")
    try:
        capver_n = int(capver)
    except ValueError:
        raise CapError("capver %r is not an integer" % capver)
    if capver_n not in CAP_GRAMMAR_VERSIONS:
        raise CapError(
            "capver %d is not a grammar version this reader knows %r; refusing "
            "rather than guessing" % (capver_n, list(CAP_GRAMMAR_VERSIONS))
        )
    payload_kind = header.get("payload")
    if capver_n == 1:
        # Grammar 1 predates the field and is samples by definition. A grammar-1 file that
        # carries the field anyway is a producer disagreeing with its own version stamp.
        if payload_kind not in (None, CAP_PAYLOAD_SAMPLES):
            raise CapError(
                "capver 1 declares payload=%s, but grammar 1 has no payload field and "
                "means samples; the producer contradicts its own version stamp"
                % payload_kind)
    elif payload_kind not in (CAP_PAYLOAD_SAMPLES, CAP_PAYLOAD_EVENTS):
        raise CapError(
            "capver 2 carries payload=%r; it must say %r or %r, because the two are "
            "read differently and guessing wrong yields confident nonsense"
            % (payload_kind, CAP_PAYLOAD_SAMPLES, CAP_PAYLOAD_EVENTS))

    # Checked BEFORE the payload is walked. The CRC-16 and CRC-32 below can both
    # pass on a capture the producer already disowned -- they measure the bytes
    # that were encoded, not the alphabet used to spell them -- so a later
    # checksum success must never be allowed to look like a clean result.
    if block.get("b64bad") is not None:
        raise CapError(
            "producer disowned its own alphabet: [[CAP-B64BAD]] at sequence %06X. "
            "capB64Alpha changed during the export, after capB64SelfTest() had "
            "certified it, so every line from there on was spelled with an "
            "uncertified table. The per-line CRC-16 cannot see this and will pass."
            % block["b64bad"],
            seq=block["b64bad"],
        )

    payload = bytearray()
    expected_seq = 0
    for seq, b64, want_crc in block["lines"]:
        if seq != expected_seq:
            # A checksum cannot see a line that never arrived. Only the
            # sequence can, which is why it exists.
            raise CapError(
                "sequence break: expected %06X, saw %06X" % (expected_seq, seq), seq=seq
            )
        try:
            chunk = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise CapError("base64 did not decode: %s" % exc, seq=seq)

        bound = seq.to_bytes(4, "big") + chunk
        got_crc = crc16_ccitt_false(bound)
        if got_crc != want_crc:
            raise CapError(
                "CRC-16 mismatch: line says %04X, payload computes %04X"
                % (want_crc, got_crc),
                seq=seq,
            )
        payload.extend(chunk)
        expected_seq += 1

    trailer = block["trailer"]
    if len(block["lines"]) != trailer["lines"]:
        raise CapError(
            "trailer says %d lines, transcript carries %d"
            % (trailer["lines"], len(block["lines"]))
        )
    if len(payload) != trailer["bytes"]:
        raise CapError(
            "trailer says %d bytes, payload reassembles to %d"
            % (trailer["bytes"], len(payload))
        )
    got32 = crc32_iso_hdlc(payload)
    if got32 != trailer["crc32"]:
        raise CapError(
            "CRC-32 mismatch: trailer says %08X, payload computes %08X"
            % (trailer["crc32"], got32)
        )
    return bytes(payload)


def scan(lines):
    """Walk a transcript and return (complete_blocks, truncated_count).

    A block that opens and never closes is a truncated run. Its completed
    predecessors are still good and are returned; the partial one is dropped.
    That asymmetry is the whole point -- a run that died half way through its
    second capture still delivered its first.
    """
    blocks = []
    truncated = []
    current = None

    for raw in lines:
        if RE_BEGIN.search(raw):
            if current is not None:
                truncated.append(current)
            current = {"header": {}, "lines": [], "trailer": None, "b64bad": None}
            continue
        if current is None:
            continue

        match = RE_HDR.search(raw)
        if match:
            current["header"].update(parse_header_line(match.group("kv")))
            continue

        match = RE_DATA.search(raw)
        if match:
            current["lines"].append(
                (
                    int(match.group("seq"), 16),
                    match.group("b64"),
                    int(match.group("crc"), 16),
                )
            )
            continue

        match = RE_B64BAD.search(raw)
        if match:
            # First one wins, matching the producer's own latch.
            if current["b64bad"] is None:
                current["b64bad"] = int(match.group("seq"), 16)
            continue

        match = RE_END.search(raw)
        if match:
            current["trailer"] = {
                "lines": int(match.group("lines")),
                "bytes": int(match.group("bytes")),
                "crc32": int(match.group("crc32"), 16),
            }
            blocks.append(current)
            current = None

    if current is not None:
        truncated.append(current)
    return blocks, truncated


def write_cap(path, header, payload):
    """Write header lines then raw bytes, with the VERIFIED digest inside.

    Rule 4 of the spec: if verification lives only in this tool's exit code,
    trust is really "somebody ran the extractor" -- process memory, which is
    what this project keeps getting burned by. Carrying the digest in the file
    lets any reader re-verify in milliseconds, years later, having inherited
    none of the context in which it was taken.
    """
    with open(path, "wb") as handle:
        for key in sorted(header):
            handle.write(("%s=%s\n" % (key, header[key])).encode("ascii", "replace"))
        handle.write(b"\n")
        handle.write(payload)


def extract(transcript_path, out_dir, repo_root, verbose=True):
    """Returns (written_paths, failures). Failures never produce a .cap."""
    with open(transcript_path, "r", errors="replace") as handle:
        lines = handle.readlines()

    blocks, truncated = scan(lines)
    # *** SAY WHERE IT STOPPED, NOT JUST THAT IT DID. ***
    # A truncated block is the signature of a run that HUNG, and the last sequence number
    # emitted localises the stall to a byte offset in the buffer. Reporting only "1 block
    # opened and never closed" throws that away. The tool should always name a sequence
    # number: on a mid-stream CRC failure it does; on truncation-at-open the number is the
    # one that is diagnostic rather than merely accurate.
    for partial in truncated if verbose else []:
        got = len(partial["lines"])
        if got:
            last = partial["lines"][-1][0]
            print(
                "  TRUNCATED -- no .cap written. Block opened, %d line(s) read, last sequence "
                "%06X (payload byte offset %d), never closed."
                % (got, last, (last + 1) * 96),
                file=sys.stderr,
            )
        else:
            print(
                "  TRUNCATED -- no .cap written. Block opened and NO data line followed; "
                "the run stopped between [[CAP-BEGIN]] and its first payload.",
                file=sys.stderr,
            )

    provenance = git_provenance(repo_root)
    stem = os.path.splitext(os.path.basename(transcript_path))[0]
    written = []
    failures = []

    for index, block in enumerate(blocks):
        try:
            payload = verify_block(block)
        except CapError as exc:
            where = "" if exc.seq is None else " at sequence %06X" % exc.seq
            failures.append("capture %d%s: %s" % (index, where, exc))
            continue

        header = dict(block["header"])
        header.update(provenance)
        header["capseq"] = header.get("capseq", str(index))
        header["verified_bytes"] = str(len(payload))
        header["verified_lines"] = str(len(block["lines"]))
        header["verified_crc32"] = "%08X" % crc32_iso_hdlc(payload)
        header["source_transcript"] = os.path.basename(transcript_path)
        header["extracted_utc"] = datetime.datetime.now(
            datetime.timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

        out_path = os.path.join(out_dir, "%s.%s.cap" % (stem, header["capseq"]))
        write_cap(out_path, header, payload)
        written.append(out_path)
        if verbose:
            print(
                "  wrote %s  (%d bytes, crc32=%s)"
                % (out_path, len(payload), header["verified_crc32"])
            )

    return written, failures


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract verified .cap captures from a transcript. "
        "The transcript is never modified."
    )
    parser.add_argument("transcript", help="PNut-Term transcript (tools/logs/*.log)")
    parser.add_argument(
        "-o", "--out-dir", default=".", help="directory for the .cap files"
    )
    args = parser.parse_args(argv)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.makedirs(args.out_dir, exist_ok=True)
    written, failures = extract(args.transcript, args.out_dir, repo_root)

    for failure in failures:
        print("  FAILED -- no .cap written: %s" % failure, file=sys.stderr)

    if not written and not failures:
        print("  no capture blocks found in %s" % args.transcript, file=sys.stderr)
        return 1
    return 2 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
