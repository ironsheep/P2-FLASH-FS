# P2-FLASH-FS - How to contribute code you write
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

## Table of Contents

On this Page:

- [Contributing](#contributing) - why your help is welcome
- [How to make a clean pull request](#how-to-make-a-clean-pull-request) - the steps, from fork to merge
  - [What a pull request must pass](#what-a-pull-request-must-pass) - the four checks, and the rule for the test region
- [Running the regression tests](#running-the-regression-tests) - before you run, the runner and its options
  - [Adding a test](#adding-a-test) - audit each call on the raw flash, then read it back through the API
  - [Adding a folder test](#adding-a-folder-test) - audit a folder call by the names it leaves
  - [Determine debug output routing](#determine-debug-output-routing-rt_spin2-files) - the two lines every program keeps, and where to send the output
- [How to Contribute](#how-to-contribute) - file an issue, or send a pull request

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [API Reference](flash_fs.txt) - every driver method, its parameters and error codes
- [Folders](FOLDERS.md) - the folder object: paths, folders, handles and its methods
- [Folder API Reference](flash_fs_folders.txt) - every method of the folder object
- [Utilities](UTILITIES.md) - the audit and the FSCK, for a flash that may be damaged
- [Theory of Operations](THEOPSv2.md) - block formats, life cycles, mount, wear leveling and the rules V1 to V12
- [Change Log](CHANGELOG.md) - what each release changed
- [Regression Tests](RegresssionTests/README.md) - the test programs, their logs and counts
- [Test Coverage](RegresssionTests/COVERAGE.md) - which program checks which method and behavior
- [Regression Suite Theory of Operations](RegresssionTests/THEOPS.md) - how the suite checks the flash against the format rules, and what it cannot see

## Contributing

If you want to contribute to our project and make it better, your help is very welcome. Useful contributions include bug reports, feature requests and pull requests. The steps below take a change from fork to merge, and show how to run and extend the regression tests of this driver for the Parallax Propeller 2 [P2 or P2X8C4M64P].

### How to make a clean pull request

- Create a personal fork of this project on GitHub.
- Clone the fork on your local machine. Your remote repo on GitHub is called `origin`.
- Add the original repository as a remote called `upstream`.
- If you created your fork a while ago be sure to pull upstream changes into your local repository.
- Create a new branch to work on! Branch from `main`.
- Implement/fix your feature, comment your code.
- Follow the code style of the project, including indentation. The formatter and the style gate below check it for you.
- Build the driver, the folder object, the demos and the example with **pnut-ts**: `pnut-ts flash_fs.spin2 && pnut-ts flash_fs_folders.spin2 && pnut-ts -d flash_fs_demo.spin2 && pnut-ts flash_fs_folders_demo.spin2 && pnut-ts -d -I . examples/flash_fs_folders_example.spin2`. Each should compile with no warnings. The folder demo is compiled without `-d`: it uses the programming port for its terminal.
- If you changed a doc comment of the driver or the folder object, regenerate its interface document, **flash_fs.txt** or **flash_fs_folders.txt**. Never edit one by hand. Run `node tools/spin2_docgen.js flash_fs.spin2 flash_fs_folders.spin2`, or open the `.spin2` file in VS Code and have the Spin2 extension generate its documentation. Either way the page is written beside the source.
- Run the regression tests (see [Running the regression tests](#running-the-regression-tests)): **tools/run_tests.sh** compiles every program in **RegresssionTests/** and the audit and the FSCK, and on a Mac with a Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) attached it also downloads and runs each one, capturing its log. `tools/run_tests.sh --help` shows the options.
- Write or adapt tests as needed.
- Add or change the documentation as needed.
- Squash your commits into a single commit with git's [interactive rebase](https://help.github.com/articles/interactive-rebase). Create a new branch if necessary.
- Push your branch to your fork on GitHub, the remote `origin`.
- From your fork open a pull request against the project's `main` branch.
- If the maintainer requests further changes just push them to your branch. The PR will be updated automatically.
- Once the pull request is approved and merged you can pull the changes from `upstream` to your local repo and delete your extra branch(es).

Last, write your commit messages in the present tense. A commit message states what the commit does to the code.

#### What a pull request must pass

Run these four from the top of your clone before you push:

| Check | What it holds you to |
| --- | --- |
| `tools/check_style.sh` | The Spin2 style gate over every tracked `.spin2` file (Jon McPhalen's demo and the bus instrument are left out) and over the `spin2` examples in the pages, with the project's rules L1 to L5. L2 writes every preprocessor directive in lower case. L3 to L5 hold the programs in **RegresssionTests/**: L3 allows no call whose result is dropped, L4 no check of a value against itself or against two constants, and L5 no call in an arm of a ternary, because Spin2 evaluates both arms |
| `tools/check_docs.sh` | The pages against the source: the public methods and error codes of the driver and the folder object, the version strings, and the pass and fail counts in [Regression Tests](RegresssionTests/README.md) against the logs. It ends with `RESULT: CLEAN` |
| `node tools/spin2_format.js --check FILE.spin2 ...` | Every changed `.spin2` file is as the Spin2 extension's formatter leaves it. Without `--check` the script rewrites the file. A formatter pass must leave every built image byte-identical |
| `node tools/spin2_docgen.js flash_fs.spin2 flash_fs_folders.spin2` | The two `.txt` pages are regenerated from the `''` comments. Run it after any change to a doc comment, then look at what `git diff` shows |

The two `node` tools run the Spin2 VS Code extension from the command line, so the extension has to be installed on the machine (they look in `~/.vscode-server/extensions` and `~/.vscode/extensions`, or in the folder `SPIN2_EXTENSION_DIR` names).

One more rule applies when you touch the test region, the `#ifdef FLASH_FS_INCLUDE_TEST` block at the end of **flash_fs.spin2**: a build without the symbol has to stay byte-identical. That build is the driver that ships, and the region exists only so the tests can reach inside it. Compile **flash_fs.spin2** with `pnut-ts` before and after your change, with no `-D` and a different `-o` file each time, and compare the two images with `cmp`. [How a run is certified](RegresssionTests/THEOPS.md#how-a-run-is-certified) says why the rule exists.

### Running the regression tests

The programs compile the shipped **flash_fs.spin2**, with its test region built in: the raw block methods and the controls that sit between `#ifdef FLASH_FS_INCLUDE_TEST` and the end of the file. **tools/run_tests.sh** compiles each program with **pnut-ts** and `-D FLASH_FS_INCLUDE_TEST`, and on the macOS host downloads and runs each one with **pnut-term-ts**, then judges its log. A plain run makes no copy of the driver, and the repository's **flash_fs.spin2** is only ever read; a driver built without the symbol has none of the test region and is the image that ships.

**WARNING:** *Before you run a program on a board, know what it does to the flash.*

- **It formats.** Every program but three calls `format()` early in its run, which cancels every file in the filesystem (blocks `$080` to `$FFF`). The three are the bus instrument's two, **RT_bus_log_tests** and **RT_bus_journal_tests**, and **RT_read_circular_compat_tests**, which reads the files the v1.4.0 driver left on the flash. The boot image in the first 512 KB sits below the filesystem and is not touched: **RT_full_flash_tests** and **RT_fsck_utility_tests** read the block just below it and check that it did not change. Anything you keep on the board's flash above that is lost, and every run spends erase cycles of the chip. **RT_full_flash_tests** fills the whole filesystem, and the suite as a whole erases a great deal, so use a board you can spare the wear on.
- **The tools.** **pnut-ts** compiles (the release is certified with v1.55.13). The suite builds with **pnut-ts** only: the bus instrument in `RegresssionTests/instrument/` uses `LOCKCHK`, which **FlexSpin** does not define. The shipped sources compile with FlexSpin; the test programs do not. **pnut-term-ts** downloads and runs, in `--headless` mode. Both go on your `PATH`: the runner stops with a message when either is missing, and `--compile-only` needs only **pnut-ts**. **RT_read_circular_compat_tests** also needs the `v1.4.0` tag in your clone.
- **The port.** The runner names none and leaves the choice to **pnut-term-ts**; an exit 1 from it the runner reports as a port problem. With more than one P2 attached, give `--plug DEVICE` on every run (`pnut-term-ts -n` lists the devices). A run through a plug works in `RegresssionTests/build/plug-DEVICE/`, so two runners on two boards never share a session log.
- **The timeout.** Each program gets 600 seconds by default (`--timeout SECONDS` changes it), and five programs need more on a #P2-EC at 320 MHz. **RT_full_flash_tests** took 11 min 41 s (701 s), and **RT_fsck_utility_tests**, **RT_power_loss_tests**, **RT_folders_fixes_tests** and **RT_bad_block_tests** took about 35 min, 29 min, 14 min and 13 min. Give `--timeout 3600` for a whole run, and raise it if your setup is slower.
- **The host.** The runner's default is `--run` on macOS and `--compile-only` anywhere else. On another host, add `--run` yourself.

```bash
# compile every program and the audit and the FSCK, do not run anything (the default off the macOS host)
tools/run_tests.sh --compile-only

# compile, download, run and judge every program (the default on the macOS host)
tools/run_tests.sh --run

# one program only
tools/run_tests.sh --run RT_rmw_extended_tests

# one program, on one of several attached boards
tools/run_tests.sh --run --plug <device> RT_rmw_extended_tests

# run the suite with a driver built another way (replaces the default value of a CON constant)
tools/run_tests.sh --run --set HANDLE_BASE=1
tools/run_tests.sh --run --set MAX_FILES_OPEN=1 RT_single_handle_smoke_tests

# run the images a --compile-only run built, compiling nothing
tools/run_tests.sh --prebuilt

# judge a log you already have, compiling and running nothing
tools/run_tests.sh --judge RegresssionTests/RT_rmw_extended_tests.log
```

| Option | What it does |
| --- | --- |
| `--compile-only` / `--run` | compile only, or compile, download, run and capture |
| `--prebuilt` | compile nothing: check the md5 of every image listed in `RegresssionTests/build/bin/MANIFEST.md5`, then download and run those images. It refuses on a missing or changed image |
| `--set NAME=VALUE` | replace the default value of the CON constant NAME in a copy of the driver, written to `RegresssionTests/build/set/` |
| `--define SYMBOL` | define a preprocessor symbol for every program (for example `FULL_FLASH_GUARD_ONLY`) |
| `--timeout SECONDS` | per-program run timeout (default 600) |
| `--plug DEVICE` | the PropPlug to download through, for a run with more than one P2 attached. It goes with `--run` or `--prebuilt` |
| `--add-variant` | with `--compile-only` and one or more of `--set`, `--define` and `--driver`: build that variant of the named programs and add its images to the manifest beside the plain ones, so that `--prebuilt` with the same options runs them without compiling. A variant the manifest already lists is refused |
| `--new-manifest` | with `--compile-only`: replace a manifest that holds variant images. Without it, a plain build refuses to drop them |
| `--driver FILE` | test this driver file instead of the repository's `flash_fs.spin2`, from a copy written to `RegresssionTests/build/driver/` |
| `--judge LOGFILE` | judge an existing log and compile nothing |

The runner prints one line per program: `PASS`, `FAIL`, `UNKNOWN` (no usable summary in the log) or, in compile-only mode, `COMPILED`; and a `TOTAL` line. It exits 0 when every program passed or compiled. A program passes when its log carries a `RESULT: PASS` line with equal counts. A plain run writes the log to `RegresssionTests/<program>.log`, replacing the tracked log; a run with `--set`, `--driver` or `--define` writes under `RegresssionTests/build/` so a tracked log is only replaced by a plain run. A generated copy of the driver exists only for the build that asked for it, and the runner deletes every old copy first, so a stale copy is never built in place of the shipped file. `tools/run_tests.sh --help` lists everything.

**RT_read_circular_compat_tests** reads files that the v1.4 driver wrote. Before it, the runner takes **flash_fs.spin2** from the `v1.4.0` tag, compiles **RegresssionTests/fixtures/populate_v14.spin2** against it and runs it, so the files on the flash are the ones that driver writes.

The [Regression Tests](RegresssionTests/README.md) page lists every program and its result, and [Test Coverage](RegresssionTests/COVERAGE.md) says which program checks what on the flash.

#### Adding a test

The suite audits each call that changes the flash: a test reads the flash raw, checks that the call changed what it should and nothing more, then reads the result back through the API. The harness for that is **RegresssionTests/RT_audit_utilities.spin2**, which sits on the checker, **flash_fs_fsck_utility.spin2**, and is shared by the driver programs and the folder programs. [Regression Suite Theory of Operations](RegresssionTests/THEOPS.md) explains the audit, the chain between audits, the seeded data and the bus journal that a new test relies on. A new test follows this pattern:

1. Format the flash when the program starts, and write the files a test reads through the harness's write helpers, with a seed. Every byte a test writes is regenerated from its seed, so the harness can compare each byte of the flash with what it should hold.
2. Around each call that changes the flash, call `auditBegin()`, make the call, declare what it should have changed, and call `auditEnd()`. It fails on any rule the flash breaks, any expectation not met, and any block that changed which no expectation accounts for.
3. Read the result back through the API, against the audited flash.
4. End each group of tests with `auditGroupEnd()`, which checks every block, proves the flash mounts, and proves `unmount()` and `mount()` change nothing.
5. A call that must be refused is audited too: declare `expectNoChange()`.
6. Anything the API can write is written through it. Only a state the API cannot make (a damaged block, a power cut's leftovers, a v1.4 file) is planted with `raw_write_block()` and `raw_clear_bits()`, with the CRCs computed from [Checking a flash](THEOPSv2.md#checking-a-flash-v).

Every result a test gets is compared with the value the test intends, and the style gate fails a call whose result is dropped. Here is a whole program that follows the pattern. It renames one file, and the helper `renameSucceeds()` is the same shape as the one in **RT_rename_delete_tests.spin2**:

```spin2
CON

    _CLKFREQ      = 320_000_000

    ' cog 7 is the audit's bus logger and takes no debug interrupt; the debugger's receive pin is moved off P63
    DEBUG_COGS    = %0111_1111
    DEBUG_PIN_RX  = 54

OBJ
    flash       : "flash_fs"
    audit       : "RT_audit_utilities"
    utils       : "RT_utilities"

CON

    DATA_BYTES  = 64                                                            ' bytes of the file the test renames
    SEED_DATA   = 21                                                            ' the seed of its bytes

DAT

oldName         BYTE    "old.txt", 0
newName         BYTE    "new.txt", 0

PUB go() | status
'' Format, mount, then rename one file under audit and read the result back.

' Local Variables:
' @local status - what format() and mount() returned

    status := flash.format()
    if status == flash.SUCCESS
        status := flash.mount()

    if status == flash.SUCCESS
        utils.startTestGroup(@"rename() of a closed file")
        utils.startTest(@"format() leaves a formatted flash")
        utils.evaluateSingleValue(audit.auditFormatted(), @"auditFormatted()", TRUE)

        utils.startTest(@"set up the file")
        utils.evaluateSubValue(audit.writeFile(@oldName, DATA_BYTES, SEED_DATA), @"writeFile()", TRUE)

        renameSucceeds(@oldName, @newName)

        utils.startTest(@"the new name holds the file and the old name is gone")
        utils.evaluateSubValue(flash.exists(@newName), @"exists() of the new name", TRUE)
        utils.evaluateSubValue(flash.exists(@oldName), @"exists() of the old name", FALSE)
        utils.evaluateSubValue(flash.file_size(@newName), @"file_size() of the new name", DATA_BYTES)

        utils.startTest(@"the group's flash is whole and mount-stable")
        utils.evaluateSubValue(audit.auditGroupEnd(), @"auditGroupEnd()", TRUE)
    else
        utils.startTest(@"format() and mount()")
        utils.evaluateResultNegError(status, flash.SUCCESS)

    utils.ShowTestResult(@"RT_example_tests")

PRI renameSucceeds(pOldName, pNewName) | status, errCode
' Rename a file as a test that passes when rename() and error() report SUCCESS and the audit finds the head block rewritten under the new name and nothing else changed.

' @param pOldName - address of zstring with the name of the file
' @param pNewName - address of zstring with the name to give it

' Local Variables:
' @local status - what rename() returned
' @local errCode - error() after rename()

    utils.startTest(@"rename() of a closed file")
    audit.auditBegin()
    audit.allocates(audit.AUDIT_ONE_BLOCK)              ' the new head takes a block the driver picks, which may move a block first
    status := flash.rename(pOldName, pNewName)
    errCode := flash.error()                            ' read before anything else calls the driver
    utils.evaluateSubStatus(status, @"rename()", flash.SUCCESS)
    utils.evaluateSubStatus(errCode, @"error() after rename()", flash.SUCCESS)
    audit.expectRenamed(pOldName, pNewName)
    utils.evaluateSubValue(audit.auditEnd(), @"auditEnd(): the head block was rewritten under the new name, exactly and only", TRUE)
```

In `renameSucceeds()` the pattern is everything from `audit.auditBegin()` to `audit.auditEnd()`: begin, record the allocations the call makes, make the call and keep its status and `error()`, check both against what the test intends, declare what the call changed, and end. The driver picks the block as it does for any user, and the audit proves any block that pick moved. `go()` around it is the setup and the group end that every program repeats. The two top lines of the program's CON, `DEBUG_COGS` and `DEBUG_PIN_RX`, are required, as [Determine debug output routing](#determine-debug-output-routing-rt_spin2-files) explains. For a real starting point, copy **RT_rename_delete_tests.spin2**: it has the helpers for a call that succeeds, a call that is refused, a file made under audit and a group end, and it is small enough to read in one sitting.

A test records its verdicts with **RT_utilities.spin2**, which keeps the pass and fail counts and prints the `RESULT:` line that the runner judges. Name the file `RT_<what>_tests.spin2`, and the runner picks it up with the others. The top of **RT_audit_utilities.spin2** lists every expectation and helper and says what each checks. When you add a program, add its row to [Regression Tests](RegresssionTests/README.md) and its behaviors to [Test Coverage](RegresssionTests/COVERAGE.md); the run's log gives its counts.

A program that cannot spare cog 7 or a hub lock for the logger defines and exports `AUDIT_NO_JOURNAL` (`#define AUDIT_NO_JOURNAL`, then `#pragma exportdef AUDIT_NO_JOURNAL`, before its CON) and its audits read the whole flash instead. Two programs do, **RT_read_write_8cog_tests** and **RT_mount_state_tests**, because each starts a worker on every other cog. Leave it out of a new program unless you need all eight cogs: the journal sees things the whole-flash read cannot.

#### Adding a folder test

A program for the folder object declares **RegresssionTests/RT_folders_utilities.spin2** as its `utils`, where a driver program declares **RT_utilities**. The folder harness holds the one **RT_utilities** instance, and its header asks the program to declare the folder object and the driver with no overrides, so that the two are one driver with one set of handles. A folder program never declares **RT_utilities** itself. It declares **RT_audit_utilities** beside them, as **RT_folders_api_tests.spin2** does.

A folder call is audited by the names it leaves. The folder object stores a file under its full path from the root, so the helper resolves the path you give it, relative or absolute, to the name the driver will hold. It wraps the call in `auditBegin()` and `auditEnd()` and declares the names the call should leave: `expectRenamed()` for `rename()` and `moveFile()`, `expectNewFile()` for `create_file()` and `copyFile()` (or `expectFileReplaced()` for `copyFile()` over an existing file), `expectFileRemoved()` for `deleteFile()`, and `expectNoChange()` when the call fails. The helpers are `createFile()`, `renameFile()`, `deleteFile()`, `moveFile()`, `copyFile()`, `auditedOpen()`, `auditedOpenCircular()`, `auditedWrite()`, `auditedClose()` and `auditedFlush()`, and each returns the status or handle the call returned.

The audit proves only that the flash agrees with the outcome the call reported. A call that fails where it should have succeeded is audited as a change of no block, and that audit passes. So compare the status the helper returns with the one the test intends. End a group with `utils.auditGroupVerdict()`, which checks that every audited call of the group changed the flash as it declared, and then runs the full audit. Name the file `RT_folders_<what>_tests.spin2`, and copy **RT_folders_api_tests.spin2** as your starting point.

#### Determine debug output routing (RT_*.spin2 files)

At the head of each program in **RegresssionTests/** that uses the bus logger, the top CON holds two lines that you leave alone:

```spin2
    ' cog 7 is the audit's bus logger and takes no debug interrupt; the debugger's receive pin is moved off P63
    DEBUG_COGS    = %0111_1111
    DEBUG_PIN_RX  = 54
```

The audit's logger runs on cog 7 and never prints, so `DEBUG_COGS` leaves cog 7 out of the cogs that take the debug interrupt. `DEBUG_PIN_RX = 54` moves the debugger's receive pin off P63, as the header of **RegresssionTests/instrument/isp_bus_monitor.spin2** asks of every program that arms it. The logger's receiver sits on P57 and reads the flash's DI (P59) and CLK (P60) through its input selectors, and the logger reads CS (P61) directly. It does not watch DO (P58).

Below those lines is a commented block that sends the debug output to a pin pair, for logging on a Raspberry Pi. As written it does not fit these programs: uncommenting it redefines `DEBUG_PIN_RX`, and the compiler refuses a constant defined twice (`Expected a unique constant name`). It also sets `DEBUG_PIN_TX = 57`, which is the logger's receiver pin. To route the output with the logger in use, keep the two lines above and add only the transmit pin and the other settings, on a pin the logger does not use:

```spin2
    ' debug via serial to an external logger: any free pin except P57 and P58 to P61
    DEBUG_PIN_TX = 55
    DEBUG_WINDOWS_OFF = -1      ' no debug windows showing
    DEBUG_BAUD = 2_000_000      ' comms at 2Mbit
```

With the block commented out, the debug output goes to the terminal over the programming port, where **pnut-term-ts** or the compiler's debug window shows it. **RT_read_write_8cog_tests** and **RT_mount_state_tests** have no logger, so they have none of these lines, and their commented block (pins 56 and 57, as I wire them to the Raspberry Pi) uncomments as it stands.

We're excited to see what changes you would like to contribute!

*(Special Thanks to [Marc Diethelm](https://github.com/MarcDiethelm) for this initial content for this page.)*

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](CONTRIBUTING.md)

*Last Updated: 2026-12-09*

---

> If you like my work and/or this has helped you in some way then feel free to help me out for a couple of :coffee:'s or :pizza: slices!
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
