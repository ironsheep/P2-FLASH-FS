# examples

Short programs to read and run, each calling the folder object or the driver in order, with its output in the debug window.

| Filename | Purpose | Description |
| --- | --- | --- |
| [flash_fs_folders_example.spin2](flash_fs_folders_example.spin2) | The folder object's calls in one short program | Builds a small folder tree, lists every folder, then renames, moves, copies and deletes files between folders, listing the tree after each change. It erases the filesystem area of the flash first. |

An example uses **flash_fs.spin2** and **flash_fs_folders.spin2** from the top of the repository. From there, compile it with debug enabled and the top folder on the include path, then download and run it:

```bash
# compile with debug, finding the driver and the folder object in the top folder
pnut-ts -d -I . examples/flash_fs_folders_example.spin2
# download to the P2 Edge and run, showing its debug output
pnut-term-ts -r examples/flash_fs_folders_example.bin
```

*Last Updated: 2026-12-02*

- [Top README](../README.md) - Return to the top-level README for this repository
