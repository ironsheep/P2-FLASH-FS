# P2-FLASH-FS - Measuring Memory Consumption with pnut-ts
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

On this page you'll learn how to work out how much hub RAM the `flash_fs` driver consumes - the method table, the DAT buffers, the bytecodes and the total runtime footprint - using the pnut-ts compiler's `-m` (map) and `-l` (listing) output files.

- **Compiler**: pnut-ts v1.55.12 (every figure below was measured with it)
- **Driver**: flash\_fs v2.1.0

---

## Table of Contents

On this Page:

- [1. Background: flash\_fs and Hub RAM](#1-background-flash_fs-and-hub-ram) - why the driver is DAT-heavy
- [2. Generating Map and Listing Files](#2-generating-map-and-listing-files) - the pnut-ts flags
- [3. Driver Standalone: Reading the Map File](#3-driver-standalone-reading-the-map-file) - the driver's own footprint
- [4. DAT Section Breakdown](#4-dat-section-breakdown) - every DAT variable, by category
- [5. Impact of MAX\_FILES\_OPEN](#5-impact-of-max_files_open) - what each handle costs
- [6. Analyzing a Program That Uses flash\_fs](#6-analyzing-a-program-that-uses-flash_fs) - the demo program as an example
- [7. Calculating Total Runtime Hub RAM](#7-calculating-total-runtime-hub-ram) - code, VAR and stacks
- [8. Sizing Audit Methodology](#8-sizing-audit-methodology) - a repeatable process for your own project
- [9. Quick Reference](#9-quick-reference) - commands, formulas and the key figures
- [10. The Folder Layer](#10-the-folder-layer) - the folder object's DAT and the handle it adds
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [SPI Performance Analysis](./SPI-PERFORMANCE-ANALYSIS.md) - where the time goes in a read, a write and a mount

---

## 1. Background: flash\_fs and Hub RAM

The Parallax Propeller 2 [P2 or P2X8C4M64P] has **512 KB of hub RAM**. Every Spin2 program must fit within this space along with its runtime data. The `flash_fs` driver is a single monolithic object that manages the onboard 16 MB SPI flash chip as a block-based filesystem. Because all driver state - translation tables, per-handle buffers and a temporary block buffer - lives in DAT (static data), the driver has a significant and predictable memory footprint.

A compiled Spin2 program consists of three memory regions loaded into hub RAM:

| Region | Contents | When Allocated |
|---|---|---|
| **Code/Data** | Method table + DAT sections + Spin2 bytecodes, for all objects | At load time (fixed) |
| **VAR** | Instance variables declared in `VAR` blocks, for all object instances | At load time (fixed) |
| **Stack** | Call stack for each running cog (not in the binary) | At runtime |

The **binary file** (.bin) includes the code/data region plus a ~6 KB P2 loader stub. The VAR region is not stored in the binary - it is allocated in hub RAM at load time immediately following code/data.

### Why flash\_fs is DAT-Heavy

Unlike many Spin2 objects that store per-instance state in VAR, `flash_fs` stores nearly all state in DAT. This is a deliberate design choice: DAT variables are shared across all cogs and accessible via absolute addresses, which is required for the driver's LOCK-based multi-cog synchronization. The consequence is that the driver's VAR footprint is minimal (8 bytes) while its DAT footprint dominates (about 20 KB at default settings).

---

## 2. Generating Map and Listing Files

The pnut-ts compiler has two diagnostic output flags:

| Flag | Output File | Purpose |
|---|---|---|
| `-m` | `.map` | Memory map: object tree, memory layout, per-object details (methods, DAT variables, VAR) |
| `-l` | `.lst` | Listing: symbol table (constants, method names, struct definitions with values) |

### Compiling the Driver Standalone

The `flash_fs` object has a `PUB null()` placeholder method as entry point 0, which allows standalone compilation:

```bash
# Driver alone -- generates map + listing + binary
pnut-ts -m -l flash_fs.spin2
```

This produces:
- `flash_fs.map` - memory map (primary sizing tool)
- `flash_fs.lst` - symbol listing
- `flash_fs.bin` - binary (39,324 bytes including the ~6 KB P2 loader stub)

### Compiling a Program That Uses flash\_fs

```bash
# Demo program that includes flash_fs as a child object
pnut-ts -m flash_fs_demo.spin2

# Regression test (needs include path to find flash_fs.spin2)
pnut-ts -m -I .. RegresssionTests/RT_read_write_tests.spin2
```

---

## 3. Driver Standalone: Reading the Map File

Compiling `flash_fs.spin2` standalone with `-m` produces a map file showing the driver's intrinsic footprint.

### Summary

```text
=== SUMMARY ===

  The top object became 1 instance, built from 1 image; no image is shared.

  Code/DAT bytes  33044
  VAR bytes           8
  Total bytes     33052
  Hub base        $01888
```

The driver consumes **33,052 bytes** of hub RAM in total: 33,044 bytes of code/data (in the binary) plus 8 bytes of VAR (allocated at load time).

### Memory Layout

```text
=== MEMORY LAYOUT ===

  Images
  Range           Size  Image  Source          Instances
  -------------  -----  -----  --------------  ---------
  $00000-$08113  33044  #1     flash_fs.spin2  (top)

  VAR blocks
  Range          Size  Image  Instance
  -------------  ----  -----  --------
  $08114-$0811B     8  #1     (top)
```

### Object Details: Methods

The map lists all 103 methods with their offsets:

```text
  Methods
  Name                          Offset   Address
  ----------------------------  -------  -------
  NULL                          +$05074  $05074
  VERSION                       +$05076  $05076
  SERIAL_NUMBER                 +$05085  $05085
  FORMAT                        +$050DF  $050DF
  MOUNT                         +$0516E  $0516E
  ...
  FLASH_RECEIVE                 +$080D0  $080D0
```

The first 34 methods (`NULL` to `STRING_FOR_ERROR`) are the public API. The remaining 69 are private implementation methods.

### Object Details: DAT

Each DAT variable shows its type, name and offset within the object:

```text
  DAT
  Type  Name                Offset   Address
  ----  ------------------  -------  -------
  LONG  ERRORCODE           +$001A0  $001A0
  LONG  FSLOCK              +$001C0  $001C0
  ...
  BYTE  HBLOCKBUFF          +$0206C  $0206C
  BYTE  TMPBLOCKBUFFER      +$0406C  $0406C
```

To calculate the size of a DAT variable, subtract its offset from the next variable's offset:

```text
HBLOCKBUFF      at +$0206C
TMPBLOCKBUFFER  at +$0406C
  => HBLOCKBUFF size = $0406C - $0206C = $2000 = 8,192 bytes (2 handles x 4,096 bytes)
```

---

## 4. DAT Section Breakdown

The DAT section is the dominant consumer of the driver's memory. Using the map file offsets, here is the complete itemization:

### Region Overview

The 33,044-byte image breaks down into three regions:

| Region | Size | % of Image |
|---|---|---|
| Method table (104 entries x 4 B) | 416 B | 1.3% |
| DAT section (static data) | 20,180 B | 61.1% |
| Bytecodes (compiled methods) | 12,448 B | 37.7% |
| **Total** | **33,044 B** | **100%** |

### DAT Variables by Category

#### Driver State - Per-Cog (64 bytes)

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `errorCode` | LONG[8] | 32 B | Last error code, one per cog |
| `fsCogCts` | LONG[8] | 32 B | Lock-election counts, one per cog |

#### Driver State - Global (40 bytes)

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `fsLock` | LONG | 4 B | LOCK semaphore for multi-cog access |
| `fsElection` | LONG | 4 B | State of the election that creates the lock |
| `fsFreeHndlCt` | LONG | 4 B | Count of available handles |
| `showRTdebug` | LONG | 4 B | Debug output flag |
| `fsMounted` | LONG | 4 B | Filesystem mounted flag |
| `fsDeviceFault` | LONG | 4 B | Set after a flash timeout, cleared by `mount()` |
| `fsFlashWaitMs` | LONG | 4 B | Longest flash wait, in milliseconds |
| `fsFaultCountdown` | LONG | 4 B | Flash fault countdown (off in normal operation) |
| `fsSkipCreateChecks` | LONG | 4 B | Test flag, off in normal operation |
| `fsTargetBlock` | LONG | 4 B | Test flag, off in normal operation |

#### Block Translation Tables (7,452 bytes)

These tables map the filesystem's 3,968 logical block IDs (the 4 KB blocks at flash addresses `$080` to `$FFF`) to physical flash addresses and track block states:

| Variable | Type | Size | Purpose |
|---|---|---|---|
| `IDToBlocks` | WORD[] | 5,952 B | 12-bit block address per ID |
| `IDToBlock` | LONG | 4 B | Field pointer for 12-bit access |
| `IDValids` | BYTE[] | 496 B | 1-bit valid flag per ID |
| `IDValid` | LONG | 4 B | Field pointer for 1-bit access |
| `BlockStates` | BYTE[] | 992 B | 2-bit state per block (free/temp/head/body) |
| `BlockState` | LONG | 4 B | Field pointer for 2-bit access |

The translation tables are fixed-size - they always cover all `BLOCKS` (= `LAST_BLOCK - FIRST_BLOCK + 1` = 3,968) regardless of how many files exist.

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
| Driver state (per-cog + global) | 104 B | 0.5% |
| Block translation tables | 7,452 B | 36.9% |
| Per-handle state (2 handles) | 80 B | 0.4% |
| Per-handle buffers (2 handles) | 8,448 B | 41.9% |
| Temporary block buffer | 4,096 B | 20.3% |
| **Total DAT** | **20,180 B** | **100%** |

The two dominant categories are **per-handle buffers** (42%) and **block translation tables** (37%). Together they account for nearly 80% of the DAT section.

---

## 5. Impact of MAX\_FILES\_OPEN

The `MAX_FILES_OPEN` constant (default: 2) controls how many files can be open simultaneously. Changing it affects per-handle state and buffers.

**Each handle takes 4,264 bytes of hub RAM**: the 4,096-byte block buffer, the 128-byte filename buffer and 40 bytes of state. The figure is the growth of the image between a build with `MAX_FILES_OPEN = 2` and one with 3 in the map, and the code/data grows by the same amount from 3 to 4 and from 4 to 6.

| MAX\_FILES\_OPEN | Handle Buffers | Handle State | DAT Delta | Total Code/Data |
|---|---|---|---|---|
| 1 | 4,224 B | 40 B | -4,315 B | 28,729 B |
| 2 (default) | 8,448 B | 80 B | baseline | 33,044 B |
| 3 | 12,672 B | 120 B | +4,264 B | 37,308 B |
| 4 | 16,896 B | 160 B | +8,528 B | 41,572 B |
| 6 | 25,344 B | 240 B | +17,056 B | 50,100 B |

Each row is a compiled map of `flash_fs.spin2` (pnut-ts v1.55.12, `-m`) in a top-level object that declares the driver with `MAX_FILES_OPEN` set to that value on its OBJ line, the same way as the driver figure in [Section 3](#3-driver-standalone-reading-the-map-file).

**NOTE:** *The one-handle image is 51 bytes smaller than the 4,264-byte step predicts, so the DAT delta at 1 handle is the measured 4,315.*

The block translation tables and temporary buffer are not affected by `MAX_FILES_OPEN` - they remain at 7,452 B and 4,096 B respectively regardless of handle count.

---

## 6. Analyzing a Program That Uses flash\_fs

When `flash_fs` is included as a child object in a program, the map file shows each object's contribution. Here is the `flash_fs_demo` program:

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
  $001EC-$082FF  33044  #2     flash_fs.spin2       FLASH

  VAR blocks
  Range          Size  Image  Instance
  -------------  ----  -----  --------
  $08300-$08303     4  #1     (top)
  $08304-$0830B     8  #2     FLASH
```

### Per-Object Breakdown

| Object | Code/Data | % of Total | Purpose |
|---|---|---|---|
| flash\_fs\_demo (top-level) | 491 B | 1.5% | Demo application logic |
| flash\_fs (driver) | 33,044 B | 98.5% | Flash filesystem driver |
| **Total** | **33,536 B** | **100%** | (includes 1 byte of alignment padding) |

The driver dominates at 98.5% of code/data. The demo application adds only 491 bytes of its own code. VAR is 12 bytes in total (4 bytes for the demo and 8 for the driver).

The binary file is 39,816 bytes (33,536 code/data plus the ~6 KB P2 loader stub).

---

## 7. Calculating Total Runtime Hub RAM

The binary file size is NOT your runtime memory footprint. Runtime hub RAM usage is:

```text
Runtime Hub RAM = Code/Data + VAR + Stacks
```

The map file gives you the first two directly from the SUMMARY block. Stacks must be accounted for separately.

### Stack Estimation

Every cog running Spin2 code needs a stack. The top-level cog uses the remainder of hub RAM above the program as its stack. Additional cogs launched with `cogspin()` use explicitly allocated stack buffers (typically declared in DAT or VAR).

The `flash_fs` driver itself does not launch any additional cogs - it runs entirely within the calling cog's context using LOCK-based synchronization. So there are no hidden stack allocations within the driver.

### Complete Accounting Example

For the `flash_fs_demo` program:

```text
Code/Data:           33,536 bytes   (from map: Code/DAT bytes)
VAR:                     12 bytes   (from map: VAR bytes)
                    ---------
Program Total:       33,548 bytes

P2 Hub RAM:         524,288 bytes   (512 KB)
Available:          490,740 bytes   (for main cog stack + other uses)
```

The driver leaves ample room for application code and data. Even with `MAX_FILES_OPEN` set to 6 (50,100 bytes for the driver alone), the total program would consume under 10% of hub RAM.

---

## 8. Sizing Audit Methodology

This section describes a repeatable process for auditing the memory footprint of `flash_fs` in your project.

### Step 1: Measure the Driver in Isolation

Compile `flash_fs.spin2` as top-level to measure its intrinsic footprint:

```bash
pnut-ts -m flash_fs.spin2
```

Record from the SUMMARY:
- Total code/data size (33,044 bytes at default settings)
- Method count (103)
- VAR size (8 bytes)

### Step 2: Extract Region Sizes from the Map

Open the map file and identify the three regions:

- **Method table**: from `$00000` to the first DAT variable's offset (`$001A0`) = 416 bytes
- **DAT section**: from the first DAT variable (`ERRORCODE`) to the first method (`NULL`, `$05074`) = 20,180 bytes
- **Bytecodes**: image size minus method table minus DAT = 12,448 bytes

### Step 3: Itemize the DAT Section

Walk the DAT variables in the map file. For each variable, compute its size by subtracting its offset from the next variable's offset:

```text
IDTOBLOCKS      +$00200
IDTOBLOCK       +$01940
  => IDTOBLOCKS is $01940 - $00200 = $1740 = 5,952 bytes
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
Available RAM       = 524,288 - Runtime Hub RAM
```

### flash\_fs Driver Quick Reference

| Metric | Value |
|---|---|
| Code/Data (standalone) | 33,044 B |
| Methods | 103 (34 public + 69 private) |
| VAR | 8 B |
| Binary size | 39,324 B |
| DAT section | 20,180 B (61% of the image) |
| Method table | 416 B |
| Bytecodes | 12,448 B |

### DAT Category Summary

| Category | Size | Scales With |
|---|---|---|
| Block translation tables | 7,452 B | BLOCKS (fixed at 3,968) |
| Per-handle buffers | 8,448 B | MAX\_FILES\_OPEN (default 2) |
| Temporary block buffer | 4,096 B | Fixed |
| Per-handle state | 80 B | MAX\_FILES\_OPEN (default 2) |
| Driver state | 104 B | Fixed |
| **Total DAT** | **20,180 B** | |

### Per-Handle Cost

```text
Additional handle = 4,096 B (block buffer) + 128 B (filename) + 40 B (state) = 4,264 B
```

---

## 10. The Folder Layer

**flash_fs_folders.spin2** is the folder object, and it declares the driver itself. A program that declares the object holds the object's image and the driver's image. The figures below are from pnut-ts v1.55.12 `-m` on **flash_fs_folders.spin2**, with its overrides at their defaults:

| Part | Bytes |
|---|---|
| Object image (code, methods and DAT) | 8,846 |
| Of which DAT | 4,508 |
| Driver image at `MAX_FLASH_BUFFERS` 3 (the object's default) | 37,308 |
| Driver image at flash_fs's default of 2 open files | 33,044 |

The object's DAT, by variable:

| Variable | Size |
|---|---|
| `CWDPATH` | 1,024 B |
| `ENTRYTEXT` | 1,024 B |
| `DIRDEDUP` | 1,536 B |
| `DIRPREFIXTEXT` | 768 B |
| The other 12 variables | 156 B |
| **Total DAT** | **4,508 B** |

The object defaults to three open files and flash_fs to two, so the object's driver holds one more 4 KB file buffer than flash_fs alone. The difference of the two driver images is 4,264 bytes, the per-handle figure of [Section 5](#5-impact-of-max_files_open). A directory takes no driver handle and no buffer. To measure a folder program yourself, use the method of [Section 8](#8-sizing-audit-methodology) on a top-level object that declares **flash_fs_folders.spin2**.

---

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](../CONTRIBUTING.md)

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
