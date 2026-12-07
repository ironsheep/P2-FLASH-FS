# P2-FLASH-FS
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

**Latest Changes**

```text
v2.2.0 (2026-12-07)
- New: the folder object, flash_fs_folders.spin2, and its demo, flash_fs_folders_demo.spin2
- New: sync() and abandon() in the driver
- New: flash_fs_audit.spin2, which reports what a flash holds and every format rule it breaks without writing, and flash_fs_fsck.spin2, which repairs a flash without deleting a file's data
- New: raw_read_block(), raw_read_longs(), raw_write_block() and raw_clear_bits(), built into the driver only when FLASH_FS_INCLUDE_TEST is defined
- Changed: a name is a file or a folder, never both
- Fixed: a damaged block is never copied or rewritten; the call returns E_BAD_BLOCK
- Upgrading from v2.1? See MIGRATING.md
```

## Table of Contents

On this Page:

- [The Project](#the-project) - what the Flash FS is, and whether it fits your project
- [Flash Filesystem Features](#flash-filesystem-features) - key features of this filesystem / design goals
  - [System clock](#system-clock) - the clock range, and how long mount() takes at each clock
- [Quick start](#quick-start) - include it, mount it, use it
- [Known limits](#known-limits) - what the driver does not check
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

**Getting started**

- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, and a complete first program
- [Migrating](MIGRATING.md) - what a program written for v2.1, v2.0 or v1.4 may notice

**Using the driver**

- [Using the API](USING.md) - the open modes, how we differ from C, circular files, read-modify-write and multi-cog use
- [API Reference](flash_fs.txt) - every public method, with its parameters and error codes

**Using the folder object**

- [Folders](FOLDERS.md) - adding the object, a first program, paths, folders, the file-or-folder rule, every method, and the move from flash_fs alone or from the dual SD/flash driver
- [Folder API Reference](flash_fs_folders.txt) - every public method of the folder object, with its parameters and error codes
- [Folder demo](flash_fs_folders_demo.spin2) - an interactive terminal demo: the flash file demo's commands, with folders, `cd`, `pwd` and `tree`
- [Folder example](examples/README.md) - a short program that builds a folder tree, lists it, and moves, copies and renames files between folders

**A flash that may be damaged**

- [Utilities](UTILITIES.md) - the audit and the FSCK: what each checks and repairs, how to build and run them, and what they print

**Sizing and speed**

- [Memory Sizing Guide](./DOCs/MEMORY-SIZING-GUIDE.md) - what the driver costs in hub RAM
- [SPI Performance Analysis](./DOCs/SPI-PERFORMANCE-ANALYSIS.md) - where the time goes in a read, a write and a mount

**How it works**

- [Theory of Operations](THEOPSv2.md) - block formats, life cycles, mount and wear-leveling
- [v1.x Theory of Operations](THEOPSv1.md) - the v1 archive, kept for earlier versions
- [SPI FLASH Datasheet](./DOCs/W25Q128JV-210823.pdf) - the W25Q128JV flash chip

**The project**

- [CHANGELOG](CHANGELOG.md) - the release history
- [Regression Tests](./RegresssionTests/README.md) - the test programs and their results
- [Test Coverage](./RegresssionTests/COVERAGE.md) - which program checks which method and behavior
- [Regression Suite Theory of Operations](./RegresssionTests/THEOPS.md) - how the suite checks the flash against the format rules, and what it cannot see
- [Certifying a Driver by Measuring It](./DOCs/CERTIFYING-THE-DRIVER.md) - a case study: the bus instrument on the flash's pins, what it bought us, and how to do the same for your driver
- [Contributing](CONTRIBUTING.md) - how to send a clean pull request

## The Project

Provide a ready-to-use object, easily incorporated into your own code, that gives your Parallax Propeller 2 [P2 or P2X8C4M64P] project a filesystem. The Flash FS manages the 16 MB SPI flash chip (a W25Q128JV) on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) and gives you an ANSI-C-like file API: `open()`, `read()`, `write()`, `seek()` and `close()`, with a handle for each open file. Both modules carry the flash on pins P58 to P61. The first 512 KB of the flash stays reserved for the boot image.

An optional second object, the folder object **flash_fs_folders.spin2**, sits beside the driver and adds `/`-separated paths, a current folder for each cog and directory listings. Each object comes with an interactive demo that you drive from a terminal, and the [examples](examples/README.md) show the folder calls in a short program.

The following files can be found at the top level of this repository:

| Key Files | Description |
| --- | --- |
| [`flash_fs.spin2`](./flash_fs.spin2) | The complete FLASH driver object
| [`flash_fs_folders.spin2`](./flash_fs_folders.spin2) | The folder object: `/`-separated paths and a current folder for each cog, over the FLASH driver
| [`flash_fs.txt`](./flash_fs.txt) | Object Interface Document for the FLASH driver
| [`flash_fs_folders.txt`](./flash_fs_folders.txt) | Object Interface Document for the folder object
| [`FOLDERS.md`](./FOLDERS.md) | The folder object's page: its methods, its errors and the move from flash_fs alone or from the dual SD/flash driver
| [`flash_fs_audit.spin2`](./flash_fs_audit.spin2) | The audit: a program that reads every block and reports the files and each format rule the flash breaks, and never writes
| [`flash_fs_fsck.spin2`](./flash_fs_fsck.spin2) | The FSCK: a program that audits, repairs what it can without deleting a file's data, and audits again
| [`flash_fs_fsck_utility.spin2`](./flash_fs_fsck_utility.spin2) | The checker the audit and the FSCK share
| [`UTILITIES.md`](./UTILITIES.md) | The audit's and the FSCK's page: what they check and repair, building and running them
| [`CHANGELOG.md`](./CHANGELOG.md) | What changed in each release
| [`packages/cgsm_flash_file_demo/`](./packages/cgsm_flash_file_demo/) | Jon McPhalen's Interactive Filesystem Demo
| [`flash_fs_demo.spin2`](./flash_fs_demo.spin2) | Chip's original light-weight non-interactive demo
| [`flash_fs_folders_demo.spin2`](./flash_fs_folders_demo.spin2) | An interactive terminal demo of the folder object
| [`examples/`](./examples/) | Example programs: a short, non-interactive program using the folder object

Each [release](https://github.com/ironsheep/P2-FLASH-FS/releases) offers two zips. Each holds its files in one folder, with a **\_README\_.txt** that lists them, the **CHANGELOG.md**, the **copyright** and the **LICENSE**:

| Release zip | What it holds |
| --- | --- |
| `cgsm_flash_file_demo.zip` | The driver, `flash_fs.spin2`, its interface document, Jon McPhalen's interactive demo with its objects, and the audit and the FSCK |
| `flash_fs_folders.zip` | The driver and the folder object, `flash_fs_folders.spin2`, with both interface documents, the folder demo, and the audit and the FSCK |

Will it fit your project?

| Question | Answer |
| --- | --- |
| How big is it? | 3,968 blocks of 4 KB; up to 3,968 files; filenames of 1 to 127 characters; the largest single file is 16,221,052 bytes ([how that is worked out](THEOPSv2.md#a-file-is-comprised-of-blocks)) |
| How much hub RAM? | 34,468 bytes at the default of 2 open files, compiled with **pnut-ts** v1.55.13 ([Memory Sizing Guide](DOCs/MEMORY-SIZING-GUIDE.md#3-driver-standalone-reading-the-map-file)). The folder object adds the amount that [FOLDERS.md](FOLDERS.md#what-it-costs-in-hub-ram) gives |
| Which board? | The P2 Edge Module; the driver uses pins P58 to P61 |
| Which compilers? | **pnut-ts** v1.55.13: the driver, the folder object and the full regression suite, run on a P2 Edge ([Regression Tests](./RegresssionTests/README.md)); the demos and the example compile with no warning. **FlexSpin** 7.6.1: the driver, the folder object, the demos, the example, the audit and the FSCK compile with no warning or error. **Propeller Tool**: not tested, and it cannot build the audit or the FSCK, which need **pnut-ts** or **FlexSpin** ([Utilities](UTILITIES.md#building-them)). |

## Flash Filesystem Features

Key features of this Flash Filesystem for the P2 Edge Flash chip:

- Wear-leveling write mechanism
- Writes are structured to facilitate recovery of file structure after unplanned power failure
- Block identification is independent of a block's physical location
- Filenames are 1 to 127 characters (plus the zero terminator)
- Seeks supported
- File Append supported
- Read-Modify-Write supported, see [Features of Note](USING.md#features-of-note)
- Circular file writes supported, see [Features of Note](USING.md#features-of-note)
- Supports multi-cog use, see [Multi-cog use](USING.md#multi-cog-use)
- Bulk transfers: `read()`, `write()`, `rd_str()` and `wr_str()` move a run of bytes in each call, see [SPI Performance Analysis](DOCs/SPI-PERFORMANCE-ANALYSIS.md)
- Handle numbers count from 0 (the default) or from 1 (`HANDLE_BASE`), see [Configuring the driver](DEVELOP.md#step-3-configuring-the-driver)
- `error()` is kept per cog and holds the reason for the last failed call
- `sync()` commits every file open for writing, and `abandon()` backs out a handle's uncommitted writes
- A name is a file or a folder, never both: a call that would make it both returns E_NOT_A_DIR or E_NOT_A_FILE, see [A name is a file or a folder](FOLDERS.md#a-name-is-a-file-or-a-folder)
- **Folders:** `/`-separated paths with a current folder for each cog, and directory listings, with the folder calls of the [P2 Dual uSD FAT32 and FLASH FS](https://github.com/ironsheep/P2-Dual-uSD-FAT32-n-FLASH-FS) driver. They come from the optional **flash_fs_folders.spin2** object, which sits beside the driver: see [Folders](FOLDERS.md)
- Runs at any system clock up to 320 MHz, see [System clock](#system-clock)

### System clock

The driver runs at any system clock up to 320 MHz. Its SPI timing is counted in system clocks, so it has no lower limit: a slower clock makes every operation proportionally slower. It is certified at 320 MHz on a P2 Edge.

`mount()` reads every block of the flash, so it is the longest call most programs make, and the one to plan for at power-up. This table gives its time for a full flash:

| System clock | SPI clock | `mount()` of a full flash |
| --- | --- | --- |
| 320 MHz | 40 MHz | 5.4 s (measured) |
| 200 MHz | 25 MHz | 8.7 s |
| 160 MHz | 20 MHz | 10.8 s |
| 80 MHz | 10 MHz | 21.6 s |
| 20 MHz (RCFAST) | 2.5 MHz | 86.5 s |

The other figures are scaled from the 320 MHz measurement, since every step of a mount is counted in system clocks. A flash that holds less mounts faster, because `mount()` reads in full only the blocks in use, and at 320 MHz each block in use adds about 1.35 ms:

| Blocks in use | `mount()` at 320 MHz |
| --- | --- |
| 294 | 0.46 s (measured) |
| Half of the 3,968 | about 2.7 s (interpolated between the 294-block and full-flash measurements) |
| All 3,968 | 5.4 s (measured) |

Rates for reading and writing are in [SPI Performance Analysis](DOCs/SPI-PERFORMANCE-ANALYSIS.md).

## Quick start

Download **cgsm_flash_file_demo.zip** from the [latest release](https://github.com/ironsheep/P2-FLASH-FS/releases), copy the **flash_fs.spin2** it holds into your project, and include it in your top-level object. You simply include the file with something like:

```spin2
OBJ { Objects Used by this Object }

    flash  : "flash_fs"    ' the Flash Filesystem
```

Then mount the filesystem at the start of your application. On a flash chip that has never been formatted, call `flash.format()` once instead (it mounts for you):

```spin2
PRI main() | status

    status := flash.mount()                 ' start up the FLASH filesystem
```

[Adding to Your Project](DEVELOP.md) has the steps in full, the constants you can override and a complete first program. [Using the API](USING.md) says how each open mode behaves and where we differ from C. Upgrading? See [Migrating](MIGRATING.md). To see the driver at work first, run Jon McPhalen's interactive demo, **cgsm_flash_file_demo.spin2**, which the zip also holds.

For folders (`/`-separated paths and a current folder for each cog), download **flash_fs_folders.zip** instead. Copy the **flash_fs.spin2** and **flash_fs_folders.spin2** it holds into your project, and declare both objects from one shared constant, so that the compiler builds one driver:

```spin2
CON { files }

    FILES_OPEN = 2                                                  ' files open at one time

OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN     ' names and folders
    flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN                ' mounting, and every call on an open file

PRI main() | status

    status := flash.mount()                     ' start up the FLASH filesystem
    status := dfs.changeDirectory(@"logs")      ' relative names are now in logs/
```

[Adding the object](FOLDERS.md#adding-the-object) and the first program after it take it from there. To see folders at work first, run the interactive folder demo, **flash_fs_folders_demo.spin2**, which the zip also holds. The [examples](examples/README.md) show the folder calls in a short program.

Please Enjoy!  
*Stephen*

## Known limits

The driver does not check or handle these. They are also listed in the driver's header.

- **Two copies of an ID, at most.** A power loss part-way through moving a block leaves two blocks with one ID, and `mount()` resolves the pair by keeping the newer. It assumes no ID is held by more than two blocks.
- **A partial read does not check the CRC.** Every call that loads a whole block checks its CRC, and returns E_BAD_BLOCK on a damaged block without changing the flash. A call that reads only part of a block (a name lookup, a file size, a listing) does not, and the next `mount()` removes a damaged file.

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

## Credits

Thank you to **Chip Gracey** for the **Flash File System 16MB** written for the P2 which is the core of this filesystem.

Thank you to **Jon McPhalen** for helping to specify the customer facing API for this filesystem and for guidance in our future directions for the dual filesystem driver as well. Jon also contributed his interactive filesystem demo.

Thank you also to members of the [forum thread - "On-Board Flash File System"](https://forums.parallax.com/discussion/175470/on-board-flash-file-system#latest) for contributing ideas and guidance for implementation of this driver.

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
