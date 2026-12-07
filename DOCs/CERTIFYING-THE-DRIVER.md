# P2-FLASH-FS - Certifying a Driver by Measuring It

Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

How we certified our flash filesystem driver by recording every command it sends to the flash chip, what that recording caught, and how you can do the same for a driver of your own.

The driver runs on the Parallax Propeller 2 [P2 or P2X8C4M64P] and manages the 16 MB flash chip (a W25Q128JV) on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB). **Chip Gracey** wrote it, and **Jon McPhalen** and I have added to it since. Every measurement here was made on a #P2-EC at a 320 MHz system clock, with images built by **pnut-ts** v1.55.13. The full mechanics of the test suite are in [Regression Suite Theory of Operations](../RegresssionTests/THEOPS.md).

## Table of Contents

On this Page:

- [Where we started](#where-we-started) - a read-back test, and the raw check that replaced it
- [Listening to the flash chip](#listening-to-the-flash-chip) - the bus instrument, and the flash decoder we added to it
- [Recording each call](#recording-each-call) - one window of commands for each audited call, and the seven checks made on it
- [Making sure the instrument tells the truth](#making-sure-the-instrument-tells-the-truth) - three independent readings, and every check made to fail
- [What it caught](#what-it-caught) - the driver mutants, and the one only the recording sees
- [What it cost, and what it saved](#what-it-cost-and-what-it-saved) - the run times, measured
- [What we learned](#what-we-learned) - three lessons you can carry to your own driver
- [Doing it for your own driver](#doing-it-for-your-own-driver) - the steps to copy
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [Regression Suite Theory of Operations](../RegresssionTests/THEOPS.md) - the audit, the chain, the checks J1 to J7, the group end and the sealed manifest
- [Regression Tests](../RegresssionTests/README.md) - the test programs and the log of each
- [Theory of Operations](../THEOPSv2.md) - block formats, life cycles, and the rules V1 to V12 the suite checks
- [Utilities](../UTILITIES.md) - the audit and the FSCK, which run the same checker
- [Bus instrument host tools](../tools/bus_instrument/README.md) - the scripts that read the instrument's logs

## Where we started

The simplest test of a filesystem writes a file and reads it back. The trouble is that the driver is reading back what the driver wrote. A write that went to the wrong block, or recorded a wrong link or length, reads back perfectly whenever the read path makes the same mistake. A read-back test tells you the driver agrees with itself, but it can't tell you what is actually on the flash.

So for v2.2.0 we rebuilt our regression suite to read the flash raw. After each call, a checker that shares no decoding with the driver compares the blocks before and after, and the audit proves that the call changed exactly what it should have and nothing else. [Why the suite certifies the flash](../RegresssionTests/THEOPS.md#why-the-suite-certifies-the-flash) explains the reasoning.

That left two problems. Some writes leave nothing a before-and-after comparison can see (I'll show you one below). And reading the flash to find what changed takes time, a lot of it once the flash fills up.

We solved both by recording the commands the driver sends to the flash chip, right at the chip's pins, and having each audit read that record along with the flash. We call the record the journal.

## Listening to the flash chip

I wrote the bus instrument, **isp_bus_monitor.spin2**, for our P2-uSD-FAT32-FS project, where it records the SPI bus of an SD card. It is released under the MIT license (copyright Iron Sheep Productions, LLC). For this project we added a flash decoder to it (`BUS_LOG_FLASH`), which teaches it the command set of a W25Q serial flash. The decoder shares the instrument's receiver, its pin rules and its record memory. The source is [RegresssionTests/instrument/isp_bus_monitor.spin2](../RegresssionTests/instrument/isp_bus_monitor.spin2), and the host tools that read its logs are in [tools/bus_instrument](../tools/bus_instrument/README.md).

Here's how it works on the P2 Edge Module:

- **No extra wiring.** The flash chip is already on P58 (DO), P59 (DI), P60 (CLK) and P61 (CS). A smart pin on the free pin P57, in synchronous receive mode, reads DI and CLK through its input selectors, and the instrument reads CS directly on P61. It drives no pin at all.
- **One spare cog.** The decoder is a PASM image running on cog 7. A program that uses it leaves cog 7 out of `DEBUG_COGS` and moves the debugger's receive pin off P63 (`DEBUG_COGS = %0111_1111` and `DEBUG_PIN_RX = 54`).
- **A 16-byte record for each command.** A record holds the opcode, the address bytes, the number of bytes after the address, how the transaction ended and, for a page program, a 32-bit fold (a rotate-and-add checksum) of the data bytes.
- **Every command that can change the flash is kept.** That means each write enable (`$06`), sector erase (`$20`) and page program (`$02`). The instrument also keeps a record of any opcode the driver never sends, and a LOST record of any transaction that is cut short or carries more bytes than its opcode takes.
- **Everything else is counted.** Reads (`$03`), status polls (`$05`) and unique-ID reads (`$4B`) are counted but not kept. The instrument also counts LOST records (whether or not there was room to keep them), runts (chip-select cycles that ended before a complete byte arrived) and records that arrived after the record memory was full.

The record layout and the counters are documented in the header of [flash_log.py](../tools/bus_instrument/flash_log.py), the host reader.

## Recording each call

The suite takes one window of the journal for each audited call: it arms the logger, triggers it, freezes it and then finishes the window. The window opens at the end of the last audit that passed, which we call the chain point, rather than at the call's `auditBegin()`. That way anything that touched the flash between two audits shows up in the next audit's journal.

At each `auditEnd()` the harness freezes and finishes the window, then makes seven checks on its records. The first four, J1 to J4, ask whether the logger saw the call properly: the record memory didn't overflow, no transaction was cut short, the receiver decoded a complete byte, and one known read was decoded. The last three, J5 to J7, ask whether what it saw was legal: the driver sent no opcode it never uses, a write enable came before every erase and program, and every erase and program landed inside the file system. [The bus journal for each call](../RegresssionTests/THEOPS.md#the-bus-journal-for-each-call) has the full table, the strict reading and the handling of calls too large for one window.

On the host, [flash_log.py](../tools/bus_instrument/flash_log.py) decodes a printed logger log, one line per record, and gives a verdict. Its `--compare` option checks a logger log against a ring-recorder capture of the same calls.

The runner also never compiles anything during a test run. It runs only images that were built ahead of time and listed in a manifest with their md5 and size (we call them sealed), so the image that passed is exactly the image that ships. [How a run is certified](../RegresssionTests/THEOPS.md#how-a-run-is-certified) has the details.

## Making sure the instrument tells the truth

An instrument that audits your driver is more code that can be wrong. If the logger drops a command, every audit that depends on it passes on faith. So before any audit used the journal, the logger got a test program of its own, **RT_bus_log_tests**.

The program drives known traffic through the driver's raw methods (a block program, a one-bit program and a block erase), and each log is checked three ways:

1. Against the commands the program issued: the records in order, with each opcode, address, byte count and fold, and the counters.
1. Against a raw scan of the whole flash before and after the calls, in both directions. A block that changed with no record naming it is a command the logger missed. A block named by a record that didn't change is a command the logger invented or put in the wrong place.
1. On the host, against a ring capture of the same calls taken from the wires, compared with `flash_log.py --compare`.

The program also sends commands that a logger must flag, and checks that it flags them:

| What is sent or broken | What the logger must show |
| --- | --- |
| The JEDEC ID read (`$9F`), an opcode the driver never sends | a record flagged UNKNOWN |
| A sector erase cut short after two address bytes | a LOST record flagged SHORT |
| A write enable carrying one byte past its opcode | a LOST record flagged EXTRA |
| A page program a faulted flash wait leaves open | a record that ends at the freeze, with chip select still low |

Then we built two broken versions of the program, to watch the checks fail on real traffic. In `NEG_DEAD_RECEIVER` the receiver gets no clock. Every log's record test and counter test fails, and so does the flash-scan test of each log that changes the flash, because a block changed that no record names. In `NEG_SMALL_DEPTH` the record memory holds only 16 records, and the two logs that produce 34 records fail on records and on overflow. Each broken build failed exactly the tests it should have, and no others.

Finally we did the same inside the full suite, on the board, against the journal checks themselves:

- A logger whose receiver gets no clock: every journaled `auditEnd()` fails on J3 and J4, and on nothing else.
- A record memory that is too small: the first audit of a block write fails on J1, while an audit with fewer records passes.
- The extra-page driver mutant from [What it caught](#what-it-caught): it fails where it should, and only the journal catches it.
- A test in the checker's program that sends an erase to the boot image's last block. It reads status register 1 first and sends the erase only while write enable is clear, so the chip ignores the erase and the boot image is never at risk. The journal flags the erase (J6 and J7), and the block's CRC is unchanged.

[How a check is proven able to fail](../RegresssionTests/THEOPS.md#how-a-check-is-proven-able-to-fail) describes every broken build and every driver mutant.

The journal does have gaps. J7 has no negative test for a block past the end of the file system: at the default size the file system ends at the flash's last block, so there is no address beyond it to try. And since the journal keeps writes and only counts reads, it won't notice a read the driver shouldn't have made. [Its limits](../RegresssionTests/THEOPS.md#its-limits) lists the rest.

## What it caught

A driver mutant is a copy of the driver with one decision changed. The clearest example programs one extra page into the block below every block a write programs. When that block is free (erased or cancelled), a whole-flash comparison can't see the extra page, because the quick read of a free block reads only two longs of it and the extra page lands past them.

With the journal, **RT_read_write_block_tests** fails at the audit of each of its one-, two- and three-block writes, because a command programmed a block that no expectation accounts for. Every one of the program's group ends still passes, and the group end (the check of the whole flash at the end of each group of tests) is the strongest whole-flash check in the suite.

The extra page is one of three kinds of write that a whole-flash comparison misses. The other two are a block rewritten with the bytes it already holds, and a command that leaves its block exactly as it was. The journal names every block an erase or a page program touched, whether or not its bytes changed, so it catches all three. [Reading it strictly](../RegresssionTests/THEOPS.md#reading-it-strictly) explains how.

The extra-page mutant was one of 33 one-change driver mutants in the final run of the v2.2.0 suite, each run against the program written to catch it. All 33 failed their programs. Before the run we worked out from the code which test each mutant should fail first, and 31 of the 33 failed exactly there. The other two were caught a step earlier, by tests the same change also reaches. A mutant only shows that the suite catches that particular change, so 33 caught is not a measure of coverage.

## What it cost, and what it saved

The journal itself sends no erase and no program, so it adds no wear to the flash.

We built the journal to make the audit stronger. We expected it to be faster as well, since it saves reading the whole flash to find what changed, so once it worked we timed it:

| Run, on a P2 Edge Module | Whole-flash audit | Journaled audit |
| --- | --- | --- |
| **RT_full_flash_tests**, the same 46 tests | about 24 min | 8 min 55 s |
| The 30 programs | about 2 h 28 min | 2 h 07 min |

**NOTE:** *The whole-flash times were measured with an earlier version of the test harness than the journaled times.*

How much it saves depends on how full the flash is. A whole-flash read grows with the number of blocks in use, because it reads each active block whole, so **RT_full_flash_tests**, which audits every call on a full flash, gains the most. In the other programs the flash is mostly empty and the whole-flash read was already quick, so there the journal adds strength rather than speed.

In that final run all 30 programs passed, 3,335 tests in all. Each program's log is committed beside it in [Regression Tests](../RegresssionTests/README.md), including [RT_full_flash_tests.log](../RegresssionTests/RT_full_flash_tests.log).

## What we learned

1. **Watch every check fail before you trust it.** Until a check has failed on something real, you don't know that it checks anything. Every check in our suite has a build or a step made to fail it, and we read each failure before relying on the check. The failures also showed us where each check stops: the dead receiver failed J3 and J4 and nothing else, which is how we knew those checks were independent of the rest.
1. **Measure the payoff instead of assuming it.** We expected the journal to be stronger, and it is. We also expected it to be faster, and it is much faster only on a full flash. Had we published the speed-up we expected rather than the one we measured, we would have overstated it.
1. **Test the exact image you ship.** The runner runs only sealed images and never compiles, so a stale file or a different compiler can't slip a different binary into the results.

## Doing it for your own driver

Here's what carries over, whatever your driver does:

1. Find an oracle: a way to read the state your driver leaves behind without using your driver's decoding.
1. Write down what each call should change, and fail the test on anything else that changed.
1. If your driver talks to a device over a bus, put a recorder on the bus. A smart pin and a spare cog were enough here, and **isp_bus_monitor.spin2** is MIT licensed, so you can start from it. Our flash decoder is a good model for decoding another command set.
1. Test the recorder before it audits anything: known traffic, three independent readings, and every fault seen to fail.
1. Change one decision in your driver at a time, and require the suite to fail at the test meant to catch it.
1. Run only the images you built and listed, so the binary that passed is the binary you ship.

If you put a recorder on your own driver's bus, please let me know what it finds!

*Stephen*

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
