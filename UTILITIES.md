# P2-FLASH-FS - The audit and the FSCK

Two programs for the Parallax Propeller 2 [P2 or P2X8C4M64P] that check the flash chip against the format rules, and one of them repairs what it finds.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

The programs run on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) and read its flash chip. The audit reports the files and blocks the flash holds and each format rule it breaks, and it never writes. The FSCK audits the flash, repairs what it can, and audits it again. Run them after a power cut in the middle of a write, when a file will not open, or when `mount()` has returned `E_BAD_BLOCKS_REMOVED`.

## Table of Contents

On this Page:

- [The two programs](#the-two-programs) - what each does, and the files they need
- [What the audit checks](#what-the-audit-checks) - the rules V1 to V12, in plain words
- [What the FSCK repairs](#what-the-fsck-repairs) - each rule, and how its repair keeps your data
- [Building them](#building-them) - pnut-ts or FlexSpin only, and why
- [Running them](#running-them) - the order to use, and what the report says
- [Sample output](#sample-output) - a clean flash, and a flash that needed repair
- [What they do not do](#what-they-do-not-do) - the limits
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Theory of Operations](THEOPSv2.md) - the rules V1 to V12 and what `mount()` repairs, written so that a program can check them
- [Using the API](USING.md) - the open modes, and what to do about a flash that does not mount
- [Regression Tests](RegresssionTests/README.md) - the test programs that prove the checker

## The two programs

| File | What it is |
| --- | --- |
| **flash_fs_audit.spin2** | The audit. Reads every block of the filesystem, reports the files and the blocks it found and each rule that is broken. It never writes: it does not even mount the filesystem |
| **flash_fs_fsck.spin2** | The FSCK. Runs the audit, repairs what it can without deleting the data of any file, and runs the audit again |
| **flash_fs_fsck_utility.spin2** | The checker both programs share. It reads each block raw and decodes it from the rules in [THEOPSv2.md](THEOPSv2.md#checking-a-flash-v), and computes every CRC itself |

Both programs need the three files and **flash_fs.spin2** in one folder, and each release zip holds all four. You run them as programs; they are not objects to declare in your code.

A flash that `mount()` can mount is usually fine, and `mount()` already repairs what a power cut leaves; the audit also reports what `mount()` does not look at, such as two files with one name, and the FSCK repairs those.

## What the audit checks

Each rule has a number, which the report prints. [Theory of Operations](THEOPSv2.md#the-rules-v1-to-v12) says why each rule holds on a flash the driver wrote.

| Rule | A flash breaks it when |
| --- | --- |
| V1 | an active block's fields are out of range |
| V2 | an active block's CRC does not match |
| V3 | an ID is held by two active blocks with different lifecycles (the state a power cut leaves between a new copy and the cancel of the old one) |
| V4 | an ID is held by copies the lifecycle ring cannot order |
| V5 | a file's chain is broken |
| V6 | a body block is on the chains of two files |
| V7 | an active block is reached by no file |
| V8 | two files have one name |
| V9 | a file's name is a folder of another file's name |
| V10 | a head's name, or its filename CRC, is not valid |
| V11 | a block outside the filesystem changed (not checked, see [What they do not do](#what-they-do-not-do)) |
| V12 | a file holds no byte |

The report also lists what is not a problem. A **leftover** is an inactive block from a write that was never committed, which `mount()` removes. A **part-written** block is a program cut short, which is free, and neither counts toward the problems.

## What the FSCK repairs

The FSCK never deletes a file's data: when a repair would lose a byte, it leaves the fault on the flash and shows it. The FSCK does not write to a flash on which the audit finds nothing to repair, and it leaves the filesystem unmounted when it ends.

| Rule | The repair |
| --- | --- |
| V1, V2, V3, V5, V7, a write never committed | `mount()` does it: the bad block is cancelled, the older of two copies is cancelled, a broken file is removed, a block no file reaches is cancelled. Each cancelled block is one repair |
| V6, a block on two chains | the file whose head is at the higher address gets a separate copy of its chain from the first shared block on. The other file keeps the blocks it had |
| V4, copies the ring cannot order | `mount()` would keep one copy and cancel the others. Before it does, the FSCK makes each copy it would cancel a separate file, named by adding `~1`, `~2` and so on to the kept file's name |
| V10, a head with a wrong filename CRC | the head is rewritten with the CRC computed from its name, its data kept |
| V10, a head with no name | the head is named `fsck_recovered~1`, then `~2`, and so on |
| V8, two files of one name | the second file is renamed by adding `~1`, `~2` and so on to the last part of its name |
| V9, a file whose name is a folder of another file | the file is renamed the same way |

A new name is the first one that no file has, that no file lies under, and that no file stands for a folder of. A name already near 127 characters has its last part shortened from its end to make room for the suffix, and the folder part stays whole. The report prints the old name and the new one.

The repairs that copy blocks need free blocks and free IDs. When the flash has too few, or no free name is left, the FSCK stops writing and shows the fault as `LEFT:`. It never runs a `mount()` that would cancel a copy whose data is not yet saved elsewhere.

A power cut during a repair leaves what `mount()` already knows how to resolve: either the files as they were, or the files as repaired. Running the FSCK again resumes the repair.

## Building them

Build both with **pnut-ts** or **FlexSpin**. The **Propeller Tool** and **PNut** cannot build them.

The checker reads and writes blocks through the driver's raw access methods, which the driver compiles only when the symbol `FLASH_FS_INCLUDE_TEST` is defined (see [Raw access](THEOPSv2.md#raw-access)). Each program defines that symbol and passes it on to the driver with `#pragma exportdef`, a directive that the **Propeller Tool** and **PNut** do not have. The driver you use in your programs is unchanged and builds with every compiler. The utility images also carry the raw write methods and the driver's test controls, although the programs never call them.

```bash
# compile with debug, in the folder that holds the three utility files and flash_fs.spin2
pnut-ts -d flash_fs_audit.spin2
pnut-ts -d flash_fs_fsck.spin2
```

Download the one you want to the P2 Edge Module and open the debug terminal, because both print their report with `DEBUG`. With **FlexSpin**, compile the same files with its debug option on. The programs run the P2 at 320 MHz, the clock the driver is tested at.

## Running them

1. Run **flash_fs_audit** first. It writes nothing, so it is safe on any flash, including one that has never been formatted (every block is then reported).
2. Read the report. A flash that ends `AUDIT: CLEAN` needs nothing.
3. If it reports problems, run **flash_fs_fsck**. It prints the audit as `BEFORE`, each repair, and the audit again as `AFTER`.
4. Mount the flash from your own program as usual.

Reading every block takes some seconds, and the report says so before it starts. Run one utility at a time, and with no other program using the flash.

| Report line | What it says |
| --- | --- |
| `DRIVER:` | the driver's version |
| `FILES:` and `BLOCKS:` | how many files, and how many blocks of each class |
| `FILE:` | each file with its length, its block count, its head block and its name |
| `PROBLEM:` | one violation: its rule, the rule's text, the block's address and ID, and the name of its file |
| `LEFTOVER:` and `PARTIAL:` | a block that is not a problem, as above |
| `AUDIT:` | the audit's verdict: `CLEAN`, or `<n> PROBLEMS` |
| `REPAIR:` | one repair the FSCK made (FSCK only) |
| `LEFT:` | a fault the FSCK could not repair without losing data (FSCK only) |
| `FSCK:` | the FSCK's verdict: `CLEAN, <n> REPAIRS`, or `<n> PROBLEMS LEFT` (FSCK only) |

Each program ends its output with `END_SESSION`.

## Sample output

*Captured from a P2 Edge Module, with the time stamps of the debug terminal taken off.*

The audit of a clean flash that holds four files, two of them in the folder `log`:

```text
FLASH FILE SYSTEM AUDIT: reads the flash, never writes it
DRIVER: 2.2.0
NOT CHECKED: V11, a change to a block outside the file system
CHECKING: every block is read, which takes some seconds
FILES: 4
BLOCKS: 3_968 in all, 0 erased, 11 active, 3_957 cancelled
BLOCKS: 0 inactive and whole, 0 inactive and part written, 0 not read
FILE: 120 bytes, 1 blocks, head $0B95, name config.txt
FILE: 9_000 bytes, 3 blocks, head $02D0, name log/day2.txt
FILE: 5_000 bytes, 2 blocks, head $0451, name log/day1.txt
FILE: 20_000 bytes, 5 blocks, head $031F, name data.bin
LEFTOVERS: 0, not problems and not in the count below
AUDIT: CLEAN
```

The FSCK on a flash with two faults: two files named `notes.txt`, and a file `settings.ini` whose filename CRC has one bit wrong. Both are repaired, and no byte of any file is lost:

```text
FLASH FILE SYSTEM CHECK: audits the flash, repairs it, and audits it again
DRIVER: 2.2.0
NOT CHECKED: V11, a change to a block outside the file system
CHECKING: every block is read, which takes some seconds
BEFORE: FILES: 4, LEFTOVERS: 0
BEFORE: BLOCKS: 3_968 in all, 2 erased, 6 active, 3_960 cancelled, 0 inactive
BEFORE: PROBLEMS: 2
BEFORE: PROBLEM: V8, two files have one name, block $0F7F, ID 3_966, file notes.txt
BEFORE: PROBLEM: V10, a head's name or its filename CRC is not valid, block $0F7D, ID 3_965, file settings.ini
REPAIRING: the file system is unmounted while blocks are written raw
REPAIR: V10 head $0F7D: filename CRC rewritten from its name settings.ini, head now at block $0F7B
REPAIR: V8 two files are named notes.txt: the one at the lower head block renamed notes.txt~1
REPAIRS: 2 made, 0 problems found after them
AFTER: FILES: 4, LEFTOVERS: 0
AFTER: BLOCKS: 3_968 in all, 1 erased, 6 active, 3_961 cancelled, 0 inactive
AFTER: PROBLEMS: 0
FSCK: CLEAN, 2 REPAIRS
```

A cancelled block is free: it held data once, and the next write that takes it erases it first. Reading every block took about 5.5 seconds at 320 MHz.

## What they do not do

- **V11 is not checked.** A change to a block outside the filesystem, such as the boot image, can only be seen by comparing what was there before, and a program run once has no copy from before. Each report says so.
- **One cog, one utility at a time.** The checker keeps one copy of its tables, and a check assumes nothing else changes the flash while it runs.
- **A file that holds no byte (V12) is reported and left as it is.** The FSCK keeps the empty file and counts it as a problem left.
- **A flash that is not a v2 flash is not checked.** The checker understands only the v2 head block and the v1.4 head block.

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](CONTRIBUTING.md)

*Last Updated: 2026-12-07*

---

> If you like my work and/or this has helped you in some way then feel free to help me out for a couple of :coffee:'s or :pizza: slices!
>
> [![coffee](https://www.buymeacoffee.com/assets/img/custom_images/black_img.png)](https://www.buymeacoffee.com/ironsheep) &nbsp;&nbsp; -OR- &nbsp;&nbsp; [![Patreon](./DOCs/images/patreon.png)](https://www.patreon.com/IronSheep?fan_landing=true)[Patreon.com/IronSheep](https://www.patreon.com/IronSheep?fan_landing=true)

---

## Disclaimer and Legal

> *Parallax, Propeller Spin, and the Parallax and Propeller Hat logos* are trademarks of Parallax Inc., dba Parallax Semiconductor
>
> This project is in no way affiliated with, authorized, maintained, sponsored or endorsed by *Parallax Inc., dba Parallax Semiconductor* or any of its affiliates or subsidiaries.

---

## License

Licensed under the MIT License.

Follow these links for more information:

### [Copyright](copyright) | [License](LICENSE)

[maintenance-shield]: https://img.shields.io/badge/maintainer-stephen%40ironsheep%2ebiz-blue.svg?style=for-the-badge

[license-shield]: https://img.shields.io/badge/License-MIT-yellow.svg
