# P2-FLASH-FS - Measuring Memory Consumption with pnut-ts
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

On this page you'll learn how to work out how much hub RAM the **flash_fs** driver and the optional **flash_fs_folders** object consume - the method table, the DAT buffers, the bytecodes, the stack a call takes and the total runtime footprint - using the **pnut-ts** compiler's `-m` (map) and `-l` (listing) output files.

The figures below are for the driver alone, except [Section 10](#10-the-folder-object), which covers the folder object, and the folder rows of What You Pay and of Sections 5, 7 and 9.

- **Compiler**: **pnut-ts** v1.55.13 (every measured figure below was made with it)
- **Driver**: flash\_fs v2.2.1
- **Folder object**: flash\_fs\_folders v2.2.1

---

## Table of Contents

On this Page:

- [What You Pay](#what-you-pay) - the figures most programs need, in one table
- [1. Background: flash\_fs and Hub RAM](#1-background-flash_fs-and-hub-ram) - why the driver is DAT-heavy
- [2. Generating Map and Listing Files](#2-generating-map-and-listing-files) - the pnut-ts flags
- [3. Driver Standalone: Reading the Map File](#3-driver-standalone-reading-the-map-file) - the driver's footprint
- [4. DAT Section Breakdown](#4-dat-section-breakdown) - every DAT variable, by category
- [5. Impact of MAX\_FILES\_OPEN](#5-impact-of-max_files_open) - what each file handle costs, and what each folder listing costs
- [6. Analyzing a Program That Uses flash\_fs](#6-analyzing-a-program-that-uses-flash_fs) - the demo program as an example
- [7. Calculating Total Runtime Hub RAM](#7-calculating-total-runtime-hub-ram) - code, VAR and stacks, with a driver program and a folder program worked through
- [8. Sizing Audit Methodology](#8-sizing-audit-methodology) - a repeatable process for your own project
- [9. Quick Reference](#9-quick-reference) - commands, formulas and the key figures, for the driver and the folder object
- [10. The Folder Object](#10-the-folder-object) - the folder object's image and DAT, its per-cog state and whole programs with and without it
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [Adding to Your Project](../DEVELOP.md) - download, include, configure, mount, a first program
- [Folders](../FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [SPI Performance](./SPI-PERFORMANCE-ANALYSIS.md) - where the time goes in a read, a write and a mount
- [Theory of Operations](../THEOPSv2.md) - block formats, life cycles, mount, wear leveling and the rules V1 to V12

---

## What You Pay

These are the figures most programs need, measured with **pnut-ts** v1.55.13 (`-m`) at the defaults: 2 open files and the whole flash window, `$080` to `$FFF`. Add your own code and VAR on top.

| What | Hub RAM | Condition |
|---|---|---|
| The driver | 35,436 B of code and data, plus 8 B of VAR | the defaults; 7,452 B of it is the block tables and 8,448 B the two handles' buffers |
| Each open file handle | 4,264 B | `MAX_FILES_OPEN`: a 4,096 B block buffer, a 128 B filename buffer and 40 B of state |
| The block tables | 7,452 B | 3,968 blocks; a smaller flash window shrinks them by about 1.875 B per block ([Section 4](#block-translation-tables-7452-bytes-at-the-default-3968-blocks)) |
| The folder object (optional) | 6,188 B of code and data (image 6,178 B), plus 12 B of VAR | beside the driver, with the same overrides on both declarations; 2,120 B of it is fixed per-cog state for 8 cogs |
| Each folder listing | 390 B | `MAX_OPEN_DIRS`, default 3 |
| The stack of a cog that calls the folder object | up to 640 B, before the driver's frames | derived from the source (`copyFile()`), not measured; the driver's frames are not measured |
| Below your program in hub RAM | 6,280 B | the hub base `$01888` ([Section 3](#summary)) |

The driver's buffers and the folder object's per-cog state do not shrink when you use less of them. And a program that gives the folder object and the driver different counts gets a second copy of the driver, an image of 39,698 B in the measured case ([Section 10](#10-the-folder-object)).

---

## 1. Background: flash\_fs and Hub RAM

The Parallax Propeller 2 [P2 or P2X8C4M64P] has **512 KB of hub RAM**. Every Spin2 program must fit within this space along with its runtime data. The **flash_fs** driver is a single monolithic object that manages the 16 MB W25Q128JV SPI flash chip on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) as a block-based filesystem. Both modules carry the flash chip on P58-P61. Because all driver state - translation tables, per-handle buffers and a temporary block buffer - lives in DAT (static data), the driver has a significant and predictable memory footprint.

A program that also declares the folder object **flash_fs_folders.spin2** gets a second image beside the driver's. [Section 10](#10-the-folder-object) has its figures, and the sections between say where it changes a number.

A compiled Spin2 program consists of three memory regions loaded into hub RAM:

| Region | Contents | When Allocated |
|---|---|---|
| **Code/Data** | Method table + DAT sections + Spin2 bytecodes, for all objects | At load time (fixed) |
| **VAR** | Instance variables declared in `VAR` blocks, for all object instances | At load time (fixed) |
| **Stack** | Call stack for each running cog (not in the binary) | At runtime |

The **binary file** (.bin) includes the code/data region plus a ~6 KB P2 loader stub. The VAR region is not stored in the binary - it is allocated in hub RAM at load time immediately following code/data.

### Why flash\_fs is DAT-Heavy

Unlike many Spin2 objects that store per-instance state in VAR, **flash_fs** stores nearly all state in DAT. This is a deliberate design choice: DAT variables are shared across all cogs and accessible via absolute addresses, which suits the driver's LOCK-based multi-cog synchronization. The consequence is that the driver's VAR footprint is minimal (8 bytes) while its DAT footprint dominates (about 20 KB at default settings).

---

## 2. Generating Map and Listing Files

The pnut-ts compiler has two diagnostic output flags:

| Flag | Output File | Purpose |
|---|---|---|
| `-m` | `.map` | Memory map: object tree, memory layout, per-object details (methods, DAT variables, VAR) |
| `-l` | `.lst` | Listing: symbol table (constants, method names, struct definitions with values) |

### Compiling the Driver Standalone

The **flash_fs** object has a `PUB null()` placeholder method as entry point 0, which allows standalone compilation:

```bash
# Driver alone - generates map + listing + binary
pnut-ts -m -l flash_fs.spin2
```

This produces:
- **flash_fs.map** - memory map (primary sizing tool)
- **flash_fs.lst** - symbol listing
- **flash_fs.bin** - binary (41,716 bytes including the ~6 KB P2 loader stub)

### Compiling a Program That Uses flash\_fs

```bash
# Demo program that includes flash_fs as a child object
pnut-ts -m flash_fs_demo.spin2

# Regression test (built with the driver's test region, and an include path to find flash_fs.spin2)
cd RegresssionTests
pnut-ts -m -D FLASH_FS_INCLUDE_TEST -I . -I .. RT_read_write_tests.spin2
```

---

## 3. Driver Standalone: Reading the Map File

Compiling **flash_fs.spin2** standalone with `-m` produces a map file showing the driver's intrinsic footprint.

### Summary

```text
=== SUMMARY ===

  The top object became 1 instance, built from 1 image; no image is shared.

  Code/DAT bytes  35436
  VAR bytes           8
  Total bytes     35444
  Hub base        $01888
```

The driver consumes **35,444 bytes** of hub RAM in total: 35,436 bytes of code/data (in the binary) plus 8 bytes of VAR (allocated at load time). The image itself is 35,434 bytes; the code/data figure is the image rounded up to a whole number of longs, which here adds 2 bytes.

The **hub base**, `$01888` (6,280 bytes), is where the program's bytes start in hub RAM. The map's addresses are offsets from the first byte of the top object, and a hub address is the offset plus the hub base. The 6,280 bytes below it are the stub the binary carries ahead of the program, which is why the binary (41,716 bytes) is 6,280 bytes larger than the code/data (35,436 bytes). Those bytes are in use at run time, and [Section 7](#7-calculating-total-runtime-hub-ram) takes them out of the free hub RAM.

### Memory Layout

```text
=== MEMORY LAYOUT ===

  Images
  Range           Size  Image  Source          Instances
  -------------  -----  -----  --------------  ---------
  $00000-$08A69  35434  #1     flash_fs.spin2  (top)

  VAR blocks
  Range          Size  Image  Instance
  -------------  ----  -----  --------
  $08A6C-$08A73     8  #1     (top)
```

### Object Details: Methods

The map lists all 120 methods with their offsets:

```text
  Methods
  Name                          Offset   Address
  ----------------------------  -------  -------
  NULL                          +$050C0  $050C0
  VERSION                       +$050C2  $050C2
  SERIAL_NUMBER                 +$050D1  $050D1
  FORMAT                        +$0512B  $0512B
  MOUNT                         +$051B0  $051B0
  ...
  FLASH_RECEIVE                 +$08A26  $08A26
```

The first 36 methods (`NULL` to `STRING_FOR_ERROR`) are the public API. The remaining 84 are private implementation methods.

### Object Details: DAT

Each DAT variable shows its type, name and offset within the object:

```text
  DAT
  Type  Name                Offset   Address
  ----  ------------------  -------  -------
  LONG  ERRORCODE           +$001E4  $001E4
  LONG  FSLOCK              +$00204  $00204
  ...
  BYTE  HBLOCKBUFF          +$020B4  $020B4
  BYTE  TMPBLOCKBUFFER      +$040B4  $040B4
```

To calculate the size of a DAT variable, subtract its offset from the next variable's offset:

```text
HBLOCKBUFF      at +$020B4
TMPBLOCKBUFFER  at +$040B4
  => HBLOCKBUFF size = $040B4 - $020B4 = $2000 = 8,192 bytes (2 handles x 4,096 bytes)
```

---

## 4. DAT Section Breakdown

The DAT section is the dominant consumer of the driver's memory. Using the map file offsets, here is the complete itemization:

### Region Overview

The 35,434-byte image breaks down into three regions:

| Region | Size | % of Image |
|---|---|---|
| Method table (121 entries x 4 B: the 120 methods and one more) | 484 B | 1.4% |
| DAT section (static data) | 20,188 B | 57.0% |
| Bytecodes (compiled methods) | 14,762 B | 41.7% |
| **Total** | **35,434 B** | **100%** |

### DAT Variables by Category

#### Driver State - Per-Cog (64 bytes)

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `errorCode` | LONG[8] | 32 B | Last error code, one per cog |
| `fsCogCts` | LONG[8] | 32 B | Lock-election counts, one per cog |

#### Driver State - Global (48 bytes)

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `fsLock` | LONG | 4 B | LOCK semaphore for multi-cog access |
| `fsElection` | LONG | 4 B | State of the election that creates the lock |
| `fsFreeHndlCt` | LONG | 4 B | Count of available handles |
| `showRTdebug` | LONG | 4 B | Debug output flag |
| `fsMounted` | LONG | 4 B | Filesystem mounted flag |
| `fsDeviceFault` | LONG | 4 B | Set after a flash write that did not finish or did not take, cleared by `mount()` |
| `fsFlashWaitMs` | LONG | 4 B | Longest flash wait, in milliseconds |
| `fsFaultCountdown` | LONG | 4 B | Flash fault countdown (off in normal operation) |
| `fsWriteHold` | LONG | 4 B | Flash write hold (off in normal operation): the kind, run and countdown of writes held, which send no command |
| `fsNameClash` | LONG | 4 B | The file-or-folder outcome of a name search, read under the lock |
| `fsSkipCreateChecks` | LONG | 4 B | Test flag, off in normal operation |
| `fsTargetBlock` | LONG | 4 B | Test flag, off in normal operation |

#### Block Translation Tables (7,452 bytes at the default 3,968 blocks)

These tables map the filesystem's 3,968 logical block IDs (the 4 KB blocks at flash addresses `$080` to `$FFF`, the defaults of `FIRST_BLOCK` and `LAST_BLOCK`) to physical flash addresses and track block states:

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `IDToBlocks` | WORD[] | 5,952 B | 12-bit block address per ID |
| `IDToBlock` | LONG | 4 B | Field pointer for 12-bit access |
| `IDValids` | BYTE[] | 496 B | 1-bit valid flag per ID |
| `IDValid` | LONG | 4 B | Field pointer for 1-bit access |
| `BlockStates` | BYTE[] | 992 B | 2-bit state per block (free/temp/head/body) |
| `BlockState` | LONG | 4 B | Field pointer for 2-bit access |

The translation tables do not depend on how many files exist. They cover every block of the flash window, `BLOCKS` (= `LAST_BLOCK - FIRST_BLOCK + 1`, which is 3,968 at the defaults), and 7,452 bytes is the figure at that size. Each block takes 12 + 1 + 2 = 15 bits across the three tables, each table rounded up to a whole word or byte, plus three 4-byte field pointers (from the `ID_TO_BLOCKS_SZ`, `FLAGS_SIZE` and `STATES_SIZE` constants in the source):

```text
IDToBlocks   = 2 x ceil(BLOCKS x 12 / 16)   = 5,952 B at 3,968 blocks
IDValids     = ceil(BLOCKS / 8)             =   496 B
BlockStates  = ceil(BLOCKS x 2 / 8)         =   992 B
Field pointers (3 x 4 B)                    =    12 B
                                              -------
Block tables                                = 7,452 B   (about 1.875 B per block)
```

A program that gives the driver a smaller window with `FIRST_BLOCK` and `LAST_BLOCK` shrinks only these tables. Two **pnut-ts** v1.55.13 `-m` builds of the driver:

| Window | Block tables | Driver image |
|---|---|---|
| 3,968 blocks (the defaults) | 7,452 B | 35,434 B |
| 1,920 blocks (`LAST_BLOCK = $7FF`) | 3,612 B | 31,513 B |

The 3,921 bytes saved are the tables' 3,840 plus 81 bytes of code. The buffers do not shrink: the 4,096-byte buffer of each handle and the 4,096-byte temporary buffer cost the same at any window size. `BLOCKS` can be no more than 4,095.

#### Per-Handle State (80 bytes for 2 handles, 40 bytes each)

| Variable | Type | Per Handle | Total | Purpose |
|---|---|---|---|---|
| `hStatus` | BYTE | 1 B | 2 B | Handle mode flags |
| `hHeadBlockID` | WORD | 2 B | 4 B | First block ID of file |
| `hChainBlockID` | WORD | 2 B | 4 B | First block ID of commit chain |
| `hChainBlockAddr` | WORD | 2 B | 4 B | First block address of commit chain |
| `hChainLifeCycle` | BYTE | 1 B | 2 B | Lifecycle bits for replacement |
| `hModified` | BYTE | 1 B | 2 B | Block modified flag |
| `hEndPtr` | WORD | 2 B | 4 B | Next byte pointer in block |
| `hSeekPtr` | LONG | 4 B | 8 B | Seek position within block |
| `hSeekFileOffset` | LONG | 4 B | 8 B | Seek offset within file |
| `hCircularLength` | LONG | 4 B | 8 B | Circular buffer length |
| `hHeadPending` | BYTE | 1 B | 2 B | A `"w+"` head block not yet committed |
| `hTrimPending` | BYTE | 1 B | 2 B | A circular trim still owed after a flush |
| `hWindowStart` | LONG | 4 B | 8 B | First byte of an old-format circular read |
| `hReplacedID` | LONG | 4 B | 8 B | Head block of the file this handle replaces at close |
| `hCacheBlockID` | WORD | 2 B | 4 B | Seek cache: block last located |
| `hCacheStart` | LONG | 4 B | 8 B | Seek cache: file offset of that block |
| `hCacheOldFmt` | BYTE | 1 B | 2 B | Seek cache: old-format head flag |

#### Per-Handle Buffers (8,448 bytes for 2 handles)

| Variable | Type | Per Handle | Total | Purpose |
|---|---|---|---|---|
| `hFilename` | BYTE[] | 128 B | 256 B | Filename buffer (127 chars + terminator) |
| `hBlockBuff` | BYTE[] | 4,096 B | 8,192 B | 4 KB data buffer for active block |

The per-handle block buffers are the largest scaling component. Each open file handle requires a full 4 KB buffer because the filesystem operates on complete flash blocks.

#### Temporary Buffer (4,096 bytes)

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `tmpBlockBuffer` | BYTE[] | 4,096 B | Scratch buffer for block copy operations |

### Summary by Category

| Category | Size | % of DAT |
|---|---|---|
| Driver state (per-cog + global) | 112 B | 0.6% |
| Block translation tables (at 3,968 blocks) | 7,452 B | 36.9% |
| Per-handle state (2 handles) | 80 B | 0.4% |
| Per-handle buffers (2 handles) | 8,448 B | 41.8% |
| Temporary block buffer | 4,096 B | 20.3% |
| **Total DAT** | **20,188 B** | **100%** |

The two dominant categories are **per-handle buffers** (42%) and **block translation tables** (37%). Together they account for nearly 80% of the DAT section.

---

## 5. Impact of MAX\_FILES\_OPEN

The `MAX_FILES_OPEN` constant (default: 2) controls how many files can be open simultaneously. Changing it affects per-handle state and buffers.

**Each handle takes 4,264 bytes of hub RAM**: the 4,096-byte block buffer, the 128-byte filename buffer and 40 bytes of state. The figure is the growth of the image between a build with `MAX_FILES_OPEN = 2` and one with 3 in the map, and the image grows by the same amount from 3 to 4 and by twice it from 4 to 6.

| MAX\_FILES\_OPEN | Handle Buffers | Handle State | DAT Delta | Driver Image |
|---|---|---|---|---|
| 1 | 4,224 B | 40 B | -4,341 B | 31,093 B |
| 2 (default) | 8,448 B | 80 B | baseline | 35,434 B |
| 3 | 12,672 B | 120 B | +4,264 B | 39,698 B |
| 4 | 16,896 B | 160 B | +8,528 B | 43,962 B |
| 6 | 25,344 B | 240 B | +17,056 B | 52,490 B |

Each row is a compiled map of **flash_fs.spin2** (pnut-ts v1.55.13, `-m`) in a top-level object that declares the driver with `MAX_FILES_OPEN` set to that value on its OBJ line, the same way as the driver figure in [Section 3](#3-driver-standalone-reading-the-map-file).

The last column is the driver's image as the map's MEMORY LAYOUT gives it, and an image is not rounded to a whole long: the one-handle image is 31,093 bytes. A program's Code/DAT figure is the sum of its images rounded up to whole longs, so a program holding that image reads 31,096 bytes for it when the rest is a whole number of longs (a 37-byte top-level object and this image gave 31,136).

**NOTE:** *The one-handle image is 77 bytes smaller than the 4,264-byte step predicts, so the DAT delta at 1 handle is the measured 4,341.*

A program that declares the folder object sets this count on the object, as `MAX_FLASH_BUFFERS`, which is the driver's `MAX_FILES_OPEN` under another name (both default to 2). The driver's declaration must carry the same value, as [Section 10](#10-the-folder-object) explains.

The block translation tables and the temporary buffer stay at 7,452 B and 4,096 B respectively whatever the value of `MAX_FILES_OPEN`.

### The Folder Object's MAX\_OPEN\_DIRS

The folder object has a count, `MAX_OPEN_DIRS` (default 3): the folder listings `openDirectory()` can hold open at once. It is not forwarded to the driver, because a listing takes no driver handle and no 4 KB buffer. **Each listing takes 390 bytes** of the object's DAT:

| Variable | Per Listing | Purpose |
|---|---|---|
| `dirInUse` | 1 B | Nonzero while the listing is open |
| `dirPrefixText` | 128 B | The folder the listing lists |
| `dirCursor` | 4 B | The block ID cursor, one past the file last read |
| `dirDedup` | 256 B | The folder names listed so far |
| `dirOverflow` | 1 B | Set when a folder name did not fit the 256 bytes |
| **Total** | **390 B** | |

The figure is the growth of the object's image, and it is the same at every step in the map:

| MAX\_OPEN\_DIRS | Object DAT | Object Image | Image Delta |
|---|---|---|---|
| 1 | 2,518 B | 5,398 B | -780 B |
| 2 | 2,908 B | 5,788 B | -390 B |
| 3 (default) | 3,298 B | 6,178 B | baseline |
| 6 | 4,468 B | 7,348 B | +1,170 B |
| 10 | 6,028 B | 8,908 B | +2,730 B |

Each row is a compiled map (pnut-ts v1.55.13, `-m`) of **flash_fs_folders.spin2** in a top-level object that declares it with `MAX_OPEN_DIRS` set to that value on its OBJ line, beside **flash_fs.spin2** at its defaults (a 35,434-byte image in every row). The object's DAT is the size from its first variable to its first method, read off the map as in [Section 3](#3-driver-standalone-reading-the-map-file). A listing costs under a tenth of a file handle's 4,264 bytes, and the rest of the object does not change with the value.

---

## 6. Analyzing a Program That Uses flash\_fs

When **flash_fs** is included as a child object in a program, the map file shows each object's contribution. Here is the **flash_fs_demo** program:

### Object Tree

```text
=== OBJECT TREE ===

  Instance  Image  Source               Overrides
  --------  -----  -------------------  ---------
  (top)     #1     flash_fs_demo.spin2  -
    FLASH   #2     flash_fs.spin2       -
```

### Memory Layout

```text
=== MEMORY LAYOUT ===

  Images
  Range           Size  Image  Source               Instances
  -------------  -----  -----  -------------------  ---------
  $00000-$001EA    491  #1     flash_fs_demo.spin2  (top)
  $001EC-$08C55  35434  #2     flash_fs.spin2       FLASH

  VAR blocks
  Range          Size  Image  Instance
  -------------  ----  -----  --------
  $08C58-$08C5B     4  #1     (top)
  $08C5C-$08C63     8  #2     FLASH
```

### Per-Object Breakdown

| Object | Code/Data | % of Total | Purpose |
|---|---|---|---|
| flash\_fs\_demo (top-level) | 491 B | 1.4% | Demo application logic |
| flash\_fs (driver) | 35,434 B | 98.6% | Flash filesystem driver |
| **Total** | **35,928 B** | **100%** | (includes 3 bytes of alignment padding) |

The driver dominates at 98.6% of code/data. The demo application adds only 491 bytes of code. VAR is 12 bytes in total (4 bytes for the demo and 8 for the driver).

The binary file is 42,208 bytes (35,928 code/data plus the ~6 KB P2 loader stub).

---

## 7. Calculating Total Runtime Hub RAM

The runtime memory footprint differs from the binary file size, which includes the loader stub and leaves out the VAR region and the stacks. Runtime hub RAM usage is:

```text
Runtime Hub RAM = Code/Data + VAR + Stacks
```

The map file gives you the first two directly from the SUMMARY block. Stacks must be accounted for separately.

### Stack Estimation

Every cog running Spin2 code needs a stack. The top-level cog uses the remainder of hub RAM above the program as its stack. Additional cogs launched with `cogspin()` use explicitly allocated stack buffers (typically declared in DAT or VAR).

The **flash_fs** driver itself does not launch any additional cogs - it runs entirely within the calling cog's context using LOCK-based synchronization, so the driver allocates no stack. Its calls and the folder object's calls do run on the stack of the cog that makes them, and the figures below are what they put there.

#### The Driver's Calls

No driver method declares an array local. Every local is a single long, and the largest frame by the parameter, result and local count in the source is 15 longs (60 bytes), in `create_file()` and `walk_file_bytes()`. The driver's 4 KB buffers are in DAT ([Section 4](#4-dat-section-breakdown)), not on your stack. A driver call nests several of these small frames, and the source does not give their total, so the depth of a driver call is for you to measure on your own cog.

#### The Folder Object's Calls

The folder object keeps its name buffers on the stack. A stored name is 128 bytes (the driver's `FILENAME_SIZE`), and a method that resolves a path declares its buffer as a local. The table gives the deepest path through the object's methods for each call that holds a buffer. **These figures are derived from the source, not measured on a running cog.** Each parameter, result and local of a Spin2 method is a long on the stack and an array local takes what it declares, so they are added up from the method signatures in **flash_fs_folders.spin2**, following the object's helpers (the path resolver, the name check and the listing helpers) to the deepest one.

| Call | Name Buffers (128 B each) | Frames on the Deepest Path |
|---|---|---|
| `moveFile()` | 3 (the third is 132 B) | 472 B |
| `copyFile()` | 2, plus the 256 B copy buffer | 640 B |
| `readDirectoryHandle()` | 2 | 432 B |
| `open_circular()` | 2 | 364 B |
| `open()` | 2 | 360 B |
| `stat()` | 2 | 340 B |
| `rename()` | 2 | 316 B |
| `directory()` | 1 | 200 B |
| `create_file()` | 1 | 192 B |
| `exists()`, `file_size()`, `file_size_unused()`, `openDirectory()` | 1 | 188 B |
| `deleteFile()`, `changeDirectory()` | 1 | 184 B |
| `getcwd()` and the other calls | 0 | 16 B or less |

Four of the rows hold a second buffer only on one path. `open()`, `open_circular()` and `copyFile()` reach their second name buffer only when a read finds no file and the object works out whether the name is a folder. `readDirectoryHandle()` reaches its second only after a listing has met more folder names than its 256-byte list holds (otherwise it is 220 B with one buffer). The table gives those deepest cases, because the stack has to hold them.

The figures leave out two things: whatever the interpreter keeps for each call's return, which the source does not show, and the driver's frames below each call (see the driver paragraph above). Read each one as the least the stack must hold.

A cog you start with `cogspin()` runs these calls on the stack you hand it, so that stack has to hold the deepest of them that the cog makes, the driver's frames below it and your own methods above it. A worker that only calls `copyFile()` has 640 bytes to find before the driver's frames. The top-level cog uses the remainder of hub RAM above the program and is not a concern.

### Complete Accounting Example

For the **flash_fs_demo** program:

```text
Code/Data:           35,928 bytes   (from map: Code/DAT bytes)
VAR:                     12 bytes   (from map: VAR bytes)
                    ---------
Program Total:       35,940 bytes

P2 Hub RAM:         524,288 bytes   (512 KB)
Below the program:    6,280 bytes   (hub base $01888, from the map)
Available:          482,068 bytes   (for main cog stack + other uses)
```

The 488,348 bytes you get by taking only the program from the 524,288 leave out the 6,280 bytes below it ([Section 3](#summary)), so 482,068 is the figure to plan with. It is arithmetic on the map, not a measurement of free memory on a running cog. A build with debug enabled (`-d`) was not measured, and whatever it reserves is not taken out here.

The demo program's share of the 524,288 bytes of hub RAM:

| `MAX_FILES_OPEN` | Program | % of hub RAM | With the 6,280 B below it | % of hub RAM |
|---|---|---|---|---|
| 2 (default) | 35,940 B | 6.9% | 42,220 B | 8.1% |
| 6 (derived) | about 52,990 B | 10.1% | 59,270 B | 11.3% |

The 6-handle row is derived: the demo's 491 and 12 bytes added to the measured 6-handle driver image (52,490 bytes).

### Complete Accounting Example With the Folder Object

For **flash_fs_folders_example.spin2** in the `examples` folder, which declares both objects from one `FILES_OPEN` of 3 (pnut-ts v1.55.13, `-m`):

| Object | Code/Data |
|---|---|
| flash\_fs\_folders\_example (top-level) | 1,408 B |
| flash\_fs\_folders (folder object, `MAX_OPEN_DIRS` 3) | 6,178 B |
| flash\_fs (driver, 3 open files) | 39,698 B |
| **Total** | **47,288 B** (includes 4 bytes of alignment padding) |

```text
Code/Data:           47,288 bytes   (from map: Code/DAT bytes)
VAR:                     24 bytes   (from map: VAR bytes)
                    ---------
Program Total:       47,312 bytes

P2 Hub RAM:         524,288 bytes   (512 KB)
Below the program:    6,280 bytes   (hub base $01888, from the map)
Available:          470,696 bytes   (for main cog stack + other uses)
```

The program takes 47,312 bytes (9.0% of hub RAM), 53,592 bytes (10.2%) with the 6,280 below it. The driver is one image used by two instances, so it is counted once in the code/data and has one VAR block for each instance: the VAR is 24 bytes, 4 for the example, 4 for the folder object, and 8 for each of the two instances of the driver. The folder demo **flash_fs_folders_demo.spin2**, built the same way, is 52,036 bytes of code/data and 988 bytes of VAR (53,024 bytes, 10.1%); 968 of those VAR bytes are the demo's. Both figures match the program table in [Section 10](#10-the-folder-object).

Add the stack of each cog you start, from [the stack figures above](#stack-estimation).

---

## 8. Sizing Audit Methodology

Follow these steps to audit the memory footprint of **flash_fs** in your project:

### Step 1: Measure the Driver in Isolation

Compile **flash_fs.spin2** as top-level to measure its intrinsic footprint:

```bash
pnut-ts -m flash_fs.spin2
```

Record from the SUMMARY:
- Total code/data size (35,436 bytes at default settings)
- Method count (120)
- VAR size (8 bytes)

### Step 2: Extract Region Sizes from the Map

Open the map file and identify the three regions:

- **Method table**: from `$00000` to the first DAT variable's offset (`$001E4`) = 484 bytes, which is 121 long entries: one for each of the 120 methods the map lists and one more
- **DAT section**: from the first DAT variable (`ERRORCODE`) to the first method (`NULL`, `$050C0`) = 20,188 bytes
- **Bytecodes**: image size (35,434 bytes) minus method table minus DAT = 14,762 bytes

### Step 3: Itemize the DAT Section

Walk the DAT variables in the map file. For each variable, compute its size by subtracting its offset from the next variable's offset:

```text
IDTOBLOCKS      +$00248
IDTOBLOCK       +$01988
  => IDTOBLOCKS is $01988 - $00248 = $1740 = 5,952 bytes
```

Group variables into logical categories (translation tables, handle buffers, state) and total each category. See [Section 4](#4-dat-section-breakdown) for the complete breakdown.

### Step 4: Measure Your Application

Compile your top-level program with `-m` and check the map:

```bash
pnut-ts -m -I path/to/flash_fs my_application.spin2
```

Record:
- Total binary size (.bin file)
- Code/Data total (from map)
- VAR total (from map)
- Runtime hub RAM = Code/Data + VAR

If the program declares **flash_fs_folders.spin2** as well, read the OBJECT TREE first: the driver should appear once as an image, with the same overrides on both declarations. A second driver image in MEMORY LAYOUT means the overrides differ ([Section 10](#10-the-folder-object) has the cost).

### Step 5: Automate for Repeatability

For projects with many programs, create a benchmark script:

```bash
# For each source file:
pnut-ts -m [flags] "$filename"
size=$(wc -c < "$binfile")
md5=$(md5 -q "$binfile")    # or md5sum on Linux
```

This produces a repeatable baseline. When you upgrade the compiler, change `MAX_FILES_OPEN`, or refactor code, re-run the benchmark and diff against the previous run to detect size changes.

---

## 9. Quick Reference

### Generate Files

```bash
pnut-ts -m flash_fs.spin2              # Map file only
pnut-ts -l -m flash_fs.spin2           # Map + listing
pnut-ts -m -d flash_fs.spin2           # Map with debug enabled
```

### Key Map File Sections

| Section | What It Tells You |
|---|---|
| SUMMARY | Total size = code/data + VAR |
| OBJECT TREE | Which objects are included and their nesting |
| MEMORY LAYOUT | Per-image code/data size and address ranges, and the VAR blocks |
| Object Details: Methods | Every method name and offset |
| Object Details: DAT | Every DAT variable with offset and address |

### Size Formulas

```text
Binary File Size    = Code/Data + P2 Loader Stub (~6 KB)
Runtime Hub RAM     = Code/Data + VAR + Stack allocations
Object Code/Data    = Method Table + DAT Section + Bytecodes
DAT Variable Size   = (next variable offset) - (this variable offset)
Available RAM       = 524,288 - 6,280 (hub base) - Runtime Hub RAM
Block tables        = 2 x ceil(BLOCKS x 12 / 16) + ceil(BLOCKS / 8) + ceil(BLOCKS x 2 / 8) + 12, with BLOCKS = LAST_BLOCK - FIRST_BLOCK + 1 (7,452 B at 3,968)
Program with folders = top-level + folder object (6,178 B at MAX_OPEN_DIRS 3) + driver (35,434 B at 2 open files)
Folder object image = 6,178 B + 390 B x (MAX_OPEN_DIRS - 3)
Driver image        = 35,434 B + 4,264 B x (MAX_FILES_OPEN - 2), for 2 or more open files
```

### flash\_fs Driver Quick Reference

| Metric | Value |
|---|---|
| Code/Data (standalone) | 35,436 B |
| Methods | 120 (36 public + 84 private) |
| VAR | 8 B |
| Binary size | 41,716 B |
| DAT section | 20,188 B (57% of the image) |
| Method table | 484 B |
| Bytecodes | 14,762 B |

### DAT Category Summary

| Category | Size | Scales With |
|---|---|---|
| Block translation tables | 7,452 B | BLOCKS = LAST\_BLOCK - FIRST\_BLOCK + 1 (3,968 at the defaults), about 1.875 B per block; the buffers do not shrink |
| Per-handle buffers | 8,448 B | MAX\_FILES\_OPEN (default 2) |
| Temporary block buffer | 4,096 B | Fixed |
| Per-handle state | 80 B | MAX\_FILES\_OPEN (default 2) |
| Driver state | 112 B | Fixed |
| **Total DAT** | **20,188 B** | |

### Per-Handle Cost

```text
Additional handle = 4,096 B (block buffer) + 128 B (filename) + 40 B (state) = 4,264 B
```

### flash\_fs\_folders Object Quick Reference

Defaults, with the driver at its defaults (pnut-ts v1.55.13, `-m`):

| Metric | Value |
|---|---|
| Object image (`MAX_OPEN_DIRS` 3) | 6,178 B |
| Object DAT | 3,298 B |
| Per-cog state (current folder, entry text, error and entry values, 8 cogs) | 2,120 B, fixed |
| Listing table | 1,170 B (390 B for each of `MAX_OPEN_DIRS`) |
| Object lock and candidate | 8 B |
| Added to a program's VAR | 12 B (4 for the object, 8 for the driver instance it declares) |
| Added to a program's code/data, beside the driver | 6,188 B |
| Stack, deepest call | `copyFile()`: 640 B before the driver's frames (derived from the source) |

[Section 10](#10-the-folder-object) splits the DAT by variable and gives whole programs. The 6,188 B is the measured difference between a program with both objects and one with the driver alone, at the same open-file count.

---

## 10. The Folder Object

**flash_fs_folders.spin2** is the folder object, and it declares the driver itself. A program declares the object beside the driver with the same overrides on both, so the compiler builds one driver image and the object's image beside it.

**WARNING:** *Give the two declarations the same counts. The object forwards `MAX_FLASH_BUFFERS`, `FS_FIRST_BLOCK`, `FS_LAST_BLOCK` and `FS_HANDLE_BASE` to its driver as `MAX_FILES_OPEN`, `FIRST_BLOCK`, `LAST_BLOCK` and `HANDLE_BASE`, and your declaration of **flash_fs.spin2** has to carry the same four values. One that differs builds a second driver, with separate block tables and lock over the one flash chip, and the compiler gives no warning. It costs a whole extra driver image, 39,698 B here: a program whose two counts differ (3 on the object, 2 on the driver) is 81,364 B, against 41,664 B for the same program with matching counts (the table below has both rows). Read the OBJECT TREE in the map, as [Section 8](#step-4-measure-your-application) describes: the driver is one image when the declarations agree.*

The figures below are from pnut-ts v1.55.13 `-m` on **flash_fs_folders.spin2** as the top-level object, with its overrides at their defaults:

| Part | Bytes |
|---|---|
| Object image (code, methods and DAT) | 6,178 |
| Of which DAT | 3,298 |
| Driver image at `MAX_FLASH_BUFFERS` 2 (the object's default, the driver's too) | 35,434 |
| Driver image at 3 open files | 39,698 |

The object's DAT, by variable:

| Variable | Size | Scales with |
|---|---|---|
| `CWDPATH` | 1,024 B | fixed: 8 cogs x 128 B |
| `ENTRYTEXT` | 1,024 B | fixed: 8 cogs x 128 B |
| `DIRDEDUP` | 768 B | `MAX_OPEN_DIRS` x 256 B |
| `DIRPREFIXTEXT` | 384 B | `MAX_OPEN_DIRS` x 128 B |
| The other 8 variables | 98 B | 18 B with `MAX_OPEN_DIRS` (6 B per listing), 80 B fixed |
| **Total DAT** | **3,298 B** | |

The object's constants are `MAX_OPEN_DIRS` (default 3), which sizes `DIRDEDUP`, `DIRPREFIXTEXT` and the rest of the listing table, and the forwarded `MAX_FLASH_BUFFERS`, which sets the driver's open-file count and costs the per-handle figure of [Section 5](#5-impact-of-max_files_open). A listing takes no driver handle and no buffer, and [Section 5](#the-folder-objects-max_open_dirs) has what each listing does cost.

### Per-Cog State: a Fixed Cost

The object keeps a current folder for each cog, so `changeDirectory()` in one cog does not move another's paths. The table is indexed by cog and `COG_SLOTS` is 8, so it is always 8 entries whether your program runs one cog or all eight:

| Variable | Size | Holds |
|---|---|---|
| `cwdPath` | 8 x 128 B = 1,024 B | One stored folder name for each cog, empty for the root |
| `entryText` | 8 x 128 B = 1,024 B | The name `readDirectoryHandle()` last returned to each cog |
| `cogError` | 8 x 4 B = 32 B | The last code of each cog's call, for `error()` |
| `entrySizeValue` | 8 x 4 B = 32 B | The size of each cog's current entry |
| `entryAttrValue` | 8 x 1 B = 8 B | The attribute of each cog's current entry |
| **Total** | **2,120 B** | 265 B for each of the 8 cogs |

`cwdPath` and `entryText` are the two largest variables in the object's DAT, and none of this changes with `MAX_OPEN_DIRS`, `MAX_FLASH_BUFFERS` or the number of cogs you start. A program that never calls `changeDirectory()` still carries it. The rest of the 3,298 bytes is the listing table (1,170 B at the default, [Section 5](#the-folder-objects-max_open_dirs)) and the object's two lock variables (8 B).

### Whole Programs, With and Without the Folder Object

Measured with pnut-ts v1.55.13 and its `-m` map. Each program is a top-level object with a `main()` that mounts the flash and opens one file, built at the defaults unless the row says otherwise:

| Program | Drivers built | Code and DAT | VAR | Total |
|---|---|---|---|---|
| flash_fs alone, default 2 open files | 1 | 35,476 | 12 | 35,488 |
| flash_fs alone, 3 open files | 1 | 39,740 | 12 | 39,752 |
| Both objects, defaults (2 open files) | 1 | 41,664 | 24 | 41,688 |
| Both objects, `FILES_OPEN` = 3 in both declarations | 1 | 45,928 | 24 | 45,952 |
| Both objects, 3 open files on the object and 2 on the driver (mismatched) | 2 | 81,364 | 24 | 81,388 |
| The folder demo, `flash_fs_folders_demo.spin2` | 1 | 52,036 | 988 | 53,024 |
| The folder example, `examples/flash_fs_folders_example.spin2` | 1 | 47,288 | 24 | 47,312 |

Declaring the object beside the driver adds 6,188 bytes of code and DAT and 12 bytes of VAR, at either open-file count. The two declarations of the driver are one image, so a program whose declarations agree holds one driver, while the mismatched build holds a whole second copy of it. A listing takes no driver handle and no 4 KB buffer; the listing table is part of the object's DAT. The two rows for the demo and the example are the programs of [Section 7](#complete-accounting-example-with-the-folder-object).

To measure a folder program yourself, use the method of [Section 8](#8-sizing-audit-methodology) on a top-level object that declares **flash_fs_folders.spin2** and **flash_fs.spin2** with the same overrides.

---

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](../CONTRIBUTING.md)

*Last Updated: 2026-12-09*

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
