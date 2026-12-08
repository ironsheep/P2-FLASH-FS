flash_fs_folders - the Flash FS driver, the folder object and its demo
Release v2.2.1

The flash filesystem for the 16 MB flash chip on the Parallax Propeller 2 [P2 or
P2X8C4M64P], on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB). Both modules
carry the W25Q128JV flash chip on P58-P61. The folder object sits beside the driver and
adds "/"-separated paths, a current folder for each cog and folder listings, with the
folder calls of the dual SD/flash driver's flash API. The driver mounts the flash and does
every call on an open file.

Files:
  flash_fs_folders_demo.spin2   an interactive terminal demo: the top-level file to run
  flash_fs_folders.spin2        the folder object
  flash_fs_folders.txt          the folder object's interface: every method, constant
                                and error code
  flash_fs.spin2                the Flash FS driver, version 2.2.1
  flash_fs.txt                  the driver's interface
  flash_fs_audit.spin2          the audit: reads every block and reports what the flash holds
                                and any rule it breaks, never writes
  flash_fs_fsck.spin2           the FSCK: audits, repairs the flash and keeps every file
                                it can save, then audits again
  flash_fs_fsck_utility.spin2   the checker engine the audit and the FSCK both use
  CHANGELOG.md                  what changed in each release
  copyright                     where this came from, its authors and its copyright
  LICENSE                       the MIT License it is released under

To use folders in your program, copy flash_fs_folders.spin2 and flash_fs.spin2 into
your project and declare both in an OBJ block, giving each the same open-file count from
one constant:

  CON FILES_OPEN = 3
  OBJ dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN
      flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN

Your program mounts the flash and reads and writes open files through flash_fs, and names
files and folders through flash_fs_folders: its open() returns the driver's handle. With
the same overrides on both declarations the compiler builds one driver. If any of them
differs (the open-file count, the block limits or the handle base), the compiler builds
two drivers, with no warning: see FOLDERS.md. A complete first program is under "A
first program" in FOLDERS.md.

To run the interactive demo: compile flash_fs_folders_demo.spin2 and download it to the
P2 Edge, then open a terminal at 230,400 baud on the programming port and press a key.
Type "help" for the commands, "mount" to mount the flash, then "demo" to write a small
tree of folders and files. It has the commands of the flash-only demo, and cd, pwd, tree,
write and unmount. Its mv renames a file, or moves it to another folder or into a folder.
The prompt shows the current folder.

To run the audit or the FSCK, compile flash_fs_audit.spin2 or flash_fs_fsck.spin2 with
debug and open the debug terminal, where each prints its report. Build them with pnut-ts
or FlexSpin only: each defines FLASH_FS_INCLUDE_TEST for the driver, which PNut
and the Propeller Tool cannot do. The FSCK removes only what mount() removes: a block that
fails its CRC, with the file that uses it, a broken chain, and blocks no file reaches.
Run the audit first, and copy out what matters from its FILE: lines.

A short example program, examples/flash_fs_folders_example.spin2, is in the repository,
not in this zip.

"format" erases every file in the filesystem area of the flash.

A folder exists only while it holds a file, so to make one, change to a new folder and
create a file there; the folder is gone when its last file is. A name can be a file or a
folder, but never both. The documentation, FOLDERS.md for the folder object, is at
https://github.com/ironsheep/P2-FLASH-FS
