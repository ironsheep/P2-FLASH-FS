# P2-FLASH-FS - Regression Test Coverage

Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

The regression tests exercise each of the driver's methods in both the normal and the error or exception cases, and they prove on the flash what each call that changes it did. Each expectation comes from the documented contract and the format rules. To check it, a program reads the flash raw, proves that a call changed exactly what it should and nothing else, and only then reads the result back through the API. The five **RT_folders_** programs listed in [Regression Tests](README.md) cover the folder object, method by method, in [Folder object coverage](#folder-object-coverage).

The tests run on the Parallax Propeller 2 [P2 or P2X8C4M64P], on a Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB). Every run reported here was made on a #P2-EC.

## Table of Contents

On this Page:

- [Test Coverage](#test-coverage) - which programs exercise which method and mode of the driver
- [Folder object coverage](#folder-object-coverage) - the same for the methods of the folder object
- [Behaviors the programs check](#behaviors-the-programs-check) - the rules, and the program that holds each
- [What each program certifies on the flash](#what-each-program-certifies-on-the-flash) - the blocks and bytes each proves, read raw
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [API Reference](../flash_fs.txt) - every driver method, its parameters and error codes
- [Folders](../FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Folder API Reference](../flash_fs_folders.txt) - every method of the folder object
- [Utilities](../UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [Contributing](../CONTRIBUTING.md) - how to send a pull request, and run or extend the tests
- [Regression Tests](README.md) - the test programs, their logs and counts
- [Regression Suite Theory of Operations](THEOPS.md) - how the suite checks the flash against the format rules, and what it cannot see

## Test Coverage

The table lists the test programs that call each public method and, for the open modes, the programs that open a file in that mode. A program appears only where its source calls the method or opens the mode. **RT_utilities.spin2** holds the helpers the programs share, among them the typed write and read helpers (`wr_word()`, `wr_long()`, `wr_str()`, `rd_word()`, `rd_long()`) that **RT_read_write_tests** and **RT_write_append_tests** run.

| Public Method | Mode or case | Programs | Notes |
| --- | --- | --- | --- |
| PUB version() : result | | `RT_error_paths_tests`, `RT_full_flash_tests` | the harness also prints it in every banner |
| PUB serial\_number() : sn\_hi, sn\_lo | mounted, and not mounted | `RT_read_write_tests`, `RT_write_append_tests`, `RT_mount_handle_basics_tests`, `RT_error_paths_tests` | |
| PUB mount() : status | clean flash | every program | |
| PUB mount() : status | a bad block, a duplicate ID, a head never activated, out-of-range fields | `RT_power_loss_tests` | status and survivors checked after the repair |
| PUB mount() : status | two copies of an ID one lifecycle apart (SUCCESS); two copies with one lifecycle and three copies of an ID, each at several address orders (the copy kept by address order, the others cancelled, E\_BAD\_BLOCKS\_REMOVED); the cancel of the older copy refused (resent, then the block erased, then E\_FLASH\_TIMEOUT) | `RT_bad_block_tests` | |
| PUB mount() : status | no free hub lock, from two cogs, after an unmount from another cog | `RT_mount_state_tests` | |
| PUB mount() : status | `MAX_FILES_OPEN` below 1, `HANDLE_BASE` of 2 | `RT_single_handle_smoke_tests`, `RT_error_paths_tests` | |
| PUB can\_mount() : bool | clean flash, bad block, mounted | `RT_mount_state_tests`, `RT_power_loss_tests`, `RT_error_paths_tests` | also called by `RT_full_flash_tests`, `RT_single_handle_smoke_tests`, `RT_performance_baseline`, `RT_read_circular_compat_tests`, `RT_read_write_circular_tests` |
| PUB can\_mount() : bool | two copies of an ID one lifecycle apart (FALSE, `error()` SUCCESS); two copies with one lifecycle, and three copies (FALSE, `error()` E\_BAD\_BLOCKS\_REMOVED); no block changed | `RT_bad_block_tests` | |
| PUB mounted() : bool, PUB null() | | `RT_mount_state_tests`, `RT_error_paths_tests` | neither changes `error()` |
| PUB unmount() : status | no writer, and a writer of each kind open | `RT_read_write_tests`, `RT_mount_handle_basics_tests`, `RT_mount_state_tests`, `RT_error_paths_tests`, `RT_rmw_extended_tests`, `RT_full_flash_tests`, `RT_power_loss_tests` | `RT_mount_state_tests` holds the writer cases |
| PUB format() : status | | every program that starts from a clean flash | `RT_mount_state_tests` formats while another cog loops on `open()` |
| PUB error() : result | | every program | `RT_error_paths_tests` holds the per-call contract |
| PUB open(p\_filename,"r") : handle | new file (refused), existing file | `RT_read_write_tests`, `RT_read_seek_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` and every program that reads a file back | |
| PUB open(p\_filename,"w") : handle | new file, existing file, closed with and without a write | `RT_rmw_extended_tests`, `RT_read_write_tests`, `RT_boundary_size_tests`, `RT_filename_tests` | the delete-on-empty-close rule is in `RT_rmw_extended_tests` |
| PUB open(p\_filename,"a") : handle | new file, existing file, closed with and without a write | `RT_write_append_tests`, `RT_rmw_extended_tests` | |
| PUB open(p\_filename,"r+") : handle | new file (refused), existing file, read, write inside and at the end, grow | `RT_read_modify_write_tests`, `RT_rmw_extended_tests`, `RT_seek_edge_tests`, `RT_boundary_size_tests`, `RT_full_flash_tests`, `RT_mount_state_tests`, `RT_error_paths_tests`, `RT_power_loss_tests` | |
| PUB open(p\_filename,"w+") : handle | new file, existing file, closed with and without a write, flush | `RT_rmw_extended_tests`, `RT_seek_edge_tests`, `RT_full_flash_tests`, `RT_mount_state_tests`, `RT_error_paths_tests`, `RT_power_loss_tests` | |
| PUB open(p\_filename, other mode) : handle | `"a+"` and other letters (E\_FILE\_MODE) | `RT_error_paths_tests`, `RT_rmw_extended_tests` | |
| PUB open\_circular(p\_filename,"r") : handle | new-format and old-format (v1.4) files | `RT_read_write_circular_tests`, `RT_read_circular_compat_tests`, `RT_seek_edge_tests`, `RT_error_paths_tests` | |
| PUB open\_circular(p\_filename,"a") : handle | create, append, trim at close | `RT_read_write_circular_tests`, `RT_seek_edge_tests`, `RT_full_flash_tests`, `RT_mount_state_tests`, `RT_error_paths_tests` | a trim that finds no free block, then a later close, is in `RT_full_flash_tests` |
| PUB flush(handle) : status | "a", "w", "w+", "r+", circular | `RT_write_append_tests`, `RT_rmw_extended_tests`, `RT_full_flash_tests`, `RT_power_loss_tests`, `RT_error_paths_tests`, `RT_mount_handle_basics_tests` | a flush that finds no free block, then a later close that commits, is in `RT_full_flash_tests` |
| PUB sync() : status | not mounted; no file open for writing; a read handle open; "w" and "a" files open, both committed and left open; a full flash (the first failure, then success once a block is free) | `RT_error_paths_tests`, `RT_full_flash_tests` | |
| PUB close(handle) : status | every mode, a handle closed twice, a handle never opened | every program that opens a file | the double close is in `RT_error_paths_tests` |
| PUB abandon(handle) : status | "w", "a" and "w+" (blocks given back, the file as at its last commit), "r" (closes as `close()` does), "r+" and a committed "w+" (E\_FILE\_MODE), a bad handle, not mounted, a damaged block | `RT_abandon_tests`, `RT_mount_handle_basics_tests`, `RT_fsck_utility_tests` | `RT_abandon_tests` holds every mode; `RT_fsck_utility_tests` abandons the writer whose fork the audit's R8 proves |
| PUB rename(p\_old\_filename, p\_new\_filename) : status | mounted, not mounted, new name taken, old name missing, open file, full flash | `RT_rename_delete_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_filename_tests`, `RT_mount_handle_basics_tests` | the order of the checks is in `RT_rename_delete_tests` |
| PUB delete(p\_filename) : status | mounted, not mounted, file open, file missing | `RT_rename_delete_tests`, `RT_error_paths_tests`, `RT_filename_tests`, `RT_mount_handle_basics_tests` | |
| PUB create\_file(p\_filename, fill\_value, byte\_count) : status | lengths at the block edges, length 0 or less, full flash, name in use | `RT_boundary_size_tests`, `RT_read_write_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_power_loss_tests`, `RT_filename_tests`, `RT_mount_handle_basics_tests` | |
| PUB exists(p\_filename) : result | present, absent, bad name | `RT_rename_delete_tests`, `RT_filename_tests`, `RT_rmw_extended_tests`, `RT_write_append_tests`, `RT_error_paths_tests`, `RT_power_loss_tests`, `RT_mount_handle_basics_tests` | |
| PUB file\_size(p\_filename) : size\_in\_bytes | plain and trimmed circular files | `RT_read_write_tests`, `RT_boundary_size_tests`, `RT_seek_edge_tests`, `RT_read_write_circular_tests`, `RT_rmw_extended_tests`, `RT_write_append_tests`, `RT_rename_delete_tests`, `RT_filename_tests`, `RT_error_paths_tests`, `RT_power_loss_tests` | |
| PUB file\_size\_for\_handle(handle) : size\_in\_bytes | read, old-format circular, handle not open | `RT_read_seek_tests`, `RT_read_circular_compat_tests`, `RT_seek_edge_tests`, `RT_error_paths_tests` | |
| PUB file\_size\_unused(p\_filename) : size\_in\_bytes\_unused | | `RT_read_write_block_tests`, `RT_boundary_size_tests`, `RT_read_modify_write_tests`, `RT_read_write_8cog_tests`, `RT_seek_edge_tests`, `RT_filename_tests`, `RT_error_paths_tests`, `RT_mount_state_tests`, `RT_mount_handle_basics_tests` | |
| PUB seek(handle, position, whence) : result | "r", "r+", "w+", circular; SK\_FILE\_START and SK\_CURRENT\_POSN; POSX; before the first byte; past the end | `RT_read_seek_tests`, `RT_seek_edge_tests`, `RT_read_modify_write_tests`, `RT_rmw_extended_tests`, `RT_read_circular_compat_tests` | every handle method on a handle in a mode that does not serve it (E\_FILE\_MODE), a seek among them, is in `RT_error_paths_tests` |
| PUB write(handle, p\_buffer, count) : result | "w", "a", "r+", "w+"; across block edges; a negative count | `RT_read_write_block_tests`, `RT_boundary_size_tests`, `RT_rmw_extended_tests`, `RT_full_flash_tests`, `RT_error_paths_tests` | |
| PUB wr\_byte(handle, byte\_value) : result | "w", "a"; across block ends | `RT_write_append_tests`, `RT_typed_boundary_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, and the helpers in `RT_utilities` | |
| PUB wr\_word(), wr\_long(), wr\_str() : result | "w", "a", "r+"; across block ends; a short write on a full flash | `RT_read_write_tests`, `RT_write_append_tests` (typed helpers in `RT_utilities`), `RT_typed_boundary_tests`, `RT_read_write_8cog_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_mount_handle_basics_tests` | |
| PUB read(handle, p\_buffer, count) : bytes\_read | "r", "r+", "w+"; across block edges; at the end; a negative count | `RT_read_write_block_tests`, `RT_read_write_tests`, `RT_boundary_size_tests`, `RT_seek_edge_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` | |
| PUB rd\_byte(handle) : value | "r", "r+"; across block ends | `RT_read_write_tests`, `RT_typed_boundary_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` | |
| PUB rd\_word(), rd\_long() : value | "r", "r+"; across block ends; fewer bytes left than asked | `RT_read_write_tests` (typed helpers in `RT_utilities`), `RT_typed_boundary_tests`, `RT_read_write_8cog_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests`, `RT_mount_handle_basics_tests` | |
| PUB rd\_str(handle, p\_str, buf\_size) : result | buffer edges; truncated and incomplete strings; "r+" | `RT_rd_str_boundary_tests`, `RT_read_write_tests`, `RT_rmw_extended_tests`, `RT_error_paths_tests` | |
| PUB directory(p\_block\_id, p\_filename, p\_file\_size) | end of list; a 127-character name; a writer's next block ID with no block on the flash yet, beside a committed head at block address 0 | `RT_filename_tests`, `RT_mount_handle_basics_tests`, `RT_seek_edge_tests`, `RT_mount_state_tests`, `RT_error_paths_tests` | |
| PUB stats() : used\_blocks, free\_blocks, file\_count | | `RT_rename_delete_tests`, `RT_mount_handle_basics_tests`, `RT_boundary_size_tests`, `RT_filename_tests`, `RT_full_flash_tests`, `RT_error_paths_tests`, `RT_mount_state_tests`, `RT_power_loss_tests` | |
| PUB string\_for\_error(error\_code) : p\_interpretation | every code, an unknown code | `RT_error_paths_tests` | the harness uses it for every failure line |
| PUB raw\_read\_block(), raw\_read\_longs() | a block read as the chip holds it; an address, an offset or a count outside the filesystem or the block (refused, nothing sent to the flash) | `RT_mount_handle_basics_tests`, and every program through `RT_audit_utilities` | only in a build with `FLASH_FS_INCLUDE_TEST` |
| PUB raw\_write\_block(), raw\_clear\_bits() | a block planted from an image; bits cleared in one byte; an address or an offset outside the filesystem (refused) | `RT_mount_handle_basics_tests`, `RT_power_loss_tests`, `RT_bad_block_tests`, `RT_mount_state_tests`, `RT_abandon_tests`, `RT_fsck_utility_tests`, and the plant helpers of `RT_audit_utilities` | only in a build with `FLASH_FS_INCLUDE_TEST` |

Coverage here means the call sites in the programs. [Regression Tests](README.md) gives the number of checks each program makes.

## Folder object coverage

A program appears where its source calls the method, or calls the audited helper of **RT_folders_utilities.spin2** that wraps it (`createFile()`, `renameFile()`, `deleteFile()`, `moveFile()`, `copyFile()`, `auditedOpen()` and `auditedOpenCircular()`). The folder programs also call the driver's methods on the handles the object opens, and the driver's table counts those. **RT_folders_api_tests** is the program that takes each method on its success path and on each of its error paths.

| Public Method | Mode or case | Programs | Notes |
| --- | --- | --- | --- |
| PUB open(p\_filename, mode) : handle | every mode; a mode it does not know; a file that is missing or open; every driver handle in use | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests`, `RT_folders_dirhandle_tests`, `RT_folders_8cog_tests` | |
| PUB open\_circular(p\_filename, mode, max\_file\_length) : handle | "r" and "a"; mode "w" (E\_FILE\_MODE); a length of zero or less; a file that is missing or open | `RT_folders_api_tests` | |
| PUB create\_file(p\_filename, fill\_value, byte\_count) : status | a new file; a file that exists or is open; a length of zero or less; before the mount | `RT_folders_api_tests`, `RT_folders_fixes_tests` | |
| PUB exists(p\_filename) : result | a file; a path that names no file; a path that does not name a file (E\_BAD\_FILENAME); before the mount | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests`, `RT_folders_8cog_tests` | |
| PUB stat(p\_name) : attr | a file, a folder, the root from the root and from a folder, a name that is nothing, the folder forms (trailing `/`, `.`, `..`, `g/..`), a null pointer or a name over 127 characters, before the mount | `RT_folders_api_tests` | |
| PUB file\_size(p\_filename) : size\_in\_bytes | a file; a file that is missing; a path that does not name a file; before the mount | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests` | |
| PUB file\_size\_unused(p\_filename) : size\_in\_bytes\_unused | a file; a file that is missing; a path that does not name a file; before the mount | `RT_folders_api_tests` | |
| PUB rename(p\_old\_name, p\_new\_name) : status | a new name; into another folder; an open file, a name in use, a file that is missing; a path that does not name a file | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests` | each call audited as a head rewritten under its new name |
| PUB deleteFile(p\_filename) : status | a file; an open file; a file that is missing; a path that does not name a file | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests` | |
| PUB moveFile(p\_filename, p\_dest\_folder) : status | another folder; the root (an empty destination); a destination from the root whatever the current folder is; a name of exactly 127 characters, and one over; an open file, a name in use, a file that is missing | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests` | audited as a rename |
| PUB copyFile(p\_src, p\_dst) : status | a new target; a file over one block; a target that exists; a source that is missing or open; onto itself; every driver handle in use; a copy that fails part way | `RT_folders_api_tests`, `RT_folders_fixes_tests` | a failed copy leaves its destination as it was: `RT_folders_fixes_tests` |
| PUB changeDirectory(p\_folder) : status | a folder; `..`, `/`, `.`, `''` and `dirA/..`; a folder with no file in it; a file (E\_NOT\_A\_DIR); a null pointer or a name over 127 characters; a refused call leaves the current folder as it was | every `RT_folders_` program | the current folder of each cog is in `RT_folders_8cog_tests` |
| PUB getcwd(p\_buffer, size) : p\_path | the root; a nested folder; a buffer that fits exactly, one byte short, 1 or 2 bytes at the root, a null buffer; before the mount | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_8cog_tests` | the harness also calls it to resolve every relative path |
| PUB directory(p\_block\_id, p\_filename, p\_file\_size) : status | the files directly in a folder, by bare name; a folder with no file; the end of the list, and again on the next call; before the mount | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests`, `RT_folders_8cog_tests` | |
| PUB openDirectory(p\_folder) : handle | each folder of a fixture tree; `''` and `.`; relative and absolute paths; two listings at once; a file (E\_NOT\_A\_DIR); a full table (E\_NO\_HANDLE); before the mount | `RT_folders_api_tests`, `RT_folders_dirhandle_tests`, `RT_folders_cwd_tests`, `RT_folders_fixes_tests`, `RT_folders_8cog_tests` | |
| PUB readDirectoryHandle(handle) : p\_entry | each entry; the end of the folder (0, with `error()` SUCCESS); no listing open or a bad handle (E\_BAD\_HANDLE) | `RT_folders_api_tests`, `RT_folders_dirhandle_tests`, `RT_folders_cwd_tests`, `RT_folders_fixes_tests`, `RT_folders_8cog_tests` | |
| PUB closeDirectoryHandle(handle) | a listing closed and its slot reused; no listing open or a bad handle (E\_BAD\_HANDLE) | `RT_folders_api_tests`, `RT_folders_dirhandle_tests`, `RT_folders_cwd_tests`, `RT_folders_fixes_tests`, `RT_folders_8cog_tests` | |
| PUB fileName() : p\_name | the current entry; an empty entry before any listing | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests`, `RT_folders_dirhandle_tests` | |
| PUB fileSize() : size\_in\_bytes | the size of the current entry | every `RT_folders_` program | |
| PUB attributes() : attr\_byte | a file (`DIR_ATTR_ARCHIVE`); a folder (`DIR_ATTR_DIRECTORY`); an empty entry | every `RT_folders_` program | every cog's own entry is in `RT_folders_8cog_tests` |
| PUB error() : status | the code of the latest call, left alone by `string_for_error()`; each cog's own code | every `RT_folders_` program | each cog's own code is in `RT_folders_8cog_tests` |
| PUB string\_for\_error(status) : p\_interpretation | the driver's codes, E\_NOT\_A\_DIR and E\_NOT\_A\_FILE included, and an unknown code | `RT_folders_api_tests` | the harness uses it for every failure line |

## Behaviors the programs check

| Behavior | Program |
| --- | --- |
| Every open mode on a new and on an existing file: what happens at open, at write, and at close with and without a write; `"w"` and `"w+"` on an existing file closed with no write delete it and return SUCCESS | `RT_rmw_extended_tests` |
| `error()` holds SUCCESS or the code of that call after every call; the four accessors leave a pending code alone | `RT_error_paths_tests` |
| A handle out of range, not open, closed, or closed twice gives E\_BAD\_HANDLE and disturbs no other handle | `RT_error_paths_tests` |
| E\_DRIVE\_FULL from every route: `open()`, `write()` (and from another cog), `open_circular()`, `create_file()`, `rename()`, a close that finds no block, a flush that finds no block, an unmount whose first close fails; a `"w"` or `"a"` file over an existing file that has written blocks when `create_file()` or another handle's close takes the last block gives every block and ID back and leaves the existing file | `RT_full_flash_tests` |
| Byte, WORD and LONG writes and reads whose bytes cross the end of a head block and of a body block, after a seek into such a value, cut short by the end of the file, with "r+" over such a value and growing the file, and with "a" past a full head block | `RT_typed_boundary_tests` |
| A write past the end through "r+" and "w+" grows the file; a seek past the end is refused | `RT_rmw_extended_tests`, `RT_seek_edge_tests` |
| File sizes at the edges of the block layout (head block, head plus one body, 64 KB, 1 MB) | `RT_boundary_size_tests` |
| Names of 1 and 127 characters work; empty, NULL and 128-character names are refused by every call that takes a name | `RT_filename_tests` |
| A name is a file or a folder, never both: every call that creates a name is refused with E\_NOT\_A\_DIR or E\_NOT\_A\_FILE, counting the names of open uncommitted files, and two cogs opening a name and a name under it at once see exactly one succeed | `RT_filename_tests`, `RT_read_write_8cog_tests` |
| Block states a power cut can leave, planted raw, and the flash timeout injected at each step of a commit; `can_mount()` reports each state and changes no block, and `mount()` repairs exactly what the format page says | `RT_power_loss_tests` |
| A lifecycle write or a block program that does not take: an activation held back and sent again, a cancel refused and the block erased, a block program held back and the block written to another, and a second refusal that returns E\_FLASH\_TIMEOUT with the old file whole and the failed blocks left inactive | `RT_power_loss_tests`, `RT_bad_block_tests` (the chip's write protection of the top block, and the hook that holds writes back) |
| A block an open file will replace is not moved: the old head of a "w" file, the last block of an "a" file and the block of an "r+" handle, each named for the next allocation, are left in place and a free block is taken, and a fault at the cancel leaves the new data kept by the next `mount()` | `RT_power_loss_tests`, `RT_error_paths_tests` |
| `mount()` changes no byte of a good flash: every group of every program ends with the flash checked whole, then unmounted and mounted again, with the full-flash digest as before | every program, through `auditGroupEnd()` |
| A block damaged while mounted: each call that loads, copies or rewrites it returns E\_BAD\_BLOCK and changes nothing; planted copies of one ID, two a generation apart, two with one lifecycle and three, each with the status of `mount()` and `can_mount()` and the copy kept checked | `RT_bad_block_tests` |
| `abandon()` gives every block the handle wrote back, read from the flash as cancelled, and changes nothing else | `RT_abandon_tests` |
| A refused call changes no block (`expectNoChange()`) | `RT_error_paths_tests`, `RT_mount_handle_basics_tests`, `RT_filename_tests`, `RT_rename_delete_tests`, `RT_full_flash_tests`, `RT_single_handle_smoke_tests`, `RT_folders_cwd_tests`, `RT_folders_dirhandle_tests`, `RT_folders_api_tests`, `RT_folders_fixes_tests` and `RT_folders_8cog_tests` |
| The raw methods refuse an address outside the filesystem and send nothing to the flash | `RT_mount_handle_basics_tests` |
| Files written by v1.4 are audited against the old block format; `rename()` of one, and the trim of a circular one, keep the head valid | `RT_read_circular_compat_tests` |
| The checker finds each rule V1 to V10 and V12 at the block that breaks it and nothing else, passes a flash the driver wrote in every shape a file takes, and the FSCK's repairs leave every file's data and a clean flash unwritten | `RT_fsck_utility_tests` |
| The flash outside the file system is left as it was (V11, which the checker never reports): the CRC of the sector just below the file system is read before the run and compared at the end of every case, and the boot image's last block is read before and after a sector erase the chip ignores | `RT_full_flash_tests` (its fixed mode), `RT_fsck_utility_tests` |
| Mount state, the lock, and the handle pool across the open modes; `mount()` and `unmount()` from several cogs | `RT_mount_state_tests`, `RT_read_write_8cog_tests` |
| `rd_str()` with a buffer one and two bytes short of the string, exactly as long, 1 or 2 bytes, and a string cut off by the end of the file | `RT_rd_str_boundary_tests` |
| A driver built with `MAX_FILES_OPEN` of 1 works; one built with 0 refuses to mount | `RT_single_handle_smoke_tests` |
| A circular file written by v1.4 reads through its window | `RT_read_circular_compat_tests` |
| Timing of reads, writes, opens, seeks, mount, `can_mount()` and `format()`, in system clock ticks and µs; the flash audited after each timed step, outside the window | `RT_performance_baseline` |
| A name is a file or a folder, never both, through the folder object: `open()`, `open_circular()`, `create_file()`, `rename()`, `copyFile()` and `moveFile()` refuse a name below a file with E\_NOT\_A\_DIR and the name of a folder with E\_NOT\_A\_FILE, from the root and from a folder, counting the name an open "w" handle holds | `RT_folders_api_tests` |
| A path resolves to one stored name (`.` and empty segments dropped, `..` removing one segment); a path that names a folder where a file is needed, a null pointer, and a name over 127 characters are E\_BAD\_FILENAME; a name of exactly 127 characters works | `RT_folders_api_tests`, `RT_folders_fixes_tests`, `RT_folders_cwd_tests` |
| The current folder of each cog, its directory entry and its `error()` code are its own; two cogs that create names that clash see exactly one win, and more cogs than listing slots opening a listing together | `RT_folders_8cog_tests` |
| The listing table: a full table is E\_NO\_HANDLE, a freed slot is reused, and the listing slots and the driver's handles are counted apart | `RT_folders_dirhandle_tests`, `RT_folders_api_tests` |
| A `copyFile()` that fails leaves its destination as it was, and every route to E\_DRIVE\_FULL on a full flash is checked on the flash | `RT_folders_fixes_tests` |
| The navigation and listing calls change no block | `RT_folders_cwd_tests`, `RT_folders_dirhandle_tests` |

## What each program certifies on the flash

Each program below audits every call it makes that changes the flash, as [Regression Tests](README.md) describes, and then reads the result back through the API.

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
| `RT_power_loss_tests`, `RT_bad_block_tests` | planted states and damage are reported by `can_mount()` without a change, and repaired by `mount()` exactly as the format page says, no other block changing; a write that does not take leaves exactly the inactive or part-written blocks a failed write leaves, and the old copy active |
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

*Last Updated: 2026-12-09*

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
