cgsm_flash_file_demo - the Flash FS driver and Jon McPhalen's interactive demo
Release v2.2.0

The flash filesystem for the 16 MB flash chip on the Parallax Propeller 2 [P2 or
P2X8C4M64P], on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB). Both modules
carry the W25Q128JV flash chip on P58-P61. With it comes an interactive terminal demo.
Type a command and the demo runs it against the flash: help, version, cls, mount, format,
stats, dir (or ls), type (or cat), ren (or mv), copy (or cp), del (or rm),
demo (writes a set of demo files) and snum (or uid, the flash chip's serial number).

Files:
  cgsm_flash_file_demo.spin2   the demo, the top-level file to compile and run
  flash_fs.spin2               the Flash FS driver, version 2.2.0
  flash_fs.txt                 the driver's interface: every method, constant and error code
  flash_fs_audit.spin2         the audit: reads every block and reports what the flash holds
                               and any rule it breaks, never writes
  flash_fs_fsck.spin2          the FSCK: audits, repairs the flash and keeps every file it
                               can save, then audits again
  flash_fs_fsck_utility.spin2  the checker engine the audit and the FSCK both use
  jm_fullduplexserial.spin2    the demo's serial terminal
  jm_parser.spin2              the demo's command-line parsing
  jm_nstr.spin2                the demo's number formatting
  CHANGELOG.md                 what changed in each release
  copyright                    where this came from, its authors and its copyright
  LICENSE                      the MIT License it is released under

To use the driver in your program, copy flash_fs.spin2 into your project and declare
it in an OBJ block, then mount the flash when your program starts:

  OBJ
      flash : "flash_fs"

  flash.mount()

A flash that has never been formatted mounts empty, so mount() is all it needs.

The compilers: pnut-ts v1.55.13 and FlexSpin 7.6.1 both build the driver and the demo
with no warning. The Propeller Tool is not tested.

To run the demo: compile cgsm_flash_file_demo.spin2 and download it to the P2 Edge, then
open a terminal at 230,400 baud on the programming port and press a key. Type "help" for
the commands.

To run the audit or the FSCK, compile flash_fs_audit.spin2 or flash_fs_fsck.spin2 with
debug and open the debug terminal, where each prints its report. Build them with pnut-ts
or FlexSpin only: each defines FLASH_FS_INCLUDE_TEST for the driver, which PNut
and the Propeller Tool cannot do. The FSCK removes only what mount() removes: a block that
fails its CRC, with the file that uses it, a broken chain, and blocks no file reaches.
Run the audit first, and copy out what matters from its FILE: lines.

"format" erases every file in the filesystem area of the flash.

For files in folders, see flash_fs_folders.zip in the same release. The documentation is
at https://github.com/ironsheep/P2-FLASH-FS: DEVELOP.md adds the driver to your own project
step by step, and USING.md says how each open mode behaves and where we differ from C.
