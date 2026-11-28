# P2-FLASH-FS - Folders and the dual driver's file API
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

This page covers **flash_fs_folders.spin2**, the object that adds `/`-separated folders, a current folder for each cog and directory listing to the Flash FS: how to declare it, how paths and folders behave, every method with what it returns, the error names, how to mix it with direct flash_fs calls, and what changes for a program written for the dual SD/flash driver.

## Table of Contents

On this Page:

- [What the object is](#what-the-object-is) - what it adds to flash_fs, and what it leaves alone
- [Adding the object](#adding-the-object) - the two files, the OBJ line and the mount
- [A first program](#a-first-program) - mount, write a file in a folder, read it back, list a folder, and the folder demo
- [Paths](#paths) - absolute and relative forms, `.` and `..`, the 127-character limit and the current folder
- [Folders](#folders) - what a folder is on a flash that stores files only
- [Handles and cogs](#handles-and-cogs) - one pool for files and directories, and what each cog keeps for itself
- [Declaring the object](#declaring-the-object) - the constants, the matching-override rule and the hub RAM it takes
- [The methods](#the-methods) - every public method, by group, with its return
- [Errors](#errors) - every error name, its text and the other names the object accepts
- [Mixing with direct flash_fs calls](#mixing-with-direct-flash_fs-calls) - one driver, one set of names, two kinds of handle
- [Migrating from the dual SD/flash driver](#migrating-from-the-dual-sdflash-driver) - drop `dev`, the methods not provided, and what now reports an error
- [Known limits](#known-limits) - what the object does not guard against
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, and a complete first program
- [Using the API](USING.md) - the open modes, how we differ from C, circular files, read-modify-write and multi-cog use
- [Migrating](MIGRATING.md) - what a program written for an earlier release may notice
- [Folder API Reference](flash_fs_folders.txt) - every public method of the folder object, with its parameters and error codes
- [API Reference](flash_fs.txt) - every public method of the driver, with its parameters and error codes

## What the object is

**flash_fs_folders.spin2** sits on top of **flash_fs.spin2**. You declare it on an OBJ line and it declares the driver itself. It gives you the flash half of the API of the [P2 Dual uSD FAT32 and FLASH FS](https://github.com/ironsheep/P2-Dual-uSD-FAT32-n-FLASH-FS) driver: the same method names, the same parameter order and the same return shapes, without the `dev` parameter that picks the SD card or the flash.

- **Folders are part of a file's name.** The flash holds files only. A file called `logs/today/note.txt` is stored under exactly that name, and the folders `logs` and `logs/today` exist because a file lies in them. The on-flash format does not change, so a flash written through the object reads through flash_fs, and the other way round.
- **No cog is started.** Every call runs in the cog that makes it. The object keeps a lock of its own for its handle table, and flash_fs keeps its lock for the flash.
- **Each cog has its own current folder, `error()` and current directory entry.** See [Handles and cogs](#handles-and-cogs).
- **The object documents itself.** Its header and the doc comments on each method are complete without this page; this page gathers them. The source is [flash_fs_folders.spin2](flash_fs_folders.spin2).

| | flash_fs | flash_fs_folders |
| --- | --- | --- |
| Names | the name as given | `/`-separated paths, from the root or from the calling cog's current folder |
| Listing | `directory()` lists every file with its stored name | `directory()` lists the files in the current folder; `openDirectory()` lists files and subfolders |
| Handles | files only: `MAX_FILES_OPEN` of them, counted from `HANDLE_BASE` | files and directories from one pool of `MAX_OPEN_FILES`, always counted from 0 |
| Method names | the C names: `read()`, `write()`, `delete()` | the dual driver's names: `readHandle()`, `writeHandle()`, `deleteFile()` |
| `error()` | the driver's | the object's own, for each cog |

Versions: `version()` returns the version of the flash_fs driver the object runs on, as major * 10000 + minor * 100 + patch (20100 is 2.1.0). `versionStr()` returns it as "2.1.0". The object's own version is the constant `OBJECT_VERSION`, 2.1.1.

## Adding the object

1. **Get the two files.** Download **flash_fs_folders.zip** from the [latest release](https://github.com/ironsheep/P2-FLASH-FS/releases) and copy the **flash_fs_folders.spin2** and **flash_fs.spin2** it holds into your project. The zip also holds both interface documents and the two folder demos.
2. **Declare the object** in your top-level file. It declares flash_fs itself, so you do not:

   ```spin2
   OBJ { Objects Used by this Object }

       dfs : "flash_fs_folders"                    ' folders and files over the Flash Filesystem
   ```

3. **Mount the flash through the object.** Call `dfs.mount()` when your program starts, or `dfs.format()` once on a flash that has never been formatted (it mounts for you). Mount, unmount and format through the object, so that its handle table follows the driver.

At its defaults the object has six handles, at most three of them files at one time. [Declaring the object](#declaring-the-object) lists the constants you can change and what the object costs in hub RAM. A program that also declares flash_fs directly must follow [Matching overrides](#matching-overrides-one-driver-or-two).

## A first program

This program mounts the filesystem (or formats it on a flash that has never been formatted), changes to a folder that holds no file yet, writes a file there, reads it back by its path from the root and checks `error()` after each step.

```spin2
CON { timing }

    _CLKFREQ = 320_000_000                      ' the system clock the driver is tested at

CON { first run }

    NEVER_FORMATTED = TRUE                      ' TRUE only for the first run on a never-formatted flash

OBJ { Objects Used by this Object }

    dfs : "flash_fs_folders"                    ' folders and files over the Flash Filesystem

DAT

    message     BYTE    "Hello from a folder", 0

PUB main() | status, handle, count, BYTE readBuf[64]

    ' --- mount, or format a flash that has never been formatted
    if NEVER_FORMATTED
        status := dfs.format()                  ' erases the filesystem area, then mounts it
    else
        status := dfs.mount()
    ifnot dfs.mounted()                         ' E_BAD_BLOCKS_REMOVED still leaves it mounted
        showError(@"mount()", status)
        return

    ' --- the folder has no file yet: changing to it succeeds, and the first file creates it
    status := dfs.changeDirectory(@"logs/today")
    if status <> dfs.SUCCESS
        showError(@"changeDirectory()", status)
        return

    ' --- write a file there: its stored name is logs/today/note.txt
    handle := dfs.open(@"note.txt", "w")
    if handle < 0                               ' a negative handle is an error code
        showError(@"open() for write", handle)
        return
    count := dfs.writeHandle(handle, @message, strsize(@message))
    status := dfs.error()                       ' SUCCESS unless the write stopped short
    if status <> dfs.SUCCESS
        showError(@"writeHandle()", status)
    status := dfs.close(handle)                 ' the file reaches the flash at close()
    if status <> dfs.SUCCESS
        showError(@"close() after write", status)
        return

    ' --- read it back, naming it from the root this time
    handle := dfs.open(@"/logs/today/note.txt", "r")
    if handle < 0
        showError(@"open() for read", handle)
        return
    count := dfs.readHandle(handle, @readBuf, strsize(@message))
    status := dfs.error()                       ' E_END_OF_FILE would mean fewer bytes than asked
    if status <> dfs.SUCCESS
        showError(@"readHandle()", status)
    dfs.close(handle)
    if status == dfs.SUCCESS
        readBuf[count] := 0                     ' make the bytes a zstring
        debug("Read back: ", zstr_(@readBuf))

    ' --- and do your app stuff from here on ...

PRI showError(pCaller, errorCode)

    debug("Error in ", zstr_(pCaller), ": ", zstr_(dfs.string_for_error(errorCode)))
```

Set `NEVER_FORMATTED` to FALSE after the first run, so that the next run keeps your files.

The [folder demo](flash_fs_folders_demo.spin2) takes the next steps in one run: it builds a small folder tree, lists every folder, and renames, moves, copies and deletes files between folders. It erases the flash first.

The [folder shell](flash_fs_folders_shell.spin2) lets you try each step yourself. It is an interactive terminal at 230,400 baud on the programming port, with the commands of Jon McPhalen's flash file demo made folder-aware, and `cd`, `pwd`, `tree`, `write` and `unmount` added. Its `mv` works as on Unix: to a new name, to a name in another folder, or into a folder, keeping the file's name. A name ending in `/` is a folder, even one that holds no file yet. The prompt shows the current folder. Type `help`, then `mount`, then `demo` to write a small tree of folders and files, and try `tree /`, `cd logs/2026`, `dir` and `mv feb.txt /archive/`.

The shell changes nothing on the flash until a command does: `format` erases every file, after it asks.

To list a folder, open it, read entries until `readDirectoryHandle()` returns 0, and close it. A subfolder is an entry of its own, listed once however many files lie in it. A return of 0 is the end of the folder or a failure, and `error()` tells which:

```spin2
PRI listFolder(p_folder) | handle, p_entry

    handle := dfs.openDirectory(p_folder)
    if handle < 0
        showError(@"openDirectory()", handle)
    else
        repeat
            p_entry := dfs.readDirectoryHandle(handle)
            if p_entry == 0
                quit                            ' the end of the folder, or a failure: error() tells which
            if dfs.attributes() == dfs.DIR_ATTR_DIRECTORY
                debug("folder ", zstr_(p_entry))
            else
                debug("file   ", zstr_(p_entry), " ", udec_(dfs.fileSize()), " bytes")
        if dfs.error() <> dfs.SUCCESS
            showError(@"readDirectoryHandle()", dfs.error())
        dfs.closeDirectoryHandle(handle)
```

`eofHandle()` needs the same care. E_BAD_HANDLE has the value of TRUE, so a TRUE from `eofHandle()` on a handle that is not open looks like the end of the file. Check `error()`:

```spin2
PRI atEndOfFile(handle) : bAtEnd

    bAtEnd := dfs.eofHandle(handle)
    if dfs.error() <> dfs.SUCCESS               ' E_BAD_HANDLE has the value of TRUE: error() tells them apart
        bAtEnd := FALSE
```

## Paths

Every call that takes a name or a folder takes a path.

| Rule | What happens |
| --- | --- |
| The path starts with `/` | It is from the root |
| It starts with anything else | It is from the calling cog's current folder |
| A segment that is empty (a doubled or trailing `/`) or `.` | It is dropped |
| A segment `..` | It removes one segment of what has been built. At the root it does nothing |
| The result | One stored name of 1 to 127 characters, with no leading or trailing `/` |
| A null pointer, or a result over 127 characters | E_BAD_FILENAME |

A file call also refuses a path whose last segment is not a name: `""`, `/`, `.`, `..` and `dirA/..` all name a folder, so they return E_BAD_FILENAME wherever your current folder is. A trailing `/` after a name is dropped, so `x/` names the file `x`. The folder calls (`changeDirectory()`, `newDirectory()` and `openDirectory()`) accept all of them.

With the current folder `logs`:

| Path | Stored name |
| --- | --- |
| `today.txt` | `logs/today.txt` |
| `/today.txt` | `today.txt` |
| `../today.txt` | `today.txt` |
| `./a//b.txt` | `logs/a/b.txt` |
| `a/b/../c.txt` | `logs/a/c.txt` |
| `x/` | `logs/x` |
| `../../t.txt` | `t.txt` |

### The current folder

- Each cog has its own current folder. It starts at the root.
- `changeDirectory()` sets it, and `getFlashCwd()` returns it as a zstring in its stored form: no leading or trailing `/`, and `""` for the root.
- It is kept across `unmount()` and `format()`.
- A `changeDirectory()` that fails leaves it as it was. `changeDirectory("..")` at the root succeeds and stays there.
- `openDirectory()` fixes its folder when the handle is opened: a later `changeDirectory()` does not move a handle already open.

Only `moveFile()` ignores the current folder: its destination folder is from the root, with or without a leading `/`, and an empty destination is the root.

The calls that take a path keep their name buffers on the calling cog's stack, 128 bytes each. `moveFile()` holds three of them, and `copyFile()` holds a 256-byte copy buffer besides.

## Folders

A flash that stores files only has no folder records, so a folder is whatever the file names say it is.

- **Folders are implicit.** A folder exists while a file lies in it, and it is gone with its last file.
- **`newDirectory()` stores nothing.** It checks that the folder name can be stored and returns SUCCESS.
- **There is no empty folder.** To use a folder, `changeDirectory()` to it (this succeeds whether or not it exists) and create the first file there.
- **There is no folder rename and no folder delete.** `rename()` and `moveFile()` move one file at a time, and `deleteFile()` deletes one. To move a folder, list it with `openDirectory()` and move each file.
- **A file and a folder can share a name.** The file `a` and the folder `a/` (holding `a/b`) exist together: one name is a file, the other holds files.
- **`openFileWrite()` and `createFileNew()` replace the file of that name when it is closed**, as `open()` in mode "w" does. A file closed with nothing written leaves no file. [Using the API](USING.md#what-each-open-mode-does) has the rules for each mode.

Two calls list a folder:

| Call | What it lists |
| --- | --- |
| `directory()` | The files directly in the calling cog's current folder, one per call, with their bare names. Subfolders are not returned |
| `openDirectory()` with `readDirectoryHandle()` | The files and the subfolders of any folder. `fileName()`, `fileSize()` and `attributes()` describe the entry |

## Handles and cogs

An object handle is 0 to `MAX_OPEN_FILES` - 1. The lowest free handle is the one returned. A handle names a file or a directory, and a call that takes the other kind refuses it:

| Situation | Result |
| --- | --- |
| A handle that is out of range, not open or already closed | E_BAD_HANDLE |
| An open handle of the other kind (a directory given to a file call, or a file given to a directory call) | E_NOT_A_DIR_HANDLE, and the handle stays open |
| Every handle of the object is in use | E_TOO_MANY_FILES, from a file open and a directory open alike |
| `MAX_FLASH_BUFFERS` files are open and the pool is not full | E_NO_HANDLE from a file open. A directory open still succeeds |

A handle used by one cog while another cog closes it, or unmounts the flash, is the program's race, as with flash_fs handles.

| State | Kept |
| --- | --- |
| The handle table and the open files | Once, shared by every cog |
| The current folder | For each cog |
| `error()` | For each cog |
| The current directory entry: what `fileName()`, `fileSize()` and `attributes()` describe | For each cog |

## Declaring the object

Call `init()` or `mount()` first. Either creates the object's lock, which is kept until reset or power-off. Mount, unmount and format the flash through this object, so that its handle table follows the driver.

### The constants

You override these on the OBJ line, as you do for flash_fs:

```spin2
OBJ { Objects Used by this Object }

    dfs : "flash_fs_folders" | MAX_OPEN_FILES = 8, MAX_FLASH_BUFFERS = 4    ' 8 handles, 4 of them files at one time
```

| Constant | Default | What it sets |
| --- | --- | --- |
| `MAX_OPEN_FILES` | 6 | The object's handles, shared by files and directories. The handles are 0 to `MAX_OPEN_FILES` - 1 whatever `FS_HANDLE_BASE` is |
| `MAX_FLASH_BUFFERS` | 3 | The files open at one time. It is the driver's `MAX_FILES_OPEN`: each open file takes a driver handle and its 4 KB buffer. A directory takes none |
| `FS_FIRST_BLOCK` | `$080` | The driver's `FIRST_BLOCK`: the first 4 KB block the filesystem uses. The default leaves the first 512 KB for the boot image |
| `FS_LAST_BLOCK` | `$FFF` | The driver's `LAST_BLOCK`: the last block it uses |
| `FS_HANDLE_BASE` | 0 | The driver's `HANDLE_BASE`, 0 or 1. The driver's handle inside an object handle is never returned to you |

The compiler checks none of the values. `mount()` and `format()` check `MAX_FLASH_BUFFERS` (1 or more) and `FS_HANDLE_BASE` (0 or 1) when they run, and return E_NO_HANDLE or E_BAD_HANDLE for a build outside them. The block limits are the driver's: `FS_LAST_BLOCK - FS_FIRST_BLOCK + 1` can be no more than 4,095 blocks.

At the defaults, six handles are three files plus three directories, or any mix with at most three files.

The object also defines the names a program uses with its calls:

| Names | What they are |
| --- | --- |
| `FILEMODE_READ`, `FILEMODE_WRITE`, `FILEMODE_APPEND`, `FILEMODE_READ_EXTENDED`, `FILEMODE_WRITE_EXTENDED` | The open modes "r", "w", "a", "r+" and "w+", for a compiler that does not take the `%"r+"` form |
| `SK_FILE_START`, `SK_CURRENT_POSN` | The seek origins |
| `DIR_ATTR_DIRECTORY`, `DIR_ATTR_ARCHIVE` | The attribute `attributes()` returns for a subfolder and for a file |
| `BLOCK_SIZE`, `BYTES_IN_HEAD_BLOCK`, `BYTES_IN_BODY_BLOCK`, `LONGS_IN_HEAD_BLOCK`, `LONGS_IN_BODY_BLOCK` | The flash geometry, as the driver defines it |
| `FL_FILENAME_SIZE` | The bytes that hold a stored name: 127 characters and the zero |
| `OBJECT_VERSION` | The object's own version |
| The error names | See [Errors](#errors) |

### Matching overrides: one driver or two

**WARNING:** *If your program also declares flash_fs directly, that declaration must carry the overrides the object forwards: `MAX_FILES_OPEN = MAX_FLASH_BUFFERS`, `FIRST_BLOCK = FS_FIRST_BLOCK`, `LAST_BLOCK = FS_LAST_BLOCK` and `HANDLE_BASE = FS_HANDLE_BASE`, each at its value. If any one differs, the compiler builds a second copy of the driver, with its own block tables and its own lock, over the one flash chip. It gives no warning.*

Declarations that agree share one driver. Declarations that disagree build two, and neither knows what the other has written or holds open, and the lock of one does not hold off the other. A program built that way is not safe to run on a flash that holds files.

A declaration whose overrides equal the driver's defaults builds the same image as one with no overrides, so you can leave out an override that is at its default.

```spin2
OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = 4, FS_FIRST_BLOCK = $100, FS_LAST_BLOCK = $FFF, FS_HANDLE_BASE = 0
    flash : "flash_fs"         | MAX_FILES_OPEN = 4, FIRST_BLOCK = $100, LAST_BLOCK = $FFF, HANDLE_BASE = 0
```

The same holds for the object itself: every declaration of **flash_fs_folders.spin2** in one program, in any of your objects, must give the same overrides. Otherwise the program builds two handle tables over the one driver.

### What it costs in hub RAM

Measured with pnut-ts 1.55.12 and its `-m` map, on a program that declares the object, calls `mount()` and does nothing else, at the defaults:

| Part | Bytes |
| --- | --- |
| Code and DAT, all images | 46,184 |
| VAR | 16 |
| **Total** | **46,200** |
| Of the code and DAT: the image of **flash_fs_folders.spin2** | 8,846 |
| Of the code and DAT: the image of **flash_fs.spin2** at `MAX_FLASH_BUFFERS` 3 | 37,308 |

The object defaults to three open files and flash_fs to two, so a program that uses only the object holds one more 4 KB file buffer than a program that uses flash_fs alone. The next table sets the same measurement beside the other ways of declaring them:

| Program | Drivers built | Code and DAT | VAR | Total |
| --- | --- | --- | --- | --- |
| flash_fs alone, default 2 open files | 1 | 33,072 | 12 | 33,084 |
| flash_fs alone, 3 open files | 1 | 37,336 | 12 | 37,348 |
| The object alone, defaults | 1 | 46,184 | 16 | 46,200 |
| The object and flash_fs with `MAX_FILES_OPEN = 3` (matching) | 1 | 46,196 | 24 | 46,220 |
| The object and flash_fs at its defaults (mismatched) | 2 | 79,240 | 24 | 79,264 |

Each program in the table is a `main()` that calls `mount()` of what it declares. The mismatched build holds a whole second copy of the driver.

## The methods

The calls below take the dual driver's names and parameter order. Every call except `error()`, `string_for_error()` and `mounted()` sets `error()` for the calling cog to SUCCESS or the reason it failed. Where a call returns a code in place of a value (a handle, a count, a position, a size), the code is negative, so test the result with `< 0`. A code the driver returns is passed on unchanged, under the driver's name. Every `p_` parameter is the address of a zstring unless it says otherwise. The [Folder API Reference](flash_fs_folders.txt), generated from the doc comments in [flash_fs_folders.spin2](flash_fs_folders.spin2), gives each method in full.

### Lifecycle

| Method | Returns |
| --- | --- |
| `init() : callerCog` | The calling cog's ID, or a negative value when no hub lock was free (`error()` holds E_NO_LOCK_AVAIL). Optional: `mount()` creates the lock too |
| `stop()` | Nothing. Unmounts the flash if it is mounted, and `error()` holds what `unmount()` returned. No cog is stopped |
| `mount() : status` | SUCCESS, E_BAD_BLOCKS_REMOVED (damage was repaired), E_NO_LOCK_AVAIL, E_FLASH_TIMEOUT (the flash stays unmounted), E_NO_HANDLE (`MAX_FLASH_BUFFERS` below 1) or E_BAD_HANDLE (`FS_HANDLE_BASE` not 0 or 1). A flash that is already mounted is left as it is. Mounting an unmounted flash frees every handle of the object |
| `unmount() : status` | SUCCESS, E_NOT_MOUNTED, E_DRIVE_FULL (a file could not be committed; every handle is still freed) or E_FLASH_TIMEOUT. Commits every file open for writing, then frees every handle, files and directories |
| `mounted() : bMounted` | TRUE or FALSE. Does not change `error()` |
| `canMount() : bMountable` | TRUE when `mount()` would change nothing, and always when the flash is mounted. FALSE with E_BAD_BLOCKS_REMOVED: `mount()` would remove damaged data. FALSE with SUCCESS: `mount()` would only tidy up a move that was interrupted. FALSE with E_NO_LOCK_AVAIL, E_FLASH_TIMEOUT, E_NO_HANDLE or E_BAD_HANDLE: the check could not be made. Changes no block |
| `format() : status` | SUCCESS, E_BAD_BLOCKS_REMOVED, E_NO_LOCK_AVAIL, E_FLASH_TIMEOUT (the flash is left unmounted), E_NO_HANDLE or E_BAD_HANDLE (no block is changed). Removes every file and frees every handle. The flash is mounted when it returns SUCCESS |
| `version() : flashVersion` | The flash_fs driver's version as major * 10000 + minor * 100 + patch (20100 is 2.1.0) |
| `versionStr() : p_str` | The address of the driver's version as a zstring, for example "2.1.0" |
| `serial_number() : sn_hi, sn_lo` | The flash chip's 64-bit ID as two longs. Both are 0 when the call fails (`error()` holds E_NOT_MOUNTED) |
| `stats() : used_blocks, free_blocks, file_count` | The blocks in use, the free blocks and the number of files on the whole flash, in every folder. When it fails, `used_blocks` is E_NOT_MOUNTED and the other two are 0 |
| `freeSpace() : free_count` | The free blocks, or 0 when the call fails (`error()` holds E_NOT_MOUNTED) |

### Opening and closing files

| Method | Returns |
| --- | --- |
| `open(p_filename, mode) : handle` | The handle, or a code: E_NOT_MOUNTED, E_BAD_FILENAME, E_TOO_MANY_FILES, E_NO_HANDLE, E_FILE_MODE (the mode is not valid), E_FILE_NOT_FOUND ("r" and "r+"), E_FILE_OPEN, E_DRIVE_FULL (any mode but "r") or E_NO_LOCK_AVAIL. The modes are "r", "w", "a", "r+" and "w+" |
| `open_circular(p_filename, mode, max_file_length) : handle` | As `open()`, for a circular file that keeps its newest `max_file_length` bytes. The mode is "a" or "r"; any other is E_FILE_MODE. E_BAD_FILE_LENGTH when `max_file_length` is zero or negative |
| `openFileRead(p_path) : handle` | `open()` in mode "r" |
| `openFileWrite(p_path) : handle` | `open()` in mode "w": the file replaces any file of the name when it is closed |
| `createFileNew(p_path) : handle` | `open()` in mode "w", as `openFileWrite()` |
| `create_file(p_filename, fill_value, byte_count) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME, E_BAD_FILE_LENGTH (`byte_count` zero or negative), E_FILE_OPEN, E_FILE_EXISTS, E_DRIVE_FULL or E_FLASH_TIMEOUT. Makes a file of `byte_count` bytes, each `fill_value`; the flash must have room for the whole file, or nothing is written |
| `close(handle) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE (the directory stays open), E_DRIVE_FULL (no free block for the commit) or E_FLASH_TIMEOUT. The file handle is freed whatever the commit returned |
| `closeFileHandle(handle) : status` | `close()` under its other name |
| `flush(handle) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE, E_FILE_MODE (a file open for reading only), E_DRIVE_FULL (the file stays open and a later `flush()` or `close()` commits it) or E_FLASH_TIMEOUT. Commits what was written and keeps the file open at the same position |
| `syncHandle(handle) : status` | `flush()` under its other name |
| `syncAllHandles() : status` | SUCCESS, E_NOT_MOUNTED, or the first code a flush returned. Flushes every file open for writing ("w", "a", "r+" and "w+"); each stays open, and every one is flushed even after a failure |

### Position and size

| Method | Returns |
| --- | --- |
| `seekHandle(handle, position) : status` | SUCCESS, or a code as `seek()` returns them. Moves to `position` from the start of the file |
| `seek(handle, position, whence) : end_position` | The new position from the start, or a code: E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE, E_BAD_SEEK_ARG (`whence` is neither origin), E_FILE_MODE (only "r", "r+" and "w+" files seek), E_FILE_SEEK (past either end), E_DRIVE_FULL or E_FLASH_TIMEOUT (a modified block was not rewritten; the position is unchanged). `whence` is `SK_FILE_START` or `SK_CURRENT_POSN` |
| `flashSeek(handle, position, whence) : end_position` | `seek()` under its other name |
| `tellHandle(handle) : position` | The position in the file, in every mode, leaving it where it is. A "w" or "a" file writes only at the end, so its position is its size. In "r+" and "w+" a modified block can be rewritten first, as a read at that position would rewrite it. A code in place of the position: E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE, E_DRIVE_FULL or E_FLASH_TIMEOUT |
| `eofHandle(handle) : is_eof` | TRUE at the end of the file, FALSE before it, leaving the position where it is. A "w" or "a" file is always at its end. The codes are those of `tellHandle()`, and E_BAD_HANDLE has the value of TRUE, so check `error()` |
| `fileSizeHandle(handle) : size` | The size in bytes, in every mode, counting bytes written and not yet on the flash. E_NOT_MOUNTED, E_BAD_HANDLE or E_NOT_A_DIR_HANDLE in place of a size |

### Reading and writing

| Method | Returns |
| --- | --- |
| `readHandle(handle, p_buffer, count) : bytes_read` | The bytes read. Fewer than `count` at the end of the file, with `error()` E_END_OF_FILE. A read the driver stops returns the bytes read so far, and `error()` holds why: E_FILE_MODE (not open for reading), E_BAD_FILE_LENGTH (`count` negative), E_DRIVE_FULL or E_FLASH_TIMEOUT. `p_buffer` is the address of the buffer. When the handle cannot be used, the result is E_NOT_MOUNTED, E_BAD_HANDLE or E_NOT_A_DIR_HANDLE |
| `writeHandle(handle, p_buffer, count) : bytes_written` | The bytes written. A write that stops part-way returns the bytes written so far, and `error()` holds why: E_FILE_MODE (not open for writing), E_BAD_FILE_LENGTH, E_DRIVE_FULL (no free block for the next byte) or E_FLASH_TIMEOUT. A count of 0 writes nothing and is not an error. When the handle cannot be used, the result is E_NOT_MOUNTED, E_BAD_HANDLE or E_NOT_A_DIR_HANDLE |
| `wr_byte(handle, byte_value) : status` | SUCCESS, or E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE, E_FILE_MODE, E_DRIVE_FULL or E_FLASH_TIMEOUT |
| `wr_word(handle, word_value) : status` | As `wr_byte()`. Writes 16 bits, little-endian. A write that stops part-way returns the reason, and the bytes already written stay in the file |
| `wr_long(handle, long_value) : status` | As `wr_word()`, for 32 bits |
| `wr_str(handle, p_str) : status` | As `wr_word()`, for a zstring and its terminator |
| `rd_byte(handle) : byte_value` | The byte (0 to 255), or a code: E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE, E_FILE_MODE, E_END_OF_FILE, E_DRIVE_FULL or E_FLASH_TIMEOUT |
| `rd_word(handle) : word_value` | The WORD (0 to 65535), or a code as `rd_byte()` returns them (E_END_OF_FILE when fewer than 2 bytes were left) |
| `rd_long(handle) : long_value` | The LONG, or 0 when it fails. Every LONG is a valid value, so check `error()` before using it; it holds a code as `rd_byte()` returns them (E_END_OF_FILE when fewer than 4 bytes were left) |
| `rd_str(handle, p_str, count) : bytes_read` | The characters placed in the buffer, not counting the terminator. The string is always zero terminated when `count` is at least 1. `error()` holds E_TRUNCATED_STRING when the buffer filled first, E_INCOMPLETE_STRING when the file ended first, a code as `rd_byte()` returns them, or E_BAD_FILE_LENGTH when `count` is negative. A failure returns the characters placed so far (0 when none): check `error()` before using the string |

### Names

| Method | Returns |
| --- | --- |
| `exists(p_filename) : bFound` | TRUE when the file exists. FALSE when it does not, which is an answer and not an error (`error()` is SUCCESS), or when the call could not be made (`error()` holds E_NOT_MOUNTED or E_BAD_FILENAME). A name that only has files below it is a folder, so it does not exist |
| `file_size(p_filename) : size_in_bytes` | The size in bytes as it is on the flash, not counting bytes an open handle has yet to write (`fileSizeHandle()` counts them). E_NOT_MOUNTED, E_BAD_FILENAME or E_FILE_NOT_FOUND in place of a size |
| `file_size_unused(p_filename) : size_unused` | The bytes not yet written in the last block the file uses, or a code as `file_size()` returns them |
| `rename(p_old_name, p_new_name) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME (either name), E_FILE_OPEN (either file), E_DRIVE_FULL (a rename needs one free block; without it the file keeps its name), E_FILE_EXISTS (the new name is in use; it is not replaced), E_FILE_NOT_FOUND or E_FLASH_TIMEOUT. A new name in another folder moves the file there |
| `deleteFile(p_filename) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME, E_FILE_OPEN, E_FILE_NOT_FOUND or E_FLASH_TIMEOUT. A folder cannot be deleted |
| `moveFile(p_filename, p_dest_folder) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME (a name is null, `p_filename` names a folder, or the moved name would be over 127 characters), or a code as `rename()` returns them. Moves the file to `p_dest_folder`, from the root, keeping its bare name. A move to the folder it is already in is E_FILE_EXISTS |
| `copyFile(p_src, p_dst) : status` | SUCCESS, or the code of the call that failed, unchanged: a code as `open()` returns them for either name, as `readHandle()` or `writeHandle()` returns them (E_DRIVE_FULL), or as `close()` returns them. The copy replaces any file of that name when it is closed. A copy that fails part-way can leave the destination holding what was copied before the failure. It needs two handles, and so two of `MAX_FLASH_BUFFERS` |

### Folders

| Method | Returns |
| --- | --- |
| `changeDirectory(p_folder) : status` | SUCCESS, E_NOT_MOUNTED or E_BAD_FILENAME (null, or over 127 characters). The folder need not exist |
| `newDirectory(p_folder) : status` | SUCCESS, E_NOT_MOUNTED or E_BAD_FILENAME. Stores nothing |
| `getFlashCwd() : p_cwd` | The address of the calling cog's current folder as a zstring, in its stored form. `changeDirectory()` from the same cog replaces it |
| `directory(p_block_id, p_filename, p_file_size) : status` | SUCCESS, or E_NOT_MOUNTED. Gets the next file directly in the current folder. `p_block_id` is the address of a LONG you set to 0 before the first call and leave to the call after that. `p_filename` is the address of a 128-byte buffer that receives the bare name, and `p_file_size` the address of a LONG that receives the size. Call until the name returned is empty: that call is SUCCESS with a size of 0 |
| `openDirectory(p_folder) : handle` | The handle of the open directory, or E_NOT_MOUNTED, E_BAD_FILENAME, E_TOO_MANY_FILES or E_NO_LOCK_AVAIL. `""` and `.` are the current folder and `/` is the root. A directory handle takes no driver handle |
| `readDirectoryHandle(handle) : p_entry` | The address of the entry's name, which is also what `fileName()` returns; or 0 at the end of the folder (`error()` is SUCCESS) or when the call fails (`error()` holds E_NOT_MOUNTED, E_BAD_HANDLE, E_NOT_A_DIR_HANDLE or the driver's code for the listing). A file is listed with its size and the attribute `DIR_ATTR_ARCHIVE`. A subfolder is listed once, with size 0 and the attribute `DIR_ATTR_DIRECTORY`, however many files lie in it |
| `closeDirectoryHandle(handle)` | Nothing. A handle that is not an open directory is not closed: `error()` holds E_BAD_HANDLE, or E_NOT_A_DIR_HANDLE for an open file (`close()` closes it) |
| `fileName() : p_name` | The address of the name of the calling cog's current entry: the one `readDirectoryHandle()` last returned to this cog, as a name relative to the folder that was listed. The string is the cog's own, and the cog's next `readDirectoryHandle()` replaces it. It is empty before the cog has read an entry |
| `fileSize() : size_in_bytes` | The size of the current entry in bytes (0 for a subfolder) |
| `attributes() : attr_byte` | `DIR_ATTR_ARCHIVE` for a file, or `DIR_ATTR_DIRECTORY` for a subfolder |

### Error reporting

| Method | Returns |
| --- | --- |
| `error() : status` | The code of the most recent call the calling cog made to this object. SUCCESS means no error. It leaves itself, `string_for_error()` and `mounted()` as they were |
| `string_for_error(status) : p_interpretation` | The address of a zstring that describes a code, in the form "E_NAME: text". A code the object and the driver do not define gives the driver's text for an unknown code. Does not change `error()` |

## Errors

Use the names. The values are not part of the interface, and a program that compares a result with a number in place of a name is not supported.

Every code the driver returns passes through the object unchanged, under the driver's name. The object adds two of its own. Each name below is one error, and two different errors never share a name.

| Name | Text from `string_for_error()` |
| --- | --- |
| SUCCESS | No error |
| E_BAD_HANDLE | Handle is invalid |
| E_NO_HANDLE | Out of available handles |
| E_FILE_NOT_FOUND | File not present |
| E_DRIVE_FULL | Out of space on flash chip |
| E_FILE_OPEN | File is open |
| E_FILE_EXISTS | the File exists |
| E_END_OF_FILE | no more data available, at end of file |
| E_FILE_MODE | file not opened in desired mode |
| E_FILE_SEEK | Attempted seek past either end of file |
| E_BAD_BLOCKS_REMOVED | Block bit failure detected, bad blocks removed |
| E_NO_LOCK_AVAIL | Unable to obtain a LOCK for driver use |
| E_TRUNCATED_STRING | Buffer full, before reaching string terminator |
| E_INCOMPLETE_STRING | End of file reached before string terminator |
| E_NOT_MOUNTED | Filesystem NOT yet accessible |
| E_BAD_FILE_LENGTH | File length is negative or zero |
| E_BAD_SEEK_ARG | Invalid seek argument |
| E_BAD_FILENAME | Filename is a null pointer, empty or longer than 127 characters |
| E_FLASH_TIMEOUT | Flash chip did not finish an erase or program in time, filesystem unmounted |
| E_TOO_MANY_FILES | Every handle of the folder object is in use |
| E_NOT_A_DIR_HANDLE | The handle is open as the other kind, file or directory |

In the object, E_BAD_FILENAME also means a path that names a folder where a file is needed. E_NO_HANDLE means that `MAX_FLASH_BUFFERS` files are open, and E_TOO_MANY_FILES that every handle of the object is in use. E_TOO_MANY_FILES and E_NOT_A_DIR_HANDLE are the two codes the object itself reports.

### Other names for the same errors

The dual driver gave some errors a second name. The object defines each of them as the name it equals, so a program written for the dual driver compiles unchanged:

| Name | Is the same error as |
| --- | --- |
| E_FLASH_BAD_HANDLE | E_BAD_HANDLE |
| E_INVALID_HANDLE | E_BAD_HANDLE |
| E_FLASH_NO_BUFFER | E_NO_HANDLE |
| E_FLASH_NO_HANDLE | E_TOO_MANY_FILES |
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

`string_for_error()` of an alias gives the text of the name it equals.

## Mixing with direct flash_fs calls

A program can call the object and flash_fs together, when it declares them as [matching overrides](#matching-overrides-one-driver-or-two) require.

- **One driver, one set of names.** Every error name is the same in both, with the same value, so a code from one reads correctly against the other's names. Each keeps its own `error()`: a direct flash_fs call does not set the object's `error()`, and the other way round.
- **Mount, unmount and format through the object.** A program that mounts or unmounts the driver directly can leave the object holding handles the driver has freed.
- **The handles are not interchangeable.** An object handle is not a flash_fs handle, and a flash_fs handle is not an object handle. Close each with the object that opened it.
- **A direct file takes a driver handle.** A file opened through flash_fs counts against `MAX_FLASH_BUFFERS` along with the object's files, so the object's `open()` can return E_NO_HANDLE while its own pool has room.
- **flash_fs takes the stored name.** It does not resolve `.`, `..` or your current folder. To reach a file the object stored as `logs/today/note.txt`, give flash_fs `logs/today/note.txt`, with no leading `/`.

```spin2
OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = 4
    flash : "flash_fs"         | MAX_FILES_OPEN = 4    ' the same value as MAX_FLASH_BUFFERS

PUB main() | status, handle, count, BYTE readBuf[64]

    status := dfs.mount()                       ' mount through the object, so its handle table follows
    handle := flash.open(@"logs/today/note.txt", "r")   ' flash_fs takes the stored name as it is
    if handle >= 0
        count := flash.read(handle, @readBuf, 19)
        flash.close(handle)                     ' close it with flash_fs: this handle is not the object's
        readBuf[count] := 0
        debug("Read back: ", zstr_(@readBuf))
    else
        debug("flash_fs: ", zstr_(flash.string_for_error(handle)))   ' the same names and values as dfs
```

## Migrating from the dual SD/flash driver

A program written for the flash half of the dual SD/flash driver (`dual_sd_fat32_flash_fs`) needs these changes to build and run against this object.

### Drop `dev`

The object serves the flash only, so every call that took a `dev` parameter drops it, and the `DEV_FLASH` constant goes with it. `copyFile()` loses both of its device parameters. Every other parameter keeps its place.

```text
status := dfs.mount(dfs.DEV_FLASH)
handle := dfs.open(dfs.DEV_FLASH, @"data.bin", "r")
status := dfs.copyFile(dfs.DEV_FLASH, @"a.txt", dfs.DEV_FLASH, @"backup/a.txt")
```

becomes

```spin2
OBJ { Objects Used by this Object }

    dfs : "flash_fs_folders"                    ' folders and files over the Flash Filesystem

PUB main() | status, handle, p_dir

    status := dfs.mount()
    handle := dfs.open(@"data.bin", "r")
    status := dfs.copyFile(@"a.txt", @"backup/a.txt")
    status := dfs.moveFile(@"backup/a.txt", @"old")
    p_dir := dfs.getFlashCwd()
```

The calls that took `dev` are `mount`, `unmount`, `mounted`, `canMount`, `format`, `version`, `versionStr`, `serial_number`, `stats`, `freeSpace`, `open`, `open_circular`, `create_file`, `openFileRead`, `openFileWrite`, `createFileNew`, `openDirectory`, `newDirectory`, `changeDirectory`, `directory`, `exists`, `file_size`, `file_size_unused`, `rename`, `deleteFile`, `moveFile` and `copyFile`. `init()` and `stop()` start and stop no cog here: `init()` returns the calling cog's ID, or a negative value when no lock was free, so a program that tests it for `< 0` works as before.

### Methods and constants not provided

The object provides the flash methods and no others. A method that has no meaning on the flash, or that exists for the SD card, the worker cog or the dual driver's debug and test builds, is not provided, and a program that calls one gets a compile error naming it. A constant that names the SD card or the device, `DEV_FLASH` for example, and `MAX_P2_COGS` are not defined either.

| Class | Examples |
| --- | --- |
| The SD card and its volume | `sync`, `readDirectory`, `syncDirCache`, `volumeLabel`, `setVolumeLabel`, `clusterBytes`, `sectorsPerCluster`, `cardWarnings` |
| Dates and times | `setDate`, `getDate`, `wrtDate`, `wrtTime` |
| Asynchronous transfers | `startReadHandle`, `startWriteHandle`, `isComplete`, `getResult`, `cancelAsync` |
| Fragmentation and defragmentation | `fileFragments`, `isFileContiguous`, `createFileContiguous`, `compactFile`, `largestFreeExtent` |
| Raw sectors and card registers | `readSectorRaw`, `writeSectorRaw`, `readCIDRaw`, `getOCR` |
| Stack checks and test support | `checkStackGuard`, `reportStackDepth`, `TEST_count_file_bytes`, the `debug` and `setTest` groups |

### Error names not provided

The object defines every error name a flash program can receive. It leaves out the names that report no error the object can return, and a program that names one gets a compile error at that line:

| Class | Examples |
| --- | --- |
| Names with no flash meaning | E_IO_ERROR, E_BAD_DEVICE, E_NOT_SUPPORTED, E_INVALID_PARAM |
| The flash names of errors the driver never returns | E_FLASH_FILE_WRITING, E_FLASH_FILE_READING |
| The SD card and worker codes | E_TIMEOUT, E_NO_CARD, E_NOT_FAT32, E_DISK_FULL, E_ASYNC_BUSY, E_DEVICE_NOT_MOUNTED, E_STACK_OVERFLOW |

Where a left-out name had a flash meaning, the flash meaning has a name here. A full flash is E_DRIVE_FULL, a handle that is not open is E_BAD_HANDLE, and a path that cannot be stored is E_BAD_FILENAME. The driver's E_FILE_WRITING, E_FILE_READING and E_SHORT_TRANSER are reserved names the driver never returns, and the object does not define them.

### What now reports an error

The dual driver let these failures pass without a code. Each is reported here:

| Call | The dual driver | This object |
| --- | --- | --- |
| `close()` | Never reported a failure | Returns the driver's status, for example E_DRIVE_FULL when the commit finds no free block. The handle is freed either way |
| A write that fills the flash | Reported success and the full count | `writeHandle()` returns the bytes written so far and `error()` holds E_DRIVE_FULL. `wr_byte()` and the others return E_DRIVE_FULL |
| `rd_str()` | A truncated or incomplete string never reached `error()` | The return is still the length; `error()` holds E_TRUNCATED_STRING or E_INCOMPLETE_STRING |
| `format()` | Said the flash was remounted and left it unmounted, so the next call returned E_NOT_MOUNTED | The flash is mounted when `format()` returns SUCCESS |
| `unmount()` | Freed open write handles without committing them, and their data was lost | Commits every file open for writing, then frees every handle, directory handles included |
| `rd_long()` and `rd_word()` | `rd_long()` had no way to report a failure, and `rd_word()` returned `error()`'s value on a short read | The same return shapes. `error()` holds the code, and `rd_long()` returns 0 on a failure, so check `error()` |
| `syncAllHandles()` | Never synced a flash handle | Flushes every flash file open for writing and returns the first failure |
| `mount()` | Turned E_BAD_BLOCKS_REMOVED into SUCCESS | Returns E_BAD_BLOCKS_REMOVED when it removed damaged blocks, and the flash is mounted |
| `copyFile()` | Returned E_IO_ERROR for a short write | Returns the code of the call that failed, for example E_DRIVE_FULL |

### What now works as documented

These folder calls did something other than what they said. They now do what they say:

| Call | The dual driver | This object |
| --- | --- | --- |
| `tellHandle()`, `eofHandle()`, `fileSizeHandle()` | `eofHandle()` and `fileSizeHandle()` moved the read position to the end of the file, and all three failed on "w" and "a" handles | None moves the position. They work in every mode, and on a "w" or "a" handle they give the length written |
| Paths | Several paths produced a broken current folder or a wrong stored name, and an overflow was reported as SUCCESS | Paths are normalised as [Paths](#paths) says. A path that cannot be stored returns E_BAD_FILENAME, and so does a file call on a path that names a folder |
| `directory()` | Read one byte past its 128-byte name buffer | The name buffer is 128 bytes and is not overrun |
| `stats()` | Its note said the file count was for the current folder, and it returned the count for the whole flash | The note says what it does: `file_count` counts every file on the flash |
| `fileName()` | Gave an 8.3 name, padded with spaces, from one buffer shared by every cog | Gives the full name relative to the listed folder, with no padding, from a buffer for each cog |
| A listing | Past about 28 folders, folders were repeated | Each folder is listed once, however many there are |
| `readDirectoryHandle()` and `closeDirectoryHandle()` | Accepted a file handle, and the close freed it without closing the file | Both refuse a file handle with E_NOT_A_DIR_HANDLE and leave it open. A directory handle given to a file call returns E_NOT_A_DIR_HANDLE as well |
| `moveFile()` | Overran its 128-byte buffer when the moved name was long | A moved name over 127 characters returns E_BAD_FILENAME |

The dual driver's `directory()` and `openDirectory()` calls keep their shapes. Handles still count from 0, and the object's pool of six handles holds files and directories together, as the dual driver's does.

## Known limits

- **A handle race is the program's.** A handle in use by one cog while another cog closes it or unmounts the flash is not guarded, as with flash_fs handles.
- **A cog stopped part-way through a call.** A cog stopped with `COGSTOP` while its `open()`, `close()` or directory call is under way can leave `mount()`, `unmount()` and `format()` waiting for it. flash_fs has the same limit for a cog stopped while it holds the driver's lock.
- **`tellHandle()` and `eofHandle()` on "r+" and "w+".** They can rewrite a modified block that a read at that position would rewrite too. If the flash has no free block or the chip times out, they return E_DRIVE_FULL or E_FLASH_TIMEOUT, and the position stays where it was.
- **A stored name is at most 127 characters.** A deep folder tree leaves less room for the file name, and a path that resolves longer is refused with E_BAD_FILENAME.

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](CONTRIBUTING.md)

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
