# P2-FLASH-FS - Regression Suite Theory of Operations

Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](../LICENSE)

On this page you'll learn how the regression suite of our Flash FS proves that the flash is right, and what that proof does and does not cover. The suite runs on the Parallax Propeller 2 [P2 or P2X8C4M64P] and tests the 16 MB flash chip (a W25Q128JV) on the Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB). Every run reported here was made on a #P2-EC. If you want to know what "certified" means for this driver, read [How a run is certified](#how-a-run-is-certified), [The wins](#the-wins) and [Its limits](#its-limits).

The format rules the suite checks against are in [Checking a flash](../THEOPSv2.md#checking-a-flash-v). The test programs and their results are in [Regression Tests](README.md), and the pattern for writing one is in [Adding a test](../CONTRIBUTING.md#adding-a-test).

## Table of Contents

On this Page:

- [Concepts](#concepts) - the terms the rest of the page uses
- [Why the suite certifies the flash](#why-the-suite-certifies-the-flash) - what a read-back test can and cannot show
- [The raw checker is the source of truth](#the-raw-checker-is-the-source-of-truth) - one oracle, independent of the driver
- [Exactly and only, for each call](#exactly-and-only-for-each-call) - the audit, the chain between audits, seeded data, the read back
- [The bus journal for each call](#the-bus-journal-for-each-call) - what the flash was sent, the checks J1 to J7, strict reading
- [The group end](#the-group-end) - the full tier, the tables, and mount and unmount changing nothing
- [Folder programs](#folder-programs) - how a folder call is audited, by the names it leaves
- [How a check is proven able to fail](#how-a-check-is-proven-able-to-fail) - self-tests, builds made to fail, driver mutants
- [How a run is certified](#how-a-run-is-certified) - the manifest, the sealed images and the runner that compiles nothing
- [The wins](#the-wins) - what the method catches that a read-back suite cannot
- [Its limits](#its-limits) - what no check here can see
- [How to Contribute](#how-to-contribute) - you can contribute to this project

Additional pages:

- [README](../README.md) - the top page, with every page by topic
- [Folders](../FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Utilities](../UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [Theory of Operations](../THEOPSv2.md) - block formats, life cycles, mount, wear leveling and the rules V1 to V12
- [Change Log](../CHANGELOG.md) - what each release changed
- [Contributing](../CONTRIBUTING.md) - how to send a pull request, and run or extend the tests
- [Regression Tests](README.md) - the test programs, their logs and counts
- [Test Coverage](COVERAGE.md) - which program checks which method and behavior
- [Certifying a Driver by Measuring It](../DOCs/CERTIFYING-THE-DRIVER.md) - a case study: certifying a driver with a bus instrument
- [Bus instrument host tools](../tools/bus_instrument/README.md) - the scripts that read the instrument's logs

## Concepts

**The driver**: **flash_fs.spin2**, built with the symbol `FLASH_FS_INCLUDE_TEST`, which adds the raw block methods and the test controls at the end of the file. The driver that ships is the same file built without the symbol.

**The checker**: **flash_fs_fsck_utility.spin2**. It reads every block raw and applies the rules V1 to V12. The same engine is the oracle of the suite and the engine of the audit and the FSCK in [Utilities](../UTILITIES.md).

**The harness**: **RT_audit_utilities.spin2**. It sits on the checker, and every driver program and every folder program declares it. It holds the audit, the expectations, the pattern generator, the write helpers and the suite's one copy of the block format.

**An audit**: the steps `auditBegin()`, the call, the `expect` calls and `auditEnd()`. `auditEnd()` proves from the raw flash that the call changed exactly what the expectations declare and nothing else.

**An expectation**: what a test declares a call should change, for example `expectNewFile()` or `expectRenamed()`. A block an expectation names and has proved is **accounted for**. A block that **changed** and that no expectation accounts for fails the audit.

**A snapshot**: a copy of the checker's block table and file table, taken at a begin.

**The fast tier and the full tier**: the checker's two ways of reading the flash. The fast tier, `check()`, reads two longs of each block, and reads the whole of each block that those two longs class as active, or as inactive and not erased. The full tier, `check_full()`, reads every block whole. [The raw checker is the source of truth](#the-raw-checker-is-the-source-of-truth) gives both.

**The chain**: a passing audit end keeps the checker's tables as the snapshot the next `auditBegin()` starts from, so the flash is scanned once for each audited call instead of twice.

**A chain point**: a place where the checker's tables are known to match the flash, and the one where a journal window opens: a passing `auditEnd()`, `auditGroupEnd()` or `auditFormatted()`, and the scan of a begin that does not chain. See [Where the window opens](#where-the-window-opens).

**The journal**: a record of the erase, page program and write enable commands the flash is sent, made by the bus logger on the flash's pins. **The window** is the stretch of bus activity one journal holds, from a chain point to the audit end that reads it.

**A fork**: what an open writer has written and not yet committed, an inactive first block and the active body blocks after it, which no file's head reaches. `close()`, `flush()` or `sync()` commits it by activating the first block, and `abandon()` cancels it. See [What a correct flash holds](../THEOPSv2.md#what-a-correct-flash-holds).

**An allocation**: a block the driver takes for a call, picked at random as it is for every user. A pick that lands on a file's block moves that block first. A test records each call's allocations with `allocates()`, and the audit allows that many moves. See [Allocations and moves](#allocations-and-moves).

**A seed**: the number that fixes every byte of a file the suite writes. The bytes are regenerated from it when they are checked, never stored.

**The group end**: `auditGroupEnd()`, the full tier at the end of a group of tests.

**A sealed image**: a compiled program whose md5 and size are listed in the manifest. The runner runs only sealed images and compiles nothing.

## Why the suite certifies the flash

A test that writes a file and then reads it back through `open()` and `read()` asks the driver whether the driver did right. It shows only that the driver answers consistently with itself, and cannot show that the flash holds what the format says it should hold. A driver can program a wrong CRC, leave a stale copy of a block, write one block too many or spend an erase on a block that did not need one, and still return every byte it was given.

For that reason, for each call that changes the flash, a test reads the flash raw, before and after, proves what changed against the format rules, and only then reads the result back through the API. The read back still has a job, which is to check the answers the API gives against a flash already proved right. A state the API cannot make, such as a damaged block, a power cut's leftovers or a file written by v1.4, is planted raw. Raw writes, and raw commands sent on the flash's bus, serve only to plant a state or a fault that a check must then find.

## The raw checker is the source of truth

The checker is the suite's one oracle, and four choices make it independent of the driver:

| Choice | Why |
| --- | --- |
| It reads the flash only through the driver's `raw_read_block()` and `raw_read_longs()`, and calls no driver method that decodes a block | The driver's decoding is what is under test. A checker that used it would agree with the driver by construction |
| It decodes each block from [Checking a flash](../THEOPSv2.md#checking-a-flash-v), and computes every CRC itself with `GETCRC` | A misreading of the format has to be made twice, in two pieces of code that share no constant, to go unseen |
| The harness holds a separate copy of the format constants and decoders, apart from the names the driver and the checker use | A checker that misreads the format cannot agree with a test by sharing a constant |
| A test computes every expected value from the format and from the bytes it wrote. `data_crc()` is the one checker method an expected value is computed with, and the checker's contract for it is the reason | The expected value never comes from the thing being checked |

The checker has two tiers, and both apply V1 to V10 and V12:

| Tier | Method | What it reads | What it cannot see |
| --- | --- | --- | --- |
| Fast | `check()` | the first long and the long at `$FFC` of every block, and the whole of each block that those two longs class as active, or as inactive and not erased | a byte written in the body of an erased or a cancelled block: nothing in either body decides a rule or a class of this tier |
| Full | `check_full()` | every block whole, which takes some seconds: proves each erased block all `$FF`, digests every block, computes every file's data CRC | nothing in the file system; V11 lies outside it, and the engine never reports it |

The engine never reads outside the file system, so it never reports V11. A program proves V11 by comparing what it reads there before and after: **RT_full_flash_tests** keeps the CRC of the sector just below the file system and, in its fixed mode, compares it at the end of every case.

The checker is itself under test. **RT_fsck_utility_tests** plants a block raw to break each of V1 to V10 and V12, and requires that rule to report it at that block and nothing else. It also requires that a flash the driver wrote, in every shape a file takes, passes with no violation. See [How a check is proven able to fail](#how-a-check-is-proven-able-to-fail).

## Exactly and only, for each call

Here's a quick diagram of one audited call.

```text
auditBegin()          keep the last end's tables (the chain), or check() and snapshot()
   |                  the journal window is already open at the chain point
   v
the call              its allocations recorded; the driver picks their blocks
   |
   v
expect...()           one declaration for each change the call should make
   |
   v
auditEnd()            check again (from the journal's named blocks, or the whole flash),
                      prove each expectation from the blocks read raw, then fail on any block
                      that changed or that a command named and that nothing accounts for
   |
   v
read back by the API  only now, against a flash proved right
```

**Figure 1**: the steps of one audited call.

Basically, this figure shows that the checks wrap the call and that the read back through the API comes last.

### The audit

`auditBegin()` forgets every expectation. With a chain it keeps the snapshot the last passing end took and scans nothing. Without one it runs `check()` and takes a snapshot. A flash that breaks a rule at the begin is shown at once and makes `auditEnd()` fail, unless a declared `expectDamaged()` accounts for the violation.

`auditEnd()` checks the flash again and fails on:

- any violation of a format rule;
- any expectation not met;
- any uncommitted fork that no `expectOpenWriter()` declares;
- any move of a block that is not declared;
- any block that changed since the begin and that no expectation accounts for.

An audit with no expectation fails, so a call that changes nothing declares `expectNoChange()`. A call that must be refused is audited the same way, and its audit is the proof that it changed no block.

A block **changed** when its first long, its stored CRC, its class or the checker's verdict on its block CRC reads differently from the snapshot. An expectation **accounts for** a block when it names the block and has proved the block's new state. Every block an expectation accounts for is read with `raw_read_block()` and decoded with the harness's copy of the format. Each finding prints as one line, with the rule or expectation, the block address and the file name, and the values found and expected on the line after it.

`auditEnd()` and `auditGroupEnd()` return TRUE or FALSE and keep no counts. The test records the verdict with the **RT_utilities** counts, and can expect FALSE where it shows that a wrong expectation fails.

### Seeded data

A file the suite writes holds the bytes of one seed. `patternByte()` gives the byte at each file offset, and the audit regenerates every byte a file should hold from the seed and compares it, one by one, with the bytes it read raw. Bytes written in more than one run are declared with `expectRun()` and `expectRunFill()`. Each expectation is printed as it is declared, with its seed, so a run can be repeated.

Because nothing is stored, a file of 1 MB costs the suite no RAM and the comparison covers every byte. The pattern mixes in each file offset, so a byte in the wrong place reads wrong: a block written at the wrong offset, or the bytes of another file, do not match. A case that is written twice gets a different seed each time, because a block that the second write programs with the bytes it already holds would otherwise read the same at the end as at the begin, and the whole-flash audit would not see it.

The write helpers, `writeFile()`, `appendFile()`, `writeAndClose()`, `writePattern()`, `closeFile()` and `rewriteAt()`, write in chunks of at most one body block's data bytes, 4,088. A chunk then crosses at most one block end and makes at most one allocation.

### Allocations and moves

The driver chooses a block at random, and moves a file's block that the pick lands on, as [Locating a next block to allocate to a file](../THEOPSv2.md#locating-a-next-block-to-allocate-to-a-file-l) says. The suite leaves that choice to the driver, as every user does: a test that chose the blocks would certify a path no user runs, and it would wear one region of the flash. So each audit is not the same on every run, and it does not need to be. The write helpers record each allocation they make with `allocates()`, and a test records those of a call it makes itself. One allocation moves at most one block, so `auditEnd()` allows as many moves, a new file's head moved after its commit included, as the allocations recorded. It proves each moved copy by its payload. An audit with no allocation recorded and no move declared still expects no move. A test that knows a call must move a block declares it with `expectMoved()`, which is then the least the audit accepts.

The journal names every block a call erases or programs, so a move is never missed. A call whose allocations, each with a move, could send more commands than the journal's record memory holds is read whole instead: the harness sees that from the allocations recorded, and only then excuses the overflow.

A test names one block for an allocation, with `steerTo()`, only when its question is about that block: a block planted raw, a block an open handle has pinned, a move forced on purpose, or the flash's top block, which the write-protection groups protect. Where any free block would do, it takes one at random with `pickRandomFree()`, and its log shows the block.

A block an open handle will replace is pinned: the block a `"w"` or `"a"` commit replaces, until that commit has cancelled it, and the block in the buffer of an `"r+"` or `"w+"` handle. No allocation moves it. A test that names a pinned block finds the allocation takes the highest free block at or below it, the block `pickTableFreeFrom()` gives, and the name stays set. With no free block there the name is cleared and the driver picks as it does with no name.

### The rules inside the audit

The header of **RT_audit_utilities.spin2** states ten rules for how blocks written inside an audit are accounted for, and R1 to R10 are its numbering. They are the harness's rules, not the format rules V1 to V12 that the checker applies. Each gives the audit a check that a read-back test has no way to make:

| Rule | What it proves |
| --- | --- |
| R1 | a copy written and cancelled inside the audit is accounted for by the proof of its ID |
| R2 | a block's first copy is programmed for lifecycle 011, and each rewrite moves the copy one step on round the ring 011, 101, 110 and cancels the copy before it |
| R3 | a move inside the audit is counted: at least the moves `expectMoved()` declares, and at most the bound of `expectMovedUpTo()` plus the allocations recorded; a new head's steps from 011 are counted apart, and `expectHeadMoved()` or an allocation recorded excuses them |
| R4 | an old copy that a move took again, in a trimming close, is proved byte by byte |
| R5 | a head that a `rename()`, a replacement or a trim wrote at the block of the old head is proved from the exact copy the move left |
| R6 | a block of the begin that is moved two or three times stays within the bound a test declares, each moved copy proved by its payload |
| R7 | with a writer open, `expectNoChange()` means no block differs, a head copy or a body block included |
| R8 | a fork of the begin that `abandon()` cancels is proved cancelled, every block of it, every byte |
| R9 | a move whose copy the same call then cancels by its ID, in a replacement, a remove or a trim, is proved a moved copy by its block CRC |
| R10 | a head or block written from the moved copy of the block it replaces, the move having taken the block before the call read it, is proved from that exact copy |

A commit or a rewrite always stands one lifecycle on from the copy it replaces, because that copy is pinned while its handle holds the lifecycle (see [Allocations and moves](#allocations-and-moves)). A copy that stands no step on is one step short of its one copy, and R3 counts it as two moves.

### The chain

The `auditBegin()` of a chained audit scans nothing, which is the point of the chain: one flash scan for each audited call. The cost is that the copied snapshot would hide a change made between two audits, and the design guards against that in two ways:

- a program calls `auditForget()` after it changes the flash outside any audit by anything but the harness's write helpers (setup writes it does not audit, raw plants, a `format()` it does not prove, a `mount()` that repairs), and the next begin then scans;
- a change that is not forgotten shows at the next `auditEnd()` as a block no expectation accounts for, with a note that the begin was chained, and the bus journal names it as well (see [The bus journal for each call](#the-bus-journal-for-each-call)).

The chain is dropped, and the next begin scans, for a first audit, after an audit that failed, after `auditBeginFaulted()`, and after an audit that declares damage. The write helpers and `snapshotBuffer()` drop it themselves when no audit is open.

A `format()` is proved by `auditFormatted()`, called straight after it. Its one `check()` is the scan the next begin would have made, and a passing proof makes the chain from it. Where a chain is valid at the call, the proof is also exact, block by block: each block that was active must now be that block cancelled, every byte, and every other block must be as the snapshot holds it.

### Faulted flash and damaged flash

The states the API cannot make are audited with two more begins:

- `auditBeginFaulted()`, with the filesystem not mounted, records the violations a planted flash shows. The test declares one `expectRepair()` for each, then calls `mount()`, and `auditEnd()` proves that `mount()` cancelled exactly those blocks and changed nothing else. A cancel that does not take is sent again and then replaced by an erase of the block, so the older copy of a duplicate (V3 or V4) can end erased instead of cancelled: that outcome is declared with `expectRepairErased()`, which proves the block was active at the begin and reads erased in every byte now, and accepts no other rule.
- A call made over a damaged block is audited as any other, with one `expectDamaged()` for each violation the damage shows. The call must leave them in place, and a block that did not change is proved so in every byte, by a CRC of all 4,096 bytes kept at the begin, since the checker's comparison cannot see a byte written in a block whose CRC fails before and after.

A fault inside a call can also leave a block inactive: programmed whole and never activated, or part written, its CRC matching no lifecycle. Such a block is free and breaks no rule, but it changed, so the test declares it by its address. `expectLeftover()` declares a whole block and names the active block it copies: the block that holds its ID now, whose next lifecycle its CRC was computed with. `AUDIT_LEFTOVER_NONE` says no block holds its ID. `expectPartWritten()` declares a part-written block by its class alone. Each declaration accounts for its one block only when the call left it there, the block was free at the begin, and it is now of the class declared.

`format()` keeps an inactive block, so a flash can hold an earlier writer's first block as a leftover, and block IDs are handed out again from the lowest after a format. A leftover's NextID can then name a block that the state under test leaves unreached, and the checker marks that block a body of the leftover's fork where a V7 was expected. `settleStaleForks()` takes such a V7 as that fork's body only when the snapshot already held the leftover and every block on the way to the body as it is now. A block the state changed after the snapshot settles nothing.

### Read back, last

After a passing audit the program reads the result through the API: the sizes, the seeks, the typed reads, the error codes. These checks run against a flash the audit has already proved, so a wrong answer is the API's.

## The bus journal for each call

The audit proves what the flash holds, and the journal records what the flash was sent. The two are independent witnesses of one call, and the audit uses the journal to read less of the flash and to see more of what happened to it.

### What records the journal

The journal is made by the bus instrument, my object **isp_bus_monitor.spin2**, with a flash decoder added for this suite (`BUS_LOG_FLASH`). Its source is in [RegresssionTests/instrument](instrument/isp_bus_monitor.spin2), and its host tools are in [tools/bus_instrument](../tools/bus_instrument/README.md). The logger runs on cog 7. It reads the flash's DI and CLK pins (P59 and P60) through a receiver on the free pin P57, and its CS pin (P61) directly, so it needs no wire and drives no pin. It keeps one 16-byte record for each write enable (`$06`), sector erase (`$20`) and page program (`$02`), and for each opcode the driver never sends, and for each transaction cut short or carrying bytes past what its opcode takes (a LOST record). It counts the reads (`$03`), the status polls (`$05`) and the unique-ID reads (`$4B`) and keeps none of them.

The logger is trusted on the strength of a test program written for it. **RT_bus_log_tests** drives known traffic through the driver's raw methods and checks each journal three ways: against the commands the program issued, against a raw scan of the whole flash before and after (the blocks that changed must be exactly the blocks the journal names), and, for the malformed commands it sends on purpose, against the alarm record each must give.

The harness gives the logger 16,384 bytes of record memory: 1,024 records. A block the driver programs is 36 records: a write enable and an erase, sixteen pairs of write enable and page program, and a write enable and the activation. A margin of 64 records is kept free, so a window holds the commands of 26 blocks, and a file of more than 106,156 bytes does not fit in one window.

A program that uses the journal sets `DEBUG_COGS = %0111_1111` and `DEBUG_PIN_RX = 54` in its top CON, so that cog 7 takes no debug interrupt and P63 is not the debugger's receive pin.

### Where the window opens

The window opens at each **chain point**: a passing `auditEnd()`, `auditGroupEnd()` or `auditFormatted()`, and the scan of a begin that does not chain. It does not open at `auditBegin()`.

A chained `auditBegin()` scans nothing, so a change made after the last passing end and before the begin would be missed by a window armed at the begin, and the copied snapshot would hide it for the rest of the run. A window armed at the chain point holds every command since the last chain point, so an unaudited change is in the audit's journal. Wherever the chain is dropped, the window is closed and its records discarded, so the chain holds only while a window is open.

### The checks

A journaled `auditEnd()` reads one long of block 0, so that every window carries one known read. It then freezes and finishes the window and checks it. Each failure is a finding.

| Check | Fails when |
| --- | --- |
| J1 | a record went past the record memory |
| J2 | a transaction was cut short, or carried bytes past its command |
| J3 | chip select fell with no complete byte: the receiver decoded nothing |
| J4 | the known read was not decoded |
| J5 | the flash was sent an opcode the driver never sends |
| J6 | an erase or a page program has no write enable before it |
| J7 | an erase or a page program is outside the file system: below `FIRST_BLOCK` (the boot image) or past the last block |

J1 to J4 say whether the logger saw the call. A journal that fails any of them names no block that can be trusted, and `auditEnd()` then reads the whole flash with `check()`, as it does for an audit with no journal. A flash with a dead receiver therefore fails the audit.

### Reading it strictly

The blocks that the erases and page programs name are read and classed by `check_journaled()`. Every other block's entry is taken from the snapshot, and each active head taken from it is read again from `$000` to `$087`, which is the part a file table entry needs. A head whose first long is not the snapshot's is reported as `JOURNAL_MISSED`: a change the journal did not name. The expectations are proved from the flash read raw, exactly as with `check()`.

The journal is also read in the other direction, and strictly. A block that a command erased or programmed, and that no expectation accounts for, is a finding **whether or not its bytes changed**. The reverse, an expectation that accounts for a block no command named, is shown as a note when the audit fails: the block's entry is the snapshot's, so the proof that needed it changed has already failed on it.

The strict reading is where the journal is stronger than a whole-flash read, as well as cheaper. Three cases leave a block's entry unchanged, so a comparison of entries cannot fail them, and a command still names the block: an identical rewrite, a program into the body of an erased or a cancelled block (the fast tier reads two longs and misses it), and a command that ends with the block as it was.

### Calls too large for the window

`auditBeginWhole()` begins an audit with no window, for a call whose records the record memory cannot hold, and its `auditEnd()` reads the whole flash with `check()`. `auditedNew()` takes it for a file of more than `AUDIT_JOURNAL_WHOLE_BYTES`, and a few programs take it directly at a call that writes hundreds of blocks, such as a file of 1 MB or a file that fills the flash. A `format()` of a full flash is more cancels than the record memory holds, so `auditFormatted()` closes the window and proves the format by `check()`.

### The opt-outs

A program that defines and exports `AUDIT_NO_JOURNAL` audits with the whole-flash read and no logger. Two programs do, because the logger holds cog 7 and one hub lock:

- **RT_read_write_8cog_tests** starts a worker on every other cog;
- **RT_mount_state_tests** starts a worker on every other cog, and takes every free hub lock.

Their audits are as strong as the whole-flash read: see [Its limits](#its-limits).

## The group end

`auditGroupEnd()` is the full tier, called at the end of each group of tests that changed the flash. It does what no per-call audit does:

1. `check_full()` finds no violation.
2. The driver's tables, while they are still as the group's calls left them, agree with the checker's block table. Each block on a file's chain is `B_HEAD` or `B_BODY` by its type, and `TEST_getBlockAddressForId()` of its ID gives its address. Every other block is `B_FREE`. `TEST_freeBlockIdCount()` is `BLOCKS` less the blocks on files' chains. This comes before a `mount()` rebuilds the tables from the flash and hides a table that drifted.
3. `unmount()`, then `can_mount()` is TRUE, then `mount()`.
4. `check_full()` again finds no violation, and `flash_digest()` is as it was before the unmount: `mount()` changed no byte of a good flash.
5. The driver's tables, as `mount()` rebuilt them, agree with the checker again.

It leaves the filesystem mounted, and is called with no writer open. After a passing group end the chain is made from its last `check_full()`.

With the journal, the group end reads the window since the last verdict as well. A block an erase or a program named there was changed outside any audit. A block whose entry in the first `check_full()` differs from the chain's snapshot, and that the window does not name, was changed with no journal naming it, which is how a frame the logger missed shows.

`auditTables()` is the shorter form, for a group whose calls changed no block: the same table comparison, straight after a passing `auditEnd()`, with no flash read.

## Folder programs

The five **RT_folders_** programs audit the folder object with the same harness, and a call is audited by the names it leaves. The flash holds files only, and a file's name is its path from the root (a folder exists while a file lies in it), so a folder call changes blocks as a driver call does, and the audit declares the change as a change of names.

**RT_folders_utilities.spin2** holds the audited calls. Each resolves the path a test gives it, relative to the calling cog's current folder or from the root, to the stored name, wraps the call in `auditBegin()` and `auditEnd()`, and declares what the call should leave:

| Call | What the audit declares |
| --- | --- |
| `rename()`, `moveFile()` | `expectRenamed()`: the head block rewritten under the stored name the path resolves to |
| `create_file()` | `expectNewFile()`, with the fill value as its run |
| `copyFile()` | `expectNewFile()` or, over an existing file, `expectFileReplaced()`; a copy that fails part way, `expectForkCancelled()`: the destination as it was and no block of the copy left active |
| `deleteFile()` | `expectFileRemoved()` |
| a call that fails | `expectNoChange()`, except for a copy that wrote blocks before it failed |
| `open()`, `open_circular()`, the writes, `close()` and `flush()` | the writer's audit, begun at the open and declared when the writer closes: the new file, a file replaced, bytes appended, the name removed when nothing was written over a file, or no change |

The audit proves only that the flash agrees with the outcome the call reported. A call that fails where it should have succeeded is audited as a change of no block, and that audit passes. So each helper returns the call's status or handle, and the program compares it with the one it intends. Each group ends with `auditGroupVerdict()`, which checks that every audited call of the group changed the flash as it declared and then runs `auditGroupEnd()`.

## How a check is proven able to fail

### The self-tests

**RT_fsck_utility_tests** runs the harness on fresh flash. Each expectation passes the operation it describes, and a wrong expectation of that kind must fail: a length one byte short, one block too many rewritten, a replacement declared as a new file, a rename to another name, a move not declared, one data byte different, a file changed that no expectation names. A step that declares its operation wrongly passes only when `auditEnd()` returns FALSE. The findings that print above such a verdict are the expected ones, and the step's comment names them.

Five more steps plant a block raw inside an audit, as a fault leaves it, and declare it wrongly. Each must fail, and the planted block must be the one block the journal names that no expectation accounts for, so the wrong declaration excused nothing:

| Step | What it plants | What it declares |
| --- | --- | --- |
| the leftover left undeclared | a whole copy of a file's head, never activated | `expectNoChange()` |
| the wrong active block | the same copy | `expectLeftover()` with the file's body block, which holds another ID |
| no active block for a copy | the same copy | `expectLeftover()` with `AUDIT_LEFTOVER_NONE` |
| a part-written block declared whole | the copy with its last page left erased | `expectLeftover()` with the file's head |
| a whole block declared part written | the whole copy | `expectPartWritten()` |

The same plants declared as they are pass: the copy with the file's head, a whole block of an ID no block holds with `AUDIT_LEFTOVER_NONE`, and the part-written block with `expectPartWritten()`.

Four more steps audit the `mount()` that repairs a head planted twice under one ID (V3), declared two ways. Each declaration passes the outcome it describes and must fail the other, and the older copy must be the one block the journal names that no expectation accounts for when it fails:

| Step | What the mount() does to the older copy | What it declares | Result |
| --- | --- | --- | --- |
| a repair that takes | cancels it | `expectRepair()` | passes |
| a cancel declared erased | cancels it | `expectRepairErased()` | fails: the block does not read as erased |
| an erase declared as erased | the cancel program and its resend are held, so the erase takes | `expectRepairErased()` | passes |
| an erase declared as a cancel | the same | `expectRepair()` | fails: the block is not cancelled as it was |

Six more steps audit a new file whose head stands one lifecycle on from 011. A move of the head after its commit leaves that head, and so does a driver that activates a new head a step on, so no declaration of moves may excuse it:

| Step | The head | What it declares | Result |
| --- | --- | --- | --- |
| a head the next commit moves | moved by a second file's commit, which takes the block still named | `expectHeadMoved(1)` | passes |
| the head step undeclared | the same | nothing beside the two files | fails |
| the head step declared as a move | the same | `expectMoved(1)` | fails: one head step, and no move found |
| the head step under any moves | the same | `expectMovedAny()` | fails: one head step against none allowed |
| a two-block file's head planted a step on | its own block, programmed raw again one lifecycle on | `expectMovedUpTo(1)`, the bound of its moves | fails: one head step against none allowed |
| the planted head within a head bound | the same | `expectMovedUpTo(1)` and `expectHeadMoved(1)` | passes |

The two steps of the repair table above that hold writes use `TEST_holdWrites()`, which the v2.2.0 driver lacks, and a build against that driver leaves them out.

Further steps prove the rules for a move that the driver's own pick makes. Each passes the state the driver leaves and must fail a copy that differs from it:

| Step | The state | Fails when |
| --- | --- | --- |
| a block moved twice, then three times (R6) | a base block moved by two or three allocations the test names; three moves bring it back to the lifecycle of the begin | the bound is one short, the three moves are declared by `expectMoved(3)` with no bound, or the copy is planted with one data byte flipped and a valid CRC |
| a replacement whose commit cancels a moved copy (R9) | a "w+" replacement whose head allocation moves a body block of the file it replaces | no move is declared, or the cancelled copy has one bit of its stored CRC or of a data byte cleared, or a second cancelled copy is beside it |
| a head written from a moved copy (R10) | a "w+" replacement whose growth moves the old head before the commit reads it | the cancelled moved copy has one bit of its stored CRC cleared |
| a head written at the old head's block (R5) | a trim replayed raw whose pick took the old head | the head's copy differs in one byte |

Nine more steps test the journal. Each declares `expectNoChange()` or the exact operation and must fail:

| Step | What it does to the flash | Fails on |
| --- | --- | --- |
| a bit cleared in the body of a cancelled block | one raw program, no entry changes | the block a command named that no expectation accounts for |
| a cancelled block erased and programmed again with the bytes it held | no byte changes | the same |
| the JEDEC ID read | no byte changes | J5 |
| a file made outside any audit, then the group end | one erase and programs | the group end's journal since the last verdict |
| a sector erase cut short after two address bytes | the chip erases nothing | J2 |
| a sector erase with no write enable | the chip erases nothing | J6, and the named block |
| a sector erase of the boot image's last block, with no write enable | the chip erases nothing | J6 and J7 |
| a delete with the journal made to miss the head's frame | the file is deleted | `JOURNAL_MISSED` at the head |
| a delete outside any audit, the journal made to miss the head's frame, then the group end | the file is deleted | the head differing from the last verdict's tables |

The three steps that send an erase with no write enable read status register 1 first and send the erase only while WEL is 0, which the chip ignores. No write enable is ever sent in them, so no step can damage the boot image.

### Builds made to fail

Stronger and slower than the self-tests, a symbol builds a program so that a check must fail on real material:

| Symbol | Program | What it builds |
| --- | --- | --- |
| `AUDIT_JOURNAL_DEAD_RECEIVER` | any journaled program | the receiver's clock pad moved to P56 and held low: it sees no edge, and the first journaled `auditEnd()` fails |
| `AUDIT_JOURNAL_SMALL` | any journaled program | a record memory of 16 records, too few for one block: the first journaled audit of a block write fails on J1 |
| `NEG_DEAD_RECEIVER`, `NEG_SMALL_DEPTH` | **RT_bus_log_tests** | the same two faults for the logger's test, each failing the tests it should |
| `FSCK_TESTS_STOP_AT_FIRST_FAIL` | **RT_fsck_utility_tests** | a run that ends at its first failing group: for a build that must fail, such as a copy of the checker with one decision changed |
| `FULL_FLASH_STOP_AT_FIRST_FAIL` | **RT_full_flash_tests** | the same, so a mutant run does not spend the whole fill |

The variants are sealed into the manifest like any image, so they run without compiling.

On the board, each journal build fails only on the checks it targets. With the dead receiver, every journaled `auditEnd()` fails on J3 and J4 and on nothing else. With the small record memory, the first audit of a block write fails on J1, and an audit with fewer records passes.

### Driver mutants

Stronger and slower again, a mutant is a copy of the driver with one decision changed: a block not cancelled, a lifecycle one step too far, a name copied one character short. It is built with `--driver` and sealed with `--add-variant`, and the suite must fail on it at the test that checks that decision. Each mutant names the test it must fail at, and a mutant the suite lets through is a hole in the suite. One of them programs one extra page into the block below each block a write programs. When that block is free (erased, or cancelled), the whole-flash read cannot see it: the fast tier reads two longs of such a block, and the extra page lands past them. The journal names the block. **RT_read_write_block_tests** fails at the audit of each of its one-, two- and three-block writes, with the finding that a command programmed a block no expectation accounts for, and every one of its group ends passes, so only the journal catches this mutant.

The run of the v2.2.0 suite built 33 one-change driver mutants, each against the program written to catch it, and every one failed its program, so none survived. Before the run we derived from the code which test each mutant should fail first, and in 31 of the 33 the run failed first exactly there. The other two differed. In the first, two earlier tests that the same change reaches failed first, and the derived test failed after them. In the second, `format()` itself reported the damage: the format left the top block active, the mount inside it removed that block, and `format()` returned `E_BAD_BLOCKS_REMOVED` where the test expects `SUCCESS`, so the run ended at that test. A mutant shows only that the suite catches that one change, so 33 caught is not a measure of coverage.

The final run of the v2.2.1 suite built 18 one-change mutants, each a change to a line that release touched and each built to stop at its first failed test, and every one failed its program, so none survived. Before the run we named the test each should fail at, and in 17 of the 18 the run stopped exactly there. The 18th, a `deleteFile()` that leaves the blocks of the file it deletes, was named at or before test 7 of **RT_folders_api_tests** and stopped at test 5, on its own finding: `mount()` returned `E_BAD_BLOCKS_REMOVED` where the test expects `SUCCESS`, and the audit had named the blocks the delete left active in test 4.

## How a run is certified

**tools/run_tests.sh** builds and runs the suite. A certified run is a run of sealed images, made and used in three steps:

1. A `--compile-only` run compiles every program against the shipped **flash_fs.spin2** with `-D FLASH_FS_INCLUDE_TEST`, and writes **RegresssionTests/build/bin/MANIFEST.md5**: one line for each image, with its md5, its size, its program and its options (`drivertag`, `settag`, `defines`, and the v1.4 fixture where it applies).
2. A variant (a `--set`, a `--define` or a `--driver` build, including a mutant) is added with `--add-variant`. The lines already in the manifest stay as they were, and the run refuses if an image is missing or changed, or if the manifest already lists the program with those options.
3. `--prebuilt` compiles nothing. It checks the md5 and size of every image the manifest lists, then downloads and runs the images asked for. It refuses on a missing manifest, a missing image, a changed image or a program the manifest does not list with the options given.

The runner compiles nothing during a test run because the image that was built and sealed is then the image that runs. A compile at that point could differ from it by a changed file, a different compiler or a stale copy of the driver. The runner also deletes every generated copy of the driver before each build, and refuses a build when a **flash_fs.spin2** it did not place is ahead of the shipped one.

The shipped driver is the file built without the symbol. A change to the test region must leave that no-symbol build byte-identical, so that what is tested is the code that ships. The v1.4 files that **RT_read_circular_compat_tests** reads are written by the v1.4.0 driver itself, taken from its tag by the runner, and audited against the old format before they are read.

The same rule holds for the checker. Its journaled entry, `check_journaled()`, is compiled only with `FSCK_JOURNALED_CHECK`, which only the harness defines, so the audit and the FSCK in [Utilities](../UTILITIES.md) build to the same image with or without it.

A program passes when its log holds a `RESULT: PASS` line whose counts agree. The runner marks a log FAIL for any `BAD TEST COUNTS` line, for a `RESULT: FAIL` line, for a compiler message other than the banner lines, or for a timeout, and UNKNOWN for a log with no usable summary. The log of each program's last plain run is committed beside it, and [Regression Tests](README.md) gives its counts.

The final run of the v2.2.1 suite passed in every program, with images built by **pnut-ts** v1.55.13 on a #P2-EC at a 320 MHz system clock. [Regression Tests](README.md) has the counts of each program and the total.

## The wins

What the method catches that a read-back suite cannot, each with the mechanism that catches it:

| What goes wrong | Why a read back passes it | What catches it here |
| --- | --- | --- |
| A byte is wrong in a block the test never reads, or a CRC is wrong | The API reads only what the call returns | Every block an expectation accounts for is read raw and decoded, and every file byte is compared with the regenerated seed |
| A call writes one block too many, or one too few | The file reads back whole | Exactly and only: a changed block no expectation accounts for fails the audit, and `expectBlocksRewritten()` names how many blocks are rewritten, no more |
| A block is rewritten with the bytes it already holds | No byte differs, and the file reads back the same. The flash has spent an erase cycle | The journal names the block, and the strict reading fails it |
| A program lands in the body of an erased block | The block is free, and no API call reads it | The fast tier reads two longs and misses it. The journal names the block, and the strict reading fails it |
| A lifecycle, ID, link or EndPtr is wrong in a way no read follows | The file is still reachable | Rules V1 to V12 and the lifecycle ring (R2) at every audit |
| A structure that a later `mount()` would trip on | The calls before the `mount()` all pass | The group end: the full tier, `can_mount()` TRUE, a `mount()` that changes no byte, and the driver's tables against the flash |
| The driver's tables drift from the flash | The API answers from the tables | The group end compares each table entry with the raw block table |
| A cut write leaves a state `mount()` must repair | The API cannot make the state | Planted raw, and `mount()` audited across the repair: exactly the planted blocks are cancelled |

What the release says it fixed is in the [CHANGELOG](../CHANGELOG.md). The rename of a v1.4 file is an example of what the raw check is for: **RT_read_circular_compat_tests** renames and grows files the v1.4.0 driver wrote, and reads each head raw against the format's CRCs.

### Time and wear

The journal changes what an audit reads. A fast `check()` is two short raw reads for each of the 3,968 blocks (7,936 reads), and a whole read of each block it classes active, or inactive and not erased. A journaled `auditEnd()` reads the named blocks whole, any block whose entry is not clean, and the first 34 longs of each active head. It sends no erase and no program, and the window adds one 4-byte read.

| Run, on the P2 Edge Module | Whole-flash audit | Journaled audit |
| --- | --- | --- |
| **RT_full_flash_tests**, the same tests in both runs | about 24 min | 8 min 55 s |
| The 30 programs | about 2 h 28 min | 2 h 07 min |

**NOTE:** *The whole-flash times were measured with an earlier version of the test harness than the journaled times.*

The journaled audit, in the final run of each release's suite:

| Run, on the P2 Edge Module | v2.2.0 suite | v2.2.1 suite |
| --- | --- | --- |
| **RT_full_flash_tests** | 8 min 55 s | 11 min 41 s |
| All the programs | 2 h 07 min, 30 programs | 2 h 34 min, 32 programs: the two that test the bus instrument included |

A whole-flash read grows with the blocks in use, because it reads each active block whole, so the time the journal saves is largest on a full flash. **RT_full_flash_tests** audits every call on a full flash, and its run is nearly two thirds shorter. In the other programs the flash is mostly empty and the whole-flash read is already quick, so the journal adds checks there and saves little time.

### The result gate

**tools/check_style.sh** keeps a test from passing on a result nobody looked at, with two rules over the regression sources and no allow-list:

| Rule | Fails when |
| --- | --- |
| L3 | a statement is only a call of a method declared with a return value: the value is dropped, so a failed call passes |
| L4 | an `evaluate` call compares a value with itself, or two constants: such a check cannot fail |

A method whose result has no use declares no return value. A third rule, L5, forbids a method call in an arm of a ternary in those sources: Spin2 evaluates both arms and then selects, so `x ? f() : g()` calls both. Every result is compared with the value the test intends, which is never the driver's answer. In **RT_utilities** a program's `RESULT:` line says PASS only when no test failed and the counts agree, and the runner turns any `BAD TEST COUNTS` into a FAIL.

## Its limits

The suite certifies the flash against the rules of [Checking a flash](../THEOPSv2.md#checking-a-flash-v), on the hardware it runs on.

- **The rules are the driver's contract.** The rules V1 to V12 come from what the driver writes, call by call, so a flaw in the intended format is not reported as a violation. The checker and the driver also share one SPI read, through the raw methods. A block read wrongly shows up as a CRC failure, which the checker reports, but a misread that a CRC accepts would not show.

- **J7's second arm has no negative.** J7 fails an erase or a program below the file system, and past it. The step for the boot image sends an erase that the chip ignores, so the check is shown to fail and the boot image is never at risk. No step exercises the arm for a block past the file system: at the default `LAST_BLOCK` the file system ends at the flash's last block, so no 24-bit address lies past it. No test sends an erase or a program that reaches the chip outside the file system. The driver's range check is tested separately, by handing its programming primitives a block below the file system, which they must refuse.

- **The fast tier is blind to the body of an erased or cancelled block.** `check()` reads two longs of such a block. Without the journal, a program into its body shows only in the full tier's digest, which `auditGroupEnd()` compares across the unmount and mount, and not against the audits before it. A snapshot taken by the fast tier cannot tell the body changed. Where the journal runs, it names the block, but if the logger misses the frame, nothing later does.

- **Some audits read the whole flash instead of the journal.** These are the two programs that opt out, every call too large for the window (a file of more than 106,156 bytes, the fill of a full flash), and `auditFormatted()`. The whole-flash read is the fast tier, with the same blind spot. The harness header describes a block that is cancelled at the begin, programmed by the call with the bytes it held and cancelled again: it reads as it read at the begin in every byte, and no rule sees it. A separate seed for each case is the defense, and only where the journal runs is that case named.

- **The journal names writes, and reads only by count.** Its records are the erase, the page program and the write enable, and the opcodes the driver never sends. The reads are counted, not kept: J4 needs one read decoded, and no check names a read the driver should not have made. The journal also names the command rather than its effect: an erase the chip ignores is in it, and what the chip did is proved only by the raw read.

- **One cog audits at a time, and one cog owns the journal.** A program with several cogs audits at the join of the cogs, so the outcome of a race is proved but the interleavings between joins are not. Only the owner cog uses the journal, and the journal holds cog 7 and a hub lock, which is why the two programs above do not use it.

- **Moves are counted round a ring of three.** A block moved more than once in one audit leaves a lifecycle that tells its moves only modulo three, so for more than three unnamed allocations one block's count can fall short of its moves, though its bytes are proved. Three moves of one block return it to the lifecycle of the begin. Under a bound of three or more the audit counts that as three moves, and it cannot tell them from one move that did not advance the lifecycle, so the fault tests and the driver mutants of the lifecycle lines are the check on that. Under a smaller bound, or none, the audit fails the copy. A first block with no body block on the flash is not marked a fork by the checker, and once cancelled its bytes are not compared.

- **The pattern repeats every 65,536 bytes.** `patternByte()` mixes in the offset divided by 256 and takes the low byte, so bytes displaced by a multiple of 65,536 read the same. A shift of that size in the driver would pass the data check, though the blocks, links and lengths of the file would fail it.

- **A power cut is simulated.** The leftovers of a power cut are planted raw, and a flash timeout is injected at each step of a commit, but no test cuts the power.

- **One board, one flash.** The suite has been run on one board and one flash, a #P2-EC at 320 MHz with a W25Q128JV, with images built by **pnut-ts**. A **FlexSpin** build of the driver, the utilities and the folder object compiles, but the suite does not: the bus instrument uses `LOCKCHK`, a pnut built-in that FlexSpin does not define, so the test programs build with **pnut-ts** only.

- **Capacity.** An audit holds 20 expectations, 128 data runs and 32 recorded violations, and shows the first 24 findings. More expectations, runs or violations than that fail the audit, so none is dropped silently, and the findings past 24 are counted but not shown.

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](../CONTRIBUTING.md)

*Last Updated: 2026-12-09*

---

> If you find this kind of written explanation useful, helpful I would be honored by your helping me out for a couple of :coffee:'s or :pizza: slices -or- you can support my efforts by contributing at my Patreon site!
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
