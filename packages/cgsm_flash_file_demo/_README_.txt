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
  flash_fs_fsck.spin2          the FSCK: audits, repairs what mount() and the FSCK can repair
                               without deleting a user's data, then audits again
  flash_fs_fsck_utility.spin2  the checker engine the audit and the FSCK both use
  jm_fullduplexserial.spin2    the demo's serial terminal
  jm_parser.spin2              the demo's command-line parsing
  jm_nstr.spin2                the demo's number formatting
  CHANGELOG.md                 what changed in each release
  copyright                    where this came from, its authors and its copyright
  LICENSE                      the MIT License it is released under

To use the driver in your own program, copy flash_fs.spin2 into your project and declare
it in an OBJ block.

To run the demo: compile cgsm_flash_file_demo.spin2 and download it to the P2 Edge, then
open a terminal at 230,400 baud on the programming port and press a key. Type "help" for
the commands.

To run the audit or the FSCK, compile flash_fs_audit.spin2 or flash_fs_fsck.spin2 with
debug and open the debug terminal, where each prints its report. Build them with pnut-ts
or FlexSpin only: each defines FLASH_FS_INCLUDE_TEST for the driver itself, which PNut
and the Propeller Tool cannot do.

"format" erases every file in the filesystem area of the flash.

For files in folders, see flash_fs_folders.zip in the same release. The documentation is
at https://github.com/ironsheep/P2-FLASH-FS
