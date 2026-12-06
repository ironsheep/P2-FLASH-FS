# Bus instrument host tools

The host side of the bus instrument `RegresssionTests/instrument/isp_bus_monitor.spin2`, which
records the flash's SPI bus for the regression suite.

| File | What it is |
|---|---|
| `rec_extract.py` | Rebuilds a ring-recorder capture from a run log and unrolls it into segments. |
| `cap_decode.py`, `cap_extract.py`, `cap_synth.py` | Its SD decoder and helpers; `rec_extract.py` imports them. |
| `flash_lanes.py` | Decodes a ring capture of the flash's bus (SPI mode 3) into transactions, and reports the bus timing. |

The instrument and the first four files come unchanged from the P2-uSD-FAT32-FS project
(commit `01040090`), under the MIT license in `LICENSE`. `flash_lanes.py` is this project's.

Run with `python3 -I tools/bus_instrument/flash_lanes.py RegresssionTests/RT_bus_journal_tests.log`.
