# Examples

Short programs to read and run, each using the driver's or the folder object's calls in order, without a terminal or a command parser.

| Program | What it does |
| --- | --- |
| [`flash_fs_folders_example.spin2`](flash_fs_folders_example.spin2) | Builds a small folder tree, lists every folder, then renames, moves, copies and deletes files between folders, listing the tree after each change. It writes everything it does to the debug window. |

The example erases the filesystem area of the flash first, so each run starts from the same empty flash. Don't run it on a board whose files you want to keep.

## Building an example

An example uses `flash_fs.spin2` and `flash_fs_folders.spin2` from the top of the repository. Give the compiler that folder as an include path, or copy both files beside the example.

From the top of the repository, with **pnut-ts**:

```
pnut-ts -d -I . examples/flash_fs_folders_example.spin2
```

Compile it with debug enabled (`-d`), download it to the P2 Edge and open the debug window.

For the interactive demos, see the [README](../README.md).
