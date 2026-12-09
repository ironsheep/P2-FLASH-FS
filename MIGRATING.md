# P2-FLASH-FS - Migrating
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

If your Parallax Propeller 2 [P2 or P2X8C4M64P] program already uses an earlier release of the driver, the sections below list what you may notice in a newer one. A program from an older release reads its release's section and every section above it, since the newest comes first. If you are starting a new project you can skip them and begin at [Adding to Your Project](DEVELOP.md).

Coming from the dual SD/flash driver? Its flash half is served by **flash_fs_folders.spin2** together with **flash_fs.spin2**, and [From the dual SD/flash driver](#from-the-dual-sdflash-driver) maps each call and error name.

## Table of Contents

On this Page:

- [Migration from v2.2.0 to v2.2.1](#migration-from-v220-to-v221) - what a v2.2.0 program may notice
- [Migration from v2.1 to v2.2](#migration-from-v21-to-v22) - what a v2.1 program may notice
- [Migration from v2.0 to v2.1](#migration-from-v20-to-v21) - what a v2.0 program may notice
- [Migration from v1.4 to v2.0](#migration-from-v14-to-v20) - circular files
- [From the dual SD/flash driver](#from-the-dual-sdflash-driver) - the old names and what to call now, the methods not provided, and what now reports an error

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, a first program
- [Using the API](USING.md) - open modes, where we differ from C, circular files, read-modify-write, several cogs
- [API Reference](flash_fs.txt) - every driver method, its parameters and error codes
- [Folders](FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Folder API Reference](flash_fs_folders.txt) - every method of the folder object
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [SPI Performance](DOCs/SPI-PERFORMANCE-ANALYSIS.md) - where the time goes in a read, a write and a mount
- [Change Log](CHANGELOG.md) - what each release changed

## Migration from v2.2.0 to v2.2.1

No call changed its name or its parameters, and the flash format is the same. A program that tests `mounted()` after `mount()`, as the examples do, and treats E_FLASH_TIMEOUT as "unmounted, mount again", needs no change. The items below are what a v2.2.0 program may notice.

1. **`mount()` returns E_BAD_BLOCKS_REMOVED for copies of a block ID that it cannot order.** Two copies with one lifecycle value, or a third or later copy of an ID, are what damage leaves. v2.2.0 kept one copy and returned SUCCESS. v2.2.1 keeps the same copy and returns E_BAD_BLOCKS_REMOVED, since the copy it cancelled may hold newer data. The filesystem is mounted either way. Two copies one lifecycle step apart, which a power loss during a block move leaves, still return SUCCESS. `string_for_error()` gives this code its text, "Block bit failure detected, bad blocks removed", which says nothing of copies. [What mount() repairs](THEOPSv2.md#what-mount-repairs) has the rule.
2. **`can_mount()` answers FALSE with `error()` E_BAD_BLOCKS_REMOVED for such copies.** v2.2.0 answered FALSE with `error()` SUCCESS. The answer for two copies one lifecycle step apart is still FALSE with SUCCESS.
3. **E_FLASH_TIMEOUT also comes from a write that did not take.** The driver now reads back every block it writes, and the first byte of every block it activates or cancels, since the chip reports no failure of a program. A lifecycle write that did not take is sent again, and a block that did not take is written to another block. The call returns E_FLASH_TIMEOUT when the second try fails too, and then, as before, leaves the filesystem unmounted. A cancel that still has not taken after the second try is erased instead, and fails only if the erase does not take. A retry that finds no other free block returns E_FLASH_TIMEOUT, not E_DRIVE_FULL. `string_for_error()` gives the code its text, "Flash chip did not finish an erase or program in time, filesystem unmounted", which names only the timeout. [Device faults](THEOPSv2.md#device-faults-d) has the detail.
4. **A block an open file will replace is not moved to level wear.** The block a "w" or "a" commit replaces, and the block in the buffer of an "r+" or "w+" handle, stay where they are while the handle holds them. No call changes. The pick of a block for a write is otherwise as it was: [Locating a next block to allocate to a file](THEOPSv2.md#locating-a-next-block-to-allocate-to-a-file-l) has the rule.
5. **Writes cost a little more.** Each block written is read back and checked before it is used. [SPI Performance](DOCs/SPI-PERFORMANCE-ANALYSIS.md) has the write timings.
6. **`version()` returns 221.** It returned 220 in v2.2.0.

## Migration from v2.1 to v2.2

A program that uses no `/` in its names needs no change for item 1, and neither does the flash it wrote. The other items reach every v2.1 program.

1. **BREAKING: a name is a file or a folder, never both.** A `/` in a name makes a folder of what is before it. A call that creates a name now returns E_NOT_A_DIR (-22) when a folder of the name is a file (`a/b` beside the file `a`), and E_NOT_A_FILE (-23) when files lie under the name (`a` beside the file `a/b`). A v2.1 program that stored such a pair can no longer create the second name. Files already on the flash stay readable, and open, delete and read are not checked. [Where we differ from C](USING.md#where-we-differ-from-c) has the rule and the calls it checks. If your v2.1 program used `/` in its names, run the audit on its flash to find any such pair: it reports each one under V9, and [Utilities](UTILITIES.md#what-the-audit-checks) says how to read it.
2. **Three new error codes.** E_NOT_A_DIR (-22), E_NOT_A_FILE (-23) and E_BAD_BLOCK (-24). Existing codes keep their values. E_BAD_BLOCK comes from a call that loads a block whose CRC no longer matches: a read, a seek, an open for reading, appending or "r+", a rewrite, a "w+" commit, `rename()` or a circular trim. The call changes nothing, and the next `mount()` removes the damaged file with E_BAD_BLOCKS_REMOVED.
3. **`sync()` and `abandon()` are new.** `sync()` commits every file open for writing, as `flush()` does for one, and leaves each open. It goes on past a file that fails and returns the first failure. `abandon()` is the opposite of `close()` for a writer: it drops everything a `"w"`, `"a"` or unflushed `"w+"` handle wrote since its last commit and frees the handle.
4. **A cog that uses the file system is stopped or restarted only between its calls.** Stopping a cog frees the lock it holds, and a call cut off part-way leaves the driver's tables half changed. [Multi-cog use](USING.md#multi-cog-use) states the rule.
5. **The folder object is new.** [Folders](FOLDERS.md) covers it. To add folders, declare the object beside the driver with matching overrides, so that the compiler builds one driver: [Adding the object](FOLDERS.md#adding-the-object) shows how, and [Migrating from flash_fs alone](FOLDERS.md#migrating-from-flash_fs-alone) says which calls move to the object.
6. **Reads cost a little more.** Every call that loads a whole block of a file now checks the block's CRC, which adds about 205 µs for each block loaded at a 320 MHz system clock. [SPI Performance](DOCs/SPI-PERFORMANCE-ANALYSIS.md) has the read timings.
7. **`version()` returns 221.** It returned 220 in v2.2.0 and 210 in v2.1.
8. **The documents now state a system clock of up to 320 MHz.** The v2.1 documents said the SPI timing holds up to 350 MHz. 320 MHz is the clock the driver is regression-tested at.

## Migration from v2.0 to v2.1

A program that relies on what v2.0 documented keeps working. The changes below are a program's visible difference, in two groups: fixes, where v2.0 did something other than what it documented or what C does, and additions. The one change to the bytes a read call returns is `rd_long()` on its error path (item 9).

### Behavior fixes

1. `"w"` and `"w+"` on an existing file, closed without writes, delete the file, where v2.0 kept it. `close()` returns SUCCESS and `error()` is SUCCESS: the program asked for an empty file, and the filesystem keeps none. Use `exists()` to confirm. A new file closed without writes is not created, as before.
2. `"w+"` on an existing file starts an empty file and replaces the old one when the new one is committed, at `close()` or `flush()`, where v2.0 edited the old file in place (and kept its stale tail records). Until the commit, `exists()` and `file_size()` of the name report the old file.
3. `create_file(..., byte_count)` with a count of 0 or less returns E_BAD_FILE_LENGTH and creates nothing, where v2.0 wrote an empty file.
4. `close()` and `flush()` report their errors, `can_mount()` is TRUE when the filesystem is mounted, and a full drive returns E_DRIVE_FULL, where v2.0 could write blocks over the boot area. A `"w"` or `"a"` writer fills a block only while a spare block is left for the block after it, so for a new file E_DRIVE_FULL comes from `write()` and `close()` always has room to commit. A writer that replaces or appends to an existing file can still get E_DRIVE_FULL from `close()` if other writes have used the free blocks since it was opened.
5. `wr_word()`, `wr_long()` and `wr_str()` report a short write, where v2.0 returned SUCCESS.
6. `"r+"` grows the file when it is written at or past its end, as C does, which the v2.0 notes had promised.
7. An empty name, a NULL pointer and a name of 128 or more characters return E_BAD_FILENAME from every call that takes a name, where v2.0 mishandled them.
8. A device failure (E_FLASH_TIMEOUT) leaves the filesystem unmounted until `mount()` is called, where v2.0 hung forever. From v2.2.1 a write that did not take is a device failure too: see [Migration from v2.2.0 to v2.2.1](#migration-from-v220-to-v221).
9. `rd_long()` returns 0 when it fails, where v2.0 returned the bytes it had read. The change is on the error path only: the v2.0 doc comment already said to check `error()` for SUCCESS before using the value.
10. `mount()` reports E_BAD_BLOCKS_REMOVED for a cancelled bad-CRC block too, where v2.0 cancelled such a block without reporting it.
11. `seek()`: the end of an empty file is position 0, and `SK_CURRENT_POSN` counts from the handle's true file offset.
12. `directory()` sets the file size to 0 at the end of the list, where v2.0 left the size holding the previous call's value.
13. `write()` returns the calling cog's error code, where v2.0 could return cog 0's.
14. A double `close()`, or `close()` or `flush()` of a handle that is not open, returns E_BAD_HANDLE. So does `file_size_for_handle()` for an out-of-range or closed handle. Every method that takes a handle (`seek()`, `read()`, `write()` and the `wr_` and `rd_` calls) returns E_BAD_HANDLE for a handle in range that is not open, where v2.0 returned E_FILE_MODE from several. E_FILE_MODE now means a handle that is open in a mode the method does not serve.
15. `unmount()` commits the data of files open for writing before it frees their handles, where v2.0 freed the handle first and the data was lost. It returns the first close failure and still closes every handle.
16. `mount()`, `format()` and `can_mount()` check `MAX_FILES_OPEN` (1 or more) and `HANDLE_BASE` (0 or 1) when they run, and return E_NO_HANDLE or E_BAD_HANDLE for a build outside them before they touch the flash.
17. A `flush()` that cannot commit for lack of a free block keeps the unwritten data and the handle, so a later `flush()` or `close()` commits it once a block is free. A `close()` retries the trim of a circular file that a `flush()` could not make.
18. `can_mount()` is FALSE with `error()` SUCCESS for two copies of a block ID one lifecycle step apart (a `mount()` resolves them and returns SUCCESS), and FALSE with E_BAD_BLOCKS_REMOVED for a dead block, a bad-CRC block, or one with an out-of-range field. From v2.2.1 it also answers FALSE with E_BAD_BLOCKS_REMOVED for copies it cannot order: see [Migration from v2.2.0 to v2.2.1](#migration-from-v220-to-v221).
19. `mount()` cancels a block whose ID, NextID, EndPtr or data offset is out of range, and removes a file whose chain names a block that cannot exist, where v2.0 trusted those fields.
20. `file_size()` and every size call give a trimmed circular file's readable length, where v2.0 counted the bytes the trim had dropped from the first kept block.
21. `file_size_for_handle()` on a handle open with `"w"` or `"a"` gives the file as the handle will commit it, and `seek()` and the size calls count bytes written and not yet flushed.
22. `SK_CURRENT_POSN` and `file_size_for_handle()` on an old-format (v1.4) circular file opened for read count from the start of the window the limit keeps.
23. `open_circular()` for read of a new-format file, found after an old-format file in the same flash, no longer takes the old-format path.

### Additions and new limits

New in v2.1, or a limit you may meet:

- Two new error codes: `E_BAD_FILENAME` (-20) and `E_FLASH_TIMEOUT` (-21). Existing codes keep their values. From v2.2.1, E_FLASH_TIMEOUT also means a write that did not take: see [Migration from v2.2.0 to v2.2.1](#migration-from-v220-to-v221).
- A negative count to `read()`, `write()` or `rd_str()` returns E_BAD_FILE_LENGTH and transfers nothing.
- `HANDLE_BASE` (default 0): the value of the first handle. See [Configuring the driver](DEVELOP.md#step-3-configuring-the-driver).
- The hub lock is held from the first `mount()` until power-down, and `unmount()` no longer returns it, so the driver keeps one of the P2's 16 hub locks for the life of the run. See [Multi-cog use](USING.md#multi-cog-use).
- E_FILE_WRITING (-5), E_FILE_READING (-6) and E_SHORT_TRANSER (-16) are reserved: the driver never returns them. Their values stay so the numbering of the other codes does not change.

## Migration from v1.4 to v2.0

No migration is needed unless you use circular files.

If you are using Circular files and you need to preserve them instead of just creating new ones, then you will first want to copy your existing circular file to a new one. This creates the new file head block supporting circular seeks.

Example copy file code. It assumes that `flash` is the declared driver object, and these declarations (the two values are placeholders: give `RECORD_LEN` your record size and `CIRCULAR_LEN_IN_BYTES` the exact circular length your original file was opened with):

```spin2
CON { copy }

    RECORD_LEN            = 32                  ' bytes in one record
    CIRCULAR_LEN_IN_BYTES = 8_192               ' the circular length of the original file

DAT

    record      BYTE    0[RECORD_LEN]           ' holds one record while it is copied
```

The copy checks each handle, and closes both files at the end:

```spin2
PUB exampleCopy(pOldFilename, pNewFilename) | status, rdHandle, rdLength, wrHandle, rdStatus, wrStatus, wrLength

    ' abort if there is no file to copy
    ifnot flash.exists(pOldFilename)
        debug("Abort: no file to copy")
        return

    ' remove the new file if it already exists
    if flash.exists(pNewFilename)
        status := flash.delete(pNewFilename)

    ' open existing file in basic "read" mode
    rdHandle := flash.open(pOldFilename, "r")
    if rdHandle < 0                             ' a negative handle is an error code
        debug("Abort: cannot open the old file")
        return

    ' open new file with exact circular length of your original file
    wrHandle := flash.open_circular(pNewFilename, "a", CIRCULAR_LEN_IN_BYTES)
    if wrHandle < 0
        debug("Abort: cannot open the new file")
        flash.close(rdHandle)
        return

    repeat
      rdLength := flash.read(rdHandle, @record, RECORD_LEN)
      rdStatus := flash.error()
      if rdStatus <> flash.SUCCESS and rdStatus <> flash.E_END_OF_FILE
        debug("Abort: read error")
        quit

      wrLength := flash.write(wrHandle, @record, rdLength)
      wrStatus := flash.error()
      if wrStatus <> flash.SUCCESS
        debug("Abort: write error")
        quit

      if rdStatus == flash.E_END_OF_FILE
        debug("DONE: copy complete")
        quit

    while wrStatus == flash.SUCCESS
    ' and close our files
    flash.close(rdHandle)
    flash.close(wrHandle)
```

## From the dual SD/flash driver

The flash half of the dual SD/flash driver (`dual_sd_fat32_flash_fs`) is served by **flash_fs_folders.spin2** together with **flash_fs.spin2**. They keep the dual driver's names for the folder calls and drop its `dev` parameter, which chose the SD card or the flash. A program written for that flash half changes in two ways: the `dev` parameter goes, and the calls that are not about names or folders go to the driver, under the driver's names. [Adding the object](FOLDERS.md#adding-the-object) in [Folders](FOLDERS.md) shows how to declare the two objects.

### Drop `dev`

The object serves the flash only, so every call that took a `dev` parameter drops it, and the `DEV_FLASH` constant goes with it. `copyFile()` loses both of its device parameters. Every other parameter keeps its place.

```text
status := dfs.mount(dfs.DEV_FLASH)
handle := dfs.open(dfs.DEV_FLASH, @"data.bin", "r")
status := dfs.copyFile(dfs.DEV_FLASH, @"a.txt", dfs.DEV_FLASH, @"backup/a.txt")
```

becomes

```spin2
CON { files }

    FILES_OPEN = 3

OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN
    flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN

PUB main() | status, handle, BYTE cwdText[128]

    status := flash.mount()
    handle := dfs.open(@"data.bin", "r")
    status := dfs.copyFile(@"a.txt", @"backup/a.txt")
    status := dfs.moveFile(@"backup/a.txt", @"old")
    debug(zstr_(dfs.getcwd(@cwdText, 128)))
```

### The names, old to new

Each call the dual driver offered for the flash goes to the call below. A call on an open file takes the handle `dfs.open()` returned.

| Dual driver | Now |
| --- | --- |
| `mount`, `unmount`, `mounted`, `format`, `serial_number`, `stats`, `version` | `flash.mount()` and the same names on the driver |
| `canMount` | `flash.can_mount()` |
| `freeSpace` | The second result of `flash.stats()`, `free_blocks`, which counts 4 KB blocks |
| `versionStr` | `flash.version()` returns the number: 221 is 2.2.1 |
| `init`, `stop` | None. `flash.mount()` creates the driver's lock, and no cog is started. `flash.unmount()` is what `stop()` did |
| `open`, `open_circular`, `create_file`, `exists`, `file_size`, `file_size_unused`, `rename`, `moveFile`, `copyFile` | The same names on `dfs` |
| `deleteFile` | `dfs.deleteFile()` |
| `openFileRead`, `openFileWrite`, `createFileNew` | `dfs.open()` in mode "r", "w" and "w" |
| `close`, `closeFileHandle` | `flash.close()` |
| `readHandle`, `writeHandle` | `flash.read()` and `flash.write()` |
| `wr_byte`, `wr_word`, `wr_long`, `wr_str`, `rd_byte`, `rd_word`, `rd_long`, `rd_str` | The same names on `flash` |
| `seek`, `flashSeek` | `flash.seek()`, with `flash.SK_FILE_START` or `flash.SK_CURRENT_POSN` |
| `seekHandle(handle, position)` | `flash.seek(handle, position, flash.SK_FILE_START)`, which returns the position |
| `tellHandle` | `flash.seek(handle, 0, flash.SK_CURRENT_POSN)`, or `flash.file_size_for_handle()` for a "w" or "a" file |
| `eofHandle` | A read that leaves E_END_OF_FILE in `flash.error()` |
| `fileSizeHandle` | `flash.file_size_for_handle()` |
| `flush`, `syncHandle` | `flash.flush()` |
| `syncAllHandles`, `sync` | `flash.sync()` |
| `newDirectory` | None: a folder is made by its first file. `dfs.changeDirectory()` to it and create the file |
| `changeDirectory`, `directory`, `openDirectory`, `readDirectoryHandle`, `closeDirectoryHandle`, `fileName`, `fileSize`, `attributes` | The same names on `dfs` |
| `getFlashCwd` | `dfs.getcwd(p_buffer, size)`, which copies `/` and the folder into your buffer |
| `error`, `string_for_error` | `dfs.error()` for the object's calls and `flash.error()` for the driver's; either `string_for_error()` |

### Error names, old to new

The dual driver gave some errors a second name, and the object defines only the driver's name for each error. A program that names the dual driver's flash names changes each to the name here:

| Dual driver | Now |
| --- | --- |
| E_FLASH_BAD_HANDLE, E_INVALID_HANDLE | E_BAD_HANDLE |
| E_FLASH_NO_BUFFER, E_FLASH_NO_HANDLE, E_TOO_MANY_FILES | E_NO_HANDLE |
| E_FLASH_DRIVE_FULL | E_DRIVE_FULL |
| E_FLASH_FILE_OPEN | E_FILE_OPEN |
| E_FLASH_FILE_EXISTS | E_FILE_EXISTS |
| E_FLASH_FILE_MODE | E_FILE_MODE |
| E_FLASH_FILE_SEEK | E_FILE_SEEK |
| E_FLASH_BAD_BLOCKS | E_BAD_BLOCKS_REMOVED |
| E_NO_LOCK | E_NO_LOCK_AVAIL |
| E_FLASH_TRUNCATED_STR | E_TRUNCATED_STRING |
| E_FLASH_INCOMPLETE_STR | E_INCOMPLETE_STRING |
| E_FLASH_BAD_FILE_LENGTH | E_BAD_FILE_LENGTH |
| E_FLASH_BAD_SEEK_ARG | E_BAD_SEEK_ARG |
| E_INVALID_PARAM, for a path that cannot be stored | E_BAD_FILENAME |
| E_NOT_A_DIR_HANDLE | None: a file handle and a listing handle are separate, as [Handles and cogs](FOLDERS.md#handles-and-cogs) says |

The names a program reads through the driver (`flash.E_END_OF_FILE` and the rest) are the driver's, and the folder object defines those that its calls return.

### Methods and constants not provided

A method that has no meaning on the flash, or that exists for the SD card, the worker cog or the dual driver's debug and test builds, is not provided, and a program that calls one gets a compile error naming it. A constant that names the SD card or the device, `DEV_FLASH` for example, and `MAX_P2_COGS` are not defined either.

| Class | Examples |
| --- | --- |
| The SD card and its volume | `readDirectory`, `syncDirCache`, `volumeLabel`, `setVolumeLabel`, `clusterBytes`, `sectorsPerCluster`, `cardWarnings` |
| Dates and times | `setDate`, `getDate`, `wrtDate`, `wrtTime` |
| Asynchronous transfers | `startReadHandle`, `startWriteHandle`, `isComplete`, `getResult`, `cancelAsync` |
| Fragmentation and defragmentation | `fileFragments`, `isFileContiguous`, `createFileContiguous`, `compactFile`, `largestFreeExtent` |
| Raw sectors and card registers | `readSectorRaw`, `writeSectorRaw`, `readCIDRaw`, `getOCR` |
| Stack checks and test support | `checkStackGuard`, `reportStackDepth`, `TEST_count_file_bytes`, the `debug` and `setTest` groups |

The error names that report no error a flash program can receive are not defined either, and a program that names one gets a compile error at that line:

| Class | Examples |
| --- | --- |
| Names with no flash meaning | E_IO_ERROR, E_BAD_DEVICE, E_NOT_SUPPORTED |
| The flash names of errors the driver never returns | E_FLASH_FILE_WRITING, E_FLASH_FILE_READING |
| The SD card and worker codes | E_TIMEOUT, E_NO_CARD, E_NOT_FAT32, E_DISK_FULL, E_ASYNC_BUSY, E_DEVICE_NOT_MOUNTED, E_STACK_OVERFLOW |

For each left-out name that meant something on the flash, the object reports under another name. A full flash is E_DRIVE_FULL, a handle that is not open is E_BAD_HANDLE, and a path that cannot be stored is E_BAD_FILENAME. The driver's E_FILE_WRITING, E_FILE_READING and E_SHORT_TRANSER are reserved names the driver never returns, and the object does not define them.

### What now reports an error

The dual driver let these failures pass without a code. Each is reported here, by the driver's call:

| Call | The dual driver | Now |
| --- | --- | --- |
| `close()` | Never reported a failure | `flash.close()` returns the driver's status, for example E_DRIVE_FULL when the commit finds no free block. The handle is freed either way |
| A write that fills the flash | Reported success and the full count | `flash.write()` returns the bytes written so far and `flash.error()` holds E_DRIVE_FULL. `wr_byte()` and the others return E_DRIVE_FULL |
| `rd_str()` | A truncated or incomplete string never reached `error()` | The return is still the length; `flash.error()` holds E_TRUNCATED_STRING or E_INCOMPLETE_STRING |
| `format()` | Said the flash was remounted and left it unmounted, so the next call returned E_NOT_MOUNTED | The flash is mounted when `flash.format()` returns SUCCESS |
| `unmount()` | Freed open write handles without committing them, and their data was lost | Commits every file open for writing, then frees every handle |
| `rd_long()` and `rd_word()` | `rd_long()` had no way to report a failure, and `rd_word()` returned `error()`'s value on a short read | `flash.rd_long()` returns 0 on a failure, so check `flash.error()`, which holds the code |
| `syncAllHandles()` and `sync()` | Never touched the flash: the call moved the bus to the SD card and flushed an SD directory entry | `flash.sync()` commits every file open for writing and returns the first failure |
| `mount()` | Turned E_BAD_BLOCKS_REMOVED into SUCCESS | Returns E_BAD_BLOCKS_REMOVED when it removed damaged blocks, and the flash is mounted |
| `copyFile()` | Returned E_IO_ERROR for a short write | Returns the code of the call that failed, for example E_DRIVE_FULL |

### What now works as documented

These calls did something other than what they said, and they now do what they say:

| Call | The dual driver | Now |
| --- | --- | --- |
| `tellHandle()`, `eofHandle()`, `fileSizeHandle()` | `eofHandle()` and `fileSizeHandle()` moved the read position to the end of the file, and all three failed on "w" and "a" handles | `flash.seek(handle, 0, flash.SK_CURRENT_POSN)` and `flash.file_size_for_handle()` move nothing, and the size call works in every mode |
| Paths | Several paths produced a broken current folder or a wrong stored name, and an overflow was reported as SUCCESS | Paths are normalised as [Paths](FOLDERS.md#paths) says. A path that cannot be stored returns E_BAD_FILENAME, and so does a file call on a path that names a folder |
| Names | A name could be a file and a folder at once | A name is a file or a folder: [the rule](FOLDERS.md#a-name-is-a-file-or-a-folder) refuses the call that would make it both |
| `directory()` | Read one byte past its 128-byte name buffer | The name buffer is 128 bytes and is not overrun |
| `stats()` | Its note said the file count was for the current folder, and it returned the count for the whole flash | `flash.stats()` reports `file_count` as every file on the flash |
| `fileName()` | Gave an 8.3 name, padded with spaces, from one buffer shared by every cog | Gives the full name relative to the listed folder, with no padding, from a buffer for each cog |
| A listing | Past about 28 folders, folders were repeated | Each folder is listed once, however many there are |
| `readDirectoryHandle()` and `closeDirectoryHandle()` | Accepted a file handle, and the close freed it without closing the file | A listing handle is an entry in the listing table. The calls read any number they are given as a listing handle, so a file passed to them is never read or closed: the file's state is the driver's, and the listing table holds none of it |
| `moveFile()` | Overran its 128-byte buffer when the moved name was long | A moved name over 127 characters returns E_BAD_FILENAME |

The dual driver's `directory()` and `openDirectory()` calls keep their shapes in the object.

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
