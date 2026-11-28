flash_fs_folders - the Flash FS driver, the folder object and their demos

The flash filesystem for the 16 MB flash chip on the P2 Edge Module, with the folder
object over it. The folder object adds "/"-separated paths, a current folder for each cog
and folder listings, with the flash half of the dual SD/flash driver's file API.

Files:
  flash_fs_folders_shell.spin2  an interactive terminal demo: the top-level file to run
  flash_fs_folders_demo.spin2   a short demo that writes to the debug window
  flash_fs_folders.spin2        the folder object
  flash_fs_folders.txt          the folder object's interface: every method, constant
                                and error code
  flash_fs.spin2                the Flash FS driver the folder object runs on
  flash_fs.txt                  the driver's interface
  CHANGELOG.md                  what changed in each release
  copyright                     where this came from, its authors and its copyright
  LICENSE                       the MIT License it is released under

To use folders in your own program, copy flash_fs_folders.spin2 and flash_fs.spin2 into
your project and declare flash_fs_folders in an OBJ block. Your program calls the folder
object only; it declares the driver itself.

To run the interactive demo: compile flash_fs_folders_shell.spin2 and download it to the
P2 Edge, then open a terminal at 230,400 baud on the programming port and press a key.
Type "help" for the commands, "mount" to mount the flash, then "demo" to write a small
tree of folders and files. It has the commands of the flash-only demo, and cd, pwd, tree,
write, move and unmount. The prompt shows the current folder.

To run the short demo: compile flash_fs_folders_demo.spin2 with debug enabled and run it.
It erases the filesystem area of the flash first.

"format" erases every file in the filesystem area of the flash.

A folder exists while it holds a file: change to a new folder and create a file there to
make it. It is gone with its last file. The documentation, FOLDERS.md for the folder
object, is at https://github.com/ironsheep/P2-FLASH-FS
