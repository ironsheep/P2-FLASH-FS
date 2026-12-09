# P2-FLASH-FS - Adding the Flash FS to your project
Add a filesystem for the FLASH chip on the P2 Edge Module to your project!

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

Follow these steps to add the Flash FS to your Parallax Propeller 2 [P2 or P2X8C4M64P] project:

## Table of Contents

On this Page:

- [Step 1: Download the latest flash_fs.spin2 file](#step-1-download-the-latest-flash_fsspin2-file) - one file, or two with the folder object
- [Step 2: Include the Flash FS object in your top file](#step-2-include-the-flash-fs-object-in-your-top-file) - the OBJ line
- [Step 3: Configuring the driver](#step-3-configuring-the-driver) - MAX_FILES_OPEN, HANDLE_BASE, the limits, and what a handle costs
- [Step 4: Format() or Mount() the flash filesystem](#step-4-format-or-mount-the-flash-filesystem) - get the filesystem ready
- [Step 5: A complete first program](#step-5-a-complete-first-program) - mount, write a file, read it back, check errors
- [Step 6: Work with files on flash as you would normally](#step-6-work-with-files-on-flash-as-you-would-normally) - where to go next
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Migrating](MIGRATING.md) - what a program written for an earlier release, or for the dual SD/flash driver, may notice
- [Using the API](USING.md) - open modes, where we differ from C, circular files, read-modify-write, several cogs
- [API Reference](flash_fs.txt) - every driver method, its parameters and error codes
- [Folders](FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Folder API Reference](flash_fs_folders.txt) - every method of the folder object
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [Memory Sizing Guide](DOCs/MEMORY-SIZING-GUIDE.md) - what the driver and the folder object cost in hub RAM, and how to measure it
- [Contributing](CONTRIBUTING.md) - how to send a pull request, and run or extend the tests

## Step 1: Download the latest flash_fs.spin2 file

Start from a release. The top of the repository can be ahead of the last release. Go to the [releases](https://github.com/ironsheep/P2-FLASH-FS/releases) page of [ironsheep/P2-FLASH-FS](https://github.com/ironsheep/P2-FLASH-FS) and download the latest zip. **cgsm_flash_file_demo.zip** is the driver alone, with Jon McPhalen's interactive demo, and **flash_fs_folders.zip** is the one to take for folders. The table under [The Project](README.md#the-project) says what each holds, and both hold the driver, **flash_fs.spin2**, with its interface document, **flash_fs.txt**.

The folder object needs **flash_fs.spin2** beside it, and [Adding the object](FOLDERS.md#adding-the-object) takes you from there.

## Step 2: Include the Flash FS object in your top file

Place the downloaded **flash_fs.spin2** in your project and in your top-level object include the flash object. For folders (`/`-separated paths and a current folder for each cog), also place **flash_fs_folders.spin2** in your project and include it beside the flash object, as [Adding the object](FOLDERS.md#adding-the-object) shows. You simply include the file with something like:

```spin2
OBJ { Objects Used by this Object }

    flash  : "flash_fs"    ' the Flash Filesystem
```

The space for two open files is allocated by default. You can override this in your top-level file by changing the include to something like:

```spin2
OBJ { Objects Used by this Object }

    flash  : "flash_fs" | MAX_FILES_OPEN = 4    ' the Flash Filesystem
```

In this case we are telling the compiler to allocate room for 4 simultaneously accessible files instead of the default two files. The next step lists the other constants you can override.

## Step 3: Configuring the driver

The constants below are overridden where you include the driver, on the `OBJ` line. The compiler checks none of the values: `mount()`, `format()` and `can_mount()` check `MAX_FILES_OPEN` and `HANDLE_BASE` when they run, before they take the lock or touch the flash.

```spin2
OBJ { Objects Used by this Object }

    flash  : "flash_fs" | MAX_FILES_OPEN = 4, HANDLE_BASE = 1    ' the Flash Filesystem
```

| Constant | Default | Valid values | What it sets |
| --- | --- | --- | --- |
| `MAX_FILES_OPEN` | 2 | 1 or more | The number of files that can be open at one time, which is the number of handles. Each handle takes hub RAM, see [what a handle costs](#what-a-handle-costs). Below 1, `mount()`, `format()` and `can_mount()` return E_NO_HANDLE |
| `HANDLE_BASE` | 0 | 0 or 1 | The value of the first handle `open()` returns. The handles are `HANDLE_BASE` to `HANDLE_BASE + MAX_FILES_OPEN - 1`, and every method that takes a handle takes one of these. Any other value makes `mount()`, `format()` and `can_mount()` return E_BAD_HANDLE |
| `FIRST_BLOCK` | `$080` | | The first 4 KB block of the flash the filesystem uses. The default leaves the first 512 KB for the boot image |
| `LAST_BLOCK` | `$FFF` | | The last block it uses. `LAST_BLOCK - FIRST_BLOCK + 1` can be no more than 4,095 blocks: a block ID is a 12-bit field, and the driver reserves one more value |

A program that also declares the folder object, **flash_fs_folders.spin2**, must give it the matching overrides: its `MAX_FLASH_BUFFERS` takes the driver's `MAX_FILES_OPEN`, and its `FS_FIRST_BLOCK`, `FS_LAST_BLOCK` and `FS_HANDLE_BASE` take the driver's `FIRST_BLOCK`, `LAST_BLOCK` and `HANDLE_BASE`. If any one differs the compiler builds a second driver over the one flash chip, and it gives no warning. [Matching overrides](FOLDERS.md#matching-overrides-one-driver-or-two) says how to keep them equal from one shared constant.

Two limits are fixed in the driver:

- A file name is at most 127 characters (a zero terminator follows it).
- The driver serves at most 8 cogs at once.

### What a handle costs

Each handle holds a block buffer, a filename buffer and a little state, in hub RAM: **4,264 bytes**, made of the 4,096-byte block buffer, the 128-byte filename buffer and 40 bytes of state. The [Memory Sizing Guide](DOCs/MEMORY-SIZING-GUIDE.md#5-impact-of-max_files_open) shows how that figure was measured and how to measure it for your build.

### The handle convention

`open()` and `open_circular()` return a handle, or a negative error code in its place. With the default `HANDLE_BASE` of 0, handle 0 is a good handle, so test a result with `< 0`, since `== 0` is a good handle. A program that counts handles from 1, a FemtoBasic program for example, sets `HANDLE_BASE = 1`. A handle outside the range, or one that is in range and not open, returns E_BAD_HANDLE from every method that takes a handle.

## Step 4: Format() or Mount() the flash filesystem

At the start of your application you will need to mount() the filesystem. With the folder object you still call `flash.mount()`: the folder object has no `mount()`, and its calls return E_NOT_MOUNTED until the driver is mounted.

```spin2
PUB main() | status

    status := flash.mount()                 ' start up the FLASH filesystem
    ifnot flash.mounted()                   ' E_BAD_BLOCKS_REMOVED still leaves it mounted
      '... mount() failed: status says why, and nothing is mounted ...
```

`mount()` returns SUCCESS, or one of these:

| Code | What it means |
| --- | --- |
| E_BAD_BLOCKS_REMOVED | It cancelled blocks that were damaged or that no file reached, or copies of one block it could not order, and removed any file that used a damaged block. The filesystem is mounted and usable. |
| E_NO_LOCK_AVAIL, E_FLASH_TIMEOUT | It is not mounted: no hub lock was free, or a flash write did not finish or did not take. |
| E_NO_HANDLE, E_BAD_HANDLE | It is not mounted: `MAX_FILES_OPEN` is below 1, or `HANDLE_BASE` is not 0 or 1. |

That is why the snippet tests `mounted()` and not `status`: a status that is not SUCCESS can still be a mounted filesystem.

A flash chip that has never been formatted needs no `format()`. Every byte of it is erased, so `mount()` finds no block in use, mounts an empty filesystem and returns SUCCESS. On a flash that holds other data in the filesystem area (past the first 512 KB), `mount()` treats a block as in use only when the life-cycle bits of its first byte say it is active. It cancels an active block that fails its CRC check or holds a field out of range, an active block that no file reaches, and all but one of the copies of a block ID that no lifecycle orders. A cancel writes the first byte of the block. `mount()` returns E_BAD_BLOCKS_REMOVED when it cancelled any of these, with the filesystem mounted. Theory of Operations has the scan: [the initial scan](THEOPSv2.md#m1-initial-scan).

The audit shows what a flash holds and whether it breaks any format rule, and it writes nothing to the flash. The FSCK repairs what `mount()` does not, and keeps every file it can save. Both are described in [Utilities](UTILITIES.md).

You call `format()` when you want every file on the flash chip of your Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) gone. It cancels every block in use, then does the mount for you.

```spin2
PUB main()

    flash.format()                          ' cancel every block in use, then mount the filesystem
```

**WARNING:** *format() erases every file in the filesystem area. Use it only when you want everything gone.*

## Step 5: A complete first program

This program mounts the filesystem (or formats it, when you set `FORMAT_FIRST` to TRUE), writes a file, reads it back and checks `error()` after each step. Every driver call in it is documented in the [API Reference](flash_fs.txt).

**WARNING:** *With `FORMAT_FIRST` set to TRUE the program calls format() and erases every file in the filesystem area. It is FALSE below, so a run keeps your files. A new flash needs neither: mount() mounts it empty.*

```spin2
CON { timing }

    _CLKFREQ = 320_000_000                      ' the system clock the driver is tested at

CON { start-up }

    FORMAT_FIRST = FALSE                        ' FALSE keeps the files on the flash; TRUE only for a run you mean to erase

OBJ { Objects Used by this Object }

    flash   : "flash_fs"                        ' the Flash Filesystem

DAT

    message     BYTE    "Hello from the flash filesystem", 0

PUB main() | status, handle, count, BYTE readBuf[64]

    ' --- mount, or format when you want every file gone
    if FORMAT_FIRST
        status := flash.format()                ' erases the filesystem area, then mounts it
    else
        status := flash.mount()
    ifnot flash.mounted()                       ' E_BAD_BLOCKS_REMOVED still leaves it mounted
        showError(@"mount()", status)
        return

    ' --- write a file
    handle := flash.open(@"hello.txt", "w")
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

    ' --- read it back
    handle := flash.open(@"hello.txt", "r")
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

The `debug()` lines print in the debug window, so compile with debug enabled and download with **pnut-term-ts**, which shows the output. With the program saved as **first_program.spin2** beside **flash_fs.spin2**:

```bash
# compile with debug enabled
pnut-ts -d first_program.spin2
# download to the P2 Edge and run, showing the debug output
pnut-term-ts -r first_program.bin
```

A file you wrote with `"w"`, `"a"` or `"w+"` reaches the flash when you `close()` or `flush()` it, or when `sync()` flushes every file open for writing. A file not yet closed or flushed stays as it was at its last commit. An `"r+"` handle writes each block back as it leaves it, and at `flush()` and `close()`. `unmount()` is optional: it commits every open file and closes it, for a clean shutdown, and after a power cut with no `unmount()` the next `mount()` recovers the flash.

## Step 6: Work with files on flash as you would normally

Now that your filesystem is mounted you are free to do normal file operations. The filesystem API is very similar to the ANSI-C file handling API so the calls will look familiar. Where it differs, [Differences from ANSI C](USING.md#differences-from-ansi-c) says how and why. The driver does not check some things, such as another user of the flash pins, and the README lists them under [Known limits](README.md#known-limits).

Review the [API Reference](flash_fs.txt) then start reading and writing files. With the folder object, its [Folder API Reference](flash_fs_folders.txt), the [folder demo](flash_fs_folders_demo.spin2) and the [folder example](examples/flash_fs_folders_example.spin2) are the next steps.

That's all there is to it! Please Enjoy!

*Stephen*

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
