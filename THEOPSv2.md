# P2-FLASH-FS - Theory of Operations

Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

This page applies to v2 and above. For earlier versions see the [v1.x Theory of Operations](THEOPSv1.md)

On this page you'll learn the theory behind our Flash FS, a filesystem for the FLASH chip on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) of a Parallax Propeller 2 [P2 or P2X8C4M64P]: block formats, life cycles, the mount process, how blocks are chosen, locking and device faults, and the rules a program uses to check a flash. The tags in square brackets, such as [M1] and [N], are anchors for cross-references.

## Table of Contents

On this Page:

- [Flash Filesystem Features](#flash-filesystem-features) - where the feature list is, and what this page explains
- [Initial build - Constants](#initial-build---constants) - what the build constants mean inside the driver
- [The idea in short](#the-idea-in-short) - why a power cut never leaves half a block
- [Concepts](#concepts) - and terminology
- [File System Block types/format](#file-system-block-types-and-formats-of-these-blocks) - what is in a block, and how blocks make a file
  - [Writing to a file](#writing-to-a-file) - how a file grows block by block
  - [Appending to an existing File](#appending-to-an-existing-file) - the two append cases
  - [Replacing records within a File](#replacing-records-within-a-file) - rewriting a block under the same ID
  - [Writing, Overwriting, Appending](#behavior-writing-overwriting-appending) - the commit chain
  - [Seeking within a File](#behavior-seeking-within-a-file-opened-for-read-readmodify-or-writemodify) - the seek pointer and the seek cache
  - [Treating a file as a circular buffer](#behavior-treating-a-file-as-a-circular-buffer) - the trim at commit
  - [Treating a file as Modifiable (replacing records within a file)](#behavior-treating-a-file-as-modifiable-replacing-records-within-a-file) - "r+" and "w+" transactions
- [Tracking Data - State of Filesystem](#tracking-data-state-of-filesystem) - the three tables built at mount
- [Tracking Data - Open Files](#tracking-data-open-files) - what each handle keeps
- [The Format Process [F]](#the-format-process-f) - how a flash is made empty
- [The Mount Process [M]](#the-mount-process-m) - scan, repair and build the tables
- [Locating a next block to allocate to a file [L]](#locating-a-next-block-to-allocate-to-a-file-l) - wear-leveling
- [Names and folders [N]](#names-and-folders-n) - a name is a file or a folder, never both, and how a new name is checked
  - [How the folder object maps onto this](#how-the-folder-object-maps-onto-this) - a path becomes one stored name
- [Locking: how cogs share the filesystem [K]](#locking-how-cogs-share-the-filesystem-k) - one hub lock, held for each call
- [Device faults [D]](#device-faults-d) - a flash write that does not finish, or does not take
- [Damaged blocks [C]](#damaged-blocks-c) - the CRC checked each time a block is loaded
- [Checking a flash [V]](#checking-a-flash-v) - the on-flash format as rules V1 to V12 that a program can check
  - [Raw access](#raw-access) - the four methods that read and write a block straight on the flash
  - [The two CRCs](#the-two-crcs) - polynomial, start value, the bytes covered and where each is stored
  - [The lifecycle inside a block's CRC](#the-lifecycle-inside-a-blocks-crc) - active, inactive and cancelled blocks
  - [The v1.4 head block](#the-v14-head-block) - the old head format beside the v2 one
  - [The length of a file](#the-length-of-a-file) - data areas, EndPtr and the data offset
  - [The classes of a block](#the-classes-of-a-block) - erased, inactive, active and cancelled, and which are free
  - [What a correct flash holds](#what-a-correct-flash-holds) - files, uncommitted forks, inactive leftovers and cut copies
  - [The rules V1 to V12](#the-rules-v1-to-v12) - each rule and the driver method that makes it true
  - [What mount() repairs](#what-mount-repairs) - which rules mount() repairs and which only a checker reports
- [Something missing?](#something-missing) - tell us what else you would like explained
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Using the API](USING.md) - open modes, where we differ from C, circular files, read-modify-write, several cogs
- [Folders](FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [Memory Sizing Guide](DOCs/MEMORY-SIZING-GUIDE.md) - what the driver and the folder object cost in hub RAM, and how to measure it
- [SPI Performance](DOCs/SPI-PERFORMANCE-ANALYSIS.md) - where the time goes in a read, a write and a mount
- [v1.x Theory of Operations](THEOPSv1.md) - the v1.x design, kept for history
- [Regression Suite Theory of Operations](RegresssionTests/THEOPS.md) - how the suite checks the flash against the format rules, and what it cannot see
- [SPI FLASH Datasheet](DOCs/W25Q128JV-210823.pdf) - the W25Q128JV flash chip

## Flash Filesystem Features

The feature list is in the [README](README.md#flash-filesystem-features). Four of its features are explained here:

- **Wear leveling**, in [Locating a next block to allocate to a file [L]](#locating-a-next-block-to-allocate-to-a-file-l)
- **Recovery after a power cut**, in [The idea in short](#the-idea-in-short) and [The Mount Process [M]](#the-mount-process-m)
- **Use from every cog**, in [Locking [K]](#locking-how-cogs-share-the-filesystem-k)
- **A name is a file or a folder, never both**, in [Names and folders [N]](#names-and-folders-n)

## Initial build - Constants

Key Constants in the file describe:

- `SPI_[CS|CK|DI|DO]` - The signal lines used for the SPI flash chip
- `FIRST_BLOCK` - The starting block to be used within the Flash chip. By default the value is chosen to leave the first 512KB for the boot loader code of the P2. (Default: $080)
- `LAST_BLOCK` - The address of the last block to be allocated to the filesystem. This effectively tells us the amount of space which is allocated to this filesystem (Default: $FFF)
- `MAX_FILES_OPEN` - a 4k buffer is allocated to each file we could have open at the same time as another. This is set to 2 so we can at least copy one file to another. The hub RAM a handle costs is in the [Memory Sizing Guide](DOCs/MEMORY-SIZING-GUIDE.md#5-impact-of-max_files_open). (Default: 2)
- `HANDLE_BASE` - the value of the first handle open() returns, 0 or 1. (Default: 0)
- `BLOCK_SIZE` - fixed at 4KB, this is the smallest erasable amount of space within the SPI FLASH chip we use. (Default $1000)

Most users will not need to adjust these values. The valid values, and what a bad value returns, are in [Configuring the driver](DEVELOP.md#step-3-configuring-the-driver).

**NOTE:** *The SPI signal lines are shared with the uSD socket on P2 Edge Modules that have a uSD socket.*

## The idea in short

A file is a chain of 4 KB blocks. Each block has an ID, a number that says which block it is and not where it sits on the flash. A block that points at the next block of its file writes that block's ID, never its address, and the driver keeps a table from ID to address that it builds at mount. A block can therefore move to another place on the flash, keep its ID, and leave every block that points at it unchanged.

A flash write can only turn 1 bits into 0 bits, and only an erase of a whole block turns them back. So the driver never changes a block in place. To change a block it:

1. writes the new copy into a free block with its life-cycle bits still erased (inactive), so the copy is not yet part of the filesystem. Its CRC is already computed for the life cycle it will have once active. The driver then reads the copy back and checks it. A copy that did not take stays inactive and free, and the driver writes it again to another block;
2. activates the copy with one more write of its first byte, which clears one life-cycle bit. That one write is the commit. The driver reads the byte back, and sends the write once more if it did not take;
3. cancels the old copy by clearing its life-cycle bits, and reads that byte back too.

A power cut can fall between any two of these, and every case is one that mount() resolves:

- **Before the activation**, the new copy is an inactive block, which is free, and the old copy is the block. The file is as it was.
- **Between the activation and the cancel**, two active blocks hold one ID, one life-cycle step apart. mount() keeps the one that is later in the life-cycle ring and cancels the other, and returns `SUCCESS`. No call of this version leaves two copies with one life cycle: damage does, and [What mount() repairs](#what-mount-repairs) says what mount() does with them.
- **In a write of several blocks**, a new file or an append, only the first block of the chain is activated last. Until then its body blocks are active but hang from a head that no file reaches. mount() cancels them as unreached and returns `E_BAD_BLOCKS_REMOVED`; the file the write was to replace is whole. A program that sees that code after a power cut has lost only the uncommitted write.

A block is never half visible: it is either not part of the filesystem (inactive, or cancelled) or whole and active. After any cut the chain of each file is whole, as it was or as it will be. The one place a cut shows in the data is "r+", where each block rewrite is a commit by itself: a record that runs across two blocks can be cut between them, with the new bytes in the first block and the old in the second.

## Concepts

**Allocated Block** - A block formatted as one of our block types, it contains a lifeCycle value meaning Active, a block ID, and contains a valid 32-bit CRC of the block.

**Free Block** - A block that is still erased, or a block that contains a lifeCycle value of **Cancelled** or **Inactive**. (Erased blocks appear to have a lifeCycle value of **Inactive**.)

**Block Address** - a zero-based address of a block within our filesystem (Default: 0 - 3,967 [$000 - $F7F]). We add to this block address the offset to the filesystem from the start of the flash chip (Default: $080) to get the physical address of the 4kB block within the flash Chip.

**Block IDs** - block IDs are logical IDs assigned to a block when it is first written, they are not physical block addresses or the like. This allows a block to exist anywhere within the filesystem space without being aware of its location or other blocks knowing its location. A block can be relocated (written to a new location and removed from the prior location) and the Block's ID will not change. Other blocks referencing a block know the referenced block only by its block ID.

**Block Pointer** - A Block pointer contains a block ID value. Blocks are assigned Block IDs when created. When a block wants to point to another block the ID of the target block (The pointed to block) is the value assigned to the block pointer.

**Block Placement** - to aid in wear leveling, all 4k block locations are randomly chosen

**Cancel a block** - Blocks in the file system have a life-cycle indication. When a block is to be freed/excluded from being part of a file, the block's life-cycle is written as %000 (3 bits of zero), which marks the block as available for use.

**Activate a block** - a block is written to the flash with its life-cycle bits still erased (%111, inactive), and its CRC is computed as if the life-cycle held the value it will have once active. Activating the block is then one more write of its first byte, which clears one life-cycle bit. A block is therefore either not on the flash at all (inactive: free), or whole and active. A power loss between the two writes leaves an inactive block that mount() treats as free.

**Commit chain** - a set of file writes that upon close(), flush() or sync() will become a new file, replace an existing file, or will replace the tail of an existing file. The blocks of the chain are written as the file grows; the first block of the chain (the head of a new or replaced file, or the fork block of an appended file) is activated last, and that one write is the commit. abandon() is the reverse: it cancels every block of the chain, activates nothing, and releases the chain's IDs, so the file is as it was at its last commit.

**Inactive copy** - the head block of a file opened with "w+" is held in the handle's buffer and has no copy on the flash until the first time it is rewritten. A copy that has been written stays inactive until close() or flush() commits the file. The block table records "no copy on the flash" for such a head with an address outside the filesystem (the value `BLOCKS`), so a rewrite of it cancels nothing.

**Flash Erase** - the Flash chip supports erasing a block at a time. A block is 4096 bytes. An erase of a block returns all bits of the block to 1 ($FF in all bytes of the block)

**Flash Write** - a flash write only changes 1 bits to 0 bits. If a bit is 0 it can not be changed until the block containing it is erased, at which point the bit becomes 1 once again.

**Life Cycle** - a 3-bit field within each of our blocks that indicates precedence of blocks having the same **block ID**.

## File System Block Types and Formats of these Blocks

The first long (4-bytes) of each block (addr $000-$003) identifies the block Id, the structure of the remaining bytes in the block, the location of the block within a chain of blocks that comprise a single file, as well as the state of the block.

The bits of this first long in the block are interpreted as follows:

| Bits | Field | Meaning |
| --- | --- | --- |
| 31..20 | EndPtr -or- NextId | 12-bit field: EndPtr is address of next free byte in block<br>NextID is Block ID of next block in chain
| 19..8 | ThisID | the Block ID [0-3967] assigned to this block
| 7..5 | LifeCycle | life-cycle state of this block
| 4..2 | Unused | these bits reserved
| 1..0 | Block Type | bit 1x = head/body, bit x1 = last/more <br>which yields: 00 = head/last, 01 = head/more, 10 = body/last, 11 = body/more

The LifeCycle 3-bit field describes the state of the block as inactive, canceled, or active. Active and Canceled LifeCycle values follow rules which are based upon the fact that 1-bits can only transition to 0 on a flash device. These rules are:

- Active block values follow the single-zero ring counter state sequence: 011..101..110..repeat
- Of two blocks with identical IDs, the valid block is the one whose state comes later in that ring. The order is a ring, not a numeric one: 011 is later than 110.
 (Which allows for make-before-break block replacement that can be recovered after unexpected power loss)
- To cancel a block the driver clears all three life-cycle bits (it writes 000). Any value with two or more zeroes reads as canceled, and the block is then free again. The driver reads the byte back after every activation and every cancel. A write that did not take is sent once more. A cancel that still has not taken erases the block, which frees it as a cancel does. An activation that still has not taken is a device fault (see [Device faults [D]](#device-faults-d)).

This is an overview of the possible values of the three bits:

| bit value | meaning | how to recognize
| --- | --- | --- |
| 111 | inactive | no zeroes
| 011/101/110 | **active** | one zero
| 001/010/100/000 | canceled | two or three zeroes

**NOTE1:** *A life cycle field transitions from Inactive/formatted (no zero bits) to Active (1 zero bit) to canceled (2 or more 0 bits).*

**NOTE2:** *When blocks are duplicated with the intent of the newer replacing the older then the active life cycle value transitions from 3 (011) -> 5 (101) -> 6 (110) -> 3 (011) -> ... forever. A rewritten or moved block takes the next value of the block it replaces; a new file's blocks start at 3 (011). There is one exception: the first block that "w" or "a" commits over a file that exists takes the next value of the old block as it was when the file was opened or last flushed. The old block is not moved while the handle holds that value (see [Locating a next block to allocate to a file [L]](#locating-a-next-block-to-allocate-to-a-file-l)), so the new copy is always one step after the block it replaces. A rewrite in "r+" or "w+" takes its value from the block loaded into the handle's buffer, and that block is held in place the same way.*

This is how we determine age of two blocks with identical Block IDs but the life-cycle bits are different. When we find these we want to finish the transaction by cancelling the older of the two blocks having these matching IDs. The ring cannot order two blocks that hold one value, or three or more blocks of one ID. [The Mount Process [M]](#the-mount-process-m) says what mount() does with them.

| newer block | older block | note
| --- | --- | --- |
| 011 (3) | 110 (6) | the ring wrapped from 6 back to 3
| 101 (5) | 011 (3) |
| 110 (6) | 101 (5) |

Blocks written to our flash filesystem are of the following formats:

| byte offset (hex) | purpose | notes |
| --- | --- | --- |
| **Head/Last block**
| 000..003 | long {EndPtr[11:0], ThisID[11:0], %vvv11100} | vvv = lifecycle, 00 = head/last
| 004..007 | long {DataOffset[11:0]} | offset to data in block (bits 11..0 of the long)
| 004..007 | long {FilenameCRC19[31:12]} | 20-bit CRC of the filename, without its terminator (bits 31..12 of the long); see [The two CRCs](#the-two-crcs)
| 008..087 | byte filename[127+1] | filename + terminator
| 088..FFB | byte data[3956] | data
| FFC..FFF | long crc32 | crc32 of 000..FFB
| **Head/More block** |
| 000..003 | long {NextID[11:0], ThisID[11:0], %vvv11101} | vvv = lifecycle, 01 = head/more
| 004..007 | long {DataOffset[11:0]} | offset to data in block (bits 11..0 of the long)
| 004..007 | long {FilenameCRC19[31:12]} | 20-bit CRC of the filename, without its terminator (bits 31..12 of the long); see [The two CRCs](#the-two-crcs)
| 008..087 | byte filename[127+1] | filename + terminator
| 088..FFB | byte data[3956] | data
| FFC..FFF | long crc32 | crc32 of 000..FFB
| **Body/Last block**
| 000..003 | long {EndPtr[11:0], ThisID[11:0], %vvv11110} | vvv = lifecycle, 10 = body/last
| 004..FFB | byte data[4088] | data
| FFC..FFF | long crc32 | crc32 of 000..FFB
| **Body/More block**
| 000..003 | long {NextID[11:0], ThisID[11:0], %vvv11111} | vvv = lifecycle, 11 = body/more
| 004..FFB | byte data[4088] | data
| FFC..FFF | long crc32 | crc32 of 000..FFB

#### A File is comprised of blocks

A file is a one-way linked list. From the block structures above, we see that the file contains control structures and data. The last block of the file always contains the End-Pointer which is the address of the next byte to be written or the value of $FFC which points to the CRC which means there is no more room to write in this block. In this condition (end pointer is $FFC) a next write to this file will first allocate a new block adding more space in which to write. The End pointer in this new last block is set to the first byte of data space in the new block. The former last block is set to point to the new last block and its type is set to body/more instead of body/last.

The file's control data also contains logical next pointers in each block except the last block. These next pointers contain the block ID of next block that is part of this file. We use block IDs instead of block addresses so the blocks containing the ID can be replaced with another block having the same ID when the file content changes but the block pointing to this ID doesn't have to change.

Here's a quick diagram of a three-block file:

```text
+-------------------------+     +-------------------------+     +-------------------------+
| Head/More block         |     | Body/More block         |     | Body/Last block         |
| ThisID = A              |     | ThisID = B              |     | ThisID = C              |
| NextID = B              |---->| NextID = C              |---->| EndPtr = next free byte |
| filename + data (3,956) |     | data (4,088 bytes)      |     | data (4,088 bytes)      |
| crc32                   |     | crc32                   |     | crc32                   |
+-------------------------+     +-------------------------+     +-------------------------+
```

**Figure 1**: A three-block file, a one-way chain of blocks linked by block ID

Basically, this image shows that the head block holds the filename and a NextID naming the second block, the middle block holds the NextID of the last block, and the last block holds an EndPtr, the address of the next free byte in it, in place of a NextID.

A file made up of these blocks can exist in one of three shapes:

| Constituency | Max size | Notes
| --- | --- | --- |
| Head/Last block | 3,956 bytes | 1 block file
| Head/More block -> Body/Last block | 8,044 bytes | 2 block file
| Head/More block -> (1 or more) Body/More block -> Body/Last block | 16,221,052 bytes | up to a 3,968-block file

**NOTE1:** *the largest file would be a 1 x **Head/More block** (3,956 bytes) -> 3,966 x **Body/More block**s (4,088 bytes ea.) -> 1x **Body/Last block** (4,088 bytes) which yields a max length of 16,221,052 bytes.*

**NOTE2:** *Given this block-type composition of our files, our flash chip using this system can contain a **maximum** of 3,968 **files** ea. 1 block, 3,956 bytes each.*

#### File open(filename, mode) Supported Modes

What each open mode does at open, at a write and at close, on a new file and on an existing file, is tabled in [What each open mode does](USING.md#what-each-open-mode-does). What the blocks do in each case is described under [Actions unique to open() mode](#actions-unique-to-open-mode). Any other mode, such as "a+", returns `E_FILE_MODE`.

#### Writing to a File

- A file starts out as a **Head/Last block** and remains so while it is <= 3,956 bytes.
- When the file gets to 3,957 bytes, the 3,956+1 byte is written to a **Body/Last block** and the **Head/Last block** is rewritten as a **Head/More block**
- When the file then gets to 3,956+4,088+1 (the 8,045th byte) is written to a new **Body/Last block** and the current **Body/Last block** is rewritten as a **Body/More block**.
- ... and so on ...

#### Appending to an existing File

When appending there are really two cases with the more normal case being the first:

- **Case #1**: In the case of appending to a longer file (a file which is 2 or more blocks) then the append consists of writing to the **Body/Last block** until we attempt to write the byte just past the end of this block. At this time we allocate a new **Body/Last block** to contain this new byte and rewrite the prior **Body/Last block** as a **Body/More block**.

The less frequent case is when we append to a file that contains less than 3,956 bytes:

- **Case #2**: In the case of a small file we write into the (**Head/Last block**) until we fill it. This growth of this file follows the sequence shown in "Writing to a File" (above.)

#### Replacing records within a File

When replacing records (regions of bytes) within a file, we seek to the location of the record and write **new record content** to replace the previous content. If our seek took us to the end of the current file, we then write the new record content at the end of the file. This is logically an append of a record to the current file.

Internally this is handled in a few steps. You seek to the location in the file. The seek locates the block containing the byte at the seek address which is then loaded into our block buffer for the file handle. The next writes then are written to this block in the handle buffer. If we attempt to write beyond the end of this block (or we seek to a location outside of this block) then the modified block is written to a free block with the same block ID and the next life-cycle value, activated, and the block it replaces is cancelled. The new block is then loaded into the buffer either where we continue the current write or are ready for the next write. A seek to a position past the end of the file is refused with `E_FILE_SEEK`, so a write never leaves a gap; a seek to the end of the file (`POSX`) is allowed, and a write there extends the file.

Replacing is different from writing or appending in that in this "extended" file mode (R+, W+) the changes are made one block at a time: a rewrite of a block is a commit by itself, and the file's chain of blocks is the same before and after it. For R+ that is true from the first write. For W+ the file as a whole is not committed until close() or flush(); see below.

When there is no free block for a rewrite, nothing is changed: the old block stays on the flash, the modified block stays in the handle's buffer, and the call that needed the rewrite (a seek, a read, a write that runs into the next block, a flush() or a close()) returns `E_DRIVE_FULL`.

#### BEHAVIOR: Writing, Overwriting, Appending

When a file is opened for sequential writing all the writes are accumulated into what we call a "commit chain". As a commit chain block fills it is written to the filesystem, but only while a second free block is left for the block that follows it; with none left the write stops with `E_DRIVE_FULL` and the full block stays in the handle's buffer. Upon close() or flush() the last block is written to the filesystem. sync() does what flush() does, for every file open for writing. Lastly, the commit chain head block is activated: that one write is the commit. If there was a prior file (we are overwriting or appending) then the commit head block will supersede the prior file's block and the prior block(s) will be deleted. If the power fails just before the head is activated, the blocks of the chain are never reached from any file, and mount() cancels them as unreached (a replaced or appended file is still there whole). If the power fails after the head is activated but before the older block is cancelled, the block will be discovered (block of same ID but with newer lifecycle) at mount and the older block will be canceled during the mount.

A close() or flush() that finds no free block for the last block writes nothing and activates nothing: the file stays as it was at its last commit (a new file is not created), and the call returns `E_DRIVE_FULL`. A flush() keeps the handle and the unwritten bytes, so a later flush() or close() can commit them once a block is free; a close() frees the handle and the bytes are lost. That close() also cancels the blocks the file wrote since its open or its last commit: the inactive copy of the chain's first block and the body blocks after it. It frees their IDs and the ID of the block in the buffer, so the flash is as it was at the open or the last commit, and the next mount() finds nothing to remove. This can happen to a file opened with "w" over an existing file, or with "a" on one. Its write leaves one free block for its last block, and another file's close() or a create_file() can take that block while the file is open. A new file cannot get there: its buffered block holds a block ID taken for it, and every other call that takes a block takes an ID with it, so a block is always left for it.

##### Actions unique to open() mode

When we **open(filename, %"W")** and **there is no prior file** (Write) then we are creating a new file. In this case there is no prior block to be replaced at close.

When we **open(filename, %"W")** and a **prior file DOES exist** (Replace) then we are also creating a new file but upon close we are replacing the prior file, deleting all the blocks associated with the prior file. The prior file is not touched at open. If nothing was written when the file is closed, there is nothing to replace it with, so the prior file is deleted (a file with no contents does not exist), close() returns `SUCCESS` and error() holds `SUCCESS`.

When we **open(filename, %"W")** or **open(filename, %"A")** with **no prior file** and close it with nothing written then no file is created: nothing was ever activated, and the block ID taken for its head is given back.

When we **open(filename, %"A")** and **there is no prior file** (Write) then we are creating a new file. In this case there is no prior block to be replaced at close.

When we **open(filename, %"A")** and a **prior file DOES exist** (Append) then we are opening the file, seeking to the end and then writing bytes beyond the end of the original file. Upon close the commit head block will be activated to replace the tail block of the original file.

When we **open(filename, %"W+")** and a **prior file DOES exist** (Replace) then we are also creating a new file, which the prior file does not affect: the prior file stays whole on the flash, and exists() and file_size() keep reporting it, until the new file is committed by close() or flush(). The head block of the new file is written with the head block ID of the prior file and its next life-cycle value, so activating it makes the new head supersede the old one in a single write. Only then is the chain of the prior file cancelled. A power loss before that write leaves the prior file (the new file's body blocks are cancelled as unreached by mount()); a power loss after it leaves the new file (mount() keeps the newer of the two heads). If the file is closed with nothing written, the prior file is deleted, as for "W".

When we **open(filename, %"R+")** the file is modified in place: nothing about the file changes at open, and each block that is modified is rewritten when the handle moves off it or at flush() and close().

#### BEHAVIOR: Seeking within a File opened for Read, Read/Modify or Write/Modify

Seeking within an existing file is supported without any control structures being recorded/or updated within the file itself. A seek pointer is maintained for the open file handle. When a seek is requested the location is stored in the handle state data and the block underlying that location is loaded into the handle's buffer. When a read follows the seek the seek pointer is updated with the length of the data read.

Each handle also keeps a small seek cache: the ID of the block its last seek (or size count) found, and that block's file offset. The next seek walks the chain on from the cached block when the target is at or beyond it, instead of from the head of the file. A block keeps its ID when it moves, so the cache names the block by ID; it is emptied whenever the chain can lose a block or change its head (open, close, a flush that commits, mount).

In "r+" and "w+" mode the bytes written past the end of the file and not yet flushed are part of the file, and a seek can reach them. Seeking to the end of an empty file gives position 0. A seek relative to the current position counts from the true file offset of the handle.

A handle opened with "w" or "a" does not seek: those modes write at the end only.

#### BEHAVIOR: Treating a file as a Circular Buffer

Maintaining an existing file in a circular fashion is supported without any control structures being recorded/or updated within the file itself. Two new open methods provide the functionality. When **opening for append** or **opening for read** you will **specify the max length of the file** (logically, when you want it to wrap.) We accomplish the wrap by always appending to the end of the file and removing the head block keeping the file at your desired fixed length. Here is that in slightly more detail.

##### File open_circular(filename, mode, max\_file\_length) supported Modes

| Open_circular() Mode | supports seek() | description |
| --- | --- | ---|
| <pre>read [%"r", %"R"] limit</pre> | YES | Read from an **existing file**, from its first byte. A circular file is trimmed to **max\_file\_length** each time it is committed, so its first byte is the oldest byte kept. For a file written by v1.4 (an old-format head block) that is longer than max\_file\_length, the first byte read is exactly max\_file\_length from the end of the file. |
| <pre>append [%"a", %"A"] limit </pre>  | no | Write to an **existing file**, extending the existing file. If the file didn't exist it will be created, upon close() or flush() if the file exceeds limit then the file will be froncated (truncated from the front) leaving limit bytes, from the tail of the file, active |

Under the covers this circular behavior affects reads and writes. When **opened for read as circular** the first data returned is from the front of the file. The trim at each commit (below) has already removed what lies before the front of your circular buffer. A v1.4 file was not trimmed this way: when one is longer than the limit, the first data returned is at the (file length - max size) offset, and seek positions count from there.

When the file is **opened for write as circular** after the writes are completed and the file is being closed or flushed then the entire write commit chain is written to flash. After this file is complete on flash then the file is froncated (Front Truncated) removing any/all leading blocks leaving enough blocks to contain the **max\_file\_length** bytes at the tail of the file blocks. If any blocks are removed during Froncation this means the file head block effectively moves to be the new leading block of the file blocks not removed during this Froncate process. A trimmed file's size, as file_size() and file_size_for_handle() report it, is the length that can be read from it: the bytes the trim dropped from the first kept block are not counted.

The trim needs a free block. A flush() whose trim finds none leaves the file committed and whole over its limit and returns `E_DRIVE_FULL`; the handle remembers that the trim is owed, and the close() that follows retries it even when nothing more was written.

A circular file written by v1.4 (whose head block records no data offset) is read with open_circular() through a window that starts at the first byte the limit keeps. Seek positions and file_size_for_handle() for such a handle count from the start of that window.

#### BEHAVIOR: Treating a file as Modifiable (replacing records within a file)

File content modification is supported if a file is opened in the Extended Read (R+) or Extended Write (W+) mode.

In this mode, we think of the file as containing records. Open the file, seek to a location, read the existing record, make a change in it, then seek back to the record location and write the newly modified record. We can do this anywhere within the existing file or we can append records to the file.

In the case of the **Write Extended** (W+) mode we must first append records then we can seek within the records written, replacing records as we need. The file is new: it does not exist for exists(), file_size() or any other call until close() or flush() commits it, and an existing file of the same name is left whole until then.

There are really only two underlying forms of transactions when handling extended file writes.

- **Case #1**: the record being replaced fits entirely within a block. In this case when we close(), flush(), or seek to another location away from this block the current modified block buffer contents are written to a new block with the same block ID, but the next LifeCycle value of the block it is replacing. After the block is written and activated, the prior block is cancelled.

- **Case #2**: The record being replaced overflows from the current block into the next block. In this case, as we run off the end of the current buffer we have to write the first part of the record by replacing the block containing it. The current modified block buffer contents are written to a new block with the same block ID, but the next LifeCycle value of the block it is replacing. After the block is written and activated, the prior block is cancelled. Then we resume the record write by loading the next block and continuing to write the remainder of the record into the buffer containing this next block. Lastly, when we close(), flush(), or seek to another location away from this block the current modified block buffer contents are written to a new block with the same block ID and the next LifeCycle value of the block it is replacing. After the block is written and activated, the prior block is cancelled.

A write at or past the end of the file extends it, as C's `r+` does, in both modes. Within the last block the end pointer moves with the write. When the last block is full, a new last block holding the next byte is written and activated first, and only then is the full block rewritten with a link to it, so the chain on the flash is whole at every step. That needs one free block ID and two free blocks; without them the write stops with `E_DRIVE_FULL` and nothing more changes. A "w+" file has one difference in how its first block is handled: while the file is uncommitted, the head block is rewritten as an **inactive copy** (see Concepts), because activating it is what makes the file exist. close() or flush() writes the modified body block, then activates the head, and cancels the chain of any file it replaces. When close() finds no free block to commit a new "w+" file, it cancels the inactive head copy and the body blocks it links to, and frees their IDs, so the next mount() finds nothing to remove. After a flash fault they are left as a power loss would leave them. A flush() that cannot commit keeps them, so a later flush() or close() can commit once a block is free.

## Tracking Data (State of Filesystem)

When the filesystem is first mounted the following 3 tables are zeroed and then populated by mount() as it scans all the blocks in the space allocated to the filesystem. The tables are:

### Table IDtoBlocks: ID to Block translation

This table is initialized to zeros and filled-in when mount() is called. This table is indexed by blockID and returns a blockAddress (The block containing that ID is found at filesystem location blockAddress.)

**Physically** this table is a contiguous allocation of WORDs. Its size is calculated so that it can contain a 12-bit variable for each block allocated to the filesystem which is then rounded up to nearest WORD boundary.

```spin2
CON     ID_TO_BLOCKS_SZ     = (BLOCKS * 12 + 15) / 16
DAT     IDToBlocks  WORD    0[ID_TO_BLOCKS_SZ]  ' ID-to-block translation table
        IDToBlock   LONG    0                   '(field pointer)
```

A block ID that has no copy of its block on the flash yet (the head of a new "w+" file, see Concepts) holds the value `BLOCKS`, an address one past the last block of the filesystem.

**Logically** this table is treated as a contiguous array of 12-bit variables indexed by blockID.
Each 12-bit variable contains the 12-bit block-address to be associated with the index value for that location. We accomplish this logical behavior by creating a "field pointer" indicating that it points to a 12-bit value within the contiguous allocation of WORDs:

```spin2
    IDToBlock  := ^@IDToBlocks.[11..0]
```

**Access**: To get a blockAddress from this table, we use:

```spin2
    blockAddress := field[IDToBlock][blockID]
```

This is the way we treat this table as a contiguous allocation of 12-bit variables.

### Table IDValids: ID Valid Flags

This table is initialized to zeros and filled-in when mount() is called. This table is indexed by blockID and returns a [0,1] where 1 means the blockID is in use.

**Physically** this table is a contiguous allocation of BYTEs which consists of 1 byte for every 8 valid block IDs, 1 bit per block ID. Its size is calculated so that it can contain a 1-bit variable for each block allocated to the filesystem which is then rounded up to nearest BYTE boundary.

```spin2
CON     FLAGS_SIZE          = (BLOCKS * 1 + 7) / 8
DAT     IDValids  BYTE    0[FLAGS_SIZE]    'ID-valid flags
        IDValid   LONG    0                '(field pointer)
```

**Logically** this table is treated as a contiguous array of 1-bit variables indexed by blockID.
Each 1-bit variable contains a [0,1] where 1 means the blockID is in use. We accomplish this logical behavior by creating a "field pointer" indicating that it points to a 1-bit value within the contiguous allocation of BYTEs:

```spin2
    IDValid    := ^@IDValids.[0]
```

**Access**: To determine if a blockID is valid using this table, we use:

```spin2
    if field[IDValid][blockID]    ' is blockID valid?
```

This is the way we treat this table as a contiguous allocation of 1-bit variables.

### Table BlockStates: Block States

This table is initialized to zeros and filled-in when mount() is called. This table is indexed by blockAddress (offset into the filesystem) and returns a blockState enum value [`B_FREE`, `B_TEMP`, `B_HEAD`, `B_BODY`]. `B_TEMP` is a block that is in use but not part of an active file: one a writer has taken and not yet activated, or an active block no file reaches. `B_HEAD` and `B_BODY` are the head block of a file and any later block of it.

**Physically** this table is a contiguous allocation of BYTEs which consists of 1 byte for every 4 valid block address, 2 bits per block address. Its size is calculated so that it can contain a 2-bit variable for each block allocated to the filesystem which is then rounded up to nearest BYTE boundary.

```spin2
CON     STATES_SIZE         = (BLOCKS * 2 + 7) / 8
DAT     BlockStates BYTE    0[STATES_SIZE]   'block states
        BlockState  LONG    0                '(field pointer)
```

**Logically** this table is treated as a contiguous array of 2-bit variables indexed by blockAddress (**NOTE:** this is NOT blockID).
Each 2-bit variable contains a block state enum value [`B_FREE`, `B_TEMP`, `B_HEAD`, `B_BODY`].
We accomplish this logical behavior by creating a "field pointer" indicating that it points to a 2-bit value within the contiguous allocation of BYTEs:

```spin2
    BlockState := ^@BlockStates.[1..0]
```

**Access**: To determine the state of a block at blockAddress using this table, we use:

```spin2
    blockState := field[BlockState][blockAddress]
```

This is the way we treat this table as a contiguous allocation of 2-bit variables.

## Tracking Data (Open Files)

For each open file (handle) the driver maintains the following information:

| Name |Allocation | Purpose | Notes
| --- | --- | --- | --- |
| | **File State tracking**
| hStatus | BYTE    0[MAX\_FILES_OPEN] | handle: open mode bits, a combination of H\_READ, H\_WRITE, H\_FORK and H\_MODIFY (0 is not in use)| 1 byte
| hHeadBlockID | WORD    NOT\_VALID[MAX\_FILES_OPEN] | handle: first blockID of file chain | 2 bytes
| hEndPtr | WORD    0[MAX\_FILES_OPEN] | handle: pointer to next write byte in block (or $FFC if block full) | 2 bytes
| hFilename | BYTE    0[MAX\_FILES_OPEN * FILENAME\_SIZE] | handle: 127+1 byte buffer for filename | 128 bytes
| hBlockBuff | BYTE    0[MAX\_FILES_OPEN * BLOCK\_SIZE] | handle: 4KB buffer for file data | <pre>4096 bytes</pre>
| hModified | BYTE    0[MAX\_FILES_OPEN] | T/F where T means the buffer has been modified and needs to be written to flash | 1 byte
| | **Commit-chain tracking**
| hChainBlockID | WORD    0[MAX\_FILES_OPEN] | handle: first blockID of commit chain | 2 bytes
| hChainBlockAddr | WORD    0[MAX\_FILES_OPEN] | handle: first block_address of commit chain | 2 bytes
| hChainLifeCycle | BYTE    0[MAX\_FILES_OPEN] | handle: first block lifecycle (cycle value for replacement first block of commit chain) | 1 byte
| hHeadPending | BYTE    0[MAX\_FILES_OPEN] | handle: T while the head block of a "w+" file is not yet active on the flash | 1 byte
| hReplacedID | LONG    NOT\_VALID[MAX\_FILES_OPEN] | handle: head block ID of the existing file this handle replaces at close, or NOT\_VALID | 4 bytes
| | **Special Mode tracking**<br>**(Seeking, Circular files)**
| hSeekPtr | LONG    NOT\_ENABLED[MAX\_FILES_OPEN] | handle: seek address within active block | 4 bytes
| hSeekFileOffset | LONG    0[MAX\_FILES_OPEN] | handle: logical seek address within entire file | 4 bytes
| hCircularLength | LONG    0[MAX\_FILES_OPEN] | handle: circular buffer length in bytes | 4 bytes
| hTrimPending | BYTE    0[MAX\_FILES_OPEN] | handle: T while a committed circular file is over its limit because its trim found no free block | 1 byte
| hWindowStart | LONG    0[MAX\_FILES_OPEN] | handle: file offset of the first byte of an old-format circular read, 0 for every other handle | 4 bytes
| hCacheBlockID | WORD    NO\_CACHED\_BLOCK[MAX\_FILES_OPEN] | handle: seek cache, the ID of the block the last locate found | 2 bytes
| hCacheStart | LONG    0[MAX\_FILES_OPEN] | handle: seek cache, the file offset of that block's first data byte position (negative for a head block with a data offset) | 4 bytes
| hCacheOldFmt | BYTE    0[MAX\_FILES_OPEN] | handle: seek cache, T when the file's head block is old format | 1 byte
| | | | **Total per handle: see the [Memory Sizing Guide](DOCs/MEMORY-SIZING-GUIDE.md#per-handle-cost)**

## The Format Process [F]

Formatting the Flash is a simple process. The first byte of every block allocated to the flash filesystem is read and if the lifecycle bits indicate the block is active [%011, %101, or %110] then the block is "canceled." That is the lifecycle bits are set to %000 and the byte is written to flash. Once this is complete all blocks will be seen as not in use when the mount occurs. format() then mounts the filesystem, and holds the lock from before the first block is cancelled until that mount is done, so another cog's call finds either `E_NOT_MOUNTED` or the formatted filesystem fully mounted. Every handle is freed, so a file that was open is abandoned.

## The Mount Process [M]

Upon Mount the entire flash space is scanned for well-formed blocks and work is completed if found incomplete. All files are located. Lastly any badly formed blocks/block chains are freed. In this last case an error code is returned from mount. Here's a bit more detail. Mount makes three passes over the blocks, and reads each active block whole only once, in the first:

### [M1] Initial scan

The first step in the mount process reads the first byte of every block. A block whose lifecycle is active is then read whole (4,096 bytes) and checked:

- its 32-bit CRC must match, and
- its ThisID, its NextID (when it has one), its EndPtr (when it is a last block) and, for a head block, its data offset must all lie in range: an ID is 0..3,967, an EndPtr lies in the data area of its block, and a data offset leaves the EndPtr at or past the data it skips.

A block that fails either check is "canceled" and stays free, which also keeps later mounts from checking its CRC again. A CRC can match a block whose fields no block this driver writes would hold, so the range check is what keeps a damaged block's IDs from indexing past the tables.

For a good block, the block is marked `B_HEAD` when it is a head block and `B_TEMP` when it is a body block, and its ID is marked in use. If the ID is already in use by another good block, there is a duplicate. mount() takes the copies in address order: the first is kept, and a later copy replaces it only when the lifecycle ring names the later copy newer. Every copy not kept is "canceled".

The case a power failure leaves is two copies one life-cycle step apart: the failure came after the block with the higher priority was activated but before the block with the lower priority could be canceled. mount() keeps the newer and cancels the older, and that is the whole of the repair. No call of this version leaves any other state of duplicates. Two copies with one lifecycle value, or three or more copies of one ID, are what damage leaves (or a flash an earlier version wrote), and the ring cannot order them: which copy is kept is decided by the addresses, so the copy that is cancelled may be the one that held the newer data. mount() reports them for that reason (see [M3](#m3-cancelling-bad-blocks-and-blocks-no-file-reaches)).

This step in the mount process effectively finishes the work that didn't complete due to a power failure.

### [M2] Locating complete files and canceling incomplete

This next step uses the product of the first step. The first step left indications of which blocks are valid within the entire space allocated to the flash filesystem, and it marked every head block `B_HEAD`, so no block is read again to find them. This step then iterates over the `B_HEAD` blocks and walks each file chain from its head, marking the blocks it reaches `B_HEAD` or `B_BODY`.

A chain is broken, and the file removed, when it names a NextID that is not a block ID, names an ID no good block holds, reaches a head block, or runs longer than the number of blocks. A broken chain is walked again to return the blocks it reached to `B_TEMP`.

The end product of this search is that all file locations are now known in addition to which blocks belong to files. We also know if any blocks are somehow active but no longer belong to any files.

### [M3] Cancelling bad blocks and blocks no file reaches

The final pass clears the blocks still marked `B_TEMP`, the active blocks no file reaches, by canceling each of them, which marks each as free. The body blocks written for a file whose head was never activated are such blocks.

mount() returns `E_BAD_BLOCKS_REMOVED` when it cancelled any block of these four kinds:

- a block whose CRC did not match, which is a block that aged or was damaged,
- a block with an out-of-range field,
- a copy of a block ID that the lifecycle ring cannot order against another copy: two copies with one lifecycle value, or a third or later copy of an ID. One copy is kept as [M1](#m1-initial-scan) says, and the others are cancelled, and
- a block no file reaches. Aging can leave one, and so can a power cut in the middle of a write: the write's body blocks are on the flash, and its head was never activated. A power cut that leaves such blocks is a normal case, and the file the write was to replace is whole.

The code says that mount() cancelled blocks, and `string_for_error()` gives one text for all four kinds: "E_BAD_BLOCKS_REMOVED: Block bit failure detected, bad blocks removed". The first three kinds can remove data or a file, and an unreached block removes none, so an application reads the code to tell when files may have been lost. Two copies one life-cycle step apart, which a power loss during a block move leaves, are resolved with no status: mount() returns `SUCCESS`. The [Utilities](UTILITIES.md) page shows how to see what a flash holds after the code.

can_mount() makes the same reads and the same checks without changing any block. It answers `TRUE` when mount() would change no block, and `FALSE` with `E_BAD_BLOCKS_REMOVED` for a bad block, copies the ring cannot order, or an unreached block. Two copies one life-cycle step apart give `FALSE` with error() `SUCCESS`: a mount would resolve them. A filesystem that is already mounted would not change, so can_mount() answers `TRUE`. When the check cannot be made, can_mount() answers `FALSE` and error() holds the reason: `E_NO_HANDLE` or `E_BAD_HANDLE` for a driver built with a `MAX_FILES_OPEN` below 1 or a `HANDLE_BASE` other than 0 or 1 (even when mounted), `E_NO_LOCK_AVAIL` when no hub lock was free, and `E_FLASH_TIMEOUT` when the chip was still busy.

A mount builds the tables from the flash and frees every handle. A filesystem that is already mounted is left as it is: mount() returns `SUCCESS` and the open files stay open.

## Locating a next block to allocate to a file [L]

Our wear leveling is accomplished by two mechanisms:

1. The first is by how we choose a block to be allocated. We randomly pick a block from within the entire flash filesystem space, skipping blocks that are `B_TEMP` (taken by a writer and not yet activated, so never moved) and blocks an open file has pinned (see below). The pick is made first; the free blocks are counted only as far as the pick needs.
2. The 2nd mechanism then ensures the leveling. A block whose content never changes, a file written once, would otherwise never see an erase while the free blocks around it wore out. Because the random pick can land on such a block, its content moves and the new content takes its place. Once the new location is randomly determined then if the block is already in use (`B_HEAD` or `B_BODY`) we relocate the contents of this block to another randomly picked open location and continue to place our new content in this first random location. The copy takes the next life-cycle value. It is read back and checked before it is activated, and a copy that did not take is left free and written to another free block instead. The copy is then activated at once, so it supersedes the original, and then the original is cancelled: a power loss between the two leaves a duplicate ID that mount() resolves. The block to be moved is read whole and its CRC checked first. A block that fails is never copied: it stays where it is, the free block chosen for its copy takes the new content instead, and the next mount() removes the file that holds it (see [Damaged blocks [C]](#damaged-blocks-c)).

**Pinned blocks.** A handle opened with "w" or "a" on a file that exists holds the life-cycle value its commit will give the first block of its chain: the next value of the block the commit replaces. A handle opened with "r+" or "w+" holds the same for the block in its buffer, which its next rewrite replaces. A move of such a block would give its copy that value too, and two active copies with one value cannot be ordered. So the pick passes over a block a handle holds in this way, as it passes over a `B_TEMP` block. The pin of a "w" or "a" handle ends once its commit has activated the new copy and cancelled the old one, and that of an "r+" or "w+" handle ends when its buffer holds another block. A free block is never pinned, and a move needs a free block, so a pin refuses no allocation that could be made without it.

A block that is picked and is free is taken at once when no spare block is asked for. A block written when a next block must follow it asks for one spare free block, so the block after it can be written. The spare is not held for the handle: another call can take it first, and the close() of a file whose last block then finds none is described under sequential writing. When too few blocks are free the result is `E_DRIVE_FULL` and no table and no block is changed.

## Names and folders [N]

The flash holds files only, in one flat set of names. A `/` in a name makes a folder of the characters before it, and a folder exists while a file lies under it. The driver keeps one rule for every caller, whether a program calls the driver itself or the folder object: a name is a file or a folder, never both.

**The two collisions.** A name that a call is about to create is refused when it collides with a file:

| Error | The collision | Example |
| --- | --- | --- |
| `E_NOT_A_DIR` (-22) | A folder of the new name is a file: the part of the name before one of its `/` is the name of a file | the file `a` exists, and the new name is `a/b` |
| `E_NOT_A_FILE` (-23) | The new name is a folder: a file's name is the new name, a `/` and a character other than `/` | the file `a/b` exists, and the new name is `a` |

**The calls that check.** Only a call that creates a name is checked: open() in mode "w", "a" or "w+" of a name no file has, open_circular() in mode "a" of a name no file has, create_file(), and rename() for its new name. In a rename the old file's name counts, so renaming `a` to `a/b` is `E_NOT_A_DIR`. Opening a file that exists, reading, and delete() create no name and are not checked. The files already on the flash are never checked or changed, so a flash written by an earlier version stays readable whatever its names.

**The files that count.** The rule is tested against every head block on the flash and against the name of every open handle. A new file's name reaches the flash only when its first commit activates its head block, so until then its handle is the only record of the name. Testing the handles stops two writers, on one cog or on two, from creating `a` and `a/b` at the same time. The call holds the lock from the check to the create (see [Locking](#locking-how-cogs-share-the-filesystem-k)), so no other cog's call runs between them.

**One pass over the flash.** A call that creates a name already looks the name up, to learn whether a file of it exists. The lookup reads the first two longs of each head block: the control long and the filename CRC word. Only a head block whose CRC word matches the name (the CRC19 above, or the CRC32 an earlier version wrote) is read for its whole filename. When the call can create the name, the same read of each head block goes on into its filename, as far as the name's length, a `/` and one more character. Those bytes decide both collisions, so the rule adds no second scan of the flash. The names of the open handles are then compared in hub RAM. The time this adds to opening a new name, with 1, 50 and 100 files on the flash, is tabled in [Opening a new name](DOCs/SPI-PERFORMANCE-ANALYSIS.md#opening-a-new-name).

### How the folder object maps onto this

The folder object, **flash_fs_folders.spin2** (see [Folders](FOLDERS.md)), adds nothing to the format. It resolves every path it is given to one flat stored name, from the root and with no `.`, `..`, doubled `/` or trailing `/`, and calls the driver with that name. The rules are in [Paths](FOLDERS.md#paths). With the current folder `logs`:

| Path given | Stored name the driver gets |
| --- | --- |
| `today.txt` | `logs/today.txt` |
| `../today.txt` | `today.txt` |
| `./a//b.txt` | `logs/a/b.txt` |

What follows from a flash that holds files only:

- **The current folder is in the object's RAM**, one for each cog. Nothing on the flash records it.
- **There is no folder record.** A folder exists while a file lies under it, so there is no `mkdir` and no empty folder, and a folder is gone with its last file. See [Folders](FOLDERS.md#folders).
- **The driver takes a name as stored.** It gives `.` and `..` no meaning and has no current folder. It checks that a name is 1 to 127 characters, and it reads a `/` as the edge of a folder, which is what the rule above tests. A program that calls the driver with `logs/today.txt` and one that calls the object with `today.txt` from the folder `logs` reach the same file.

## Locking: how cogs share the filesystem [K]

Every public method that reads or changes the filesystem holds one hub lock for the whole call: it takes the lock, checks that the filesystem is still mounted (another cog's unmount() may have run while this one waited), does its work, and releases the lock. A call therefore runs from start to finish before any other cog's call starts. [Multi-cog use](USING.md#multi-cog-use) states what that means for a program.

- **Taking the lock.** A cog spins on LOCKTRY until it gets the lock. The driver keeps no queue and makes no claim about which waiting cog gets the lock next: that is up to the hub. A cog could in principle wait through many other cogs' calls.
- **Creating the lock.** The first mount(), format() or can_mount() of the run finds no lock, and the cogs that call at about the same time hold an election: each cog writes its system counter into its slot, waits 10 ms for other cogs to arrive, and the cog with the lowest count (the lower cog ID on a tie) asks the hub for a lock with LOCKNEW. The others wait until the lock exists. If the hub has no free lock, every cog in the election returns `E_NO_LOCK_AVAIL` and the next call elects again.
- **Keeping the lock.** The lock is kept from the first mount() until reset or power-off. unmount() does not return it. The driver launches no cog and has no stop call, so there is no later point at which to return it, and it uses exactly one of the hub's 16 locks.
- **The folder object's lock.** A program that lists folders with the folder object uses one more hub lock, which guards the object's listing table. The first `openDirectory()` creates it, and it is kept like the driver's. [Using several cogs](FOLDERS.md#using-several-cogs) has the rules for both locks.
- **Checks before the lock.** Every call that needs a mounted filesystem tests that before it takes the lock, and a call that takes a filename tests the name there too, so such a failing call returns at once. The handle and the count of `read()`, `write()` and the typed `rd_`/`wr_` calls are tested once the lock is held. Each of these calls tests the mount again once it holds the lock.
- **Per-cog results.** error() is kept for each cog, so one cog's failed call never changes what another cog reads from error().

The tables, the handle arrays and the block buffers are in DAT, shared by every cog. A handle belongs to the program: any cog can use a handle another cog opened, and the lock serializes the calls.

## Device faults [D]

A flash erase or program that the chip does not finish within the bound (1 second, set against the datasheet's 400 ms maximum for a 4 KB erase and 3 ms for a page program) is a device fault, and so is one that it finishes without taking, as is a request to program a block outside the filesystem. The chip reports no failure of a program, so the driver reads back what it wrote and checks it:

- **A lifecycle write**, an activation or a cancel, is read back, and one that did not take is sent once more. An activation that still has not taken is a device fault, with the old copy still active, so the file is whole. A cancel that still has not taken erases the block, and is a device fault only if the block does not then read as erased.
- **A block**, the 4,096 bytes of a new copy, is read back whole and checked against its CRC before it is activated. A block that did not take is left inactive and free, never activated, and the driver writes the block again to another free block. A second block that does not take, or no other free block, is a device fault, and the call returns `E_FLASH_TIMEOUT`, not `E_DRIVE_FULL`: the call had a block and the chip failed it.

The call that finds a device fault returns `E_FLASH_TIMEOUT`, for a write that did not finish and for one that did not take alike. `string_for_error()` gives one text for both: "E_FLASH_TIMEOUT: Flash chip did not finish an erase or program in time, filesystem unmounted". The filesystem is left unmounted: every handle is freed with no commit, and every later call returns `E_NOT_MOUNTED` until mount() or format() is called. Nothing already written is undone, so the flash is as a power loss at that step would leave it, and the next mount() recovers it: it keeps the older or the newer of two copies, and cancels blocks no file reaches. Data a handle held that had not been written to the flash is lost, in every open file. mount() waits for the chip to finish any erase or program a failed wait left running before it reads a block.

## Damaged blocks [C]

Every block carries a CRC32 of its first 4,092 bytes. mount() checks it on every active block and cancels a block that fails, as [[M1]](#m1-initial-scan) describes. A block can also go bad after the mount, and a block rewritten from a damaged copy would be given a fresh CRC that matches, so the damage could never be found again. The driver therefore checks the CRC each time a call loads a whole block of a file from the flash:

- a read, a seek, `open()` for reading, appending or "r+", a rewrite in "r+" or "w+", the commit of a "w+" file, rename() and the trim of a circular file each return `E_BAD_BLOCK` (-24) when the block fails, and change nothing on the flash. A read handle stays open at the position before the bad block, and a seek leaves the position where it was;
- the wear-leveling move leaves a failing block where it is, as described under [[L]](#locating-a-next-block-to-allocate-to-a-file-l).

A damaged block is never copied or rewritten, so it stays detectable: the next mount() cancels it, removes the file that holds it, and returns `E_BAD_BLOCKS_REMOVED`. A call that reads only part of a block (a name lookup, a file size, a listing) does not check the CRC.

## Checking a flash [V]

The on-flash format is a set of rules, V1 to V12, that a program can check on a flash it reads raw. The number of a rule is the code a checker reports when a block breaks it. The rules come from what the driver writes, call by call. [What mount() repairs](#what-mount-repairs) shows which of them `mount()` repairs.

`BLOCKS` below is the number of blocks in the filesystem, `LAST_BLOCK - FIRST_BLOCK + 1` (3,968 by default). A block address runs from 0 to `BLOCKS - 1`, and the block starts at byte `(FIRST_BLOCK + address) x 4096` of the flash chip. Every long is stored low byte first, as the P2 holds it in hub RAM, so bits 7..5 of a block's first long are bits 7..5 of its first byte.

### Raw access

A checker needs the blocks as the chip holds them, so the driver can compile in four methods that read and write a block straight on the flash. They are built only when the symbol `FLASH_FS_INCLUDE_TEST` is defined (`pnut-ts -D FLASH_FS_INCLUDE_TEST`, or `-DFLASH_FS_INCLUDE_TEST` for FlexSpin). A driver built without the symbol has none of them, and is the image that ships. The driver never calls them.

| Method | What it does |
| --- | --- |
| `raw_read_block(block_address)` | returns the address of a 4 KB buffer holding the block as the chip holds it |
| `raw_read_longs(block_address, offset, p_dest, count)` | reads `count` longs of one block, from a byte offset, into your RAM |
| `raw_write_block(block_address, p_image)` | erases the block and programs the 4,096 bytes at `p_image`, exactly: no lifecycle and no CRC is added, so the caller builds both from the rules below |
| `raw_clear_bits(block_address, offset, mask)` | clears the bits of `mask` in one byte of a block (a flash program can only clear bits) |

Each takes a block address in the filesystem, 0 to `BLOCKS - 1`, and refuses any other before a command reaches the chip, so no raw call can touch the boot image. They work whether or not the filesystem is mounted, and they update none of the driver's tables: the two that write are for use while the filesystem is not mounted, and the next `can_mount()` or `mount()` reads what they left. The audit and the FSCK in [Utilities](UTILITIES.md) are built on them.

### The two CRCs

Both CRCs are computed with the Spin2 `GETCRC(address, polynomial, count)`. Its CRC register starts at all ones across the polynomial's width and shifts right at each step: the reflected form. The driver passes each polynomial bit-reversed with `REV`, so the value `GETCRC` receives is the reflected polynomial. What `GETCRC` returns is stored as it is: there is no final inversion, and `GETCRC` of zero bytes returns the start value.

| | Block CRC | Filename CRC |
| --- | --- | --- |
| Driver method | `block_crc()` | `filename_crc()` |
| Call | `GETCRC(p, $AD0424F3 REV 31, BLOCK_SIZE - 4)` | `GETCRC(p, $B5827 REV 19, strsize(p))` |
| Polynomial as `GETCRC` receives it | `$CF2420B5` | `$E41AD` |
| Width and start value | 32 bits, `$FFFF_FFFF` | 20 bits, `$F_FFFF` |
| Bytes covered | `$000..$FFB`: the whole block but its CRC, with the lifecycle bits set as the next section says | the filename's characters, **without** its zero terminator |
| Where it is stored | the long at `$FFC` | bits 31..12 of the long at `$004` of a head block |

The driver's comments call the filename CRC "CRC19", but it is 20 bits wide. A head block written by v1.4 holds a different filename CRC: the block CRC's polynomial over the filename **and** its terminator, `GETCRC(p, $AD0424F3 REV 31, strsize(p) + 1)` (`filename_crc32()`), filling the whole long at `$004`.

**NOTE:** *A checker that runs on the P2 calls `GETCRC` with these arguments and gets the driver's values. The order in which `GETCRC` takes the bits of each byte is not stated here, so a checker that runs on another machine must first be shown to match `GETCRC`.*

### The lifecycle inside a block's CRC

The CRC covers the first byte, so it covers the lifecycle bits, and those bits change after the CRC is stored. `flash_program_block()` puts the lifecycle the block is to take into bits 7..5, computes the CRC, and then programs the block with those bits at %111, inactive. `flash_activate_block()` later clears one bit, which leaves exactly the lifecycle the CRC was computed with. To check a block's CRC, set bits 7..5 of a copy of its first byte to:

| The block reads | Lifecycle to compute its CRC with |
| --- | --- |
| Active (011, 101 or 110) | the lifecycle as read |
| Inactive (111) | the lifecycle it was programmed for, which the flash does not hold: try 011, 101 and 110. The block is whole when one of them matches |
| Cancelled (000, 001, 010 or 100) | the lifecycle it had, which the cancel removed. A cancelled block is free, and nothing in it is checked |

An inactive block was programmed for 011 when it is the first block of a new file (the head copy of a "w+" file is one) or a new body block. It was programmed for the next lifecycle of the block it replaces when it is the copy made by a rewrite, a block move, a rename or a trim, the first block that "w" or "a" writes over a file that exists, or the head that the commit of a "w+" file writes over a file that exists. Nothing in the block says which, so a checker tries all three. mount() never checks the CRC of an inactive block.

### The v1.4 head block

The body blocks of v1.4 and v2 are the same. Their head blocks differ in the long at `$004` and in the filler after the name:

| byte offset (hex) | v2 head block | v1.4 head block |
| --- | --- | --- |
| 000..003 | {EndPtr or NextID, ThisID, %vvv111tt} | the same |
| 004..007 | bits 31..12: filename CRC (20 bits)<br>bits 11..0: data offset | the 32-bit filename CRC of the name and its terminator; there is no data offset |
| 008..087 | filename, its zero terminator, then $E5 to the end | filename, its zero terminator, then $FF to the end |
| 088..FFB | data; the first data-offset bytes are not part of the file | data, all of it part of the file |
| FFC..FFF | block CRC | block CRC |

A head block is v1.4 when its long at `$004` equals the 32-bit filename CRC of its name; otherwise it is v2. This is the test the driver makes in `find_name()`, `head_data_start()` and `block_fields_in_range()`. The name is the bytes from `$008` up to the first zero byte. A head with no zero byte in `$008..$087` has no name: it is not v1.4, its data offset is read as in a v2 head, and it breaks V10. The filler after the name is not part of the name, and a checker does not read it. The v1.4 driver also made a head block out of a body block when it trimmed a circular file, and it wrote that head in the same v1.4 format.

rename() writes the new head in the v2 format. A head that was v1.4 comes out with the filename CRC of the new name and a data offset of 0, since the long at `$004` of a v1.4 head holds no data offset. A v2 head keeps the data offset it had, so a trimmed circular file is still trimmed after a rename.

### The length of a file

A file's bytes are the data of its chain, in chain order, less its data offset:

- A head block's data area is `$088..$FFB` (3,956 bytes), and a body block's is `$004..$FFB` (4,088 bytes).
- A block with a next block gives its whole data area. The last block gives the bytes from the start of its data area up to, and not including, its EndPtr.
- The data offset `d` is bits 11..0 of the long at `$004` of a v2 head, and 0 for a v1.4 head. A new head has 0, and the trim of a circular file sets it (`froncate_file()`). It counts the bytes at the start of the chain's data that are not part of the file. A `d` of 3,956 or less skips the first `d` data bytes of the head. A larger `d`, up to 4,088, is found only in a head with a next block: the file then starts at data byte `d - 3,956` of the next block, and none of the head's data bytes belong to it.

So the length is the sum of what each block gives, less `d`. Every file the driver writes holds at least one byte: a file with no contents is not kept on the flash.

### The classes of a block

| Class | Lifecycle bits | And | Free |
| --- | --- | --- | --- |
| Erased | 111 | all 4,096 bytes are $FF | yes |
| Inactive, whole | 111 | not erased; its CRC matches with one of 011, 101 and 110 | yes |
| Inactive, part written | 111 | not erased; its CRC matches with none of them | yes |
| Active | 011, 101 or 110 | checked by V1 to V7 | no |
| Cancelled | 000, 001, 010 or 100 | anything | yes |

The driver programs a block's 16 pages in order, and the CRC is in the last page, so a program cut short by a power loss or a flash fault leaves an inactive block whose CRC matches nothing. So does a block the driver reads back and finds not taken, which it frees and writes again to another block. A block whose first long reads `$FFFF_FFFF` but which holds any other byte is inactive too. mount() reads only the first byte of an inactive or cancelled block and treats it as free, format() leaves it as it is, and the next program of the block erases it first. A free block is never a violation.

An active block that breaks V1 or V2 is a bad block. A checker reports it, and from then on treats it as mount() does, as if it were cancelled: it holds no ID, and no chain reaches it.

### What a correct flash holds

Besides free blocks, a flash the driver wrote holds files. It can also hold the three states below, while a file is open for writing or after a power loss.

**A file** is an active head block, v2 or v1.4, and the body blocks its chain of NextIDs names. Each block's lifecycle is any of the three active values: a block takes the next one each time it is rewritten or moved, whatever the other blocks of its file hold.

**An uncommitted fork** is an inactive, whole block from which a chain of active body blocks hangs that no file's head reaches. "w" and "a" write the first block of their chain inactive and every block after it active (`write_block()`), and close() or flush() commits the file by activating that first block (`close_no_lock()`). A "w+" file keeps its head as an inactive copy until it is committed (`rewrite_block()`, `commit_new_chain()`).

- "w" or "a" on a file that exists: the fork has the ID of the block it replaces (the head for "w", the last block for "a"), and that block is still active beside it.
- "w" or "a" of a new file, and every "w+" file: the fork is a head with a new ID, programmed for 011, and no active block holds that ID. A "w+" file that replaces another takes the other file's head ID only at its commit.
- The chain from a "w" or "a" fork can end at a NextID that no active block holds: the block still in the writer's buffer.
- A checker follows a NextID out of an inactive block only when the block is whole and its fields pass the ranges of V1.
- A checker does not compare the lifecycle a fork's CRC matched with that of the block beside it: a block move can advance that block while the file is open.

A fork is legal while its writer is open. With no writer open it is what a power loss or a flash fault left in the middle of a write, or of create_file(), which also writes its head inactive and activates it last. mount() cancels its body blocks as blocks no file reaches. That loses no committed data: nothing in the fork was ever committed, and a file it was to replace is still whole. A checker can tell the two cases apart only when it is told which files are open for writing.

**An inactive leftover** is an inactive, whole block that is not a fork: every block its NextID leads to is on a file's chain, or there is none. A power loss or a flash fault between a block's program and its activation leaves one, and so does an activation that did not take. It is programmed for the lifecycle it was to take, in a block move, a rewrite, a rename, a trim, or the commit of a file. The commit of a "w+" file also leaves its earlier inactive head copy when it is cut after the new head is activated. A leftover is free.

**Two active copies one generation apart** are what a power loss or a flash fault leaves between the activation of a new copy and the cancel of the old one, in a rewrite, a block move, a rename, a trim or the commit of a "w", "a" or "w+" file. This is V3: mount() keeps the copy the lifecycle ring names newer (the table under [File System Block Types](#file-system-block-types-and-formats-of-these-blocks)) and cancels the other.

### The rules V1 to V12

A checker applies the rules in this order: V1 and V2 to each active block, then V3 and V4 to the blocks that pass, then the chains, then the names. A block set aside by an earlier rule is not reported again by a later one, and under V5 the head and every block its chain reached are reported together, as the file mount() removes.

| | The rule | What makes it true |
| --- | --- | --- |
| V1 | Every active block's fields are in range: its ThisID is 0 to `BLOCKS - 1`; a block with a next block has a NextID of 0 to `BLOCKS - 1` and, when it is a v2 head, a data offset of at most 4,088; a last block's EndPtr is at least its data start (`$088` in a head, `$004` in a body) plus its data offset, and at most `$FFC`. | The first long of a block is built only by `create_file()`, `write_block()`, `wr_bytes_no_locks()`, `froncate_file()` and the open calls, with IDs that `next_available_block_id()` hands out. mount() makes the same test in `block_fields_in_range()`. |
| V2 | Every active block's long at `$FFC` equals its block CRC, computed with its lifecycle as read. | `flash_program_block()` computes the CRC with the lifecycle that `flash_activate_block()` then sets. |
| V3 | No block ID is held by two active blocks with different lifecycles. Where one is, the copy the lifecycle ring names newer is the block of that ID for every rule after this one. | Every call that makes a new copy of a block activates it and cancels the old copy before it returns: `rewrite_block()`, the move in `next_block_address()`, `rename()`, `froncate_file()`, `close_no_lock()` and `commit_new_chain()`. |
| V4 | No block ID is held by two active blocks with one lifecycle, or by three or more. Where one is, the block of that ID is the copy mount() keeps: taking the copies in address order, the first is kept, and a later copy replaces it only when the ring names it newer. | The same calls: none leaves more than one active copy of an ID, and none gives a copy the lifecycle of the block beside it, because a block an open file will replace is not moved (see [Locating a next block to allocate to a file [L]](#locating-a-next-block-to-allocate-to-a-file-l)). No call, and no power loss during one, leaves a flash that breaks V4: damage does, and so can a flash an earlier version wrote. |
| V5 | Every chain from a head reaches a last block with at most `BLOCKS` blocks in it, and each NextID on the way names an ID whose active block is a body block. So a chain never names a missing ID, never reaches a head, and never comes back to a block it has passed. | Each NextID is a new ID, taken from `next_available_block_id()` for the block written after it (`write_block()`, `create_file()`, `wr_bytes_no_locks()`). mount() traces each chain in `trace_file_set_flags()`. |
| V6 | No body block is on the chains of two heads. | Each body block takes a new ID, and only the block written before it names that ID; a copy keeps the ID of the block it replaces. |
| V7 | Every active block is a head, a block on a head's chain, or a body block of an uncommitted fork whose writer is open. | close() and flush() activate a fork only after its last block is written, and `cancel_uncommitted()` cancels what a writer gives up. |
| V8 | No two files have one name. | Every call that makes a name looks it up first (`find_name()`). "w" and "w+" over a file that exists give the new file the old head's ID, so the commit replaces the old head. |
| V9 | No file's name is a folder of another file's name: no name begins with another file's name, a "/" and a character other than "/". | `name_clash()` and `find_name()`, for every call that makes a name (see [Names and folders [N]](#names-and-folders-n)). |
| V10 | Every file's head holds a name of 1 to 127 characters with its zero terminator inside `$008..$087`, and a filename CRC that matches that name: bits 31..12 of `$004` in a v2 head, the whole long in a v1.4 head. | `build_head_block()` and `rename()` write the name and its CRC together. |
| V11 | No block outside the filesystem changes: below `FIRST_BLOCK`, and above `LAST_BLOCK` when it is set below `$FFF`. A checker proves it by comparing what it reads there before and after. | `flash_program_block()` and `flash_program_bit()`, the only methods that send an erase or a program, refuse any address outside 0 to `BLOCKS - 1` before a command reaches the chip. |
| V12 | Every file holds at least one byte: its length, by [The length of a file](#the-length-of-a-file), is 1 or more. A head with a next block whose data offset skips more bytes than the chain holds breaks it, though each block passes V1. | The driver keeps no file with no contents: `close()` deletes a file nothing was written to (`open()`), and every block it writes takes the data written to it. mount() checks each block's fields, not a file's length. |

A flash written by v2.1 or earlier can break V9, which those versions did not check.

### What mount() repairs

Each row is for a flash that breaks that one rule.

| Rule | mount() | can_mount() |
| --- | --- | --- |
| V1, V2 | cancels the block, and a file that used it is then removed under V5 or V7; `E_BAD_BLOCKS_REMOVED` | `FALSE`, error() `E_BAD_BLOCKS_REMOVED` |
| V3 | cancels the older copy; `SUCCESS` | `FALSE`, error() `SUCCESS` |
| V4 | keeps the copy named under V4 and cancels the others; `E_BAD_BLOCKS_REMOVED`, since the copy cancelled may hold the newer data. The copy kept is decided by the addresses, not by which was written last | `FALSE`, error() `E_BAD_BLOCKS_REMOVED` |
| V5 | removes the file: cancels its head and every block its chain reached; `E_BAD_BLOCKS_REMOVED` | `FALSE`, error() `E_BAD_BLOCKS_REMOVED` |
| V6 | nothing: both heads and the shared block stay active, and each file is still found by name; `SUCCESS`. Only a checker reports it | `TRUE`, error() `SUCCESS` |
| V7 | cancels the block; `E_BAD_BLOCKS_REMOVED` | `FALSE`, error() `E_BAD_BLOCKS_REMOVED` |
| V8, V9, V10, V11, V12 | nothing: only a checker reports these. Under V10 the file stays on the flash, and no call finds it by name | `TRUE` |
| An uncommitted fork with no writer open | cancels its body blocks; `E_BAD_BLOCKS_REMOVED` (a fork with no body blocks is left as it is, like any inactive block) | `FALSE`, error() `E_BAD_BLOCKS_REMOVED` |

## Something missing?

If I've not covered something here that you would like to see, please let me know by filing an issue, contacting me directly or by posting your request in our P2 Forums.

*Stephen*

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](CONTRIBUTING.md)

*Last Updated: 2026-12-09*

---

> If you find this kind of written explanation useful, helpful I would be honored by your helping me out for a couple of :coffee:'s or :pizza: slices -or- you can support my efforts by contributing at my Patreon site!
>
> [![coffee](https://www.buymeacoffee.com/assets/img/custom_images/black_img.png)](https://www.buymeacoffee.com/ironsheep) &nbsp;&nbsp; -OR- &nbsp;&nbsp; [![Patreon](./DOCs/images/patreon.png)](https://www.patreon.com/IronSheep?fan_landing=true)[Patreon.com/IronSheep](https://www.patreon.com/IronSheep?fan_landing=true)

---

## Disclaimer and Legal

> *Parallax, Propeller Spin, and the Parallax and Propeller Hat logos* are trademarks of Parallax Inc., dba Parallax Semiconductor
>
> This project is in no way affiliated with, authorized, maintained, sponsored or endorsed by *Parallax Inc., dba Parallax Semiconductor* or any of its affiliates or subsidiaries.

---

## License

Licensed under the MIT License.

Follow these links for more information:

### [Copyright](copyright) | [License](LICENSE)

[maintenance-shield]: https://img.shields.io/badge/maintainer-stephen%40ironsheep%2ebiz-blue.svg?style=for-the-badge

[license-shield]: https://img.shields.io/badge/License-MIT-yellow.svg
