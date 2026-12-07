# P2-FLASH-FS - How to contribute code you write
Flash FS - a filesystem for the FLASH chip on the P2 Edge Module.

![Project Maintenance][maintenance-shield]

[![License][license-shield]](LICENSE)

## Table of Contents

On this Page:

- [Contributing](#contributing) - why your help is welcome
- [How to make a clean pull request](#how-to-make-a-clean-pull-request) - the steps, from fork to merge
- [Running the regression tests](#running-the-regression-tests) - the runner, its options and the debug routing
  - [Adding a test](#adding-a-test) - audit each call on the raw flash, then read it back through the API
  - [Determine debug output routing](#determine-debug-output-routing-rt_spin2-files) - send the test output to a logging pin pair or to the debug window
- [How to Contribute](#how-to-contribute) - file an issue, or send a pull request

Additional pages:

- [README](README.md) - the top page, with every page by topic
- [Regression Tests](RegresssionTests/README.md) - the test programs and their results
- [Test Coverage](RegresssionTests/COVERAGE.md) - which program checks which method and behavior
- [Regression Suite Theory of Operations](RegresssionTests/THEOPS.md) - how the suite proves the flash is right, and what it cannot see
- [Utilities](UTILITIES.md) - the audit and the FSCK, which the tests use as their checker
- [CHANGELOG](CHANGELOG.md) - the release history

## Contributing

If you want to contribute to our project and make it better, your help is very welcome. Useful contributions include bug reports, feature requests and pull requests. The steps below take a change from fork to merge, and show how to run and extend the regression tests of this driver for the Parallax Propeller 2 [P2 or P2X8C4M64P].

### How to make a clean pull request

- Create a personal fork of this project on GitHub.
- Clone the fork on your local machine. Your remote repo on GitHub is called `origin`.
- Add the original repository as a remote called `upstream`.
- If you created your fork a while ago be sure to pull upstream changes into your local repository.
- Create a new branch to work on! Branch from `main`.
- Implement/fix your feature, comment your code.
- Follow the code style of the project, including indentation.
- Build the driver, the folder object, the demos and the example with **pnut-ts**: `pnut-ts flash_fs.spin2 && pnut-ts flash_fs_folders.spin2 && pnut-ts -d flash_fs_demo.spin2 && pnut-ts flash_fs_folders_demo.spin2 && pnut-ts -d -I . examples/flash_fs_folders_example.spin2`. Each should compile with no warnings. The folder demo is compiled without `-d`: it uses the programming port for its terminal.
- If you changed a doc comment of the driver or the folder object, regenerate its interface document, **flash_fs.txt** or **flash_fs_folders.txt**, with the Spin2 extension for VS Code: open the `.spin2` file and have the extension generate its documentation, which it writes beside the source. **tools/check_docs.sh** reports a document that no longer matches its source.
- Run the regression tests (see [Running the regression tests](#running-the-regression-tests)): **tools/run_tests.sh** compiles every program in **RegresssionTests/** and the audit and the FSCK, and on a Mac with a Parallax P2 Edge Module (#P2-EC, or the #P2-EC32MB) attached it also downloads and runs each one, capturing its log. `tools/run_tests.sh --help` shows the options.
- Write or adapt tests as needed.
- Add or change the documentation as needed.
- Squash your commits into a single commit with git's [interactive rebase](https://help.github.com/articles/interactive-rebase). Create a new branch if necessary.
- Push your branch to your fork on GitHub, the remote `origin`.
- From your fork open a pull request against the project's `main` branch.
- If the maintainer requests further changes just push them to your branch. The PR will be updated automatically.
- Once the pull request is approved and merged you can pull the changes from `upstream` to your local repo and delete your extra branch(es).

Last, write your commit messages in the present tense. A commit message states what the commit does to the code.

### Running the regression tests

The programs compile the shipped **flash_fs.spin2**, with its test region built in: the raw block methods and the controls that sit between `#ifdef FLASH_FS_INCLUDE_TEST` and the end of the file. **tools/run_tests.sh** compiles each program with **pnut-ts** and `-D FLASH_FS_INCLUDE_TEST` (**FlexSpin** takes `-DFLASH_FS_INCLUDE_TEST`), and on the macOS host downloads and runs each one with **pnut-term-ts**, then judges its log. A plain run makes no copy of the driver, and the repository's **flash_fs.spin2** is only ever read; a driver built without the symbol has none of the test region and is the image that ships.

```bash
# compile every program and the audit and the FSCK, do not run anything (the default off the macOS host)
tools/run_tests.sh --compile-only

# compile, download, run and judge every program (the default on the macOS host)
tools/run_tests.sh --run

# one program only
tools/run_tests.sh --run RT_rmw_extended_tests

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
| `--add-variant` | with `--compile-only` and one or more of `--set`, `--define` and `--driver`: build that variant of the named programs and add its images to the manifest beside the plain ones, so that `--prebuilt` with the same options runs them without compiling. A variant the manifest already lists is refused |
| `--new-manifest` | with `--compile-only`: replace a manifest that holds variant images. Without it, a plain build refuses to drop them |
| `--driver FILE` | test this driver file instead of the repository's `flash_fs.spin2`, from a copy written to `RegresssionTests/build/driver/` |
| `--judge LOGFILE` | judge an existing log and compile nothing |

The runner prints one line per program: `PASS`, `FAIL`, `UNKNOWN` (no usable summary in the log) or, in compile-only mode, `COMPILED`; and a `TOTAL` line. It exits 0 when every program passed or compiled. A program passes when its log carries a `RESULT: PASS` line with equal counts. A plain run writes the log to `RegresssionTests/<program>.log`, replacing the tracked log; a run with `--set`, `--driver` or `--define` writes under `RegresssionTests/build/` so a tracked log is only replaced by a plain run. A generated copy of the driver exists only for the build that asked for it, and the runner deletes every old copy first, so a stale copy is never built in place of the shipped file. `tools/run_tests.sh --help` lists everything.

**RT_read_circular_compat_tests** reads files that the v1.4 driver wrote. Before it, the runner takes **flash_fs.spin2** from the `v1.4.0` tag, compiles **RegresssionTests/fixtures/populate_v14.spin2** against it and runs it, so the files on the flash are the ones that driver writes. The tag must be in your clone.

Running a program needs a P2 Edge on a serial port of the computer. `--compile-only` needs none and checks only that every program compiles against the driver. The [Regression Tests](RegresssionTests/README.md) page lists every program and its result, and [Test Coverage](RegresssionTests/COVERAGE.md) says which program checks what on the flash.

#### Adding a test

The suite audits each call that changes the flash: a test reads the flash raw, checks that the call changed what it should and nothing more, then reads the result back through the API. The harness for that is **RegresssionTests/RT_audit_utilities.spin2**, which sits on the checker, **flash_fs_fsck_utility.spin2**, and is shared by the driver programs and the folder programs. [Regression Suite Theory of Operations](RegresssionTests/THEOPS.md) explains the audit, the chain between audits, the seeded data and the bus journal that a new test relies on. A new test follows this pattern:

1. Format the flash when the program starts, and write the files a test reads through the harness's write helpers, with a seed. Every byte a test writes is regenerated from its seed, so the harness can compare each byte of the flash with what it should hold.
2. Around each call that changes the flash, call `auditBegin()`, make the call, declare what it should have changed, and call `auditEnd()`. It fails on any rule the flash breaks, any expectation not met, and any block that changed which no expectation accounts for.
3. Read the result back through the API, against the audited flash.
4. End each group of tests with `auditGroupEnd()`, which checks every block, proves the flash mounts, and proves `unmount()` and `mount()` change nothing.
5. A call that must be refused is audited too: declare `expectNoChange()`.
6. Anything the API can write is written through it. Only a state the API cannot make (a damaged block, a power cut's leftovers, a v1.4 file) is planted with `raw_write_block()` and `raw_clear_bits()`, with the CRCs computed from [Checking a flash](THEOPSv2.md#checking-a-flash-v).

```spin2
OBJ
    flash   : "flash_fs"
    fsck    : "flash_fs_fsck_utility"
    audit   : "RT_audit_utilities"
    utils   : "RT_utilities"

PRI test_example()

    audit.auditBegin()
    flash.rename(@"old.txt", @"new.txt")
    audit.expectRenamed(@"old.txt", @"new.txt")
    utils.evaluateSubValue(audit.auditEnd(), @"rename() changed the head block and nothing else", TRUE)
```

A test records its verdicts with **RT_utilities.spin2**, which keeps the pass and fail counts and prints the `RESULT:` line that the runner judges. Name the file `RT_<what>_tests.spin2`, and the runner finds it. The top of **RT_audit_utilities.spin2** lists every expectation and helper and says what each checks. When you add a program, add its row to [Regression Tests](RegresssionTests/README.md) and its behaviors to [Test Coverage](RegresssionTests/COVERAGE.md); the run's log gives its counts.

#### Determine debug output routing (RT_*.spin2 files)

At the head of each of the **RT_*.spin2** test files you want to run look for the debug output lines:

```spin2
{
    ' debug via serial to RPi (using RPi gateway pins)
    DEBUG_PIN_TX = 57           ' GRY GPIO 10
    DEBUG_PIN_RX = 56           ' WHT GPIO 8 (gnd is BLK GPIO 6)
    DEBUG_WINDOWS_OFF = -1      ' no debug windows showing
    DEBUG_BAUD = 2_000_000      ' comms at 2Mbit
'}
```

These lines when uncommented route the debug serial to pins 56 and 57 which I connect to the Raspberry Pi for logging as there is a lot of output from the test runs.

In their present form (commented out) the debug output just goes to the debug window where you are running the compiler.

We're excited to see what changes you would like to contribute!

*(Special Thanks to [Marc Diethelm](https://github.com/MarcDiethelm) for this initial content for this page.)*

## How to Contribute

This is a project supporting our P2 Development Community. Please feel free to contribute to this project. You can contribute in the following ways:

- File **Feature Requests** or **Issues** (describing things you are seeing while using our code) at the [Project Issue Tracking Page](https://github.com/ironsheep/P2-FLASH-FS/issues)
- Fork this repo and then add your code to it. Finally, create a Pull Request to contribute your code back to this repository for inclusion with the projects code. See [CONTRIBUTING](CONTRIBUTING.md)

*Last Updated: 2026-12-07*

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
