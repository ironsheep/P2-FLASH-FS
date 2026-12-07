# P2-FLASH-FS - Certifying a Driver by Measuring It

Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

This page is a case study. It tells how we certified our flash driver by measuring what it puts on the flash's own bus, what that measurement showed us, and how you could do the same for a driver of your own. The driver runs on a Parallax Propeller 2 [P2 or P2X8C4M64P], on a Parallax P2 Edge Module (#P2-EC), against the 16 MB flash chip (a W25Q128JV) on the module. The page tells the story. The mechanics of the suite are in [Regression Suite Theory of Operations](../RegresssionTests/THEOPS.md), and we link there instead of repeating them.

## Table of Contents

On this Page:

- [The short version](#the-short-version) - what we did, in a paragraph
- [What the measurement bought us](#what-the-measurement-bought-us) - the time saved and the strength gained, with numbers
- [What the instrument does](#what-the-instrument-does) - the bus instrument, and the flash decoder we added to it
- [How it is captured](#how-it-is-captured) - one window for each audited call, and the images that ship
- [How the instrument was certified before it was trusted](#how-the-instrument-was-certified-before-it-was-trusted) - three readings that agree, and every check seen to fail
- [What we learned](#what-we-learned) - three lessons you can carry to your own driver
- [Doing it for your own driver](#doing-it-for-your-own-driver) - the parts to copy
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [Regression Suite Theory of Operations](../RegresssionTests/THEOPS.md) - the audit, the chain, the checks J1 to J7, the group end and the sealed manifest
- [Regression Tests](../RegresssionTests/README.md) - the test programs and the log of each
- [Theory of Operations](../THEOPSv2.md) - block formats, life cycles, and the rules V1 to V12 the suite checks
- [Utilities](../UTILITIES.md) - the audit and the FSCK, which run the same checker
- [Bus instrument host tools](../tools/bus_instrument/README.md) - the scripts that read the instrument's logs

## The short version

A test that writes a file and reads it back asks the driver whether the driver did right. It cannot tell you what the flash holds. So our suite reads the flash raw, with a checker that shares no decoding with the driver, and proves after each call that the call changed exactly what it should and nothing else (the reasons are in [Why the suite certifies the flash](../RegresssionTests/THEOPS.md#why-the-suite-certifies-the-flash)).

That raw check has a blind spot, and it has a cost. The blind spot is a write that leaves no mark the check reads. The cost is time: finding what changed means reading the flash. One more instrument fixed both. We record the commands the flash chip is sent (each erase, each page program, each write enable) on the chip's own pins, and the audit of each call reads the journal of those commands along with the flash.

## What the measurement bought us

Two gains came from the one instrument, and they are not the same size everywhere. We report both as measured.

### Strength

The journal names every block an erase or a page program touched, whether or not its bytes changed. A whole-flash read compares what each block holds before and after, so it cannot fail three cases that leave a block's entry unchanged: a block rewritten with the bytes it already holds, a program into the body of an erased or cancelled block, and a command that ends with the block as it was ([Reading it strictly](../RegresssionTests/THEOPS.md#reading-it-strictly) says why).

We made this concrete with a driver mutant: a copy of the driver that programs one extra page into the block below each block it writes. **RT_read_write_block_tests** fails at the audit of each of its one-, two- and three-block writes, and every one of its group ends passes. The group end is the suite's strongest whole-flash check, and it does not see this. Only the journal catches it.

It is one of 33 one-change driver mutants in the certifying run, each run against the program written to catch it. Every one failed its program, and none survived. We derived each one's first failing test from the code before the run, and 31 of the 33 failed first exactly there. The other two were caught a step earlier than we derived, by tests that the same change also reaches.

A mutant shows that the suite catches that change. It says nothing of a change nobody tried, so the count is not a coverage measure.

### Time

We built the journal for the strength. We measured the time afterwards, and did not assume it.

| Run, on a P2 Edge Module | Whole-flash audit | Journaled audit |
| --- | --- | --- |
| **RT_full_flash_tests**, the same 46 tests | about 24 min | 8 min 55 s |
| The 30 programs | about 2 h 28 min | 2 h 07 min |

The saving is large where the flash is full and small elsewhere. A whole-flash read grows with the blocks in use, because it reads each active block whole. **RT_full_flash_tests** audits every call on a full flash, and its run is nearly two thirds shorter. Across all 30 programs the saving is about 21 minutes. In the other programs the flash is mostly empty, the whole-flash read was already quick, and the journal's gain there is strength and not time.

**NOTE:** *The whole-flash column is an earlier run of the same programs, made before later fixes to the harness. These numbers compare runs, not builds.*

The journal sends no erase and no program of its own, so it costs the flash no wear. The certifying run was 30 programs and 3,335 tests, every one passing, with images built by pnut-ts v1.55.13 on a P2 Edge Module at a 320 MHz system clock. The log of each program's last run is committed beside it in [Regression Tests](../RegresssionTests/README.md); the log of **RT_full_flash_tests** is [here](../RegresssionTests/RT_full_flash_tests.log).

## What the instrument does

The bus instrument is **isp_bus_monitor.spin2**, written by **Stephen M Moraco** and released under the MIT license (copyright Iron Sheep Productions, LLC). It began in our P2-uSD-FAT32-FS project, where it records the SPI bus of an SD card. Its source here is [RegresssionTests/instrument/isp_bus_monitor.spin2](../RegresssionTests/instrument/isp_bus_monitor.spin2), and its host tools are in [tools/bus_instrument](../tools/bus_instrument/README.md).

The flash decoder (`BUS_LOG_FLASH`) is our addition to it. It makes the instrument decode the command stream of a W25Q serial flash instead of an SD card's. The decoder shares the instrument's receiver, its pin rules and its record memory.

What it does on the P2 Edge Module:

- **It needs no wire.** The flash's own pins are DO P58, DI P59, CLK P60 and CS P61. One smart pin on the free pin P57, in synchronous receive mode, reads DI and CLK through its input selectors, and CS is read on P61 itself. The instrument drives no pin.
- **It runs on a spare cog.** The decoder is its own PASM image on cog 7. A program that uses it keeps cog 7 out of `DEBUG_COGS` and moves the debugger's receive pin off P63 (`DEBUG_COGS = %0111_1111` and `DEBUG_PIN_RX = 54`).
- **It decodes each command into a 16-byte record.** The record holds the opcode, the address bytes, the count of bytes after the address, how the transaction ended and a fold of a page program's data bytes.
- **It keeps what changes the flash.** One record for each write enable (`$06`), sector erase (`$20`) and page program (`$02`). It also keeps one for each opcode the driver never sends, and one (a LOST record) for each transaction cut short or carrying bytes past what its opcode takes.
- **It counts the rest.** Reads (`$03`), status polls (`$05`) and unique-ID reads (`$4B`) are counted and not kept, along with the records lost, the runts and any overflow of the record memory.

The record layout and the counters are in the header of [flash_log.py](../tools/bus_instrument/flash_log.py), the host reader of its logs.

## How it is captured

The suite takes one window of the journal for each audited call: arm, trigger, freeze, finish. The window opens at the chain point, the end of the last passing audit, and not at the `auditBegin()` of the call. That way a change made between two audits is inside the next audit's journal and cannot hide.

At each `auditEnd()` the harness freezes and finishes the window, then makes seven checks on the records. J1 to J4 ask whether the logger saw the call at all (the record memory did not overflow, no transaction was cut short, the receiver decoded a complete byte, and one known read was decoded). J5 to J7 ask whether what it saw was legal (no opcode the driver never sends, a write enable before each erase and program, each erase and program inside the file system). The table, the strict reading and the calls too large for a window are in [The bus journal for each call](../RegresssionTests/THEOPS.md#the-bus-journal-for-each-call).

Two more pieces make the capture trustworthy.

- **The host reader.** [flash_log.py](../tools/bus_instrument/flash_log.py) decodes a logger's printed log, one line per record, and gives a verdict. Its `--compare` option checks a logger log against a ring-recorder capture of the same calls.
- **The sealed images.** The bench runs only images that were built, listed in a manifest with their md5 and size, and sealed. It compiles nothing. So the image that passed is exactly the image that ships ([How a run is certified](../RegresssionTests/THEOPS.md#how-a-run-is-certified)).

## How the instrument was certified before it was trusted

An instrument that audits your driver is one more piece of code that can be wrong. A logger that drops a command makes the audit pass on faith. So the logger has a test program of its own, **RT_bus_log_tests**, and it was run before any audit relied on it.

**Three readings that agree.** The program drives known traffic through the driver's raw methods (a block program, a one-bit program, a block erase) and checks each log two ways itself, and the host checks it a third:

1. against the commands the program itself issued: the records, in order, with each opcode, address, byte count and fold, and the counters;
2. against a raw scan of the whole flash before and after the calls, in both directions: a block that changed and that no record names is a command the logger missed, and a block a record names that did not change is a command the logger made up or misplaced;
3. on the host, against a ring capture of the same calls, read from the wires and compared by `flash_log.py --compare`.

**Every negative seen to fail.** The same program sends commands that a logger must flag, and checks that it does:

| What is sent or broken | What the logger must show |
| --- | --- |
| The JEDEC ID read (`$9F`), an opcode the driver never sends | a record flagged UNKNOWN |
| A sector erase cut short after two address bytes | a LOST record flagged SHORT |
| A write enable carrying one byte past its opcode | a LOST record flagged EXTRA |
| A page program a faulted flash wait leaves open | a record that ends at the freeze, with chip select still low |

Two builds of the program are made to fail, so that the checks are seen to fail on real material. In one (`NEG_DEAD_RECEIVER`) the receiver gets no clock: every log's record test and counter test fails, and so does the scan test of each log that changes the flash, since a block changed and no record names it. In the other (`NEG_SMALL_DEPTH`) the record memory holds 16 records, and the two logs that give 34 fail on records and on overflow. Each build fails the tests it should and no others.

**The same again, inside the audit.** We then built the journal's own checks to fail, on the board, in the full suite:

- A logger whose receiver gets no clock: every journaled `auditEnd()` fails on J3 and J4 and on nothing else.
- A record memory too small: the first audit of a block write fails on J1, and an audit with fewer records passes.
- The extra-page driver mutant of [Strength](#strength): it fails where it should, and only the journal catches it.
- A check in the checker's own program that sends an erase to the boot image's last block. It reads status register 1 first and sends the erase only while write enable is clear, so the chip ignores it and the boot image is never at risk. The journal flags it (J6 and J7), and the block's CRC is unchanged.

The builds made to fail, and the driver mutants, are described in [How a check is proven able to fail](../RegresssionTests/THEOPS.md#how-a-check-is-proven-able-to-fail).

**What this does not cover.** J7 has no negative for a block past the end of the file system: at the default size the file system ends at the flash's last block, so no address lies past it. The journal names writes and counts reads, so a read the driver should not have made is not caught. [Its limits](../RegresssionTests/THEOPS.md#its-limits) lists the rest.

## What we learned

**A check must be able to fail, and you watch it fail before you trust it.** A check that has never failed has not been shown to check. Every check in the suite has a build or a step made to fail, on real material, and we read the failure before we relied on the check. The failures also tell you what a check does not do: the dead receiver failed J3 and J4 and nothing else, which is how we knew the checks were separate.

**Measure a premise before building on it.** We expected the journal to be stronger, and built it for that. We expected it to be faster, and did not assume it: we measured it afterwards. The measurement showed the saving is real on a full flash (8 min 55 s against about 24 min) and small on a mostly empty one. The page you are reading says so because the numbers say so.

**Certification follows the image.** The bench runs only sealed, md5-listed images and never compiles. What passed is therefore exactly what ships, and a compile that differed by a stale file or a different compiler cannot slip in at the bench.

## Doing it for your own driver

The parts that carry over, whatever your driver does:

1. Find an oracle that reads the state your driver leaves without using your driver's decoding.
2. Declare what each call should change, and fail on anything else it changed.
3. If your driver talks to a device on a bus, put a recorder on the bus. A smart pin and a spare cog are enough, as here, and **isp_bus_monitor.spin2** is MIT licensed. Our flash decoder is the example to start from for another command set.
4. Test the recorder before it audits anything: known traffic, three independent readings, and each fault seen to fail.
5. Change one decision in your driver at a time and require the suite to fail at the test meant to catch it.
6. Run only sealed images on the bench.

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](../CONTRIBUTING.md)

*Last Updated: 2026-12-07*

---

> If you find this kind of written explanation useful, helpful I would be honored by your helping me out for a couple of :coffee:'s or :pizza: slices -or- you can support my efforts by contributing at my Patreon site!
>
> [![coffee](https://www.buymeacoffee.com/assets/img/custom_images/black_img.png)](https://www.buymeacoffee.com/ironsheep) &nbsp;&nbsp; -OR- &nbsp;&nbsp; [![Patreon](./images/patreon.png)](https://www.patreon.com/IronSheep?fan_landing=true)[Patreon.com/IronSheep](https://www.patreon.com/IronSheep?fan_landing=true)

---

## Disclaimer and Legal

> *Parallax, Propeller Spin, and the Parallax and Propeller Hat logos* are trademarks of Parallax Inc., dba Parallax Semiconductor
>
> This project is in no way affiliated with, authorized, maintained, sponsored or endorsed by *Parallax Inc., dba Parallax Semiconductor* or any of its affiliates or subsidiaries.

---

## License

Licensed under the MIT License.

Follow these links for more information:

### [Copyright](../copyright) | [License](../LICENSE)

[maintenance-shield]: https://img.shields.io/badge/maintainer-stephen%40ironsheep%2ebiz-blue.svg?style=for-the-badge

[license-shield]: https://img.shields.io/badge/License-MIT-yellow.svg
