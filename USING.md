# P2-FLASH-FS - Using the Flash FS API
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

The driver follows the C file API on the Parallax Propeller 2 [P2 or P2X8C4M64P], with a few differences and a few modes beyond plain read and write: circular files, read-modify-write and multi-cog use. The method-by-method reference, with every parameter and error code, is the [API Reference](flash_fs.txt).

The flash holds files only, so a **folder** here is not a record on the flash. It is a name prefix: a `/` in a name makes a folder of the characters before it, and the folder exists while a file lies under it. [Folders](FOLDERS.md#folders) says what that means for a program.

## Table of Contents

On this Page:

- [Differences from ANSI C](#differences-from-ansi-c) - what each open mode does, and every place we differ from C, with the reason
- [Features of Note](#features-of-note) - circular files, read-modify-write, create_file()
- [Multi-cog use](#multi-cog-use) - the lock contract, and what it costs the other cogs
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, a first program
- [Migrating](MIGRATING.md) - what a program written for an earlier release, or for the dual SD/flash driver, may notice
- [API Reference](flash_fs.txt) - every driver method, its parameters and error codes
- [Folders](FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [SPI Performance](DOCs/SPI-PERFORMANCE-ANALYSIS.md) - where the time goes in a read, a write and a mount
- [Theory of Operations](THEOPSv2.md) - block formats, life cycles, mount, wear leveling and the rules V1 to V12

## Differences from ANSI C

The filesystem API follows the ANSI C file API. Where a call differs from C, the tables below give the difference and its reason. The driver's doc comments, and **flash_fs.txt** generated from them, state the behavior of each call. The driver takes a name as stored. The folder object, [Folders](FOLDERS.md), reads `/`-separated paths and keeps a current folder for each cog.

Most of the differences come from three facts about the flash:

- A file exists when its head block is on the flash, and a head block is a 4 KB erase and program. Nothing reaches the flash until a handle has been written, so there is **no empty file**: a file with no contents has no directory entry and no name.
- A block can only be erased and rewritten whole. A file being replaced is kept until the new one is committed, so a power cut always leaves either the old file or the new one, whole.
- The writes of a `"w"`, `"a"` or `"w+"` handle are held as a commit chain that is activated as one unit when you `flush()` or `close()`. `abandon()` cancels the chain instead: the file stays as it was at its last commit, and the handle is freed.

### What each open mode does

For every open mode, the table gives what happens at open, at a write, at `flush()` or `close()` after writes, and at `close()` with no writes. "No writes" means no `write()`, `wr_byte()`, `wr_word()`, `wr_long()` or `wr_str()` moved a byte (a `write()` of 0 bytes moves none). `close()` returns SUCCESS in every row of the last column, and so does `error()`.

| Mode | File | At open | After writes, at `flush()` or `close()` | `close()` with no writes |
| --- | --- | --- | --- | --- |
| `"r"` | does not exist | E_FILE_NOT_FOUND, no handle | - | - |
| `"r"` | exists | handle at byte 0; a write gives E_FILE_MODE | nothing to commit | file unchanged |
| `"w"` | does not exist | handle; nothing is on the flash, `exists()` is FALSE | the file appears and holds what was written; after `flush()` the handle stays open and later writes extend the file | **no file is created** |
| `"w"` | exists | handle; the old file is untouched and `exists()` and `file_size()` still report it | the old file is replaced by what was written; after `flush()` the handle stays open and later writes extend the new file | **the old file is deleted** |
| `"a"` | does not exist | the same as `"w"` on a file that does not exist | the same as `"w"` on a file that does not exist | **no file is created** |
| `"a"` | exists | handle; writes go to the end of the file | the file is the old contents plus what was appended | file unchanged |
| `"r+"` | does not exist | E_FILE_NOT_FOUND, no handle | - | - |
| `"r+"` | exists | handle at byte 0; read, seek and write anywhere; a write that runs past the end overwrites up to the end, then grows the file | each modified block is written back as the handle leaves it, and at `flush()` and `close()`; the file is modified in place | file unchanged |
| `"w+"` | does not exist | handle to a new, empty file; you can read and seek only over bytes you have written (a read before any write returns 0 bytes with `error()` E_END_OF_FILE) | the file appears and holds what was written; after `flush()` the handle stays open at the same position and later writes extend the file | **no file is created** |
| `"w+"` | exists | handle to a new, empty file; the old file is untouched and `exists()` and `file_size()` still report it | the old file is replaced by the new file in one step; after `flush()` the handle stays open at the same position and later writes extend the file | **the old file is deleted** |

For your code, the table means:

- To keep an existing file, do not open it with `"w"` or `"w+"`. Use `exists()` first. To add to it, use `"a"`; to change it in place, use `"r+"`.
- A `"w"` or `"w+"` file you close without writing is gone. `close()` returns SUCCESS; check with `exists()` when you need to know.
- A commit that finds no free block changes nothing on the flash, and returns E_DRIVE_FULL. A `close()` discards the new data and frees its blocks, so an existing file stays as it was before the open. A `flush()` keeps the data in the handle for a later `flush()` or `close()`.
- To back out of a write, call `abandon()` in place of `close()`. In `"w"`, `"a"` and a `"w+"` file not yet flushed, it drops everything written since the open or the last `flush()`: a new name is not created, and a file being replaced or appended to stays as it was. An `"r"` handle is closed. An `"r+"` handle, and a `"w+"` handle after a `flush()`, edit the file in place, so `abandon()` returns E_FILE_MODE and the handle stays open.
- `file_size()` and `exists()` see the file as it is on the flash. `file_size_for_handle()` also counts the bytes the handle holds and has not yet committed.
- The modes are `"r"`, `"w"`, `"a"`, `"r+"` and `"w+"`, in upper or lower case. Anything else, including `"a+"`, returns E_FILE_MODE. `open_circular()` takes `"r"` and `"a"` only.

### Where we differ from C

Two seek terms appear in the table. `POSX` is Spin2's largest positive LONG, `$7FFF_FFFF`, and `seek()` takes it as a position to mean the end of the file. The origin, the third argument of `seek()`, is `SK_FILE_START` (the position counts from the start of the file) or `SK_CURRENT_POSN` (it counts from where the file pointer is).

| Area | ANSI C | flash_fs | Flash reason |
| --- | --- | --- | --- |
| No empty files: `"w"` and `"w+"` closed with no writes | `fopen` truncates the file to length 0 and leaves it, empty | An existing file is deleted at `close()`, a new file is not created; `close()` returns SUCCESS. `create_file()` with a length of 0 or less returns E_BAD_FILE_LENGTH and creates nothing | A file exists when its head block is on the flash, and that block is only written when there is data to commit |
| When `"w"` and `"w+"` replace a file | The old contents are gone at `fopen` | The old file stays whole until `flush()` or `close()` commits the new one | A block cannot be changed in place without an erase; keeping the old file makes the replace a single activation, so a power cut leaves one file or the other |
| Seek past the end, then write | Allowed; the gap reads as zeros | The seek itself returns E_FILE_SEEK and leaves the position where it was. `seek(handle, POSX, SK_FILE_START)` goes to the end of the file, and a write there extends it | A file is a chain of blocks with no holes; a gap would have to be written out as fill |
| No `SEEK_END` | `fseek(f, 0, SEEK_END)` goes to the end, and an offset counts back from it | The origins are `SK_FILE_START` and `SK_CURRENT_POSN` only, and any other value returns E_BAD_SEEK_ARG. `seek(handle, POSX, SK_FILE_START)` goes to the end of the file | The end is reached as a position, so no third origin is needed |
| No `ftell()` | `ftell` returns the position | `seek(handle, 0, SK_CURRENT_POSN)` returns the position and leaves it where it is: `seek()` returns the position it set. A `"w"` or `"a"` handle does not seek, so `file_size_for_handle()` is its position | The driver keeps one call for both |
| `rename()` onto a name that exists | ANSI C leaves it implementation-defined, and POSIX replaces the target | E_FILE_EXISTS: the target is not replaced. `delete()` it first when you mean to replace it | A rename writes one new head block and cancels the old one, and never deletes another file's blocks |
| Seek on `"w"` and `"a"` handles | `fseek` is allowed | E_FILE_MODE: only `"r"`, `"r+"` and `"w+"` handles seek | The writes of these handles are one commit chain that is built at the end of the file |
| Reading a `"w"` or `"a"` handle, writing an `"r"` handle | An error (the stream is not open for it) | E_FILE_MODE | The same as C |
| A file already open | A second `fopen` of the same name is allowed | `open()` returns E_FILE_OPEN. `delete()`, `rename()` and `create_file()` of an open file return E_FILE_OPEN too | Each handle holds a block of the file in its buffer; two handles would write two versions of the same block |
| Filename length | Up to the system's `PATH_MAX` | 1 to 127 characters. An empty name, a NULL pointer or a name of 128 or more characters returns E_BAD_FILENAME from every call that takes a name | The name sits in a fixed 128-byte field of the head block |
| `a+` | Opens for reading and appending | There is no `a+`: E_FILE_MODE. Use `"r+"`, which reads and writes, and `seek(handle, POSX, SK_FILE_START)` to go to the end | An append handle builds new blocks that are activated as one unit, so it keeps no read position in the file |
| `fflush` | Writes the stream's buffer to the file | `flush()` commits everything written so far, as `close()` would, and keeps the handle. Each flush that writes costs a block erase and program, so flush when the data must survive a power cut, or once for each record, since a flush for each byte would pay that cost every time. Between flushes the pending writes of a `"w"`, `"a"` or `"w+"` handle hold free blocks; see the note under [Circular files](#feature-circular-files). `sync()` does the same for every file open for writing, goes on past one that fails, and returns the first failure | A commit is a block erase and program, and the flash wears with each one |
| A name is a file or a folder, never both | Not defined by ANSI C; POSIX: a name is a file or a directory, never both. Creating `a/b` where `a` is a file fails with `ENOTDIR`, and creating `a` where `a` is a directory fails with `EISDIR` | The same, for every caller of the driver. A call that creates a name returns E_NOT_A_DIR when a folder of the name is a file (`a/b` beside the file `a`), and E_NOT_A_FILE when files lie under the name (`a` beside the file `a/b`). The calls that create a name, and so check it, are `open()` in `"w"`, `"a"` or `"w+"` on a name with no file, `open_circular()` in `"a"` on a name with no file, `create_file()`, and `rename()` for its new name, where the old file's name counts too: renaming `a` to `a/b` is E_NOT_A_DIR. The names of files open for writing count, committed or not. Opening a file that exists, reading it and `delete()` create no name and are not checked, and files already on the flash are never checked | The flash holds files only, so a folder is a name that files lie under. There is no `mkdir` and no empty folder. [A name is a file or a folder](FOLDERS.md#a-name-is-a-file-or-a-folder) adds what the folder object reports |
| `errno` | One per thread, set by a failing call | `error()` is kept per cog and every filesystem call sets it, to SUCCESS or the reason. `error()`, `string_for_error()`, `null()` and `mounted()` leave it alone. A call made by another cog never changes what your cog reads. The folder object keeps a separate `error()` for each cog, for the calls it makes | The driver is shared by up to 8 cogs |
| Return values | `EOF`, `NULL` or -1 on failure | A negative code in place of the result for calls whose results are never negative (a handle, a size, a position, a byte); a count for `read()` and `rd_str()`, with `error()` holding the reason a count came up short (0 with E_FILE_MODE or E_BAD_HANDLE when the call could not start); `write()` returns the count written, or the negative code when it wrote nothing; `rd_long()` returns 0 on failure, so check `error()`. A handle that is out of range, or in range and not open, gives E_BAD_HANDLE from every call that takes one | Codes are specific, and a `LONG` result can legitimately be negative |
| Locking | Each call on a `FILE` takes that stream's lock | One lock for the whole filesystem, held for the whole call. See [Multi-cog use](#multi-cog-use) | All files share the tables, the block buffers and the one flash chip |

## Features of Note

In addition to standard file operations this filesystem contains a couple of features worth noting:

### Feature: Circular files

Circular files are useful when you want to record the most recent journal entries (or event log entries) in a file.

You write to circular files by appending to them. At file open, you specify a maximum limit to the file size in bytes, for example:

```spin2
    handle := flash.open_circular(@"filename", "a", 8_192)
    ... many writes ...
    status := flash.close(handle)
```

In this example the file is limited to 8k bytes, so the filesystem keeps track of the last 8k bytes worth of journal or log entries. Upon close the journal will be reduced to the requested limit. The file's size, as `file_size()` reports it, is the length you can read from it.

**NOTE:** *The pending writes of a circular file hold free blocks until a `flush()` or `close()` commits them, and the trim happens only then. Call `flash.flush(handle)` often enough that the pending writes stay small and you don't run out of flash space, and not after every byte: each flush that writes costs a block erase and program.*

An `open_circular(..., "r", 8_192)` is provided so that you can open the journal file and start reading at the front of the last 8_192 bytes in the file.

### Feature: File Read-Modify-Write

You can modify existing files on flash. Think of a file which contains fixed size records, maybe the state of an array of sensors where each sensor (or group of sensors) has a record within the file.

```spin2
    handle := flash.open(@"filename", %"r+")  ' alternatively use FILEMODE_READ_EXTENDED for %"r+"
    ... many reads and/or replacing writes ...
    status := flash.close(handle)
```

Open the file with the %"r+" mode, then seek to the record you wish to replace and write it (replacing the record already there.) Continue by seeking to locations and writing new records. Of course you can seek to and read the existing records, too. A write at or past the end of the file grows the file, as it does in C. Close the file as normal when you are done.

To replace record `recNum` of `recSize` bytes each, seek to it, then write. `seek()` returns the position, or a negative code:

```spin2
    status := flash.seek(handle, recNum * recSize, flash.SK_FILE_START)     ' go to the record
    count := flash.read(handle, @record, recSize)                           ' read it ...
    ... change the bytes in record ...
    status := flash.seek(handle, recNum * recSize, flash.SK_FILE_START)     ' ... go back to it
    count := flash.write(handle, @record, recSize)                          ' and replace it
```

We also provide an open mode of `flash.open(@"filename", %"w+")`. It starts a **new, empty file**, so you first have to write the new records before you can seek to them or replace them with new records. If a file of that name already exists, it is left whole, and still the file `exists()` and `file_size()` report, until the new file is committed by `flush()` or `close()`; then the new file replaces it in one step. A `"w+"` file closed without a write leaves no file at all: an existing file of that name is deleted. The [Differences from ANSI C](#differences-from-ansi-c) section lists every mode.

Lastly we've added a `flash.create_file()` method which you can use to create an initialized file with empty records. For example:

```spin2
    ' create empty file
    status := flash.create_file(@"filename", $00, 4_096)
    ' now do updates to the file
    handle := flash.open(@"filename", %"r+")
    ... many reads and/or replacing writes ...
    status := flash.close(handle)
```

In this example we are initializing a file with 4k bytes of zeros. You can use any byte value you wish for the fill value. The length must be at least 1: a length of 0 or less returns E_BAD_FILE_LENGTH and creates nothing.

## Multi-cog use

Every cog that has the object can call it. The first `mount()` of the run (or `format()` or `can_mount()`) creates the driver's lock; if several cogs call at about the same moment they hold an election, which makes the first call take at least 10 ms. After that, one lock covers the whole filesystem:

- **Each call is exclusive.** A call takes the lock, does all its work, and releases it. No other cog's call runs in between, so a call never sees another call half done. Your program still has to order its calls, because the lock serializes calls and says nothing about your sequence of them.
- **A long call delays the other cogs.** A long `write()`, `create_file()`, `format()` or a `close()` that commits a circular file holds the lock for as long as it takes, and every other cog's call waits. The delay is about 55 to 59 ms for each 4 KB the call writes (a block erase and program); see the table below the list.
- **Waiting cogs spin.** A cog waiting for the lock repeats `locktry()` in a loop. It does not sleep, and it does nothing else meanwhile.
- **No fairness is claimed.** The driver keeps no queue. Which waiting cog gets the lock next is up to the hardware, and a cog could wait through several other cogs' calls. The longest wait we have observed is about a third of a second: one `wr_str()` or `rd_str()` call in the 8-cog stress test, waiting while other cogs' calls ran. The table below gives the figures for v2.2.1, v2.2.0 and v2.1.0.
- **If you need bounded latency, write in chunks.** Each call to `write()` holds the lock separately. A cog that writes 4 KB at a time lets the other cogs in between the chunks, where one 100 KB call would hold them out for the whole of it.
- **One hub lock, for the life of the run.** The lock is kept from the first `mount()` until reset or power-off. `unmount()` does not return it, and a call another cog makes after it returns E_NOT_MOUNTED. The driver uses exactly one of the P2's 16 hub locks, and `mount()` returns E_NO_LOCK_AVAIL when none is free. A program that lists folders with the folder object takes one more, for its listing table; see [Folders](FOLDERS.md#using-several-cogs).
- **Stop a cog that uses the file system only between its calls.** Do not `COGSTOP` or `COGINIT` such a cog while it is inside a call: stopping a cog frees the lock it holds, and a call cut off part-way leaves the driver's tables half changed for the next cog that takes the lock.
- **A device fault is handled as a power loss.** When the flash chip does not finish an erase or program in time, or finishes one that did not take, the call that hit it returns E_FLASH_TIMEOUT and the filesystem is left unmounted. The driver reads back every block and every lifecycle write it makes and tries a write that did not take once more, so a call returns E_FLASH_TIMEOUT only after the second try fails (a cancel that still has not taken is then erased): [Device faults](THEOPSv2.md#device-faults-d) has the detail. The data every open file held and had not yet committed is lost, as at a power cut, in every file and for every cog. Every later call returns E_NOT_MOUNTED until a cog calls `mount()`, which rebuilds the state from the flash. To see what a flash holds after a fault like this, or to repair what `mount()` leaves, run the audit and the FSCK: see [Utilities](UTILITIES.md).

These figures were measured on a Parallax P2 Edge Module (#P2-EC) at a 320 MHz system clock. The v2.2.1 and v2.2.0 drivers were built with **pnut-ts** v1.55.13, and the v2.1.0 driver with v1.55.12:

| What was measured | v2.2.1 | v2.2.0 | v2.1.0, per run, lowest to highest |
| --- | --- | --- | --- |
| Lock delay for each 4 KB a call writes (the mean whole-block `write()` of the 690 KB file) | 58,506 and 59,015 µs (two runs) | 58,600 and 58,319 µs (two runs) | 55 to 59 ms |
| Longest wait for the lock, one `wr_str()` or `rd_str()` call in the 8-cog stress test | 281,783 µs (one run) | 313,058 µs (one run) | 149,788 to 252,513 µs (four runs) |

The longest wait differs from run to run, and the v2.2.1 and v2.2.0 runs are above the v2.1.0 range, so do not plan around the lowest figure. The slowest single whole-block `write()` held the lock for 124,112 and 124,285 µs in the two runs of v2.2.1.

```spin2
PRI writeChunks(handle, pData, byteCount) : status | offset, chunkSize
    ' write byteCount bytes, 4 KB per call, so the other cogs can use the filesystem between calls
    status := flash.SUCCESS
    offset := 0
    repeat while offset < byteCount and status == flash.SUCCESS
      chunkSize := 4_096 <# (byteCount - offset)
      flash.write(handle, pData + offset, chunkSize)
      status := flash.error()
      offset += chunkSize
```

How the lock works inside, and what a device fault leaves on the flash, is in [Locking](THEOPSv2.md#locking-how-cogs-share-the-filesystem-k) and [Device faults](THEOPSv2.md#device-faults-d) of the Theory of Operations.

With the folder object, each cog also keeps a current folder, an `error()` for the folder object's calls, and a current directory entry. [Handles and cogs](FOLDERS.md#handles-and-cogs) has what is shared and what each cog keeps.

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
