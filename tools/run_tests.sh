#!/usr/bin/env bash
#
# run_tests.sh - hook-enabled test build and regression runner.
#
# Compiles the regression programs against the shipped flash_fs.spin2, defining
# FLASH_FS_INCLUDE_TEST (pnut-ts -D FLASH_FS_INCLUDE_TEST) so the driver's test region
# (the raw block methods and the regression controls) is built in. A plain build generates
# no driver copy. On the macOS host the runner also downloads and runs each program and
# reports it from the summary in its captured log. The shipped flash_fs.spin2 is only ever
# read. Every pnut-ts / pnut-term-ts command is echoed (prefixed `+ `) before it runs.
#
# Usage: tools/run_tests.sh [options] [PROGRAM ...]
#   PROGRAM            a regression program: RT_read_seek_tests, RT_read_seek_tests.spin2,
#                      or a path below RegresssionTests/build/ (e.g. build/mutants/M1.spin2).
#                      Default: every RegresssionTests/RT_*.spin2 (run mode skips the test
#                      harnesses RT_utilities.spin2 and RT_*_utilities.spin2, which have no tests;
#                      --prebuilt takes every program of the manifest).
#   --compile-only     compile, do not run (the default off the macOS host); writes
#                      RegresssionTests/build/bin/MANIFEST.md5, one line per image. A run that names
#                      no program and builds against the shipped driver (no --set, no --driver) also
#                      compiles the root utilities (see "Root utilities")
#   --run              compile, download, run and capture (the default on the macOS host)
#   --prebuilt         compile nothing: check the md5 and size of every image the manifest lists,
#                      then download and run the programs asked for from those images. It refuses,
#                      before any download, on a missing manifest, a missing image, a changed image,
#                      or a program the manifest does not list. The driver, --set and --define
#                      options of the build that wrote the manifest apply; do not give them again.
#   --set NAME=VALUE   replace the default value of CON constant NAME in a copy of the driver
#                      written to build/set/ (repeatable; e.g. --set MAX_FILES_OPEN=1). A --set
#                      of MAX_FILES_OPEN, FIRST_BLOCK, LAST_BLOCK or HANDLE_BASE also rewrites the
#                      matching default of each object that mirrors it (see "Mirror objects")
#   --define SYMBOL   define preprocessor SYMBOL for every program compiled (pnut-ts -D;
#                      repeatable; e.g. --define FULL_FLASH_GUARD_ONLY)
#   --timeout SECONDS  per-program run timeout passed to pnut-term-ts (default 600)
#   --driver FILE      driver to compile against instead of the repository's flash_fs.spin2; a copy
#                      (with any --set overrides) is written to build/driver/. A driver without the
#                      FLASH_FS_INCLUDE_TEST region but with a REMOVE BEFORE FLIGHT line gets
#                      that line's leading `{` changed to `'{` in the copy.
#   --judge LOGFILE    judge an existing log with the run-mode rules; generates and
#                      compiles nothing
#   -h, --help         show this text
#
# Output, one line per program, then a totals line:
#   PASS <prog> <pass>/<total>        run mode: the log shows Fail 0
#   FAIL <prog> <reason>              compile failure, any compiler output other than the
#                                     usual banner/Wrote/Done lines, Fail count above 0,
#                                     BAD TEST COUNTS, or a pnut-term-ts failure or timeout
#   UNKNOWN <prog> <reason>           no usable summary in the log, or truncated log
#   COMPILED <prog> <bytes> bytes     compile-only mode, compile succeeded
#   TOTAL <n> programs: <p> pass, <f> fail, <u> unknown, <c> compiled
# Log verdict: BAD TEST COUNTS anywhere is FAIL; else the last RESULT: PASS|FAIL line; else
# the last `Tests - Pass: P, Fail: F` line (Sub-Test lines excluded); else UNKNOWN.
#
# Include path: each program is compiled in RegresssionTests/ with -I . -I .., or, when the build
# generated a driver copy, with that copy's folder first (-I build/set or -I build/driver; only
# for that build). "." finds RT_utilities from a program below build/, and ".." finds the shipped
# flash_fs.spin2 and the objects at the repository root, such as flash_fs_folders.spin2. The
# compiler takes the first match, and a program's own folder before every -I folder.
# Mirror objects: the audit harness, the folder harness, the checker and the folder object each
# declare the driver with overrides taken from constants of their own (MIRRORS below), and an OBJ
# override cannot take another object's constant. A --set of a mirrored driver constant would
# leave such an object declaring a second driver, with state of its own, beside the program's. So
# that build also writes a copy of each mirror object into the generated folder with the matching
# default rewritten to the same value, and compiles a copy of each RT_*.spin2 program placed
# there too: the program's own folder is searched first, so its objects resolve to the copies
# ahead of RegresssionTests/ and the repository root.
# Stale copies: before every build the runner deletes build/flash_fs.spin2, the copies in
# build/set/, build/driver/ and build/v14/, and the mirror and program copies in build/set/ and
# build/driver/, and writes only what it needs. It refuses a build (exit 4) when a copy cannot be
# deleted or when a flash_fs.spin2 it did not place sits in the program's folder, in
# RegresssionTests/ or in a generated folder ahead of the shipped driver.
#
# The v1.4 fixture: RT_read_circular_compat_tests reads files that the v1.4.0 driver wrote. Before
# it the runner writes build/v14/flash_fs.spin2 from `git show v1.4.0:flash_fs.spin2`, compiles
# fixtures/populate_v14.spin2 with -I build/v14 first, and, in run mode, runs it (its log is
# build/v14/populate_v14.log). The populator formats the flash, so nothing runs between it and the
# compat program. fixtures/ is outside the RT_*.spin2 glob. The manifest carries the populator's
# md5 and size on the compat program's line (fixture=<md5>:<size>).
#
# Root utilities: flash_fs_audit.spin2 and flash_fs_fsck.spin2, at the repository root, are programs
# for users, not tests. A default --compile-only run compiles each after the test programs, from the
# root so that it takes the shipped flash_fs.spin2 and flash_fs_fsck_utility.spin2 beside it, with
# `-d -I . -I ..` and no -D: each defines and exports FLASH_FS_INCLUDE_TEST itself, and the compile
# proves it does. Each is counted in the TOTAL line and listed in the manifest under its own name
# (options drivertag=- settag=- defines=-), so --prebuilt checks its image with the others. Run and
# --prebuilt runs never download or run them. A run that names programs, or builds against a
# generated driver, does not compile them.
#
# Manifest: build/bin/MANIFEST.md5 holds one tab-separated line per image: md5, size in bytes,
# program, options (drivertag=, settag=, defines=, and fixture= where it applies). --compile-only
# and --run delete it first; a compile-only run with no failure writes it.
#
# Files: compiled images go to RegresssionTests/build/bin/ (nothing is written beside the
# sources). Run mode writes the log to RegresssionTests/<prog>.log, overwriting it; a build/
# program writes beside itself as build/<path>.log, and a run of an RT_* program with --driver,
# --set or --define writes RegresssionTests/build/<prog>.DRIVER-<driver dir>.<NAME>-<VALUE>.<SYMBOL>.log
# (each part present only when its option is given), so tracked logs are replaced only
# by plain runs of RT_* programs. pnut-term-ts runs inside RegresssionTests/build/; the session
# log it writes to build/logs/ during the run becomes the program's log, and its standard
# output is used when it wrote none (the run says which).
#
# Exit: 0 every program passed or compiled, 1 any FAIL or UNKNOWN,
#       2 usage error, tool missing, or a --prebuilt refusal,
#       3 driver marker or --set match count is not 1,
#       4 a stale driver copy could not be deleted, or a flash_fs.spin2 the runner did not place
#         is ahead of the shipped driver.

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SELF_DIR/.." && pwd)"
TESTDIR="$ROOT/RegresssionTests"
BUILDDIR="$TESTDIR/build"
BINDIR="$BUILDDIR/bin"
DRIVER="$ROOT/flash_fs.spin2"
# the line of a driver older than the FLASH_FS_INCLUDE_TEST region, whose leading `{` the
# generated copy changes to `'{` to compile the test methods in; the shipped driver has none
MARKER="REMOVE BEFORE FLIGHT"
# the generated driver copies: each build deletes all of them and writes at most one
GENPATHS=("$BUILDDIR/flash_fs.spin2" "$BUILDDIR/set/flash_fs.spin2" "$BUILDDIR/driver/flash_fs.spin2" "$BUILDDIR/v14/flash_fs.spin2")
# Mirror objects, one entry each: the file (from the repository root), then DRIVER=MIRROR for each
# driver constant whose value the object's own default MIRROR passes to the driver it declares.
MIRRORS=(
    "RegresssionTests/RT_audit_utilities.spin2 MAX_FILES_OPEN=AUDIT_FILES_OPEN FIRST_BLOCK=AUDIT_FIRST_BLOCK LAST_BLOCK=AUDIT_LAST_BLOCK HANDLE_BASE=AUDIT_HANDLE_BASE"
    "RegresssionTests/RT_folders_utilities.spin2 MAX_FILES_OPEN=HARNESS_FILES_OPEN"
    "flash_fs_fsck_utility.spin2 MAX_FILES_OPEN=MAX_FLASH_BUFFERS FIRST_BLOCK=FS_FIRST_BLOCK LAST_BLOCK=FS_LAST_BLOCK HANDLE_BASE=FS_HANDLE_BASE"
    "flash_fs_folders.spin2 MAX_FILES_OPEN=MAX_FLASH_BUFFERS FIRST_BLOCK=FS_FIRST_BLOCK LAST_BLOCK=FS_LAST_BLOCK HANDLE_BASE=FS_HANDLE_BASE"
)
V14DIR="$BUILDDIR/v14"
V14TAG="v1.4.0"
FIXTURE_SRC="fixtures/populate_v14.spin2"
FIXTURE_BIN="$BINDIR/fixtures/populate_v14.bin"
FIXTURE_LOG="$V14DIR/populate_v14.log"
COMPAT="RT_read_circular_compat_tests.spin2"
MANIFEST="$BINDIR/MANIFEST.md5"
# the utilities at the repository root that a default --compile-only run compiles; none is ever run
ROOT_UTILS=("flash_fs_audit.spin2" "flash_fs_fsck.spin2")

MODE=""
TIMEOUT=600
JUDGE=""
DRIVERTAG=""
SETS=()
DEFINES=()
PROGS=()
TMPGEN=""
TMPOUT=""
trap 'rm -f "$TMPGEN" "$TMPOUT"' EXIT

die() { echo "run_tests: $2" >&2; exit "$1"; }

# md5_of FILE - the md5 of a file, on Linux or macOS.
md5_of() {
    if command -v md5sum >/dev/null 2>&1; then
        md5sum "$1" | cut -d' ' -f1
    else
        md5 -q "$1"
    fi
}

# size_of FILE - the size of a file in bytes.
size_of() {
    local n
    n=$(wc -c < "$1")
    echo $((n))
}

# judge_log FILE - sets VERDICT (PASS|FAIL|UNKNOWN) and DETAIL from a run log.
judge_log() {
    local f="$1" line p t
    VERDICT=UNKNOWN; DETAIL="no summary line in log"
    [[ -f "$f" ]] || { DETAIL="log not found: $f"; return; }
    if grep -q "BAD TEST COUNTS" "$f"; then
        VERDICT=FAIL; DETAIL="BAD TEST COUNTS in log"; return
    fi
    line=$(grep -E 'RESULT: (PASS|FAIL) ' "$f" | tail -n 1)
    if [[ -n "$line" ]]; then
        if [[ "$line" =~ RESULT:\ (PASS|FAIL)\ ([^[:space:]]+)\ ([0-9]+)/([0-9]+) ]]; then
            VERDICT="${BASH_REMATCH[1]}"; DETAIL="${BASH_REMATCH[3]}/${BASH_REMATCH[4]}"
            if [[ "$VERDICT" == PASS && "${BASH_REMATCH[3]}" != "${BASH_REMATCH[4]}" ]]; then
                VERDICT=FAIL; DETAIL="RESULT line says PASS but counts differ: $DETAIL"
            fi
        else
            DETAIL="unparseable RESULT line: $line"
        fi
        return
    fi
    line=$(grep -E 'Tests - Pass: [0-9]+, Fail: [0-9]+' "$f" | grep -v 'Sub-Test' | tail -n 1)
    if [[ "$line" =~ Pass:\ ([0-9]+),\ Fail:\ ([0-9]+) ]]; then
        p="${BASH_REMATCH[1]}"; t=$((p + BASH_REMATCH[2]))
        DETAIL="$p/$t"
        if [[ "${BASH_REMATCH[2]}" -eq 0 && "$p" -gt 0 ]]; then VERDICT=PASS; else VERDICT=FAIL; fi
    fi
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --compile-only) MODE=compile; shift ;;
        --run)          MODE=run; shift ;;
        --prebuilt)     MODE=prebuilt; shift ;;
        --set)
            [[ $# -ge 2 ]] || die 2 "--set needs NAME=VALUE"
            SETS+=("$2"); shift 2 ;;
        --define)
            [[ $# -ge 2 && "$2" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || die 2 "--define needs a symbol name"
            DEFINES+=("$2"); shift 2 ;;
        --timeout)
            [[ $# -ge 2 && "$2" =~ ^[0-9]+$ ]] || die 2 "--timeout needs whole seconds"
            TIMEOUT="$2"; shift 2 ;;
        --driver)
            [[ $# -ge 2 ]] || die 2 "--driver needs a file"
            DRIVER="$2"
            # the name of the directory holding the driver tags the log of a run that uses it
            DRIVERTAG="$2"
            [[ "$2" == */* ]] && DRIVERTAG="${2%/*}"
            DRIVERTAG="DRIVER-${DRIVERTAG##*/}"
            DRIVERTAG="${DRIVERTAG//[^A-Za-z0-9_.-]/_}"
            shift 2 ;;
        --judge)
            [[ $# -ge 2 ]] || die 2 "--judge needs a log file"
            JUDGE="$2"; shift 2 ;;
        -h|--help)
            # the header comment block, from line 2 to the first non-comment line
            awk 'NR == 1 { next } !/^#/ { exit } { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"
            exit 0 ;;
        -*) die 2 "unknown option: $1 (try --help)" ;;
        *)  PROGS+=("$1"); shift ;;
    esac
done

if [[ -n "$JUDGE" ]]; then
    judge_log "$JUDGE"
    name="$(basename "$JUDGE" .log)"
    echo "$VERDICT $name $DETAIL"
    [[ "$VERDICT" == PASS ]]
    exit $?
fi

if [[ "$MODE" == prebuilt ]]; then
    [[ ${#SETS[@]} -eq 0 && ${#DEFINES[@]} -eq 0 && -z "$DRIVERTAG" ]] \
        || die 2 "--prebuilt compiles nothing: --set, --define and --driver belong to the build that wrote the manifest"
else
    [[ -f "$DRIVER" ]] || die 2 "driver not found: $DRIVER"
    command -v pnut-ts >/dev/null 2>&1 || die 2 "pnut-ts not found on PATH"
fi

if [[ -z "$MODE" ]]; then
    if [[ "$(uname -s)" == "Darwin" ]]; then MODE=run; else MODE=compile; fi
fi
if [[ "$MODE" == compile ]]; then
    echo "compile-only mode: nothing is downloaded or run"
else
    command -v pnut-term-ts >/dev/null 2>&1 || die 2 "$MODE mode needs pnut-term-ts on PATH (use --compile-only)"
    [[ "$MODE" == prebuilt ]] && echo "prebuilt mode: nothing is compiled"
fi

# ---- prebuilt: read the manifest and check every image before anything else ---------
MP_MD5=(); MP_SIZE=(); MP_PROG=(); MP_OPT=()
SETTAG=""
if [[ "$MODE" == prebuilt ]]; then
    [[ -f "$MANIFEST" ]] || die 2 "no manifest: $MANIFEST (a --compile-only run writes it)"
    while IFS=$'\t' read -r a b c d || [[ -n "$a" ]]; do
        [[ "$a" =~ ^[0-9a-f]{32}$ && "$b" =~ ^[0-9]+$ && -n "$c" && -n "$d" ]] \
            || die 2 "malformed manifest line: $a $b $c $d"
        MP_MD5+=("$a"); MP_SIZE+=("$b"); MP_PROG+=("$c"); MP_OPT+=("$d")
    done < "$MANIFEST"
    [[ ${#MP_PROG[@]} -gt 0 ]] || die 2 "manifest lists no image: $MANIFEST"

    # check_image FILE MD5 SIZE LABEL - refuse unless the file is there and is the one listed.
    check_image() {
        local got
        [[ -f "$1" ]] || die 2 "image missing: $1 ($4)"
        got="$(md5_of "$1")"
        [[ "$got" == "$2" ]] || die 2 "md5 mismatch for $4: manifest $2, image $got"
        [[ "$(size_of "$1")" == "$3" ]] || die 2 "size mismatch for $4: manifest $3, image $(size_of "$1")"
    }
    tags_seen=""
    for i in "${!MP_PROG[@]}"; do
        pr="${MP_PROG[$i]}"
        check_image "$BINDIR/${pr%.spin2}.bin" "${MP_MD5[$i]}" "${MP_SIZE[$i]}" "$pr"
        dt="-"; st="-"
        for tok in ${MP_OPT[$i]}; do
            case "$tok" in
                drivertag=*) dt="${tok#drivertag=}" ;;
                settag=*)    st="${tok#settag=}" ;;
                fixture=*)
                    fx="${tok#fixture=}"
                    check_image "$FIXTURE_BIN" "${fx%%:*}" "${fx##*:}" "fixture populate_v14" ;;
            esac
        done
        if [[ -z "$tags_seen" ]]; then
            tags_seen="$dt $st"
            [[ "$dt" == "-" ]] && DRIVERTAG="" || DRIVERTAG="$dt"
            [[ "$st" == "-" ]] && SETTAG="" || SETTAG="$st"
        elif [[ "$tags_seen" != "$dt $st" ]]; then
            die 2 "manifest lines come from different builds (drivertag/settag differ at $pr)"
        fi
    done
    echo "manifest checked: ${#MP_PROG[@]} images, each md5 and size as listed"
fi

# ---- validate the --set overrides ---------------------------------------------------
SETNAMES=(); SETVALS=()
for s in ${SETS[@]+"${SETS[@]}"}; do
    if [[ ! "$s" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*([A-Za-z0-9_\$%.+-]+)[[:space:]]*$ ]]; then
        die 2 "--set needs NAME=VALUE with a single-token value: $s"
    fi
    SETNAMES+=("${BASH_REMATCH[1]}"); SETVALS+=("${BASH_REMATCH[2]}")
    tag="${BASH_REMATCH[1]}-${BASH_REMATCH[2]}"
    SETTAG="${SETTAG:+$SETTAG.}${tag//[^A-Za-z0-9_.-]/_}"
done
# Each --define becomes a pnut-ts -D option, and joins the log tag so such a run never
# replaces a tracked log.
DEFARGS=(); DEFLIST=""
for d in ${DEFINES[@]+"${DEFINES[@]}"}; do
    DEFARGS+=(-D "$d")
    SETTAG="${SETTAG:+$SETTAG.}$d"
    DEFLIST="${DEFLIST:+$DEFLIST,}$d"
done
# The regression controls and raw block methods compile only with FLASH_FS_INCLUDE_TEST;
# every program here needs them, so every compile defines it (not part of the log tag).
DEFARGS+=(-D FLASH_FS_INCLUDE_TEST)
DEFLIST="${DEFLIST:+$DEFLIST,}FLASH_FS_INCLUDE_TEST"

# ---- delete every generated driver copy, then place the one this build needs ----------
GENDIR=""; GENREL=""; PLACED=""; MIRRORED=0; MIRROR_NAMES=()
if [[ "$MODE" != prebuilt ]]; then
    mkdir -p "$BUILDDIR" "$BINDIR"
    for g in "${GENPATHS[@]}"; do
        [[ "$DRIVER" -ef "$g" ]] && die 2 "--driver names a copy the runner generates and deletes: $g"
    done
    STALE=("${GENPATHS[@]}")
    for gd in set driver; do
        for m in "${MIRRORS[@]}"; do
            mf="${m%% *}"
            STALE+=("$BUILDDIR/$gd/$(basename "$mf")")
        done
        for g in "$BUILDDIR/$gd"/RT_*.spin2; do
            [[ -e "$g" || -L "$g" ]] && STALE+=("$g")
        done
    done
    for g in "${STALE[@]}"; do
        rm -f "$g" 2>/dev/null
        if [[ -e "$g" || -L "$g" ]]; then
            echo "run_tests: cannot delete the stale generated copy $g; refusing to build" >&2
            exit 4
        fi
    done
    # a stale manifest would describe images this run replaces
    rm -f "$MANIFEST"

    # A driver with the FLASH_FS_INCLUDE_TEST region is built with -D; an older one with the
    # marker line gets the toggle in its copy.
    TOGGLE=0
    if ! grep -q -E '^[[:space:]]*#ifdef[[:space:]]+FLASH_FS_INCLUDE_TEST([[:space:]]|$)' "$DRIVER"; then
        TOGGLE=1
        n=$(grep -c "$MARKER" "$DRIVER")
        if [[ "$n" -ne 1 ]]; then
            echo "run_tests: $DRIVER has no FLASH_FS_INCLUDE_TEST region and has $n lines containing '$MARKER' (expected exactly 1)" >&2
            exit 3
        fi
        grep "$MARKER" "$DRIVER" | grep -q '^{' \
            || { echo "run_tests: the '$MARKER' line does not start with '{'" >&2; exit 3; }
    fi

    # Each override must match exactly one single-token CON default line.
    for i in ${SETNAMES[@]+"${!SETNAMES[@]}"}; do
        name="${SETNAMES[$i]}"
        n=$(grep -c -E "^[[:space:]]*$name[[:space:]]*=([^=]|\$)" "$DRIVER")
        if [[ "$n" -ne 1 ]]; then
            echo "run_tests: expected exactly 1 CON line declaring '$name' in $DRIVER, found $n" >&2
            exit 3
        fi
        n=$(grep -c -E "^[[:space:]]*$name[[:space:]]*=[[:space:]]*[^[:space:]']+[[:space:]]*('.*)?\$" "$DRIVER")
        if [[ "$n" -ne 1 ]]; then
            echo "run_tests: the '$name' default is not a single token, found $n single-token lines" >&2
            exit 3
        fi
    done

    if [[ ${#SETNAMES[@]} -gt 0 || -n "$DRIVERTAG" || $TOGGLE -eq 1 ]]; then
        if [[ -n "$DRIVERTAG" ]]; then GENREL="build/driver"; else GENREL="build/set"; fi
        GENDIR="$TESTDIR/$GENREL"
        mkdir -p "$GENDIR" || die 2 "cannot create $GENDIR"
        TMPGEN="$(mktemp "$GENDIR/.flash_fs.XXXXXX")" || die 2 "cannot create a temp file in $GENDIR"
        # One sed pass: the marker toggle (older drivers only), then one expression per --set override.
        SEDARGS=()
        [[ $TOGGLE -eq 1 ]] && SEDARGS+=(-e "/$MARKER/s/^\\{/'{/")
        for i in ${SETNAMES[@]+"${!SETNAMES[@]}"}; do
            SEDARGS+=(-e "s/^([[:space:]]*${SETNAMES[$i]}[[:space:]]*=[[:space:]]*)[^[:space:]']+/\\1${SETVALS[$i]}/")
        done
        if [[ ${#SEDARGS[@]} -gt 0 ]]; then
            sed -E "${SEDARGS[@]}" "$DRIVER" > "$TMPGEN" || die 2 "generation failed"
        else
            cp "$DRIVER" "$TMPGEN" || die 2 "generation failed"
        fi
        mv "$TMPGEN" "$GENDIR/flash_fs.spin2" || die 2 "cannot place $GENDIR/flash_fs.spin2"
        TMPGEN=""
        PLACED="$GENDIR/flash_fs.spin2"
        echo "generated $PLACED from $DRIVER${SETTAG:+ with $SETTAG}"

        # Each mirror object gets a copy with the matching defaults rewritten when a --set names a
        # driver constant it mirrors; the programs are then compiled from copies beside them.
        for m in "${MIRRORS[@]}"; do
            read -r -a mparts <<< "$m"
            msrc="$ROOT/${mparts[0]}"
            MSEDARGS=()
            for pair in "${mparts[@]:1}"; do
                dname="${pair%%=*}"; mname="${pair#*=}"
                for i in ${SETNAMES[@]+"${!SETNAMES[@]}"}; do
                    [[ "${SETNAMES[$i]}" == "$dname" ]] || continue
                    n=$(grep -c -E "^[[:space:]]*$mname[[:space:]]*=[[:space:]]*[^[:space:]']+[[:space:]]*('.*)?\$" "$msrc")
                    if [[ "$n" -ne 1 ]]; then
                        echo "run_tests: expected exactly 1 single-token CON line declaring '$mname' in $msrc, found $n" >&2
                        exit 3
                    fi
                    MSEDARGS+=(-e "s/^([[:space:]]*${mname}[[:space:]]*=[[:space:]]*)[^[:space:]']+/\\1${SETVALS[$i]}/")
                done
            done
            [[ ${#MSEDARGS[@]} -gt 0 ]] || continue
            mout="$GENDIR/$(basename "$msrc")"
            TMPGEN="$(mktemp "$GENDIR/.mirror.XXXXXX")" || die 2 "cannot create a temp file in $GENDIR"
            sed -E "${MSEDARGS[@]}" "$msrc" > "$TMPGEN" || die 2 "generation of $mout failed"
            mv "$TMPGEN" "$mout" || die 2 "cannot place $mout"
            TMPGEN=""
            MIRRORED=1
            MIRROR_NAMES+=("$(basename "$msrc")")
            echo "generated $mout from ${mparts[0]} with its mirror of $SETTAG"
        done
    else
        echo "no generated driver: compiling against $DRIVER with -D FLASH_FS_INCLUDE_TEST"
    fi
fi

# check_shadow SOURCEDIR PLACEDFILE INCLUDEDIR... - refuse (exit 4) when a flash_fs.spin2 other than
# the one this run placed sits ahead of the root on the compiler's search path: the source folder
# comes first, then each -I folder before "..".
check_shadow() {
    local srcdir="$1" placed="$2" d f
    shift 2
    for d in "$srcdir" "$@" "$TESTDIR"; do
        f="$d/flash_fs.spin2"
        [[ -e "$f" || -L "$f" ]] || continue
        [[ -n "$placed" && "$f" == "$placed" ]] && continue
        echo "run_tests: $f is ahead of the shipped driver on the include path and this run did not place it; refusing to build" >&2
        exit 4
    done
}

# ---- resolve the program list -------------------------------------------------------
is_harness() { [[ "$1" == RT_utilities.spin2 || "$1" == RT_*_utilities.spin2 ]]; }
is_root_util() { local u; for u in "${ROOT_UTILS[@]}"; do [[ "$1" == "$u" ]] && return 0; done; return 1; }

BUILD_UTILS=0
if [[ ${#PROGS[@]} -eq 0 ]]; then
    if [[ "$MODE" == prebuilt ]]; then
        for pr in "${MP_PROG[@]}"; do
            is_harness "$(basename "$pr")" && continue
            # a root utility is in the manifest to have its image checked, not to be run
            is_root_util "$pr" && continue
            PROGS+=("$pr")
        done
    else
        # the utilities are built against the shipped driver, so only when no generated copy is in play
        [[ "$MODE" == compile && -z "$GENDIR" ]] && BUILD_UTILS=1
        for f in "$TESTDIR"/RT_*.spin2; do
            b="$(basename "$f")"
            # the harnesses have no tests to run
            [[ "$MODE" == run ]] && is_harness "$b" && continue
            PROGS+=("$b")
        done
    fi
fi

RESOLVED=()
for p in "${PROGS[@]}"; do
    p="${p#RegresssionTests/}"
    [[ "$p" == *.spin2 ]] || p="$p.spin2"
    case "$p" in
        build/*|RT_*) ;;
        *) die 2 "program must be RT_*.spin2 or a path below build/: $p" ;;
    esac
    [[ "$p" != *..* ]] || die 2 "program path may not contain '..': $p"
    if [[ "$MODE" == prebuilt ]]; then
        found=0
        for pr in "${MP_PROG[@]}"; do [[ "$pr" == "$p" ]] && found=1; done
        [[ $found -eq 1 ]] || die 2 "program not in the manifest: $p"
    else
        [[ -f "$TESTDIR/$p" ]] || die 2 "program not found: RegresssionTests/$p"
    fi
    RESOLVED+=("$p")
done

# ---- compile and run helpers ------------------------------------------------------------
NPASS=0; NFAIL=0; NUNK=0; NCOMP=0
TMPOUT="$(mktemp)" || die 2 "cannot create a temp file"
# Output lines a clean compile prints; anything else (errors, warnings) fails the program.
CLEAN_RE='^pnut-ts: (\* .*|Compiling with DEBUG|Wrote .* \([0-9,]+ bytes\)|Done)[[:space:]]*$'
CARGS=()
BYTES=""

# compile_one LABEL BIN SRC - compile SRC in RegresssionTests/ with the pnut-ts arguments in CARGS.
# Sets BYTES; on any failure prints the FAIL line and returns 1.
compile_one() {
    local label="$1" out="$2" src="$3" rc odd
    mkdir -p "$(dirname "$out")"
    rm -f "$out"
    echo "+ (in RegresssionTests/) pnut-ts ${CARGS[*]} -o $out $src"
    (cd "$TESTDIR" && pnut-ts "${CARGS[@]}" -o "$out" "$src") > "$TMPOUT" 2>&1
    rc=$?
    cat "$TMPOUT"
    odd=$(grep -v -E "$CLEAN_RE" "$TMPOUT" | grep -v '^$' | head -n 1)
    if [[ $rc -ne 0 ]]; then
        echo "FAIL $label compile failed (pnut-ts exit $rc)${odd:+: $odd}"
        return 1
    fi
    if [[ -n "$odd" ]]; then
        echo "FAIL $label unexpected compiler output (warning?): $odd"
        return 1
    fi
    BYTES=$(sed -n 's/.*Wrote .*(\([0-9][0-9,]*\) bytes).*/\1/p' "$TMPOUT" | tail -n 1)
    if [[ -z "$BYTES" || ! -f "$out" ]]; then
        echo "FAIL $label compile reported no output image"
        return 1
    fi
    return 0
}

# run_image BIN LOG - download and run an image; sets VERDICT and DETAIL from the captured log.
run_image() {
    local bin="$1" log="$2" rc newest stamp
    # pnut-term-ts writes its session log to logs/ under its working directory, so it runs
    # inside the gitignored build tree; the newest log written during this run becomes the
    # program's log, and its standard output is the fallback when it wrote none.
    mkdir -p "$BUILDDIR/logs"
    stamp="$BUILDDIR/logs/.run-start"
    : > "$stamp"
    echo "+ (in RegresssionTests/build/) pnut-term-ts --headless -r $bin --end-marker --timeout $TIMEOUT"
    (cd "$BUILDDIR" && pnut-term-ts --headless -r "$bin" --end-marker --timeout "$TIMEOUT") > "$TMPOUT" 2>&1
    rc=$?
    cat "$TMPOUT"
    newest=$(find "$BUILDDIR/logs" -type f -name '*.log' -newer "$stamp" -exec ls -t {} + 2>/dev/null | head -n 1)
    if [[ -n "$newest" ]]; then
        cp "$newest" "$log"
        echo "log: $newest -> $log"
    else
        cp "$TMPOUT" "$log"
        echo "log: no session log in $BUILDDIR/logs; standard output -> $log"
    fi
    rm -f "$stamp"
    case $rc in
        0)   judge_log "$log" ;;
        124) VERDICT=FAIL; DETAIL="timed out after ${TIMEOUT}s (pnut-term-ts exit 124)" ;;
        125) VERDICT=UNKNOWN; DETAIL="shutdown drain timed out, log may be truncated (exit 125)" ;;
        *)   VERDICT=FAIL; DETAIL="pnut-term-ts exit $rc (1 port, 2 bad command line, 3 download failed)" ;;
    esac
}

# build_fixture - write the v1.4.0 driver to build/v14/ and compile the populator against it.
# Sets FX_MD5 and FX_SIZE; returns 1 (after the FAIL line) on any failure.
build_fixture() {
    local lbl="fixture populate_v14"
    mkdir -p "$V14DIR"
    if ! git -C "$ROOT" show "$V14TAG:flash_fs.spin2" > "$V14DIR/flash_fs.spin2" 2> "$TMPOUT"; then
        rm -f "$V14DIR/flash_fs.spin2"
        echo "FAIL $lbl cannot read $V14TAG:flash_fs.spin2: $(head -n 1 "$TMPOUT")"
        return 1
    fi
    echo "generated $V14DIR/flash_fs.spin2 from git $V14TAG:flash_fs.spin2"
    check_shadow "$TESTDIR/$(dirname "$FIXTURE_SRC")" "$V14DIR/flash_fs.spin2" "$V14DIR"
    CARGS=(-d -I build/v14 -I . -I ..)
    compile_one "$lbl" "$FIXTURE_BIN" "$FIXTURE_SRC" || return 1
    FX_MD5="$(md5_of "$FIXTURE_BIN")"; FX_SIZE="$(size_of "$FIXTURE_BIN")"
    return 0
}

# ---- compile, then run ----------------------------------------------------------------
MLINES=()
FX_MD5=""; FX_SIZE=""

for p in "${RESOLVED[@]}"; do
    base="${p%.spin2}"
    bin="$BINDIR/$base.bin"
    fxopt=""

    if [[ "$p" == "$COMPAT" ]]; then
        if [[ "$MODE" != prebuilt ]]; then
            if ! build_fixture; then NFAIL=$((NFAIL + 1)); continue; fi
            fxopt=" fixture=$FX_MD5:$FX_SIZE"
            if [[ "$MODE" == compile ]]; then
                echo "COMPILED fixture populate_v14 $FX_SIZE bytes (compile-only, nothing run; a run would log to $FIXTURE_LOG)"
            fi
        fi
        if [[ "$MODE" != compile ]]; then
            run_image "$FIXTURE_BIN" "$FIXTURE_LOG"
            echo "$VERDICT fixture populate_v14 $DETAIL"
            if [[ "$VERDICT" != PASS ]]; then
                echo "FAIL $p the v1.4 populator did not pass, so the flash holds no v1.4 files"
                NFAIL=$((NFAIL + 1)); continue
            fi
        fi
    fi

    if [[ "$MODE" == prebuilt ]]; then
        for i in "${!MP_PROG[@]}"; do
            [[ "${MP_PROG[$i]}" == "$p" ]] && BYTES="${MP_SIZE[$i]}"
        done
    else
        # the generated copy, when this build has one, comes first; "." lets a program below
        # build/ find RT_utilities; ".." finds the shipped driver and the other repository-root
        # objects, such as flash_fs_folders.spin2.
        # With mirror copies in the generated folder, a program in RegresssionTests/ is compiled
        # from a copy placed beside them, so its own folder holds the copies. A harness that is
        # itself a mirror object is compiled from its rewritten copy, never copied over it.
        src="$p"
        if [[ $MIRRORED -eq 1 && "$p" != build/* ]]; then
            src="$GENREL/$(basename "$p")"
            is_mirror=0
            for mn in "${MIRROR_NAMES[@]}"; do [[ "$mn" == "$(basename "$p")" ]] && is_mirror=1; done
            if [[ $is_mirror -eq 0 ]]; then
                cp "$TESTDIR/$p" "$TESTDIR/$src" || die 2 "cannot place $TESTDIR/$src"
            fi
        fi
        check_shadow "$(dirname "$TESTDIR/$src")" "$PLACED" ${GENDIR:+"$GENDIR"}
        CARGS=(-d ${DEFARGS[@]+"${DEFARGS[@]}"} ${GENREL:+-I "$GENREL"} -I . -I ..)
        if ! compile_one "$p" "$bin" "$src"; then
            NFAIL=$((NFAIL + 1)); continue
        fi
    fi

    if [[ "$p" == build/* ]]; then
        log="$TESTDIR/$base${SETTAG:+.$SETTAG}.log"
    elif [[ -n "$DRIVERTAG$SETTAG" ]]; then
        log="$BUILDDIR/$base.${DRIVERTAG}${DRIVERTAG:+${SETTAG:+.}}${SETTAG}.log"
    else
        log="$TESTDIR/$base.log"
    fi

    if [[ "$MODE" == compile ]]; then
        MLINES+=("$(printf '%s\t%s\t%s\t%s' "$(md5_of "$bin")" "$(size_of "$bin")" "$p" "drivertag=${DRIVERTAG:--} settag=${SETTAG:--} defines=$DEFLIST$fxopt")")
        echo "COMPILED $p $BYTES bytes (compile-only, nothing run; a run would log to $log)"
        NCOMP=$((NCOMP + 1)); continue
    fi

    run_image "$bin" "$log"
    echo "$VERDICT $p $DETAIL"
    case $VERDICT in
        PASS) NPASS=$((NPASS + 1)) ;;
        FAIL) NFAIL=$((NFAIL + 1)) ;;
        *)    NUNK=$((NUNK + 1)) ;;
    esac
done

# the root utilities: compiled from the root, against the shipped driver, as a user builds them
NUTIL=0
if [[ $BUILD_UTILS -eq 1 ]]; then
    for u in "${ROOT_UTILS[@]}"; do
        NUTIL=$((NUTIL + 1))
        ubin="$BINDIR/${u%.spin2}.bin"
        if [[ ! -f "$ROOT/$u" ]]; then
            echo "FAIL $u root utility not found: $ROOT/$u"
            NFAIL=$((NFAIL + 1)); continue
        fi
        CARGS=(-d -I . -I ..)
        if ! compile_one "$u" "$ubin" "../$u"; then
            NFAIL=$((NFAIL + 1)); continue
        fi
        MLINES+=("$(printf '%s\t%s\t%s\t%s' "$(md5_of "$ubin")" "$(size_of "$ubin")" "$u" "drivertag=- settag=- defines=-")")
        echo "COMPILED $u $BYTES bytes (a root utility: compile-only, this script never runs it)"
        NCOMP=$((NCOMP + 1))
    done
fi

if [[ "$MODE" == compile ]]; then
    if [[ $NFAIL -eq 0 && ${#MLINES[@]} -gt 0 ]]; then
        printf '%s\n' "${MLINES[@]}" > "$MANIFEST"
        echo "manifest: $MANIFEST (${#MLINES[@]} images)"
    else
        echo "no manifest written: a program failed to compile"
    fi
fi

echo "TOTAL $((${#RESOLVED[@]} + NUTIL)) programs: $NPASS pass, $NFAIL fail, $NUNK unknown, $NCOMP compiled"
[[ $NFAIL -eq 0 && $NUNK -eq 0 ]]
