# Bus instrument host tools

The host side of the bus instrument `RegresssionTests/instrument/isp_bus_monitor.spin2`, which
records the flash's SPI bus for the regression suite.

| File | What it is |
|---|---|
| `rec_extract.py` | Rebuilds a ring-recorder capture from a run log and unrolls it into segments. |
| `cap_decode.py`, `cap_extract.py`, `cap_synth.py` | Its SD decoder and helpers; `rec_extract.py` imports them. |
| `flash_lanes.py` | Decodes a ring capture of the flash's bus (SPI mode 3) into transactions, and reports the bus timing. |
| `flash_log.py` | Decodes the flash logger's logs, one line per record, and compares a logger log with a ring capture of the same calls. |
| `test_flash_log.py`, `testdata/` | `flash_log.py`'s tests, over a real logger log and a real ring capture. |

The instrument and the first four files come from the P2-uSD-FAT32-FS project (commit
`01040090`), under the MIT license in `LICENSE`. The first four files are unchanged; the
instrument is unchanged but for the flash decoder, the `BUS_LOG_FLASH` build, which this project
added. `flash_lanes.py`, `flash_log.py` and its tests are this project's.

Run with `python3 -I tools/bus_instrument/flash_lanes.py RegresssionTests/RT_bus_journal_tests.log`.

## The flash logger's logs

`flash_log.py` reads the logs a program built with the logger on the flash's bus prints
(`BUS_LOGGER` and `BUS_LOG_FLASH`, as `RegresssionTests/RT_bus_log_tests.spin2` is): the
`LOG CAPTURE`, `LOG READING` and `LOG COUNTS` lines and the `** LOG META` and `** LOG RECORDS`
dumps, whose layout word carries the flash decoder's tag `$F1`. It prints each record decoded
(its opcode, address, file-system block, byte count and fold), the log's counters (reads,
status polls, unique-ID reads) and a verdict. A log is clean when it was finished, every row
arrived, nothing overflowed, and it holds no LOST and no flagged record; a log with no record
is clean only when its counters show the decoder saw the bus.

```
python3 -I tools/bus_instrument/flash_log.py <logger log>
python3 -I tools/bus_instrument/flash_log.py --compare <ring log> <logger log> [--ring-seq N] [--log-seq N]
```

`--compare` reads one capture of a ring-recorder log through `flash_lanes.py` and one log of the
logger log (both seq 2 by default: `raw_clear_bits()` then `raw_read_longs()`, which each holds
whole), and checks that the commands the logger keeps agree in order with the ring's (opcode,
address, byte count and the fold of the DI bytes) and that the ring's `$03`, `$05` and `$4B`
transactions number the logger's reads, polls and ids. A wrapped ring capture is refused. Exit 0
when clean or in agreement, 1 on a log not clean or any difference, each named, 2 when refused.

The tests run with `python3 -I -m unittest` in this folder, or
`python3 -I tools/bus_instrument/test_flash_log.py`.
