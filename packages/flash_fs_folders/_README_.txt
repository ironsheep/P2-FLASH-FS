flash_fs_folders - the Flash FS driver, the folder object and its demo
Release v2.2.0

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
  flash_fs.spin2                the Flash FS driver, version 2.2.0
  flash_fs.txt                  the driver's interface
  flash_fs_audit.spin2          the audit: reads every block and reports what the flash holds
                                and any rule it breaks, never writes
  flash_fs_fsck.spin2           the FSCK: audits, repairs what mount() and the FSCK can repair
                                without deleting a user's data, then audits again
  flash_fs_fsck_utility.spin2   the checker engine the audit and the FSCK both use
  CHANGELOG.md                  what changed in each release
  copyright                     where this came from, its authors and its copyright
  LICENSE                       the MIT License it is released under

To use folders in your own program, copy flash_fs_folders.spin2 and flash_fs.spin2 into
your project and declare both in an OBJ block, giving each the same open-file count from
one constant:

  CON FILES_OPEN = 3
  OBJ dfs   : "flash_fs_folders" | MAX_FLASH_BUFFERS = FILES_OPEN
      flash : "flash_fs" | MAX_FILES_OPEN = FILES_OPEN

Your program mounts the flash and reads and writes open files through flash_fs, and names
files and folders through flash_fs_folders: its open() returns the driver's handle. With
the same counts on both declarations the compiler builds one driver.

To run the interactive demo: compile flash_fs_folders_demo.spin2 and download it to the
P2 Edge, then open a terminal at 230,400 baud on the programming port and press a key.
Type "help" for the commands, "mount" to mount the flash, then "demo" to write a small
tree of folders and files. It has the commands of the flash-only demo, and cd, pwd, tree,
write and unmount. Its mv renames a file, or moves it to another folder or into a folder.
The prompt shows the current folder.

To run the audit or the FSCK, compile flash_fs_audit.spin2 or flash_fs_fsck.spin2 with
debug and open the debug terminal, where each prints its report. Build them with pnut-ts
or FlexSpin only: each defines FLASH_FS_INCLUDE_TEST for the driver itself, which PNut
and the Propeller Tool cannot do.

A short example program, examples/flash_fs_folders_example.spin2, is in the repository,
not in this zip.

"format" erases every file in the filesystem area of the flash.

A folder exists while it holds a file: change to a new folder and create a file there to
make it. It is gone with its last file. A name is a file or a folder, never both. The
documentation, FOLDERS.md for the folder object, is at
https://github.com/ironsheep/P2-FLASH-FS
