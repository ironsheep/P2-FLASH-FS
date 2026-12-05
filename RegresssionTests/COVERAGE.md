# P2-FLASH-FS - Regression Test Coverage
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

The point of the regression tests is to exercise each of the driver's methods, checking both normal and error/exception cases, and to prove on the flash what each call that changes it did. Each expectation is what the documented contract and the format rules say, not what the driver happens to do: a program reads the flash raw, proves a call changed exactly what it should and nothing else, and only then reads the result back through the API. This page says which test program checks which of the driver's methods and behaviors, and what each certifies on the flash. The folder object is covered by the five **RT_folders_** programs listed in [Regression Tests](README.md).

The tests run on the Parallax Propeller 2 [P2 or P2X8C4M64P], on a Parallax P2 Edge Module (#P2-EC).

## Table of Contents

On this Page:

- [Test Coverage](#test-coverage) - which programs exercise which method and mode
- [Behaviors the programs check](#behaviors-the-programs-check) - the rules, and the program that holds each
- [What each program certifies on the flash](#what-each-program-certifies-on-the-flash) - the blocks and bytes each proves, read raw
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [Regression Tests](./README.md) - the test programs and their results
- [Contributing](../CONTRIBUTING.md) - how to send a clean pull request

## Test Coverage

This table says which test programs call each public method, and for the open modes, which programs open a file in the mode. A program is listed only where its source calls the method or opens the mode. **RT_utilities.spin2** holds the helpers the programs share, among them the typed write and read helpers (`wr_word()`, `wr_long()`, `wr_str()`, `rd_word()`, `rd_long()`) that **RT_read_write_tests** and **RT_write_append_tests** run.

| Public Method | Mode or case | Programs | Notes |
| --- | --- | --- | --- |
| PUB version() : result | | `RT_error_paths_tests`, `RT_full_flash_tests` | the harness also prints it in every banner |
| PUB serial\_number() : sn\_hi, sn\_lo | mounted, and not mounted | `RT_read_write_tests`, `RT_write_append_tests`, `RT_mount_handle_basics_tests`, `RT_error_paths_tests` |
| PUB mount() : status | clean flash | every program | |
| PUB mount() : status | a bad block, a duplicate ID, a head never activated, out-of-range fields | `RT_power_loss_tests` | status and survivors checked after the repair |
| PUB mount() : status | no free hub lock, from two cogs, after an unmount from another cog | `RT_mount_state_tests` | |
| PUB mount() : status | `MAX_FILES_OPEN` below 1, `HANDLE_BASE` of 2 | `RT_single_handle_smoke_tests`, `RT_error_paths_tests` | |
| PUB can\_mount() : bool | clean flash, bad block, mounted | `RT_mount_state_tests`, `RT_power_loss_tests`, `RT_error_paths_tests` | also called by `RT_full_flash_tests`, `RT_single_handle_smoke_tests`, `RT_performance_baseline`, `RT_read_circular_compat_tests`, `RT_read_write_circular_tests` |
| PUB mounted() : bool, PUB null() | | `RT_mount_state_tests`, `RT_error_paths_tests` | neither changes `error()` |
| PUB unmount() : status | no writer, and a writer of each kind open | `RT_read_write_tests`, `RT_mount_handle_basics_tests`, `RT_mount_state_tests`, `RT_error_paths_tests`, `RT_rmw_extended_tests`, `RT_full_flash_tests`, `RT_power_loss_tests` | `RT_mount_state_tests` holds the writer cases |
| PUB format() : status | | every program that starts from a clean flash | `RT_mount_state_tests` formats while another cog loops on `open()` |
| PUB error() : result | | every program | `RT_error_paths_tests` holds the per-call contract |
| PUB open(p\_filename,"r") : handle | new file (refused), existing file | `RT_read_write_tests`, `RT_read_seek_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` and every program that reads a file back |
| PUB open(p\_filename,"w") : handle | new file, existing file, closed with and without a write | `RT_rmw_extended_tests`, `RT_read_write_tests`, `RT_boundary_size_tests`, `RT_filename_tests` | the delete-on-empty-close rule is in `RT_rmw_extended_tests` |
| PUB open(p\_filename,"a") : handle | new file, existing file, closed with and without a write | `RT_write_append_tests`, `RT_rmw_extended_tests` |
| PUB open(p\_filename,"r+") : handle | new file (refused), existing file, read, write inside and at the end, grow | `RT_read_modify_write_tests`, `RT_rmw_extended_tests`, `RT_seek_edge_tests`, `RT_boundary_size_tests`, `RT_full_flash_tests`, `RT_mount_state_tests`, `RT_error_paths_tests`, `RT_power_loss_tests` |
| PUB open(p\_filename,"w+") : handle | new file, existing file, closed with and without a write, flush | `RT_rmw_extended_tests`, `RT_seek_edge_tests`, `RT_full_flash_tests`, `RT_mount_state_tests`, `RT_error_paths_tests`, `RT_power_loss_tests` |
| PUB open(p\_filename, other mode) : handle | `"a+"` and other letters (E\_FILE\_MODE) | `RT_error_paths_tests`, `RT_rmw_extended_tests` |
| PUB open\_circular(p\_filename,"r") : handle | new-format and old-format (v1.4) files | `RT_read_write_circular_tests`, `RT_read_circular_compat_tests`, `RT_seek_edge_tests`, `RT_error_paths_tests` |
| PUB open\_circular(p\_filename,"a") : handle | create, append, trim at close | `RT_read_write_circular_tests`, `RT_seek_edge_tests`, `RT_full_flash_tests`, `RT_mount_state_tests`, `RT_error_paths_tests` | a trim that finds no free block, then a later close, is in `RT_full_flash_tests` |
| PUB flush(handle) : status | "a", "w", "w+", "r+", circular | `RT_write_append_tests`, `RT_rmw_extended_tests`, `RT_full_flash_tests`, `RT_power_loss_tests`, `RT_error_paths_tests`, `RT_mount_handle_basics_tests` | a flush that finds no free block, then a later close that commits, is in `RT_full_flash_tests` |
| PUB sync() : status | not mounted; no file open for writing; a read handle open; "w" and "a" files open, both committed and left open; a full flash (the first failure, then success once a block is free) | `RT_error_paths_tests`, `RT_full_flash_tests` | the full-flash case is in `RT_full_flash_tests` |
| PUB close(handle) : status | every mode, a handle closed twice, a handle never opened | every program that opens a file | the double close is in `RT_error_paths_tests` |
| PUB rename(p\_old\_filename, p\_new\_filename) : status | mounted, not mounted, new name taken, old name missing, open file, full flash | `RT_rename_delete_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_filename_tests`, `RT_mount_handle_basics_tests` | the order of the checks is in `RT_rename_delete_tests` |
| PUB delete(p\_filename) : status | mounted, not mounted, file open, file missing | `RT_rename_delete_tests`, `RT_error_paths_tests`, `RT_filename_tests`, `RT_mount_handle_basics_tests` |
| PUB create\_file(p\_filename, fill\_value, byte\_count) : status | lengths at the block edges, length 0 or less, full flash, name in use | `RT_boundary_size_tests`, `RT_read_write_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_power_loss_tests`, `RT_filename_tests`, `RT_mount_handle_basics_tests` |
| PUB exists(p\_filename) : result | present, absent, bad name | `RT_rename_delete_tests`, `RT_filename_tests`, `RT_rmw_extended_tests`, `RT_write_append_tests`, `RT_error_paths_tests`, `RT_power_loss_tests`, `RT_mount_handle_basics_tests` |
| PUB file\_size(p\_filename) : size\_in\_bytes | plain and trimmed circular files | `RT_read_write_tests`, `RT_boundary_size_tests`, `RT_seek_edge_tests`, `RT_read_write_circular_tests`, `RT_rmw_extended_tests`, `RT_write_append_tests`, `RT_rename_delete_tests`, `RT_filename_tests`, `RT_error_paths_tests`, `RT_power_loss_tests` |
| PUB file\_size\_for\_handle(handle) : size\_in\_bytes | read, old-format circular, handle not open | `RT_read_seek_tests`, `RT_read_circular_compat_tests`, `RT_seek_edge_tests`, `RT_error_paths_tests` |
| PUB file\_size\_unused(p\_filename) : size\_in\_bytes\_unused | | `RT_read_write_block_tests`, `RT_boundary_size_tests`, `RT_read_modify_write_tests`, `RT_read_write_8cog_tests`, `RT_seek_edge_tests`, `RT_filename_tests`, `RT_error_paths_tests`, `RT_mount_state_tests`, `RT_mount_handle_basics_tests` |
| PUB seek(handle, position, whence) : result | "r", "r+", "w+", circular; SK\_FILE\_START and SK\_CURRENT\_POSN; POSX; before the first byte; past the end | `RT_read_seek_tests`, `RT_seek_edge_tests`, `RT_read_modify_write_tests`, `RT_rmw_extended_tests`, `RT_read_circular_compat_tests` | every handle method on a handle in a mode that does not serve it (E\_FILE\_MODE), a seek among them, is in `RT_error_paths_tests` |
| PUB write(handle, p\_buffer, count) : result | "w", "a", "r+", "w+"; across block edges; a negative count | `RT_read_write_block_tests`, `RT_boundary_size_tests`, `RT_rmw_extended_tests`, `RT_full_flash_tests`, `RT_error_paths_tests` |
| PUB wr\_byte(handle, byte\_value) : result | "w", "a"; across block ends | `RT_write_append_tests`, `RT_typed_boundary_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, and the helpers in `RT_utilities` |
| PUB wr\_word(), wr\_long(), wr\_str() : result | "w", "a", "r+"; across block ends; a short write on a full flash | `RT_read_write_tests`, `RT_write_append_tests` (typed helpers in `RT_utilities`), `RT_typed_boundary_tests`, `RT_read_write_8cog_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_mount_handle_basics_tests` |
| PUB read(handle, p\_buffer, count) : bytes\_read | "r", "r+", "w+"; across block edges; at the end; a negative count | `RT_read_write_block_tests`, `RT_read_write_tests`, `RT_boundary_size_tests`, `RT_seek_edge_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` |
| PUB rd\_byte(handle) : value | "r", "r+"; across block ends | `RT_read_write_tests`, `RT_typed_boundary_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` |
| PUB rd\_word(), rd\_long() : value | "r", "r+"; across block ends; fewer bytes left than asked | `RT_read_write_tests` (typed helpers in `RT_utilities`), `RT_typed_boundary_tests`, `RT_read_write_8cog_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests`, `RT_mount_handle_basics_tests` |
| PUB rd\_str(handle, p\_str, buf\_size) : result | buffer edges; truncated and incomplete strings; "r+" | `RT_rd_str_boundary_tests`, `RT_read_write_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` |
| PUB directory(p\_block\_id, p\_filename, p\_file\_size) | end of list; a 127-character name; a writer's next block ID with no block on the flash yet, beside a committed head at block address 0 | `RT_filename_tests`, `RT_mount_handle_basics_tests`, `RT_seek_edge_tests`, `RT_mount_state_tests`, `RT_error_paths_tests` |
| PUB stats() : used\_blocks, free\_blocks, file\_count | | `RT_rename_delete_tests`, `RT_mount_handle_basics_tests`, `RT_boundary_size_tests`, `RT_filename_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_mount_state_tests`, `RT_power_loss_tests` |
| PUB string\_for\_error(error\_code) : p\_interpretation | every code, an unknown code | `RT_error_paths_tests` | the harness uses it for every failure line |
| PUB raw\_read\_block(), raw\_read\_longs() | a block read as the chip holds it; an address, an offset or a count outside the filesystem or the block (refused, nothing sent to the flash) | `RT_mount_handle_basics_tests`, and every program through `RT_audit_utilities` | only in a build with `FLASH_FS_INCLUDE_TEST` |
| PUB raw\_write\_block(), raw\_clear\_bits() | a block planted from an image; bits cleared in one byte; an address or an offset outside the filesystem (refused) | `RT_mount_handle_basics_tests`, `RT_power_loss_tests`, `RT_bad_block_tests`, `RT_mount_state_tests`, `RT_abandon_tests`, `RT_fsck_utility_tests`, and the plant helpers of `RT_audit_utilities` | only in a build with `FLASH_FS_INCLUDE_TEST` |

The coverage is the call sites in the programs. The test counts in [Regression Tests](README.md) say how many checks each program makes.

## Behaviors the programs check

| Behaviour | Program |
| --- | --- |
| Every open mode on a new and on an existing file: what happens at open, at write, and at close with and without a write; `"w"` and `"w+"` on an existing file closed with no write delete it and return SUCCESS | `RT_rmw_extended_tests` |
| `error()` holds SUCCESS or the call's own code after every call; the four accessors leave a pending code alone | `RT_error_paths_tests` |
| A handle out of range, not open, closed, or closed twice gives E\_BAD\_HANDLE and disturbs no other handle | `RT_error_paths_tests` |
| E\_DRIVE\_FULL from every route: `open()`, `write()` (and from another cog), `open_circular()`, `create_file()`, `rename()`, a close that finds no block, a flush that finds no block, an unmount whose first close fails; a `"w"` or `"a"` file over an existing file that has written blocks when `create_file()` or another handle's close takes the last block gives every block and ID back and leaves the existing file | `RT_full_flash_tests` |
| Byte, WORD and LONG writes and reads whose bytes cross the end of a head block and of a body block, after a seek into such a value, cut short by the end of the file, with "r+" over such a value and growing the file, and with "a" past a full head block | `RT_typed_boundary_tests` |
| A write past the end through "r+" and "w+" grows the file; a seek past the end is refused | `RT_rmw_extended_tests`, `RT_seek_edge_tests` |
| File sizes at the edges of the block layout (head block, head plus one body, 64 KB, 1 MB) | `RT_boundary_size_tests` |
| Names of 1 and 127 characters work; empty, NULL and 128-character names are refused by every call that takes a name | `RT_filename_tests` |
| A name is a file or a folder, never both: every call that creates a name is refused with E\_NOT\_A\_DIR or E\_NOT\_A\_FILE, counting the names of open uncommitted files, and two cogs opening a name and a name under it at once see exactly one succeed | `RT_filename_tests`, `RT_read_write_8cog_tests` |
| Block states a power cut can leave, planted raw, and the flash timeout injected at each step of a commit; `can_mount()` reports each state and changes no block, and `mount()` repairs exactly what the format page says | `RT_power_loss_tests` |
| `mount()` changes no byte of a good flash: every group of every program ends with the flash checked whole, then unmounted and mounted again, with the full-flash digest as before | every program, through `auditGroupEnd()` |
| A block damaged while mounted: each call that loads, copies or rewrites it returns E\_BAD\_BLOCK and changes nothing; planted copies of one ID, with their outcome recorded | `RT_bad_block_tests` |
| `abandon()` gives every block the handle wrote back, read from the flash as cancelled, and changes nothing else | `RT_abandon_tests` |
| A refused call changes no block (`expectNoChange()`) | `RT_error_paths_tests`, `RT_mount_handle_basics_tests`, `RT_filename_tests`, `RT_rename_delete_tests`, `RT_full_flash_tests`, `RT_single_handle_smoke_tests`, `RT_folders_cwd_tests`, `RT_folders_dirhandle_tests`, `RT_folders_api_tests` and `RT_folders_8cog_tests` |
| The raw methods refuse an address outside the filesystem and send nothing to the flash | `RT_mount_handle_basics_tests` |
| Files written by v1.4 are audited against the old block format; `rename()` of one, and the trim of a circular one, keep the head valid | `RT_read_circular_compat_tests` |
| The checker finds each rule V1 to V10 and V12 at the block that breaks it and nothing else, passes a flash the driver wrote in every shape a file takes, and the FSCK's repairs leave every file's data and a clean flash unwritten | `RT_fsck_utility_tests` |
| Mount state, the lock, and the handle pool across the open modes; `mount()` and `unmount()` from several cogs | `RT_mount_state_tests`, `RT_read_write_8cog_tests` |
| `rd_str()` with a buffer one and two bytes short of the string, exactly as long, 1 or 2 bytes, and a string cut off by the end of the file | `RT_rd_str_boundary_tests` |
| A driver built with `MAX_FILES_OPEN` of 1 works; one built with 0 refuses to mount | `RT_single_handle_smoke_tests` |
| A circular file written by v1.4 reads through its window | `RT_read_circular_compat_tests` |
| Timing of reads, writes, opens, seeks, mount, `can_mount()` and `format()`, in system clock ticks and µs; the flash audited after each timed step, outside the window | `RT_performance_baseline` |

## What each program certifies on the flash

Each program below audits every call it makes that changes the flash, as [Regression Tests](README.md) says, and reads the result back through the API. This table says what the audit proves on the flash, for the calls the program makes.

| Program | What it certifies on the flash |
| --- | --- |
| `RT_mount_handle_basics_tests` | a call made before the first `mount()`, out of handles, or with an illegal handle changes no byte; the raw methods refuse an address outside the filesystem; a `directory()` walk made while a writer's next block ID has no block on the flash lists a committed file, whose head is at block address 0, once and lists no uncommitted file |
| `RT_read_write_tests`, `RT_read_write_block_tests`, `RT_read_seek_tests`, `RT_rd_str_boundary_tests`, `RT_typed_boundary_tests`, `RT_boundary_size_tests`, `RT_seek_edge_tests` | each write produces the head and body blocks its length needs, each block's lifecycle, CRC and links by the format rules, and each byte of the file regenerated from its seed; the 1 MB file is audited once whole |
| `RT_write_append_tests` | an append rewrites the fork block, adds the new blocks, and cancels the old tail; a `flush()` commits exactly what was written |
| `RT_read_write_circular_tests` | each trim drops blocks from the front and writes the new head with its data offset |
| `RT_read_modify_write_tests`, `RT_rmw_extended_tests` | an "r+" rewrite changes one block, the next lifecycle, and cancels the old copy; a "w+" commit activates the head copy and cancels the old chain; the "w+" file is audited before its commit, when the old chain is untouched |
| `RT_filename_tests` | each file created holds its name, terminator and filename CRC as the format gives them; a refused name changes no block |
| `RT_rename_delete_tests` | `rename()` rewrites the head under the new name and CRC with the data unchanged; `delete()` cancels every block of the file |
| `RT_error_paths_tests` | every refused call changes no block |
| `RT_mount_state_tests` | the flash after each race of cogs holds the winner's file and nothing else |
| `RT_full_flash_tests` | the full flash is whole, and each route to E\_DRIVE\_FULL changes nothing, or exactly its documented change |
| `RT_power_loss_tests`, `RT_bad_block_tests` | planted states and damage are reported by `can_mount()` without a change, and repaired by `mount()` exactly as the format page says, no other block changing |
| `RT_abandon_tests` | every block an abandoned write gave back reads cancelled, and the file is as at its last commit |
| `RT_read_write_8cog_tests` | each cog's files, and the winner of each race, audited at the join of the cogs |
| `RT_single_handle_smoke_tests` | a driver with no handle changes no byte; with one or more, a written file is whole on the flash |
| `RT_performance_baseline` | the flash is whole after each timed step |
| `RT_read_circular_compat_tests` | files the v1.4.0 driver wrote hold the old block format; each change to them is audited |
| `RT_fsck_utility_tests` | the checker's verdict on every shape of flash, and its repairs |
| the five `RT_folders_` programs | each folder call, audited by the names it leaves: a move or a rename as a rename, `copyFile()` as a new file whose data equals the source's, a failed copy as no change |

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](../CONTRIBUTING.md)

*Last Updated: 2026-12-04*

---

> If you like my work and/or this has helped you in some way then feel free to help me out for a couple of :coffee:'s or :pizza: slices!
>
> [![coffee](https://www.buymeacoffee.com/assets/img/custom_images/black_img.png)](https://www.buymeacoffee.com/ironsheep) &nbsp;&nbsp; -OR- &nbsp;&nbsp; [![Patreon](../DOCs/images/patreon.png)](https://www.patreon.com/IronSheep?fan_landing=true)[Patreon.com/IronSheep](https://www.patreon.com/IronSheep?fan_landing=true)

---

## Disclaimer and Legal

> *Parallax, Propeller Spin, and the Parallax and Propeller Hat logos* are trademarks of Parallax Inc., dba Parallax Semiconductor
>
> This project is in no way affiliated with, authorized, maintained, sponsored or endorsed by *Parallax Inc., dba Parallax Semiconductor* or any of its affiliates or subsidiaries.

---

## License

Licensed under the MIT License.

Follow these links for more information:

### [Copyright](../copyright) | [License](../LICENSE)

[maintenance-shield]: https://img.shields.io/badge/maintainer-stephen%40ironsheep%2ebiz-blue.svg?style=for-the-badge

[license-shield]: https://img.shields.io/badge/License-MIT-yellow.svg
