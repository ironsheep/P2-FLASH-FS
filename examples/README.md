# examples

A short program that calls the folder object's methods in order and prints each result in the debug window. It is in the repository, and neither release zip holds it.

| Filename | Purpose | Description |
| --- | --- | --- |
| [flash_fs_folders_example.spin2](flash_fs_folders_example.spin2) | The folder object's calls in one short program | Builds a small folder tree, lists every folder, then renames, moves, copies and deletes files between folders, listing the tree after each change. It erases the filesystem area of the flash first. |

**WARNING:** *The example erases the filesystem area of the flash first, so every file on it is gone. Run it on a flash you can lose.*

An example uses **flash_fs.spin2** and **flash_fs_folders.spin2** from the top of the repository. From there, compile it with debug enabled and the top directory on the include path, then download and run it:

```bash
# compile with debug, finding the driver and the folder object in the top folder
pnut-ts -d -I . examples/flash_fs_folders_example.spin2
# download to the P2 Edge and run, showing its debug output
pnut-term-ts -r examples/flash_fs_folders_example.bin
```

*Last Updated: 2026-12-07*

- [Top README](../README.md) - Return to the top-level README for this repository
