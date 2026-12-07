# P2-FLASH-FS - Folders
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

**flash_fs_folders.spin2** is the object that adds `/`-separated folders, a current folder for each cog and directory listings to the Flash FS. You declare it beside the driver, and a program written for flash_fs alone or for the dual SD/flash driver moves over to it with the changes listed under Migrating below.

The Flash FS runs on the Parallax Propeller 2 [P2 or P2X8C4M64P] on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB). Both modules carry the W25Q128JV flash chip on P58-P61.

## Table of Contents

On this Page:

- [What the object is](#what-the-object-is) - what it adds to flash_fs, and what it leaves to the driver
- [Adding the object](#adding-the-object) - the two files, the OBJ lines and the mount
- [A first program](#a-first-program) - mount, write a file in a folder, read it back, list a folder, and the folder example and demo
- [Paths](#paths) - absolute and relative forms, `.` and `..`, the 127-character limit and the current folder
- [Folders](#folders) - what a folder is on a flash that stores files only, and what `stat()` tells
- [A name is a file or a folder](#a-name-is-a-file-or-a-folder) - the rule, the two codes and the calls it checks
- [Handles and cogs](#handles-and-cogs) - file handles, listing handles, what each cog keeps for itself, and using several cogs
- [Declaring the object](#declaring-the-object) - the constants, the matching-override rule and the names the object defines
- [What it costs in hub RAM](#what-it-costs-in-hub-ram) - the object's image, and programs built with and without it
- [The methods](#the-methods) - every public method, by group, with its return
- [Errors](#errors) - every error name and its text
- [Migrating from flash_fs alone](#migrating-from-flash_fs-alone) - what changes for a program that already uses the driver
- [Migrating from the dual SD/flash driver](#migrating-from-the-dual-sdflash-driver) - the old names and what to call now, the methods not provided, and what now reports an error
- [Known limits](#known-limits) - what the object does not guard against
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Adding to Your Project](DEVELOP.md) - download, include, configure, mount, and a complete first program
- [Using the API](USING.md) - the open modes, how we differ from C, circular files, read-modify-write and multi-cog use
- [Migrating](MIGRATING.md) - what a program written for an earlier release may notice
- [Folder API Reference](flash_fs_folders.txt) - every public method of the folder object, with its parameters and error codes
- [API Reference](flash_fs.txt) - every public method of the driver, with its parameters and error codes
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged

## What the object is

**flash_fs_folders.spin2** sits beside **flash_fs.spin2** and adds only what needs folders. The driver keeps everything else: it mounts, unmounts and formats the flash, and every call on an open file (`read()`, `write()`, `seek()`, `flush()`, `sync()`, `close()` and the `rd_` and `wr_` calls) is the driver's, made on the driver's handles. The object gives the folder half of the flash API of the [P2 Dual uSD FAT32 and FLASH FS](https://github.com/ironsheep/P2-Dual-uSD-FAT32-n-FLASH-FS) driver, under that driver's names where a call has one, without its `dev` parameter.

- **Folders are part of a file's name.** The flash holds files only, so a file called `logs/today/note.txt` is stored under exactly that name, and the folders `logs` and `logs/today` exist because a file lies in them. The on-flash format does not change, so a flash written through the object reads through flash_fs, and a flash written through flash_fs reads through the object.
- **`open()` returns the driver's handle.** The object resolves the path and then calls the driver, so you read, write, seek and close that handle with the driver's calls, and the folder object adds no handle table or second set of file calls.
- **No cog is started.** Every call runs in the cog that makes it. The object keeps one hub lock for its listing table, created by the first `openDirectory()`, and the driver keeps a separate lock for the flash.
- **Each cog has its own current folder, `error()` and current directory entry.** See [Handles and cogs](#handles-and-cogs).
- **The source.** The header and doc comments of [flash_fs_folders.spin2](flash_fs_folders.spin2) describe each method.

| | flash_fs | flash_fs_folders |
| --- | --- | --- |
| Names | the name as given: a `/` in it is a character, and the folder rule below applies | `/`-separated paths, from the root or from the calling cog's current folder |
| Calls that take a name | `open()`, `open_circular()`, `create_file()`, `exists()`, `file_size()`, `file_size_unused()`, `rename()`, `delete()` | the same calls with a path (`deleteFile()` for `delete()`), and `stat()`, `moveFile()` and `copyFile()` |
| Listing | `directory()` lists every file with its stored name | `directory()` lists the files in the current folder; `openDirectory()` lists files and subfolders |
| File handles | `HANDLE_BASE` to `HANDLE_BASE + MAX_FILES_OPEN - 1` | the same handles: `open()` returns the driver's |
| Listing handles | none | 0 to `MAX_OPEN_DIRS` - 1, in a separate table |
| Mount, unmount, format, `stats()` | the driver's | the driver's: the object has none |
| `error()` | the driver's | the object's, kept for each cog |

The object's version is the constant `OBJECT_VERSION`, 2_02_00 (2.2.0). The driver's `version()` returns 220.

## Adding the object

1. **Get the two files.** Download **flash_fs_folders.zip** from the [latest release](https://github.com/ironsheep/P2-FLASH-FS/releases) and copy the **flash_fs_folders.spin2** and **flash_fs.spin2** it holds into your project. Besides those two files the zip holds both interface documents, the interactive folder demo, the audit and the FSCK (**flash_fs_fsck_utility.spin2**, **flash_fs_audit.spin2** and **flash_fs_fsck.spin2**, see [Utilities](UTILITIES.md)), a **\_README\_.txt**, CHANGELOG.md, copyright and LICENSE.
2. **Declare both objects** in your top-level file, from one shared constant for the number of files that can be open:

   ```spin2
   CON { files }

       FILES_OPEN = 4                                                  ' files open at one time

   OBJ { Objects Used by this Object }

       dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN     ' names and folders
       flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN                ' mounting, and every call on an open file
   ```

   The object declares the driver as well. When your declaration gives the same values, the two are one driver, with one copy of its code, its block tables, its handles and its lock. [Matching overrides](#matching-overrides-one-driver-or-two) says what happens when they differ.
3. **Mount the flash through the driver.** Call `flash.mount()` when your program starts, or `flash.format()` once on a flash that has never been formatted (it mounts for you). The folder object has no `mount()`: it checks that the driver is mounted and returns E_NOT_MOUNTED when it is not.

The object's defaults are the driver's: `MAX_FLASH_BUFFERS` is 2. [Declaring the object](#declaring-the-object) lists every constant, and [What it costs in hub RAM](#what-it-costs-in-hub-ram) what the object adds to a program.

## A first program

This program mounts the filesystem (or formats it on a flash that has never been formatted), changes to a folder that holds no file yet, writes a file there, reads it back by its path from the root and checks `error()` after each step.

```spin2
CON { timing }

    _CLKFREQ = 320_000_000                      ' the system clock the driver is tested at

CON { first run }

    NEVER_FORMATTED = TRUE                      ' TRUE only for the first run on a never-formatted flash
    FILES_OPEN      = 3                         ' files open at one time: both declarations take it, so they are one driver

OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN     ' names and folders
    flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN                ' mounting, and every call on an open file

DAT

    message     BYTE    "Hello from a folder", 0

PUB main() | status, handle, count, BYTE readBuf[64]

    ' --- mount, or format a flash that has never been formatted
    if NEVER_FORMATTED
        status := flash.format()                ' erases the filesystem area, then mounts it
    else
        status := flash.mount()
    ifnot flash.mounted()                       ' E_BAD_BLOCKS_REMOVED still leaves it mounted
        showError(@"mount()", status)
        return

    ' --- the folder has no file yet: changing to it succeeds, and the first file creates it
    status := dfs.changeDirectory(@"logs/today")
    if status <> dfs.SUCCESS
        showError(@"changeDirectory()", status)
        return

    ' --- write a file there: its stored name is logs/today/note.txt
    handle := dfs.open(@"note.txt", "w")        ' the folder object resolves the name, and the handle is the driver's
    if handle < 0                               ' a negative handle is an error code
        showError(@"open() for write", handle)
        return
    count := flash.write(handle, @message, strsize(@message))
    status := flash.error()                     ' SUCCESS unless the write stopped short
    if status <> flash.SUCCESS
        showError(@"write()", status)
    status := flash.close(handle)               ' the file reaches the flash at close()
    if status <> flash.SUCCESS
        showError(@"close() after write", status)
        return

    ' --- read it back, naming it from the root this time
    handle := dfs.open(@"/logs/today/note.txt", "r")
    if handle < 0
        showError(@"open() for read", handle)
        return
    count := flash.read(handle, @readBuf, strsize(@message))
    status := flash.error()                     ' E_END_OF_FILE would mean fewer bytes than asked
    if status <> flash.SUCCESS
        showError(@"read()", status)
    flash.close(handle)
    if status == flash.SUCCESS
        readBuf[count] := 0                     ' make the bytes a zstring
        debug("Read back: ", zstr_(@readBuf))

    ' --- and do your app stuff from here on ...

PRI showError(pCaller, errorCode)

    debug("Error in ", zstr_(pCaller), ": ", zstr_(flash.string_for_error(errorCode)))
```

Set `NEVER_FORMATTED` to FALSE after the first run, so that the next run keeps your files.

The [folder example](examples/flash_fs_folders_example.spin2) takes the next steps in one run: it builds a small folder tree, lists every folder, and renames, moves, copies and deletes files between folders, and it erases the flash first.

The [folder demo](flash_fs_folders_demo.spin2) lets you try each step yourself. It is an interactive terminal at 230,400 baud on the programming port, with the commands of Jon McPhalen's flash file demo made folder-aware, and `cd`, `pwd`, `tree`, `write` and `unmount` added. Its `mv` works as on Unix: to a new name, to a name in another folder, or into a folder, keeping the file's name. A name ending in `/` is a folder, even one that holds no file yet. The prompt shows the current folder. Type `help`, then `mount`, then `demo` to write a small tree of folders and files, and try `tree /`, `cd logs/2026`, `dir` and `mv feb.txt /archive/`.

In the demo, `format` erases every file on the flash, after it asks you to agree.

To list a folder, open it, read entries until `readDirectoryHandle()` returns 0, and close it. A subfolder is a single entry, listed once however many files lie in it. A return of 0 means either the end of the folder or a failure, and `error()` tells which:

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

The position in an open file and its end are the driver's calls, and the folder object adds none:

| You want | Call | Notes |
| --- | --- | --- |
| The position in a file open for `"r"`, `"r+"` or `"w+"` | `flash.seek(handle, 0, flash.SK_CURRENT_POSN)` | Returns the position and leaves it where it is |
| The position in a file open for `"w"` or `"a"` | `flash.file_size_for_handle(handle)` | These files write only at their end, so the position is their size. `seek()` returns E_FILE_MODE for them |
| The size of an open file, with bytes written and not yet committed | `flash.file_size_for_handle(handle)` | Any open mode |
| Whether a read reached the end of the file | `flash.error()` after `flash.read()` | A read that comes up short leaves E_END_OF_FILE in `error()` |

## Paths

Every call that takes a name or a folder takes a path, which is resolved by these rules.

| Rule | What happens |
| --- | --- |
| The path starts with `/` | It is from the root |
| It starts with anything else | It is from the calling cog's current folder |
| A segment that is empty (a doubled or trailing `/`) or `.` | It is dropped |
| A segment `..` | It removes one segment of what has been built. At the root it does nothing |
| The result | One stored name of 1 to 127 characters, with no leading or trailing `/` |
| A null pointer, or a result over 127 characters | E_BAD_FILENAME |

A file call also refuses a path whose last segment is not a name: `""`, `/`, `.`, `..` and `dirA/..` all name a folder, so they return E_BAD_FILENAME wherever your current folder is. A trailing `/` after a name is dropped, so `x/` names the file `x`. The folder calls (`changeDirectory()`, `openDirectory()` and `stat()`) accept all of them.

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
- `changeDirectory()` sets it, and `getcwd()` copies it into your buffer: `/` for the root, else `/` and the folder, for example `/logs/today`.
- It is kept across `unmount()` and `format()`.
- A `changeDirectory()` that fails leaves it as it was. `changeDirectory("..")` at the root succeeds and stays there.
- `openDirectory()` fixes its folder when the handle is opened: a later `changeDirectory()` does not move a handle already open.

Only `moveFile()` ignores the current folder: its destination folder is from the root, with or without a leading `/`, and an empty destination is the root.

The calls that take a path keep their name buffers on the calling cog's stack, 128 bytes each. `moveFile()` holds three of them, and `copyFile()` holds a 256-byte copy buffer besides.

## Folders

A flash that stores files only has no folder records, so a folder is a name that files lie under.

- **Folders are implicit.** A folder exists while a file lies in it, and it is gone with its last file.
- **There is no `mkdir`.** A folder is made by its first file: `changeDirectory()` to it (this succeeds whether or not it exists) and create the file there.
- **There is no empty folder.** A program that needs a folder to stay keeps a file in it.
- **There is no folder rename and no folder delete.** `rename()` and `moveFile()` move one file at a time, and `deleteFile()` deletes one. To move a folder, list it with `openDirectory()` and move each file.
- **A name is a file or a folder, never both.** [The next section](#a-name-is-a-file-or-a-folder) says how that is kept.
- **`open()` in mode "w" replaces the file of that name when it is closed**, and a file closed with nothing written leaves no file. [Using the API](USING.md#what-each-open-mode-does) has the rules for each mode.

`directory()` and `openDirectory()` both list a folder, and they differ in what they return:

| Call | What it lists |
| --- | --- |
| `directory()` | The files directly in the calling cog's current folder, one per call, with their bare names. Subfolders are not returned |
| `openDirectory()` with `readDirectoryHandle()` | The files and the subfolders of any folder. `fileName()`, `fileSize()` and `attributes()` describe the entry |

`stat()` tells what one name is:

| `stat()` returns | When |
| --- | --- |
| `DIR_ATTR_ARCHIVE` | A file has the name |
| `DIR_ATTR_DIRECTORY` | Files lie under the name, or the name is the root |
| 0 | Neither |
| A negative code | E_NOT_MOUNTED, E_BAD_FILENAME (a null pointer, or a result over 127 characters), or the driver's code for the listing |

`/`, `.`, `..`, `""` and a name ending in `/` are asked about as folders only. A name is never both a file and a folder, so `stat()` never returns the two attributes together.

## A name is a file or a folder

The rule belongs to the driver, so it holds for every caller: your program calling **flash_fs** directly, the folder object, and any cog. A `/` in a name makes a folder of the characters before it, and a call that creates a name is refused when it would make the name both:

| Code | When |
| --- | --- |
| E_NOT_A_DIR (-22) | A folder of the name is a file. The file `a` exists, and the new name is `a/b` |
| E_NOT_A_FILE (-23) | Files lie under the name. The file `a/b` exists, and the new name is `a` |

The calls that create a name, and the name each checks:

| Call | The name checked |
| --- | --- |
| `open()` in mode "w", "a" or "w+" | A name with no file yet |
| `open_circular()` in mode "a" | A name with no file yet |
| `create_file()` | The new file's name |
| `rename()` | The new name |
| `moveFile()` and `copyFile()` | The destination, through `rename()` and `open()` |

- **The names of files open for writing count**, whether or not their first commit has reached the flash. Two cogs that open `a` and `a/b` for writing at the same time cannot both succeed: the second open is refused.
- **A call that creates no name is not checked.** Opening an existing file, a delete and a read never return these codes from the driver.
- **E_FILE_EXISTS is unchanged.** A name that is already a file stays a file, and `rename()` and `create_file()` of an existing name still return it.
- **A flash that already holds both** `a` and `a/b` stays readable: each file opens and deletes by its name. Only a call that would create a name is checked.
- **The object names the reason for a read.** A name opened with `open()` or `open_circular()` for reading that has no file returns E_FILE_NOT_FOUND from the driver. Through the object it returns E_NOT_A_FILE when the name is a folder, and E_NOT_A_DIR when the name lies below a file.
- **`changeDirectory()` returns E_NOT_A_DIR** for a name that is a file, and `stat()` names which one it is.

The codes are the driver's: the object defines them as `E_NOT_A_DIR` and `E_NOT_A_FILE` and returns them unchanged. A program that uses no `/` in its names sees no change.

## Handles and cogs

A file handle is the driver's. `open()` returns `FS_HANDLE_BASE` to `FS_HANDLE_BASE + MAX_FLASH_BUFFERS - 1`, and the driver's calls take it. A listing handle is the object's: `openDirectory()` returns 0 to `MAX_OPEN_DIRS` - 1, the lowest free slot of a small table of listings, and only the directory calls take it. A listing takes no driver handle and no buffer.

| Situation | Result |
| --- | --- |
| `MAX_FLASH_BUFFERS` files are open | E_NO_HANDLE from `open()` and `open_circular()`. A listing can still be opened |
| `MAX_OPEN_DIRS` listings are open | E_NO_HANDLE from `openDirectory()`. A file can still be opened |
| A listing handle that is out of range, not open or already closed | E_BAD_HANDLE, from `readDirectoryHandle()` and `closeDirectoryHandle()` |
| A file handle given to a directory call | The call treats the number as a listing handle. Pass each kind of handle only to the calls that take it |

A file handle and a listing handle can have the same value. They do not interfere, because closing one never closes the other.

| State | Kept |
| --- | --- |
| The open files, the block tables and the driver's lock | Once, by the driver, shared by every cog |
| The listing table and the object's lock | Once, shared by every cog |
| The current folder | For each cog |
| `error()` of the folder object | For each cog |
| `error()` of the driver | For each cog |
| The current directory entry: what `fileName()`, `fileSize()` and `attributes()` describe | For each cog |

### Using several cogs

- **The locks.** The driver takes its lock for each call. The listing calls take the object's lock around the listing table, and a listing call that reads the flash takes the object's lock first and then the driver's.
- **Create names from any cog.** The file-or-folder rule is checked under the driver's lock, so a clash between two cogs, one through the driver and one through the object, is refused in one of them.
- **Stop a cog that uses the file system only between its calls.** Do not `COGSTOP` or `COGINIT` a cog while it is inside a call: stopping a cog frees the lock it holds, and a call cut off part-way leaves the driver's tables half changed for the next cog that takes the lock.
- **A handle used by one cog while another cog closes it, or unmounts the flash, is the program's race**, as with flash_fs handles. That holds for a listing handle too.
- **The object's lock is one hub lock more** than the driver's. The first `openDirectory()` creates it and it is kept until reset or power-off, so a program that never lists a folder never creates it.

[Using the API](USING.md#multi-cog-use) has the driver's lock contract and what a long call costs the other cogs.

## Declaring the object

### The constants

You override these on the OBJ line, as you do for flash_fs:

```spin2
CON { files }

    FILES_OPEN = 4

OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN, MAX_OPEN_DIRS = 2
    flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN
```

| Constant | Default | What it sets |
| --- | --- | --- |
| `MAX_FLASH_BUFFERS` | 2 | The files open at one time. It is the driver's `MAX_FILES_OPEN`: each open file takes a driver handle and its 4 KB buffer |
| `FS_FIRST_BLOCK` | `$080` | The driver's `FIRST_BLOCK`: the first 4 KB block the filesystem uses. The default leaves the first 512 KB for the boot image |
| `FS_LAST_BLOCK` | `$FFF` | The driver's `LAST_BLOCK`: the last block it uses |
| `FS_HANDLE_BASE` | 0 | The driver's `HANDLE_BASE`, 0 or 1: the value of the first file handle |
| `MAX_OPEN_DIRS` | 3 | The listings open at one time. The listing handles are 0 to `MAX_OPEN_DIRS` - 1. This one is not forwarded: the driver has no listings |

The compiler checks none of these values. The driver's `mount()` and `format()` check `MAX_FILES_OPEN` (1 or more) and `HANDLE_BASE` (0 or 1) when they run, and return E_NO_HANDLE or E_BAD_HANDLE for a build outside them. The block limits are the driver's: `FS_LAST_BLOCK - FS_FIRST_BLOCK + 1` can be no more than 4,095 blocks.

The object also defines the names a program uses with its calls:

| Names | What they are |
| --- | --- |
| `FILEMODE_READ`, `FILEMODE_WRITE`, `FILEMODE_APPEND`, `FILEMODE_READ_EXTENDED`, `FILEMODE_WRITE_EXTENDED` | The open modes "r", "w", "a", "r+" and "w+", for a compiler that does not take the `%"r+"` form |
| `DIR_ATTR_DIRECTORY`, `DIR_ATTR_ARCHIVE` | The attribute `stat()` and `attributes()` return for a folder and for a file |
| `FL_FILENAME_SIZE` | The bytes that hold a stored name: 127 characters and the zero |
| `OBJECT_VERSION` | The object's version |
| The error names | See [Errors](#errors) |

The seek origins `SK_FILE_START` and `SK_CURRENT_POSN` and the flash geometry (`BLOCK_SIZE` and the others) are the driver's: use `flash.SK_CURRENT_POSN`.

### Matching overrides: one driver or two

**WARNING:** *Your declaration of flash_fs must carry the overrides the object forwards: `MAX_FILES_OPEN = MAX_FLASH_BUFFERS`, `FIRST_BLOCK = FS_FIRST_BLOCK`, `LAST_BLOCK = FS_LAST_BLOCK` and `HANDLE_BASE = FS_HANDLE_BASE`, each at its value. If any one differs, the compiler builds a second copy of the driver, with separate block tables and a separate lock, over the one flash chip, and it gives no warning.*

Declarations that agree share one driver. When they disagree the compiler builds two, and neither knows what the other has written or holds open, and the lock of one does not hold off the other, so a program built that way is not safe to run on a flash that holds files.

A declaration whose overrides equal the driver's defaults builds the same image as one with no overrides, so you can leave out an override that is at its default. Declaring both objects from one shared constant, as above, is the way to keep them equal.

```spin2
OBJ { Objects Used by this Object }

    dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = 4, FS_FIRST_BLOCK = $100, FS_LAST_BLOCK = $FFF, FS_HANDLE_BASE = 0
    flash : "flash_fs"         | MAX_FILES_OPEN = 4, FIRST_BLOCK = $100, LAST_BLOCK = $FFF, HANDLE_BASE = 0
```

The same holds for the object itself: every declaration of **flash_fs_folders.spin2** in one program, in any of your objects, must give the same overrides. Otherwise the program builds two copies of the object, each with a separate listing table and separate current folders, over the one driver.

## What it costs in hub RAM

Measured with **pnut-ts** v1.55.13 and its `-m` map. Each program is a top-level object with a `main()` that mounts the flash and opens one file, built at the defaults unless the row says otherwise. The parts, from the map of each image:

| Part | Bytes |
| --- | --- |
| The image of **flash_fs_folders.spin2** | 6,178 |
| Of which its DAT | 3,298 |
| The image of **flash_fs.spin2** at 2 open files (the default) | 34,460 |
| The image of **flash_fs.spin2** at 3 open files | 38,724 |

The same measurement, program by program:

| Program | Drivers built | Code and DAT | VAR | Total |
| --- | --- | --- | --- | --- |
| flash_fs alone, default 2 open files | 1 | 34,504 | 12 | 34,516 |
| flash_fs alone, 3 open files | 1 | 38,768 | 12 | 38,780 |
| Both objects, defaults (2 open files) | 1 | 40,692 | 24 | 40,716 |
| Both objects, `FILES_OPEN` = 3 in both declarations | 1 | 44,956 | 24 | 44,980 |
| Both objects, 3 open files on the object and 2 on the driver (mismatched) | 2 | 79,416 | 24 | 79,440 |
| The folder demo, `flash_fs_folders_demo.spin2` | 1 | 51,060 | 988 | 52,048 |
| The folder example, `examples/flash_fs_folders_example.spin2` | 1 | 46,312 | 24 | 46,336 |

Declaring the object beside the driver adds 6,188 bytes of code and DAT and 12 bytes of VAR, at either open-file count. The two declarations of the driver are one image, so a program whose declarations agree holds one driver, while the mismatched build holds a whole second copy of it. A listing takes no driver handle and no 4 KB buffer; the listing table is part of the object's DAT.

## The methods

The calls below are the folder object's. Every call except `error()` and `string_for_error()` sets the folder object's `error()` for the calling cog to SUCCESS or the reason it failed. Where a call returns a code in place of a value (a handle, a size, an attribute), the code is negative, so test the result with `< 0`. A code the driver returns is passed on unchanged, under the driver's name. Every `p_` parameter is the address of a zstring unless it says otherwise. The [Folder API Reference](flash_fs_folders.txt), generated from the doc comments in [flash_fs_folders.spin2](flash_fs_folders.spin2), gives each method in full. Mounting, unmounting, formatting, `stats()` and every call on an open file are the driver's: see the [API Reference](flash_fs.txt).

### Opening and creating files

| Method | Returns |
| --- | --- |
| `open(p_filename, mode) : handle` | The driver's handle, or a code: E_NOT_MOUNTED, E_BAD_FILENAME (null, names a folder, or over 127 characters), E_NOT_A_DIR, E_NOT_A_FILE, E_NO_HANDLE (`MAX_FLASH_BUFFERS` files are open), E_FILE_MODE (the mode is not valid), E_FILE_NOT_FOUND ("r" and "r+"), E_FILE_OPEN or E_DRIVE_FULL (any mode but "r"). The modes are "r", "w", "a", "r+" and "w+"; a "w" or "w+" file closed with nothing written leaves no file |
| `open_circular(p_filename, mode, max_file_length) : handle` | As `open()`, for a circular file that keeps its newest `max_file_length` bytes. The mode is "a" or "r"; any other is E_FILE_MODE. E_BAD_FILE_LENGTH when `max_file_length` is zero or negative |
| `create_file(p_filename, fill_value, byte_count) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME, E_NOT_A_DIR, E_NOT_A_FILE, E_BAD_FILE_LENGTH (`byte_count` zero or negative), E_FILE_OPEN, E_FILE_EXISTS, E_DRIVE_FULL or E_FLASH_TIMEOUT. Makes a file of `byte_count` bytes, each `fill_value`; the flash must have room for the whole file, or nothing is written |

### Names

| Method | Returns |
| --- | --- |
| `exists(p_filename) : bFound` | TRUE when the file exists. FALSE when it does not (that is an answer, and `error()` is SUCCESS), or when the call could not be made (`error()` holds E_NOT_MOUNTED or E_BAD_FILENAME). A name that only has files below it is a folder, so it does not exist |
| `stat(p_name) : attr` | `DIR_ATTR_ARCHIVE` when a file has the name, `DIR_ATTR_DIRECTORY` when files lie under it (the root always), or 0 when neither; or a code: E_NOT_MOUNTED, E_BAD_FILENAME or the driver's code for the listing. A name is never both |
| `file_size(p_filename) : size_in_bytes` | The size in bytes as it is on the flash, not counting bytes an open handle has yet to write (the driver's `file_size_for_handle()` counts them). E_NOT_MOUNTED, E_BAD_FILENAME or E_FILE_NOT_FOUND in place of a size |
| `file_size_unused(p_filename) : size_unused` | The bytes not yet written in the last block the file uses, or a code as `file_size()` returns them |
| `rename(p_old_name, p_new_name) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME (either name), E_NOT_A_DIR and E_NOT_A_FILE (the new name), E_FILE_OPEN (either file), E_DRIVE_FULL (a rename needs one free block; without it the file keeps its name), E_FILE_EXISTS (the new name is in use; it is not replaced), E_FILE_NOT_FOUND or E_FLASH_TIMEOUT. A new name in another folder moves the file there |
| `deleteFile(p_filename) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME, E_FILE_OPEN, E_FILE_NOT_FOUND or E_FLASH_TIMEOUT. A folder cannot be deleted |
| `moveFile(p_filename, p_dest_folder) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME (a name is null, `p_filename` names a folder, or the moved name would be over 127 characters), or a code as `rename()` returns them. Moves the file to `p_dest_folder`, from the root, keeping its bare name. A move to the folder it is already in is E_FILE_EXISTS |
| `copyFile(p_src, p_dst) : status` | SUCCESS, or the code of the call that failed, unchanged: a code as `open()` returns them for either name (E_NO_HANDLE and E_FILE_OPEN included), or the driver's code for a read (E_BAD_BLOCK), a write (E_DRIVE_FULL) or a close. The copy replaces any file of that name when it is closed. A copy that fails is backed out with the driver's `abandon()`: an existing destination is left as it was, and a new name is not created. It takes two of the driver's handles while it runs, and so two of `MAX_FLASH_BUFFERS` |

### The current folder and listings

| Method | Returns |
| --- | --- |
| `changeDirectory(p_folder) : status` | SUCCESS, E_NOT_MOUNTED, E_BAD_FILENAME (null, or over 127 characters) or E_NOT_A_DIR (the name is a file). The folder need not exist |
| `getcwd(p_buffer, size) : p_path` | `p_buffer`, holding the calling cog's current folder from the root: `/` for the root, else `/` and the folder. 0 with `error()` E_TRUNCATED_STRING when the folder and its zero do not fit in `size` bytes (the buffer is unchanged) |
| `directory(p_block_id, p_filename, p_file_size) : status` | SUCCESS, or E_NOT_MOUNTED. Gets the next file directly in the current folder. `p_block_id` is the address of a LONG you set to 0 before the first call and leave to the call after that. `p_filename` is the address of a 128-byte buffer that receives the bare name, and `p_file_size` the address of a LONG that receives the size. Call until the name returned is empty: that call is SUCCESS with a size of 0 |
| `openDirectory(p_folder) : handle` | The listing handle, or E_NOT_MOUNTED, E_BAD_FILENAME, E_NO_HANDLE (`MAX_OPEN_DIRS` listings are open) or E_NO_LOCK_AVAIL. `""` and `.` are the current folder and `/` is the root. A listing takes no driver handle |
| `readDirectoryHandle(handle) : p_entry` | The address of the entry's name, which is also what `fileName()` returns; or 0 at the end of the folder (`error()` is SUCCESS) or when the call fails (`error()` holds E_NOT_MOUNTED, E_BAD_HANDLE or the driver's code for the listing). A file is listed with its size and the attribute `DIR_ATTR_ARCHIVE`. A subfolder is listed once, with size 0 and the attribute `DIR_ATTR_DIRECTORY`, however many files lie in it |
| `closeDirectoryHandle(handle)` | Nothing. A handle that is not an open listing is not closed: `error()` holds E_BAD_HANDLE |
| `fileName() : p_name` | The address of the name of the calling cog's current entry: the one `readDirectoryHandle()` last returned to this cog, as a name relative to the folder that was listed. The string belongs to the calling cog, and that cog's next `readDirectoryHandle()` replaces it. It is empty before the cog has read an entry |
| `fileSize() : size_in_bytes` | The size of the current entry in bytes (0 for a subfolder) |
| `attributes() : attr_byte` | `DIR_ATTR_ARCHIVE` for a file, or `DIR_ATTR_DIRECTORY` for a subfolder |

### Error reporting

| Method | Returns |
| --- | --- |
| `error() : status` | The code of the most recent call the calling cog made to this object. SUCCESS means no error. A call on the driver sets the driver's `error()` and leaves this one alone |
| `string_for_error(status) : p_interpretation` | The address of a zstring that describes a code, in the form "E_NAME: text". Every code of this object is the driver's, so the text is the driver's, and a code the driver does not define gives its text for an unknown code. Does not change `error()` |

## Errors

Use the names: the values are not part of the interface, and a program that compares a result with a number in place of a name is not supported.

Every code is the driver's: the object defines the names its calls return, as the driver's names with the driver's values, and passes each code through unchanged. It adds no code, and each error has one name.

| Name | Text from `string_for_error()` |
| --- | --- |
| E_BAD_HANDLE | Handle is invalid |
| E_NO_HANDLE | Out of available handles |
| E_FILE_NOT_FOUND | File not present |
| E_DRIVE_FULL | Out of space on flash chip |
| E_FILE_OPEN | File is open |
| E_FILE_EXISTS | the File exists |
| E_FILE_MODE | file not opened in desired mode |
| E_NO_LOCK_AVAIL | Unable to obtain a LOCK for driver use |
| E_TRUNCATED_STRING | Buffer full, before reaching string terminator |
| E_NOT_MOUNTED | Filesystem NOT yet accessible |
| E_BAD_FILE_LENGTH | File length is negative or zero |
| E_BAD_FILENAME | Filename is a null pointer, empty or longer than 127 characters |
| E_FLASH_TIMEOUT | Flash chip did not finish an erase or program in time, filesystem unmounted |
| E_NOT_A_DIR | A folder of the name is a file |
| E_NOT_A_FILE | The name is a folder, not a file |
| E_BAD_BLOCK | A block of the file fails its CRC check; nothing was changed |

SUCCESS is also defined, with the text "SUCCESS: No error". In the object, E_BAD_FILENAME also means a path that names a folder where a file is needed. E_NO_HANDLE means that `MAX_FLASH_BUFFERS` files are open, or that `MAX_OPEN_DIRS` listings are. The driver's other codes (E_END_OF_FILE, E_FILE_SEEK, E_BAD_SEEK_ARG, E_BAD_BLOCKS_REMOVED and E_INCOMPLETE_STRING) come from the driver's calls, and a program names them through the driver: `flash.E_END_OF_FILE`.

## Migrating from flash_fs alone

A program that uses flash_fs and no `/` in its names needs no change: the driver's calls behave as before, and the rule of [A name is a file or a folder](#a-name-is-a-file-or-a-folder) never has a name to refuse.

To add folders, declare the object beside the driver, as [Adding the object](#adding-the-object) shows, and move the calls that take a name to the object. Everything else stays with the driver:

| Call in a program that uses flash_fs alone | With the folder object |
| --- | --- |
| `flash.mount()`, `unmount()`, `format()`, `can_mount()`, `stats()`, `serial_number()`, `version()` | Unchanged: they stay the driver's |
| `flash.read()`, `write()`, `seek()`, `flush()`, `sync()`, `close()`, `file_size_for_handle()` and the `rd_` and `wr_` calls | Unchanged: the handle `dfs.open()` returns is the driver's |
| `flash.open(p_name, mode)` | `dfs.open(p_path, mode)` |
| `flash.open_circular()`, `create_file()`, `exists()`, `file_size()`, `file_size_unused()`, `rename()` | The same name on `dfs`, with a path |
| `flash.delete(p_name)` | `dfs.deleteFile(p_path)` |
| `flash.directory()`, which lists every file with its stored name | `dfs.directory()` for the files of the current folder, or `dfs.openDirectory()` for files and subfolders |
| `flash.error()` | `flash.error()` for the driver's calls, `dfs.error()` for the object's |
| Nothing | `dfs.stat()`, `dfs.changeDirectory()`, `dfs.getcwd()`, `dfs.moveFile()` and `dfs.copyFile()` |

The stored name of a file is the same whichever object wrote it: a file stored as `logs/today/note.txt` opens by that name through either. The driver takes a name as stored. It does not resolve `.`, `..` or your current folder, and a leading `/` is part of the name to it, so give it `logs/today/note.txt`, with no leading `/`.

## Migrating from the dual SD/flash driver

A program written for the flash half of the dual SD/flash driver (`dual_sd_fat32_flash_fs`) changes in two ways: the `dev` parameter goes, and the calls that are not about names or folders go to the driver, under the driver's names.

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
| `freeSpace` | The second result of `flash.stats()`, `free_blocks` |
| `versionStr` | `flash.version()` returns the number: 220 is 2.2.0 |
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
| E_NOT_A_DIR_HANDLE | None: a file handle and a listing handle are separate, as [Handles and cogs](#handles-and-cogs) says |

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
| Paths | Several paths produced a broken current folder or a wrong stored name, and an overflow was reported as SUCCESS | Paths are normalised as [Paths](#paths) says. A path that cannot be stored returns E_BAD_FILENAME, and so does a file call on a path that names a folder |
| Names | A name could be a file and a folder at once | A name is a file or a folder: [the rule](#a-name-is-a-file-or-a-folder) refuses the call that would make it both |
| `directory()` | Read one byte past its 128-byte name buffer | The name buffer is 128 bytes and is not overrun |
| `stats()` | Its note said the file count was for the current folder, and it returned the count for the whole flash | `flash.stats()` reports `file_count` as every file on the flash |
| `fileName()` | Gave an 8.3 name, padded with spaces, from one buffer shared by every cog | Gives the full name relative to the listed folder, with no padding, from a buffer for each cog |
| A listing | Past about 28 folders, folders were repeated | Each folder is listed once, however many there are |
| `readDirectoryHandle()` and `closeDirectoryHandle()` | Accepted a file handle, and the close freed it without closing the file | A listing handle is an entry in the listing table, and a file handle is never read or closed as a listing, because the file's state is the driver's and the listing table holds none of it |
| `moveFile()` | Overran its 128-byte buffer when the moved name was long | A moved name over 127 characters returns E_BAD_FILENAME |

The dual driver's `directory()` and `openDirectory()` calls keep their shapes in the object.

## Known limits

- **A handle race is the program's.** A handle in use by one cog while another cog closes it or unmounts the flash is not guarded, as with flash_fs handles. That holds for listing handles too.
- **A cog stopped part-way through a call.** A cog stopped with `COGSTOP`, or restarted with `COGINIT`, during a call to the driver or the object can leave the next cog waiting on a lock the stop freed, or the driver's tables half changed. Stop a cog that uses the file system only between its calls.
- **A listing across a format or a mount.** A format or a mount through the driver while a listing is open leaves that listing reading the new flash, as it reads files another cog writes while it is open.
- **A file handle is not a listing handle.** The two can have the same number. Pass a file handle to the driver's calls and a listing handle to the directory calls.
- **`seek()` on "r+" and "w+".** It can rewrite a modified block first. If the flash has no free block or the chip times out, it returns E_DRIVE_FULL or E_FLASH_TIMEOUT, and the position stays where it was.
- **A stored name is at most 127 characters.** A deep folder tree leaves less room for the file name, and a path that resolves longer is refused with E_BAD_FILENAME.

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
