# P2-FLASH-FS - Migrating to a new release
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

If your Parallax Propeller 2 [P2 or P2X8C4M64P] program already uses an earlier release of the driver, the sections below list what you may notice in a newer one. If you are starting a new project you can skip them and begin at [Adding to Your Project](DEVELOP.md).

Coming from the dual SD/flash driver? Its flash half is served by **flash_fs_folders.spin2** together with **flash_fs.spin2**. They keep the dual driver's names for the folder calls and drop its `dev` parameter, which chose the SD card or the flash. [Migrating from the dual SD/flash driver](FOLDERS.md#migrating-from-the-dual-sdflash-driver) in [Folders](FOLDERS.md) maps each call and error name.

## Table of Contents

On this Page:

- [Migration from v2.1 to v2.2](#migration-from-v21-to-v22) - what a v2.1 program may notice
- [Migration from v2.0 to v2.1](#migration-from-v20-to-v21) - what a v2.0 program may notice
- [Migration from v1.4 to v2.0](#migration-from-v14-to-v20) - circular files

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, and a complete first program
- [Using the API](USING.md) - next: the open modes, how we differ from C, circular files, read-modify-write and multi-cog use
- [Folders](FOLDERS.md) - the folder object: `/`-separated paths, a current folder for each cog, and directory listings
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged

## Migration from v2.1 to v2.2

A program that uses no `/` in its names needs no change, and neither does the flash it wrote. The changes below are what a v2.1 program may notice.

1. **A name is a file or a folder, never both.** A `/` in a name makes a folder of what is before it. A call that creates a name returns E_NOT_A_DIR (-22) when a folder of the name is a file (`a/b` beside the file `a`), and E_NOT_A_FILE (-23) when files lie under the name (`a` beside the file `a/b`). The calls are `open()` in mode `"w"`, `"a"` or `"w+"` on a new name, `open_circular()` on a new name, `create_file()` and the new name of `rename()`. The names of files open for writing count. A program that stored such a pair in v2.1 can no longer create the second name. Files already on the flash stay readable, and open, delete and read are not checked. [A name is a file or a folder](FOLDERS.md#a-name-is-a-file-or-a-folder) has the rule.
2. **Three new error codes.** E_NOT_A_DIR (-22), E_NOT_A_FILE (-23) and E_BAD_BLOCK (-24). Existing codes keep their values. E_BAD_BLOCK comes from a call that loads a block whose CRC no longer matches: a read, a seek, an open for reading, appending or "r+", a rewrite, a "w+" commit, `rename()` or a circular trim. The call changes nothing, and the next `mount()` removes the damaged file with E_BAD_BLOCKS_REMOVED.
3. **`sync()` and `abandon()` are new.** `sync()` commits every file open for writing, as `flush()` does for one, and leaves each open. It goes on past a file that fails and returns the first failure. `abandon()` is the opposite of `close()` for a writer: it drops everything a `"w"`, `"a"` or unflushed `"w+"` handle wrote since its last commit and frees the handle.
4. **A cog that uses the file system is stopped or restarted only between its calls.** The driver's header states this contract: stopping a cog frees the lock it holds, and a call cut off part-way leaves the driver's tables half changed.
5. **The folder object is new.** [Folders](FOLDERS.md) covers it, including [Migrating from flash_fs alone](FOLDERS.md#migrating-from-flash_fs-alone), which says which calls move to the object when a program adds folders.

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
8. A device failure (E_FLASH_TIMEOUT) leaves the filesystem unmounted until `mount()` is called, where v2.0 hung forever.
9. `rd_long()` returns 0 when it fails, where v2.0 returned the bytes it had read. The change is on the error path only: the v2.0 doc comment already said to check `error()` for SUCCESS before using the value.
10. `mount()` reports E_BAD_BLOCKS_REMOVED for a cancelled bad-CRC block too, where v2.0 cancelled such a block without reporting it.
11. `seek()`: the end of an empty file is position 0, and `SK_CURRENT_POSN` counts from the handle's true file offset.
12. `directory()` sets the file size to 0 at the end of the list, where v2.0 left the size holding the previous call's value.
13. `write()` returns the calling cog's error code, where v2.0 could return cog 0's.
14. A double `close()`, or `close()` or `flush()` of a handle that is not open, returns E_BAD_HANDLE. So does `file_size_for_handle()` for an out-of-range or closed handle. Every method that takes a handle (`seek()`, `read()`, `write()` and the `wr_` and `rd_` calls) returns E_BAD_HANDLE for a handle in range that is not open, where v2.0 returned E_FILE_MODE from several. E_FILE_MODE now means a handle that is open in a mode the method does not serve.
15. `unmount()` commits the data of files open for writing before it frees their handles, where v2.0 freed the handle first and the data was lost. It returns the first close failure and still closes every handle.
16. `mount()`, `format()` and `can_mount()` check `MAX_FILES_OPEN` (1 or more) and `HANDLE_BASE` (0 or 1) when they run, and return E_NO_HANDLE or E_BAD_HANDLE for a build outside them before they touch the flash.
17. A `flush()` that cannot commit for lack of a free block keeps the unwritten data and the handle, so a later `flush()` or `close()` commits it once a block is free. A `close()` retries the trim of a circular file that a `flush()` could not make.
18. `can_mount()` is FALSE with `error()` SUCCESS for a duplicate block ID alone (a `mount()` resolves it and returns SUCCESS), and FALSE with E_BAD_BLOCKS_REMOVED for a dead block, a bad-CRC block, or one with an out-of-range field.
19. `mount()` cancels a block whose ID, NextID, EndPtr or data offset is out of range, and removes a file whose chain names a block that cannot exist, where v2.0 trusted those fields.
20. `file_size()` and every size call give a trimmed circular file's readable length, where v2.0 counted the bytes the trim had dropped from the first kept block.
21. `file_size_for_handle()` on a handle open with `"w"` or `"a"` gives the file as the handle will commit it, and `seek()` and the size calls count bytes written and not yet flushed.
22. `SK_CURRENT_POSN` and `file_size_for_handle()` on an old-format (v1.4) circular file opened for read count from the start of the window the limit keeps.
23. `open_circular()` for read of a new-format file, found after an old-format file in the same flash, no longer takes the old-format path.

### Additions and new limits

Each item here is new in v2.1 or is a limit you may meet.

- Two new error codes: `E_BAD_FILENAME` (-20) and `E_FLASH_TIMEOUT` (-21). Existing codes keep their values.
- A negative count to `read()`, `write()` or `rd_str()` returns E_BAD_FILE_LENGTH and transfers nothing.
- `HANDLE_BASE` (default 0): the value of the first handle. See [Configuring the driver](DEVELOP.md#step-3-configuring-the-driver).
- The hub lock is held from the first `mount()` until power-down, and `unmount()` no longer returns it, so the driver keeps one of the P2's 16 hub locks for the life of the run. See [Multi-cog use](USING.md#multi-cog-use).
- The `create_file()` doc comment now lists E_BAD_FILE_LENGTH.
- E_FILE_WRITING (-5), E_FILE_READING (-6) and E_SHORT_TRANSER (-16) are reserved: the driver never returns them. Their values stay so the numbering of the other codes does not change.

## Migration from v1.4 to v2.0

No migration is needed unless you use circular files.

If you are using Circular files and you need to preserve them instead of just creating new ones, then you will first want to copy your existing circular file to a new one. This creates the new file head block supporting circular seeks.

Example copy file code:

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
    ' open new file with exact circular length of your original file
    wrHandle := flash.open_circular(pNewFilename, "a", CIRCULAR_LEN_IN_BYTES)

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
