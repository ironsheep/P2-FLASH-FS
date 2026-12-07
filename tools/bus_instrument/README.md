# tools/bus_instrument

The host side of the bus instrument [**isp_bus_monitor.spin2**](../../RegresssionTests/instrument/isp_bus_monitor.spin2), which records the flash's SPI bus for the regression suite.

| Filename | Purpose | Description |
| --- | --- | --- |
| [rec_extract.py](rec_extract.py) | Rebuilds a ring-recorder capture from a run log | Unrolls the capture into segments. It imports **cap_decode.py** and **cap_synth.py**, and **flash_lanes.py** and **flash_log.py** import it |
| [cap_decode.py](cap_decode.py) | The SD decoder of the ring recorder | Helper that **rec_extract.py** imports |
| [cap_extract.py](cap_extract.py) | Extracts verified `.cap` bus captures from a **PNut-Term** transcript | Writes a `.cap` file only when its payload verifies against the digest, and never changes the transcript. Imported by **cap_synth.py** |
| [cap_synth.py](cap_synth.py) | Synthesizes a `.cap` capture of a known SPI transaction | Builds the samples, a ledger of every edge and a table of the expected measurements, so a decoder can be tested against an answer computed beforehand. It imports **cap_extract.py**, and **rec_extract.py** and **cap_decode.py** import it |
| [flash_lanes.py](flash_lanes.py) | Decodes a ring capture of the flash's bus | Decodes the capture (SPI mode 3) into transactions and reports the bus timing |
| [flash_log.py](flash_log.py) | Decodes the flash logger's logs | Prints one line per record, and compares a logger log with a ring capture of the same calls |
| [test_flash_log.py](test_flash_log.py) | The tests of **flash_log.py** | Run over a real logger log and a real ring capture |
| [testdata/](testdata) | The logs that **test_flash_log.py** reads | A real logger log and a real ring capture |
| [LICENSE](LICENSE) | The MIT license of the files that come from the P2-uSD-FAT32-FS project | See Origin below |

The instrument runs cog 7 in one of two modes. In the **ring recorder** mode it samples the four wires of the bus into a ring that keeps the newest activity, and the host tools unroll that ring and decode it into transactions and timing. In the **logger** mode it decodes each command the flash is sent into one 16-byte record, which the regression suite's audit reads as its bus journal and which **flash_log.py** prints. [The bus journal for each call](../../RegresssionTests/THEOPS.md#the-bus-journal-for-each-call) says how the audit uses the logger.

## Origin

The instrument and the first four files in the table (**rec_extract.py**, **cap_decode.py**, **cap_extract.py** and **cap_synth.py**) come from the P2-uSD-FAT32-FS project (commit `01040090`), under the MIT license in [LICENSE](LICENSE). Those four files are unchanged. The instrument is unchanged except for the flash decoder, the `BUS_LOG_FLASH` build, which this project added. **flash_lanes.py**, **flash_log.py** and **test_flash_log.py** belong to this project.

## Running the tools

You need Python 3. The scripts use only its standard library, and none of them sets a minimum version. Run a script with `python3 -I`, as the examples do.

Each capture a program prints starts with a label line that carries a **seq**: the sequence number the program gave the capture when it printed it (`REC CAPTURE seq=2 ...` for a ring recording, `LOG CAPTURE seq=2 ...` for a logger log). One log can hold many captures, and the tools pick one by its seq.

1. **A ring recording.** The program prints the recording into its run log (the **PNut-Term** transcript): the label line, then the `** REC META` and `** REC RING` blocks. **flash_lanes.py** reads that log, calls **rec_extract.py** to rebuild each capture's segments from it, and decodes them into transactions and bus timing. Run only **flash_lanes.py**. Run **rec_extract.py** on its own only when you want the rebuilt segments, the `.cap` files (`-o DIR`) or the JSON for themselves: its decode reads the capture as an SD bus, so it means nothing on a flash capture.
2. **A logger log.** The program prints the logger's records into its run log. **flash_log.py** reads that log and prints each record with a verdict, or compares it with a ring recording of the same calls.

To decode a ring capture of the flash's bus and report its timing:

```bash
# decode the ring capture in the journal test's log into transactions, and report the bus timing
python3 -I tools/bus_instrument/flash_lanes.py RegresssionTests/RT_bus_journal_tests.log
```

## The flash logger's logs

**flash_log.py** reads the logs printed by a program built with the logger on the flash's bus (`BUS_LOGGER` and `BUS_LOG_FLASH`, as **RegresssionTests/RT_bus_log_tests.spin2** is). Those logs hold the `LOG CAPTURE`, `LOG READING` and `LOG COUNTS` lines and the `** LOG META` and `** LOG RECORDS` dumps, whose layout word carries the flash decoder's tag `$F1`. The tool prints each record decoded (its opcode, address, file-system block, byte count and fold), the log's counters (reads, status polls and unique-ID reads) and a verdict. A log is clean when it was finished, every row arrived, nothing overflowed, and it holds no LOST and no flagged record. A log with no record is clean only when its counters show that the decoder saw the bus.

```bash
# decode one logger log, one line per record, and give the verdict
python3 -I tools/bus_instrument/flash_log.py <logger log>
# compare a ring-recorder log with a logger log of the same calls
python3 -I tools/bus_instrument/flash_log.py --compare <ring log> <logger log> [--ring-seq N] [--log-seq N]
```

`--compare` reads one capture of a ring-recorder log through **flash_lanes.py** and one log of the logger log. Both are seq 2 by default, which is `raw_clear_bits()` followed by `raw_read_longs()`, and each holds that sequence whole. It checks that the commands the logger keeps agree in order with the ring's (opcode, address, byte count and the fold of the DI bytes), and that the ring's `$03`, `$05` and `$4B` transactions number the logger's reads, polls and ids. It refuses a wrapped ring capture. The exit code is 0 when the log is clean or the two agree, 1 when a log is not clean or anything differs (each difference is named), and 2 when the capture is refused.

Run the tests from this folder or from the top of the repository:

```bash
# from this folder
python3 -I -m unittest
# or from the top of the repository
python3 -I tools/bus_instrument/test_flash_log.py
```

*Last Updated: 2026-12-07*

- [Top README](../../README.md) - Return to the top-level README for this repository
