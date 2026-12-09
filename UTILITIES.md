# P2-FLASH-FS - The audit and the FSCK

Two programs for the Parallax Propeller 2 [P2 or P2X8C4M64P] that check the flash chip against the format rules, and one of them repairs what it finds.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

The programs run on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) and read its flash chip. The audit reports the files and blocks the flash holds and each format rule it breaks, and it never writes. The FSCK audits the flash, repairs what it can, and audits it again. Reach for them after a power cut in the middle of a write, when a file will not open, or when `mount()` has returned `E_BAD_BLOCKS_REMOVED`. That code means `mount()` has already cancelled the blocks it found bad or unreached and the copies of a block it could not order, and removed each file that used a bad block. The audit then shows what the flash holds now, and neither program brings those files back.

[What the FSCK repairs](#what-the-fsck-repairs) lists the files it removes, and the audit shows you which files they are before anything is written.

## Table of Contents

On this Page:

- [The two programs](#the-two-programs) - what each does, and the files they need
- [What the audit checks](#what-the-audit-checks) - the rules V1 to V12, in plain words
- [What the report calls a block](#what-the-report-calls-a-block) - the terms used in the report
- [What the FSCK repairs](#what-the-fsck-repairs) - which files it keeps, which it removes, and each rule's repair
- [Building them](#building-them) - pnut-ts or FlexSpin only, why, and how to run and save the report
- [Running them](#running-them) - the order to use, and what each line says
- [Sample output](#sample-output) - a clean flash, and a flash that needed repair
- [When the FSCK leaves problems](#when-the-fsck-leaves-problems) - what `LEFT` and `PROBLEMS LEFT` mean, and what to do next
- [What they do not do](#what-they-do-not-do) - the limits
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, a first program
- [Using the API](USING.md) - open modes, where we differ from C, circular files, read-modify-write, several cogs
- [Folders](FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Theory of Operations](THEOPSv2.md) - block formats, life cycles, mount, wear leveling and the rules V1 to V12
- [Contributing](CONTRIBUTING.md) - how to send a pull request, and run or extend the tests
- [Regression Tests](RegresssionTests/README.md) - the test programs, their logs and counts

## The two programs

| File | What it is |
| --- | --- |
| **flash_fs_audit.spin2** | The audit. Reads every block of the filesystem, reports the files and the blocks it found and each rule that is broken. It never writes: it does not even mount the filesystem |
| **flash_fs_fsck.spin2** | The FSCK. Runs the audit, repairs what it can, and runs the audit again. It removes only what `mount()` removes |
| **flash_fs_fsck_utility.spin2** | The checker both programs share. It reads each block raw and decodes it from the rules in [THEOPSv2.md](THEOPSv2.md#checking-a-flash-v), and computes every CRC itself |

Both programs need the three files and **flash_fs.spin2** in one folder, and each release zip holds all four. You run them as programs; they are not objects to declare in your code.

A flash that `mount()` can mount is usually fine, and `mount()` already repairs what a power cut leaves; the audit also reports what `mount()` does not look at, such as two files with one name, and the FSCK repairs those.

## What the audit checks

Each rule has a number, which the report prints. [Theory of Operations](THEOPSv2.md#the-rules-v1-to-v12) says why each rule holds on a flash the driver wrote.

| Rule | A flash breaks it when |
| --- | --- |
| V1 | an active block's fields are out of range |
| V2 | an active block's CRC does not match |
| V3 | an ID is held by two active blocks with different lifecycles (the state a power cut leaves between a new copy and the cancel of the old one). `mount()` finishes the cancel and returns `SUCCESS` |
| V4 | an ID is held by copies the lifecycle ring cannot order: two with one lifecycle, or three or more. Damage leaves them, not a power cut. `mount()` keeps one and returns `E_BAD_BLOCKS_REMOVED` (see [What mount() repairs](THEOPSv2.md#what-mount-repairs)) |
| V5 | a file's chain is broken |
| V6 | a body block is on the chains of two files |
| V7 | an active block is reached by no file |
| V8 | two files have one name |
| V9 | a file's name is a folder of another file's name |
| V10 | a head's name, or its filename CRC, is not valid |
| V11 | a block outside the filesystem changed (not checked, see [What they do not do](#what-they-do-not-do)) |
| V12 | a file holds no byte |

The audit lists files only. A folder on the flash is a name that files lie under, with no block of its own (see [Folders](FOLDERS.md#folders)), so no folder appears in the report. V9 is the folder rule, and the `~1` names in the FSCK's output are its repair for V4, V8 and V9, and `fsck_recovered~1` is its repair for a head with no name.

An erased flash, one that was never formatted, holds nothing that breaks a rule. The audit of it prints `FILES: 0`, counts every block as erased, and ends `AUDIT: CLEAN`.

## What the report calls a block

The report counts every block of the filesystem in one class. Each class is defined in [The classes of a block](THEOPSv2.md#the-classes-of-a-block); in short:

| Term | What it is |
| --- | --- |
| block address and ID | The address is where the block sits in the filesystem, as in `block $0F47`. The ID is the block's logical number, as in `ID 3_966`, and the blocks of a file point at one another by ID |
| active | A block that is part of the filesystem now. Rules V1 to V7 apply to it |
| cancelled | A block that was freed by clearing its lifecycle bits. It held data once and is free: the next write that takes it erases it first. A cancelled block is never a problem |
| erased | A block that still reads all `$FF`. It is free |
| inactive and whole | A block written but never activated, the leftover of a write that was never committed or of a cut rewrite. It is free. `mount()` leaves it as it is, and the next write that takes it erases it first. The report shows it as a `LEFTOVER:` line |
| inactive and part written | A block whose program was cut short, so its CRC matches nothing. It is free. The report shows it as a `PARTIAL:` line |
| not read | A block the check did not read because a read failed. The report then ends `AUDIT: NOT DONE`, so it is 0 in a finished report |
| head | The first block of a file. It holds the file's name |
| chain | The blocks of one file, from its head to its last block, each naming the next by ID |
| lifecycle ring | The three lifecycle bits of an active block. Each rewrite of a block steps them round the ring `011`, `101`, `110`, and of two copies of one ID the one later in the ring is the newer |

Neither a leftover nor a part-written block counts toward the problems.

## What the FSCK repairs

The FSCK saves every file it can, and it removes only what `mount()` removes. It copies a chain two files share, renames a name two files hold, and rewrites a damaged head, and none of those loses a byte. The FSCK then runs `mount()`, which removes:

- **A file that has a bad block** (V1, V2). A block whose CRC does not match, or whose fields are out of range, is cancelled. A bad body block breaks the chain of its file, and the file is removed (V5). A bad head leaves the file's body blocks with no file, and they are cancelled (V7).
- **A file whose chain is broken** (V5): its head and every block of its chain are cancelled.
- **A block no file reaches** (V7), such as the body blocks of a write that never committed. The file that write was to replace is still whole.

There is one more thing the FSCK saves that `mount()` alone would drop. Of copies of one ID that the lifecycle ring cannot order (V4), `mount()` keeps one, cancels the rest and returns `E_BAD_BLOCKS_REMOVED`, and the FSCK first makes each copy it would cancel a file of its own.

A file the FSCK removes cannot be read first. `mount()` removes it before any call can open it, and a program that mounts the flash gets `E_BAD_BLOCKS_REMOVED` after the removal. So run the audit first, which writes nothing:

- A V5 line names the file whose chain is broken. A V1 or V2 line names the file when the bad block is a head, and shows `(none)` when it is a body block, whose file then appears on a V5 line.
- A file on a `FILE:` line is whole, and the FSCK keeps it.
- With no V1, V2, V4 or V5 line in the report, `mount()` removes no file's data. Mount from your own program, copy out what matters, and then run the FSCK.
- The files a V1, V2 or V5 line names are lost to `mount()` and to the FSCK. The extra copies a V4 line names are lost to `mount()`, and the FSCK saves each as a separate file. If a lost file matters more than the repair, stop at the audit: it changes nothing.

The FSCK does not write to a flash on which the audit finds nothing to repair, and it leaves the filesystem unmounted when it ends.

| Rule | The repair |
| --- | --- |
| V1, V2, V3, V5, V7, a write never committed | `mount()` does it: the bad block is cancelled and the file that used it is removed, the older of two copies is cancelled, a broken file is removed, a block no file reaches is cancelled. Each cancelled block is one repair |
| V6, a block on two chains | the file whose head is at the higher address gets a separate copy of its chain from the first shared block on. The other file keeps the blocks it had |
| V4, copies the ring cannot order | `mount()` would keep one copy, cancel the others and return `E_BAD_BLOCKS_REMOVED`. Before it does, the FSCK makes each copy it would cancel a separate file, named by adding `~1`, `~2` and so on to the kept file's name |
| V10, a head with a wrong filename CRC | the head is rewritten with the CRC computed from its name, its data kept |
| V10, a head with no name | the head is named `fsck_recovered~1`, then `~2`, and so on |
| V8, two files of one name | the file whose head is at the lower address is renamed by adding `~1`, `~2` and so on to the last part of its name |
| V9, a file whose name is a folder of another file | the file is renamed the same way |

A new name is the first one that no file has, that no file lies under, and that no file stands for a folder of. A name already near 127 characters has its last part shortened from its end to make room for the suffix, and the folder part stays whole. The report prints the old name and the new one.

The repairs that copy blocks need free blocks and free IDs. When the flash has too few, or no free name is left, the FSCK stops writing and shows the fault as `LEFT:`. It never runs a `mount()` that would cancel a copy whose data is not yet saved elsewhere.

A power cut during a repair leaves what `mount()` already knows how to resolve: either the files as they were, or the files as repaired. Running the FSCK again resumes the repair.

## Building them

Build both with **pnut-ts** or **FlexSpin**. The **Propeller Tool** and **PNut** cannot build them.

The checker reads and writes blocks through the driver's raw access methods, which the driver compiles only when the symbol `FLASH_FS_INCLUDE_TEST` is defined (see [Raw access](THEOPSv2.md#raw-access)). Each program defines that symbol and passes it on to the driver with `#pragma exportdef`, a directive that the **Propeller Tool** and **PNut** do not have. Built without the symbol, the driver is the same image as the one that ships. The utility images also carry the driver's test controls, although the programs never call them.

```bash
# compile with debug, in the folder that holds the three utility files and flash_fs.spin2
pnut-ts -d flash_fs_audit.spin2
pnut-ts -d flash_fs_fsck.spin2
# download the one you want to the P2 Edge Module and run it, showing its debug output
pnut-term-ts -r flash_fs_audit.bin
```

Both print their report with `DEBUG`, so it appears in the terminal as the program runs. With **FlexSpin**, compile the same files with its debug option on. The programs run the P2 at 320 MHz, the clock the driver is tested at.

To keep the report, copy it from the debug window, or run it under **pnut-term-ts** and take the session log it writes to a `logs` folder under the folder you ran it from. You will want the report if you file an issue.

## Running them

1. Run **flash_fs_audit** first. It writes nothing, so it is safe on any flash, including one that has never been formatted.
2. Read the report. A flash that ends `AUDIT: CLEAN` needs nothing. If it lists V1, V2, V4 or V5 problems, read [What the FSCK repairs](#what-the-fsck-repairs) before you go on: `mount()` and the FSCK remove the files a V1, V2 or V5 line names, and the FSCK saves the copies a V4 line names as separate files.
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
| `LEFT:` | a fault the FSCK did not repair, because that would lose data or a call failed (FSCK only; see [When the FSCK leaves problems](#when-the-fsck-leaves-problems)) |
| `FSCK:` | the FSCK's verdict: `CLEAN, <n> REPAIRS`, or `<n> PROBLEMS LEFT` (FSCK only) |

Each program ends its output with `END_SESSION`.

## Sample output

*Captured from a P2 Edge Module, with the time stamps of the debug terminal taken off.*

The audit of a clean flash that holds four files, two of them in the folder `log`:

```text
FLASH FILE SYSTEM AUDIT: reads the flash, never writes it
DRIVER: 2.2.1
NOT CHECKED: V11, a change to a block outside the file system
CHECKING: every block is read, which takes some seconds
FILES: 4
BLOCKS: 3_968 in all, 730 erased, 11 active, 3_227 cancelled
BLOCKS: 0 inactive and whole, 0 inactive and part written, 0 not read
FILE: 120 bytes, 1 blocks, head $0574, name config.txt
FILE: 9_000 bytes, 3 blocks, head $0A91, name log/day2.txt
FILE: 5_000 bytes, 2 blocks, head $0E77, name log/day1.txt
FILE: 20_000 bytes, 5 blocks, head $0ECC, name data.bin
LEFTOVERS: 0, not problems and not in the count below
AUDIT: CLEAN
```

The FSCK on a flash with two faults: two files named `notes.txt`, and a file `settings.ini` whose filename CRC has one bit wrong. Neither fault involves a bad block, so `mount()` removes nothing. Both are repaired, and no byte of any file is lost:

```text
FLASH FILE SYSTEM CHECK: audits the flash, repairs it, and audits it again
DRIVER: 2.2.1
NOT CHECKED: V11, a change to a block outside the file system
CHECKING: every block is read, which takes some seconds
BEFORE: FILES: 4, LEFTOVERS: 0
BEFORE: BLOCKS: 3_968 in all, 730 erased, 6 active, 3_232 cancelled, 0 inactive
BEFORE: PROBLEMS: 2
BEFORE: PROBLEM: V8, two files have one name, block $0F47, ID 3_966, file notes.txt
BEFORE: PROBLEM: V10, a head's name or its filename CRC is not valid, block $09AC, ID 3_965, file settings.ini
REPAIRING: the file system is unmounted while blocks are written raw
REPAIR: V10 head $09AC: filename CRC rewritten from its name settings.ini, head now at block $0009
REPAIR: V8 two files are named notes.txt: the one at the lower head block renamed notes.txt~1
REPAIRS: 2 made, 0 problems found after them
AFTER: FILES: 4, LEFTOVERS: 0
AFTER: BLOCKS: 3_968 in all, 728 erased, 6 active, 3_234 cancelled, 0 inactive
AFTER: PROBLEMS: 0
FSCK: CLEAN, 2 REPAIRS
```

The audit's read of every block, at 320 MHz:

| Flash | Time |
| --- | --- |
| nearly empty | about 6 seconds |
| full | about 12 seconds |

The FSCK reads the flash twice, so it takes that long again.

## When the FSCK leaves problems

The FSCK ends with `FSCK: <n> PROBLEMS LEFT` when the audit after the repair still finds `n` violations. Read the `AFTER:` problem lines and any `LEFT:` and `REPAIRS STOPPED:` lines above them, which say why each fault was not repaired.

- **`LEFT:`** is a fault the FSCK would have repaired only by losing data, or could not repair because a call failed. The common causes are too few free blocks or IDs for a copy of a shared chain (V6) or of a V4 copy, and no free name for a rename. The line names the rule, the block and the reason. After a `LEFT:` the FSCK writes nothing more, and it runs no `mount()` that would cancel a copy it has not saved.
- **`REPAIRS STOPPED:`** is a call that returned an error, with the driver's error text. The repairs end there.
- **A V12 file** is a file that holds no byte: the data offset of its head skips the whole chain. The FSCK writes nothing for it and counts it as a problem left, so a flash with only V12 problems ends `PROBLEMS LEFT` after an audit that wrote nothing. `delete()` finds a file by its name, cancels its chain and reads no length, so deleting it from your own program clears it.

What to do next:

1. Free space if a `LEFT:` line names free blocks or IDs, and run the FSCK again. It resumes the repair. Deleting a file takes a `mount()`, and a `mount()` cancels the V4 copies the FSCK has not saved, so if a `LEFT:` line names V4, do not mount first: file an issue with the report instead.
2. Clear a V12 file with `delete()`, and run the audit again to see `AUDIT: CLEAN`.
3. If the audit after the second FSCK still lists problems, keep the whole output, from the `DRIVER:` line to the last `FSCK:` line, with what the program did before (a power cut, a failed write, an error code). File it at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues).

## What they do not do

- **V11 is not checked.** A change to a block outside the filesystem, such as the boot image, can only be seen by comparing what was there before, and a program run once has no copy from before. Each report says so.
- **One cog, one utility at a time.** The checker keeps one copy of its tables, and a check assumes nothing else changes the flash while it runs.
- **A file that holds no byte (V12) is reported and left as it is.** The FSCK keeps the empty file and counts it as a problem left; [When the FSCK leaves problems](#when-the-fsck-leaves-problems) says how to clear it.
- **A flash that is not a v2 flash is not checked.** The checker understands only the v2 head block and the v1.4 head block.

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](CONTRIBUTING.md)

*Last Updated: 2026-12-09*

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
