# tools/bus_instrument

The host side of the bus instrument [isp_bus_monitor.spin2](../../RegresssionTests/instrument/isp_bus_monitor.spin2), which records the flash's SPI bus for the regression suite.

| Filename | Purpose | Description |
| --- | --- | --- |
| [rec_extract.py](rec_extract.py) | Rebuilds a ring-recorder capture from a run log | Unrolls the capture into segments. It imports **cap_decode.py**, **cap_extract.py** and **cap_synth.py** |
| [cap_decode.py](cap_decode.py) | The SD decoder of the ring recorder | Helper that **rec_extract.py** imports |
| [cap_extract.py](cap_extract.py) | Extracts verified `.cap` bus captures from a PNut-Term transcript | Writes a `.cap` file only when its payload verifies against the digest, and never changes the transcript. Imported by **rec_extract.py** |
| [cap_synth.py](cap_synth.py) | Synthesizes a `.cap` capture of a known SPI transaction | Builds the samples, a ledger of every edge and a table of the expected measurements, so a decoder can be tested against an answer computed beforehand. Imported by **rec_extract.py** |
| [flash_lanes.py](flash_lanes.py) | Decodes a ring capture of the flash's bus | Decodes the capture (SPI mode 3) into transactions and reports the bus timing |
| [flash_log.py](flash_log.py) | Decodes the flash logger's logs | Prints one line per record, and compares a logger log with a ring capture of the same calls |
| [test_flash_log.py](test_flash_log.py) | The tests of **flash_log.py** | Run over a real logger log and a real ring capture |
| [testdata/](testdata) | The logs that **test_flash_log.py** reads | A real logger log and a real ring capture |
| [LICENSE](LICENSE) | The MIT license of the files that come from the P2-uSD-FAT32-FS project | See Origin below |

## Origin

The instrument and the first four files in the table (**rec_extract.py**, **cap_decode.py**, **cap_extract.py** and **cap_synth.py**) come from the P2-uSD-FAT32-FS project (commit `01040090`), under the MIT license in [LICENSE](LICENSE). Those four files are unchanged. The instrument is unchanged except for the flash decoder, the `BUS_LOG_FLASH` build, which this project added. **flash_lanes.py**, **flash_log.py** and **test_flash_log.py** belong to this project.

## Running the tools

To decode a ring capture of the flash's bus and report its timing:

```bash
# decode the ring capture in the journal test's log into transactions, and report the bus timing
python3 -I tools/bus_instrument/flash_lanes.py RegresssionTests/RT_bus_journal_tests.log
```

## The flash logger's logs

**flash_log.py** reads the logs printed by a program built with the logger on the flash's bus (`BUS_LOGGER` and `BUS_LOG_FLASH`, as `RegresssionTests/RT_bus_log_tests.spin2` is). Those logs hold the `LOG CAPTURE`, `LOG READING` and `LOG COUNTS` lines and the `** LOG META` and `** LOG RECORDS` dumps, whose layout word carries the flash decoder's tag `$F1`. The tool prints each record decoded (its opcode, address, file-system block, byte count and fold), the log's counters (reads, status polls and unique-ID reads) and a verdict. A log is clean when it was finished, every row arrived, nothing overflowed, and it holds no LOST and no flagged record. A log with no record is clean only when its counters show that the decoder saw the bus.

```bash
# decode one logger log, one line per record, and give the verdict
python3 -I tools/bus_instrument/flash_log.py <logger log>
# compare a ring-recorder log with a logger log of the same calls
python3 -I tools/bus_instrument/flash_log.py --compare <ring log> <logger log> [--ring-seq N] [--log-seq N]
```

`--compare` reads one capture of a ring-recorder log through **flash_lanes.py** and one log of the logger log. Both are seq 2 by default, which is `raw_clear_bits()` followed by `raw_read_longs()`, and each holds that sequence whole. It checks that the commands the logger keeps agree in order with the ring's (opcode, address, byte count and the fold of the DI bytes), and that the ring's `$03`, `$05` and `$4B` transactions number the logger's reads, polls and ids. It refuses a wrapped ring capture. The exit code is 0 when the log is clean or the two agree, 1 when a log is not clean or anything differs (each difference is named), and 2 when the capture is refused.

To run the tests, use either of these commands:

```bash
# from this folder
python3 -I -m unittest
# or from the top of the repository
python3 -I tools/bus_instrument/test_flash_log.py
```

*Last Updated: 2026-12-07*

- [Top README](../../README.md) - Return to the top-level README for this repository
