#!/usr/bin/env bash
#
# check_docs.sh - documentation-drift checker: compares the driver with the files that
# describe it. Shell tools only (bash, awk, sed, grep, unzip, cmp).
#
# Checks, each reported under its own heading:
#   1. every PUB signature in flash_fs.spin2 (TEST_ methods excluded) against the
#      flash_fs.txt interface list and the per-method headings; locals after the `|`
#      are not part of the public signature and are ignored
#   2. the E_* codes in the driver's CON against the string_for_error cases (and that
#      each message begins with its code name), against the E_* names flash_fs.txt uses
#   The same two checks run for the folder object, flash_fs_folders.spin2, against FOLDERS.md:
#   1. every PUB (TEST_ methods excluded) against the method-table rows under "## The methods",
#      whose first cell is a backticked signature; a row with no PUB, or a PUB with no row, differs.
#      The same PUBs against the flash_fs_folders.txt interface list and per-method headings, as
#      for the driver
#   2. each E_* constant of the object is a pass-through (= fs.<same name>), an alias (= fs.<other
#      name> of a driver constant, or another object constant) or an own code (= a number). A
#      pass-through or alias must name a constant that exists; an own code must have a
#      string_for_error case whose text begins with its name, and a case is for an own code only.
#      FOLDERS.md's error table lists the pass-throughs and own codes, with the own codes' texts as
#      string_for_error gives them; its "Other names" table lists the aliases, each with the name
#      it equals. Every object name is in one table, and every name in a table is an object name
#   3. version strings: LIB_VERSION (and its comment), the driver header's "Version...." line and the
#      same line in flash_fs.txt, which is generated from it, and DOCs/*.md "flash_fs vX.Y.Z" lines,
#      against LIB_VERSION (decimal digits: 210 is 2.1.0); OBJECT_VERSION (major * 10000 + minor *
#      100 + patch: 20101 is 2.1.1) against the object's header "Version...." line and the same
#      line in flash_fs_folders.txt, which is generated from it. The release
#      version is the higher of the two, compared part by part: CHANGELOG.md's newest version
#      heading (absent is reported, not an error) must equal it, and every X.Y.Z in README.md
#      (lines naming a compiler excluded) must equal one of the two
#   4. the `PASS P/T` (or `FAIL P/T`) count each RegresssionTests/README.md table row gives,
#      read with every `(<name>.log)` link after it in the row (a companion log, such as
#      the same run sorted by cog, carries the row's count), against
#      the last `RESULT: PASS|FAIL <program> P/T` line of each RegresssionTests/*.log;
#      a log with no RESULT line is reported
#   5. the flash_fs.spin2 inside cgsm_flash_file_demo.zip (and cgsm_flash_file_demo/
#      flash_fs.spin2 when present, else reported as skipped) byte-identical to the
#      root driver
#
# Line prefixes: DRIFT a mismatch, INFO a fact worth knowing that is not drift,
# SKIP a check that could not run on an optional input, ok a clean comparison.
#
# Usage: tools/check_docs.sh [--root DIR]
#   --root DIR   check the tree at DIR instead of this script's parent
#
# Exit: 0 clean (no DRIFT), 1 at least one DRIFT, 2 usage error,
#       3 a required input is missing or unreadable (nothing was judged).

set -uo pipefail

die() { echo "check_docs: $2" >&2; exit "$1"; }

ROOT=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --root)
            [[ $# -ge 2 ]] || die 2 "--root needs a directory"
            ROOT="$2"; shift 2 ;;
        -h|--help)
            awk 'NR == 1 { next } !/^#/ { exit } { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"
            exit 0 ;;
        *) die 2 "unknown argument: $1 (try --help)" ;;
    esac
done
if [[ -z "$ROOT" ]]; then
    ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi
cd "$ROOT" || die 3 "cannot enter $ROOT"

DRIVER="flash_fs.spin2"
APITXT="flash_fs.txt"
README="README.md"
TESTREADME="RegresssionTests/README.md"
ZIP="cgsm_flash_file_demo.zip"
DEMOCOPY="cgsm_flash_file_demo/flash_fs.spin2"
CHANGELOG="CHANGELOG.md"
OBJECT="flash_fs_folders.spin2"
FOLDERSMD="FOLDERS.md"
OBJTXT="flash_fs_folders.txt"

drifts=0
skips=0
drift() { echo "DRIFT  $*"; drifts=$((drifts + 1)); }
info()  { echo "INFO   $*"; }
skip()  { echo "SKIP   $*"; skips=$((skips + 1)); }
ok()    { echo "ok     $*"; }

# ---- required inputs ----------------------------------------------------------------

missing=0
need_file() {
    if [[ ! -f "$1" || ! -r "$1" ]]; then
        echo "ERROR  required input missing or unreadable: $1" >&2
        missing=$((missing + 1))
    fi
}
for f in "$DRIVER" "$APITXT" "$README" "$TESTREADME" "$ZIP" "$OBJECT" "$FOLDERSMD" "$OBJTXT"; do need_file "$f"; done
if [[ ! -d DOCs ]]; then
    echo "ERROR  required input missing: DOCs/" >&2; missing=$((missing + 1))
fi
if ! command -v unzip >/dev/null 2>&1; then
    echo "ERROR  required tool missing: unzip" >&2; missing=$((missing + 1))
fi
if ! command -v cmp >/dev/null 2>&1; then
    echo "ERROR  required tool missing: cmp" >&2; missing=$((missing + 1))
fi
if [[ $missing -gt 0 ]]; then
    echo "check_docs: $missing required input(s) missing under $ROOT - nothing was judged" >&2
    exit 3
fi

TMP="$(mktemp)" || die 3 "cannot create a temporary file"
PROD="$(mktemp)" || die 3 "cannot create a temporary file"
trap 'rm -f "$TMP" "$PROD"' EXIT

# The regression-test block (from the REMOVE BEFORE FLIGHT line to the end) ships commented out
# and is not part of the public interface, so checks 1-3 read only the lines before it.
MARKER_LINE="$(grep -n 'REMOVE BEFORE FLIGHT' "$DRIVER" | head -n 1 | cut -d: -f1)"
if [[ -n "$MARKER_LINE" ]]; then
    head -n "$((MARKER_LINE - 1))" "$DRIVER" > "$PROD"
else
    cp "$DRIVER" "$PROD"
fi

echo ""
echo "Documentation drift - tree: $ROOT"

# ---- check 1: PUB signatures ----------------------------------------------------------

# load_sigs ARRAY ORDER - read PUB lines on stdin; ARRAY[name]=signature (locals dropped),
# ORDER gets the names in input order.
load_sigs() {
    local -n sigs=$1
    local -n order=$2
    local line name
    while IFS= read -r line; do
        line="${line%$'\r'}"
        line="${line%%|*}"
        line="${line%"${line##*[![:space:]]}"}"
        name="${line#PUB }"
        name="${name%%(*}"
        name="${name//[[:space:]]/}"
        sigs[$name]="$line"
        order+=("$name")
    done
}
sigkey() { local k="${1//[[:space:]]/}"; echo "$k"; }

# sigs_vs_txt SIGS ORDER TXT KIND - compare the PUB signatures in SIGS (names in ORDER) with the
# interface list and the per-method headings of the generated interface document TXT; KIND names
# the source ("driver", "object") in each finding.
sigs_vs_txt() {
    local -n srcsig=$1
    local -n srcorder=$2
    local txt=$3 kind=$4
    local -A listsig=() headsig=()
    local -a listorder=() headorder=()
    local n start=$drifts
    load_sigs listsig listorder < <(awk '/^Object .*Interface/ { inl = 1; next } inl && /^_+[[:space:]]*$/ { exit } inl && /^PUB / { print }' "$txt")
    load_sigs headsig headorder < <(awk '/^_+[[:space:]]*$/ { seen = 1; next } seen && /^PUB / { print }' "$txt")
    echo "       ${#srcorder[@]} $kind PUBs, ${#listorder[@]} in the $txt interface list, ${#headorder[@]} method headings"
    for n in "${srcorder[@]}"; do
        if [[ -z "${listsig[$n]+x}" ]]; then
            drift "PUB $n: in the $kind, not in the $txt interface list"
        elif [[ "$(sigkey "${srcsig[$n]}")" != "$(sigkey "${listsig[$n]}")" ]]; then
            drift "PUB $n: interface list differs - $kind '${srcsig[$n]}' / txt '${listsig[$n]}'"
        fi
        if [[ -z "${headsig[$n]+x}" ]]; then
            drift "PUB $n: in the $kind, no method heading in $txt"
        elif [[ "$(sigkey "${srcsig[$n]}")" != "$(sigkey "${headsig[$n]}")" ]]; then
            drift "PUB $n: method heading differs - $kind '${srcsig[$n]}' / txt '${headsig[$n]}'"
        fi
    done
    for n in "${listorder[@]}"; do
        [[ -n "${srcsig[$n]+x}" ]] || drift "PUB $n: in the $txt interface list, not in the $kind"
    done
    for n in "${headorder[@]}"; do
        [[ -n "${srcsig[$n]+x}" ]] || drift "PUB $n: has a method heading in $txt, not in the $kind"
    done
    [[ $drifts -eq $start ]] && ok "every $kind PUB matches the $txt interface list and its heading"
}

echo ""
echo "== 1. PUB signatures: $DRIVER vs $APITXT"
declare -A DSIG
DORDER=()
load_sigs DSIG DORDER < <(grep -E '^PUB ' "$PROD" | grep -v -E '^PUB[[:space:]]+TEST_')
[[ ${#DORDER[@]} -gt 0 ]] || drift "no PUB found in $DRIVER"
sigs_vs_txt DSIG DORDER "$APITXT" driver

echo "       $OBJECT vs the method tables of $FOLDERSMD"
declare -A OSIG MSIG
OORDER=(); MORDER=()
load_sigs OSIG OORDER < <(grep -E '^PUB ' "$OBJECT" | grep -v -E '^PUB[[:space:]]+TEST_')
load_sigs MSIG MORDER < <(awk '/^## The methods/ { inm = 1; next } inm && /^## / { exit }
    inm && /^\| `[A-Za-z_][A-Za-z_0-9]*\(/ { s = $0; sub(/^\| `/, "", s); sub(/`.*/, "", s); print "PUB " s }' "$FOLDERSMD")
echo "       ${#OORDER[@]} object PUBs, ${#MORDER[@]} method-table rows"
c1o=$drifts
for n in "${OORDER[@]}"; do
    if [[ -z "${MSIG[$n]+x}" ]]; then
        drift "PUB $n: in $OBJECT, no row in the $FOLDERSMD method tables"
    elif [[ "$(sigkey "${OSIG[$n]}")" != "$(sigkey "${MSIG[$n]}")" ]]; then
        drift "PUB $n: method row differs - object '${OSIG[$n]}' / md '${MSIG[$n]}'"
    fi
done
for n in "${MORDER[@]}"; do
    [[ -n "${OSIG[$n]+x}" ]] || drift "PUB $n: has a row in the $FOLDERSMD method tables, not in $OBJECT"
done
[[ ${#OORDER[@]} -gt 0 ]] || drift "no PUB found in $OBJECT"
[[ $drifts -eq $c1o ]] && ok "every object PUB matches its row in $FOLDERSMD"
echo "       $OBJECT vs $OBJTXT"
sigs_vs_txt OSIG OORDER "$OBJTXT" object

# ---- check 2: error codes -------------------------------------------------------------

echo ""
echo "== 2. error codes: CON vs string_for_error vs $APITXT"
c2=$drifts
declare -A CONVAL CASEMSG
CONORDER=()
while read -r name val; do
    CONVAL[$name]="$val"; CONORDER+=("$name")
done < <(sed -nE 's/^[[:space:]]+(E_[A-Z_0-9]+)[[:space:]]*=[[:space:]]*(-?[0-9]+).*/\1 \2/p' "$PROD")

CASEORDER=()
while IFS=$'\t' read -r label msg; do
    CASEMSG[$label]="$msg"; CASEORDER+=("$label")
done < <(awk '/^PUB string_for_error/ { inf = 1; next } inf && /^(PUB|PRI|CON)[[:space:]]/ { exit }
    inf && match($0, /^[[:space:]]+E_[A-Z_0-9]+:/) {
        line = $0
        sub(/^[[:space:]]+/, "", line)
        label = line; sub(/:.*/, "", label)
        msg = ""
        if (match(line, /@"[^"]*"/)) msg = substr(line, RSTART + 2, RLENGTH - 3)
        print label "\t" msg
    }' "$PROD")
echo "       ${#CONORDER[@]} E_* codes in CON, ${#CASEORDER[@]} in string_for_error"
[[ ${#CONORDER[@]} -gt 0 ]] || drift "no E_* code found in the CON of $DRIVER"
for n in "${CONORDER[@]}"; do
    if [[ -z "${CASEMSG[$n]+x}" ]]; then
        drift "$n (${CONVAL[$n]}): in CON, no case in string_for_error"
    elif [[ "${CASEMSG[$n]}" != "$n:"* ]]; then
        drift "$n: string_for_error text does not begin with '$n:' - '${CASEMSG[$n]}'"
    fi
done
for n in "${CASEORDER[@]}"; do
    [[ -n "${CONVAL[$n]+x}" ]] || drift "$n: string_for_error has a case, no such constant in CON"
done
declare -A TXTUSE
while read -r n; do
    TXTUSE[$n]=1
    [[ -n "${CONVAL[$n]+x}" ]] || drift "$n: named in $APITXT, no such constant in CON"
done < <(grep -o -w -E 'E_[A-Z_0-9]+' "$APITXT" | sort -u)
for n in "${CONORDER[@]}"; do
    [[ -n "${TXTUSE[$n]+x}" ]] || drift "$n (${CONVAL[$n]}): in CON, named in no $APITXT error list"
done
[[ $drifts -eq $c2 ]] && ok "CON, string_for_error and $APITXT agree"

# The object's E_* constants. Each is a pass-through (= fs.<same name>), an alias (= fs.<other
# name>, or another constant of the object) or an own code (= a number).
echo "       $OBJECT vs its string_for_error and the $FOLDERSMD error tables"
c2o=$drifts
declare -A ORHS OKIND OTARGET OCASEMSG
OBJORDER=(); OCASEORDER=()
while read -r name rhs; do
    ORHS[$name]="$rhs"; OBJORDER+=("$name")
    OTARGET[$name]=""
    if [[ "$rhs" =~ ^-?[0-9]+$ ]]; then
        OKIND[$name]="own"
    elif [[ "$rhs" =~ ^fs\.(E_[A-Z_0-9]+)$ ]]; then
        OTARGET[$name]="${BASH_REMATCH[1]}"
        if [[ "${BASH_REMATCH[1]}" == "$name" ]]; then OKIND[$name]="pass"; else OKIND[$name]="alias"; fi
    elif [[ "$rhs" =~ ^E_[A-Z_0-9]+$ ]]; then
        OKIND[$name]="alias"; OTARGET[$name]="$rhs"
    else
        OKIND[$name]="other"
    fi
done < <(sed -nE "s/^[[:space:]]+(E_[A-Z_0-9]+)[[:space:]]*=[[:space:]]*([^[:space:]']+).*/\1 \2/p" "$OBJECT")
while IFS=$'\t' read -r label msg; do
    OCASEMSG[$label]="$msg"; OCASEORDER+=("$label")
done < <(awk '/^PUB string_for_error/ { inf = 1; next } inf && /^(PUB|PRI|CON)[[:space:]]/ { exit }
    inf && match($0, /^[[:space:]]+E_[A-Z_0-9]+:/) {
        line = $0
        sub(/^[[:space:]]+/, "", line)
        label = line; sub(/:.*/, "", label)
        msg = ""
        if (match(line, /@"[^"]*"/)) msg = substr(line, RSTART + 2, RLENGTH - 3)
        print label "\t" msg
    }' "$OBJECT")
declare -A MDTBL MDTEXT
MDORDER=()
while IFS=$'\t' read -r tbl name text; do
    if [[ -n "${MDTBL[$name]+x}" ]]; then
        drift "$name: listed twice in the $FOLDERSMD error tables"
        continue
    fi
    MDTBL[$name]="$tbl"; MDTEXT[$name]="$text"; MDORDER+=("$name")
done < <(awk '/^## Errors/ { ine = 1; tbl = "error"; next } ine && /^## / { exit }
    ine && /^### Other names/ { tbl = "other"; next }
    ine && /^\| E_[A-Z_0-9]+ \|/ {
        split($0, c, "|"); a = c[2]; b = c[3]
        gsub(/^[ \t]+|[ \t]+$/, "", a); gsub(/^[ \t]+|[ \t]+$/, "", b)
        print tbl "\t" a "\t" b
    }' "$FOLDERSMD")
echo "       ${#OBJORDER[@]} E_* codes in the object CON, ${#OCASEORDER[@]} in its string_for_error, ${#MDORDER[@]} in the $FOLDERSMD error tables"
[[ ${#OBJORDER[@]} -gt 0 ]] || drift "no E_* code found in the CON of $OBJECT"
for n in "${OBJORDER[@]}"; do
    case "${OKIND[$n]}" in
        other)
            drift "$n: value '${ORHS[$n]}' in $OBJECT is not a number, fs.<name> or an object constant" ;;
        own)
            if [[ -z "${OCASEMSG[$n]+x}" ]]; then
                drift "$n (${ORHS[$n]}): an own code in $OBJECT, no case in its string_for_error"
            elif [[ "${OCASEMSG[$n]}" != "$n:"* ]]; then
                drift "$n: $OBJECT string_for_error text does not begin with '$n:' - '${OCASEMSG[$n]}'"
            fi ;;
        *)
            if [[ -n "${OTARGET[$n]}" && "${ORHS[$n]}" == fs.* ]]; then
                [[ -n "${CONVAL[${OTARGET[$n]}]+x}" ]] || drift "$n: = fs.${OTARGET[$n]} in $OBJECT, no such constant in the driver CON"
            elif [[ -n "${OTARGET[$n]}" ]]; then
                [[ -n "${ORHS[${OTARGET[$n]}]+x}" ]] || drift "$n: = ${OTARGET[$n]} in $OBJECT, no such constant in the object"
            fi ;;
    esac
    if [[ -z "${MDTBL[$n]+x}" ]]; then
        drift "$n: in $OBJECT, in no $FOLDERSMD error table"
    fi
done
for n in "${OCASEORDER[@]}"; do
    if [[ -z "${ORHS[$n]+x}" ]]; then
        drift "$n: $OBJECT string_for_error has a case, no such constant in the object"
    elif [[ "${OKIND[$n]}" != "own" ]]; then
        drift "$n: $OBJECT string_for_error has a case, but $n is not an own code (the driver's text applies)"
    fi
done
for n in "${MDORDER[@]}"; do
    if [[ -z "${ORHS[$n]+x}" ]]; then
        drift "$n: in the $FOLDERSMD error tables, no such constant in $OBJECT"
        continue
    fi
    kind="${OKIND[$n]}"
    if [[ "${MDTBL[$n]}" == "error" ]]; then
        if [[ "$kind" != "own" && "$kind" != "pass" ]]; then
            drift "$n: in the $FOLDERSMD error table, but $OBJECT defines it as an alias of ${OTARGET[$n]:-another name}"
        elif [[ "$kind" == "own" && -n "${OCASEMSG[$n]+x}" && "${OCASEMSG[$n]}" != "$n: ${MDTEXT[$n]}" ]]; then
            drift "$n: $FOLDERSMD text '${MDTEXT[$n]}' differs from string_for_error '${OCASEMSG[$n]}'"
        fi
    else
        if [[ "$kind" != "alias" ]]; then
            drift "$n: in the $FOLDERSMD other-names table, but $OBJECT defines it as a $kind code"
        elif [[ "${MDTEXT[$n]}" != "${OTARGET[$n]}" ]]; then
            drift "$n: $FOLDERSMD says it is the same error as ${MDTEXT[$n]}, $OBJECT defines it as ${OTARGET[$n]}"
        fi
    fi
done
[[ $drifts -eq $c2o ]] && ok "$OBJECT E_* constants, its string_for_error and the $FOLDERSMD error tables agree"

# ---- check 3: version strings ---------------------------------------------------------

echo ""
echo "== 3. version strings"
c3=$drifts
libv="$(sed -nE 's/^[[:space:]]*LIB_VERSION[[:space:]]*=[[:space:]]*([0-9]+).*/\1/p' "$PROD" | head -n 1)"
objv="$(sed -nE 's/^[[:space:]]*OBJECT_VERSION[[:space:]]*=[[:space:]]*([0-9_]+).*/\1/p' "$OBJECT" | head -n 1)"
objv="${objv//_/}"
# higher_version A B - the higher of two X.Y.Z strings, compared major, then minor, then patch.
higher_version() {
    local IFS=.
    local -a a=($1) b=($2)
    local i
    for i in 0 1 2; do
        if ((a[i] > b[i])); then echo "$1"; return; fi
        if ((a[i] < b[i])); then echo "$2"; return; fi
    done
    echo "$1"
}
if [[ -z "$libv" ]]; then
    drift "$DRIVER: no LIB_VERSION constant found"
elif [[ -z "$objv" ]]; then
    drift "$OBJECT: no OBJECT_VERSION constant found"
else
    want="$((libv / 100)).$(((libv / 10) % 10)).$((libv % 10))"
    objwant="$((10#$objv / 10000)).$(((10#$objv / 100) % 100)).$((10#$objv % 100))"
    relv="$(higher_version "$want" "$objwant")"
    echo "       LIB_VERSION $libv = $want, OBJECT_VERSION $objv = $objwant, release version $relv"
    # version_is FOUND MISSING-TEXT MISMATCH-PREFIX EXPECTED LABEL - one drift line when FOUND is
    # empty or differs from EXPECTED; LABEL names what EXPECTED comes from.
    version_is() {
        if [[ -z "$1" ]]; then
            drift "$2"
        elif [[ "$1" != "$4" ]]; then
            drift "$3 $1, $5 is $4"
        fi
    }
    # version_agrees FOUND MISSING-TEXT MISMATCH-PREFIX - against LIB_VERSION's X.Y.Z.
    version_agrees() { version_is "$1" "$2" "$3" "$want" "LIB_VERSION"; }
    version_is "$(grep -E "^''[[:space:]]+Version\.+" "$OBJECT" | head -n 1 | sed -nE 's/.*Version\.+[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p')" \
        "$OBJECT: the header has no 'Version.... X.Y.Z' line" "$OBJECT: header Version line says" "$objwant" "OBJECT_VERSION"
    version_agrees "$(grep -E '^[[:space:]]*LIB_VERSION[[:space:]]*=' "$PROD" | head -n 1 | sed -nE "s/.*'[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p")" \
        "$DRIVER: the LIB_VERSION line carries no X.Y.Z comment" "$DRIVER: LIB_VERSION comment says"
    version_agrees "$(grep -E "^''[[:space:]]+Version\.+" "$PROD" | head -n 1 | sed -nE 's/.*Version\.+[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p')" \
        "$DRIVER: the header has no 'Version.... X.Y.Z' line" "$DRIVER: header Version line says"
    version_agrees "$(grep -E 'Version\.+[[:space:]]*[0-9]+\.[0-9]+\.[0-9]+' "$APITXT" | head -n 1 | sed -nE 's/.*Version\.+[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p')" \
        "$APITXT: no 'Version.... X.Y.Z' line (regenerate it from the driver)" "$APITXT: Version line says"
    version_is "$(grep -E 'Version\.+[[:space:]]*[0-9]+\.[0-9]+\.[0-9]+' "$OBJTXT" | head -n 1 | sed -nE 's/.*Version\.+[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p')" \
        "$OBJTXT: no 'Version.... X.Y.Z' line (regenerate it from the object)" "$OBJTXT: Version line says" "$objwant" "OBJECT_VERSION"
    # a line naming a compiler states that tool's version, not the driver's
    mapfile -t rv < <(grep -v -i -E 'pnut|flexspin|propeller tool' "$README" | grep -o -E '\bv?[0-9]+\.[0-9]+\.[0-9]+\b' | sort -u)
    if [[ ${#rv[@]} -eq 0 ]]; then
        info "$README: no full X.Y.Z version string"
    else
        for v in "${rv[@]}"; do
            [[ "${v#v}" == "$want" || "${v#v}" == "$objwant" ]] || drift "$README: version string $v, LIB_VERSION is $want and OBJECT_VERSION is $objwant"
        done
    fi
    if [[ -f "$CHANGELOG" ]]; then
        version_is "$(grep -E '^#+ ' "$CHANGELOG" | grep -o -E '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)" \
            "$CHANGELOG: no X.Y.Z version heading" "$CHANGELOG: newest version heading is" "$relv" "the release version"
    else
        info "$CHANGELOG: absent"
    fi
    shopt -s nullglob
    for d in DOCs/*.md; do
        mapfile -t dv < <(grep -o -E 'flash\\?_fs v[0-9]+\.[0-9]+\.[0-9]+' "$d" | grep -o -E '[0-9]+\.[0-9]+\.[0-9]+$' | sort -u)
        if [[ ${#dv[@]} -eq 0 ]]; then
            info "$d: no 'flash_fs vX.Y.Z' line"
        else
            for v in "${dv[@]}"; do
                [[ "$v" == "$want" ]] || drift "$d: driver version $v, LIB_VERSION is $want"
            done
        fi
    done
    shopt -u nullglob
fi
[[ $drifts -eq $c3 ]] && ok "version strings agree"

# ---- check 4: test counts -------------------------------------------------------------

echo ""
echo "== 4. test counts: $TESTREADME vs RegresssionTests/*.log RESULT lines"
c4=$drifts
declare -A RPASS=() RFAIL=()
while IFS=$'\t' read -r name p t; do
    RPASS[$name]="$p"; RFAIL[$name]=$((t - p))
done < <(sed 's/\\//g' "$TESTREADME" | awk '
    /^\|/ && match($0, /[[:space:]](PASS|FAIL) [0-9]+\/[0-9]+/) {
        split(substr($0, RSTART + 6, RLENGTH - 6), count, "/")
        rest = substr($0, RSTART + RLENGTH)
        while (match(rest, /\([^)]*\.log\)/)) {
            printf "%s\t%s\t%s\n", substr(rest, RSTART + 1, RLENGTH - 2), count[1], count[2]
            rest = substr(rest, RSTART + RLENGTH)
        }
    }')
shopt -s nullglob
logs=(RegresssionTests/*.log)
shopt -u nullglob
echo "       ${#logs[@]} logs, ${#RPASS[@]} with counts in the README"
declare -A SEEN
for lg in "${logs[@]}"; do
    base="${lg##*/}"
    SEEN[$base]=1
    line="$(grep -E 'RESULT: (PASS|FAIL) ' "$lg" | tail -n 1)"
    if [[ -z "$line" ]]; then
        drift "$base: no RESULT line"
        continue
    fi
    if [[ ! "$line" =~ RESULT:\ (PASS|FAIL)\ ([^[:space:]]+)\ ([0-9]+)/([0-9]+) ]]; then
        drift "$base: unparseable RESULT line: $line"
        continue
    fi
    lp="${BASH_REMATCH[3]}"; lf=$((BASH_REMATCH[4] - BASH_REMATCH[3]))
    if [[ -z "${RPASS[$base]+x}" ]]; then
        drift "$base: has a RESULT line ($lp passes, $lf fails), the README lists no counts for it"
    elif [[ "${RPASS[$base]}" != "$lp" || "${RFAIL[$base]}" != "$lf" ]]; then
        drift "$base: README says ${RPASS[$base]} passes, ${RFAIL[$base]} fails; the log says $lp passes, $lf fails"
    fi
done
for base in "${!RPASS[@]}"; do
    [[ -n "${SEEN[$base]+x}" ]] || drift "$base: the README lists counts for it, no such log in RegresssionTests/"
done
[[ $drifts -eq $c4 ]] && ok "README counts match every log"

# ---- check 5: demo driver copies ------------------------------------------------------

echo ""
echo "== 5. demo driver copies vs $DRIVER"
c5=$drifts
mapfile -t members < <(unzip -Z1 "$ZIP" 2>/dev/null | grep -E '(^|/)flash_fs\.spin2$' | grep -v -E '^__MACOSX/')
if [[ ${#members[@]} -ne 1 ]]; then
    echo "ERROR  $ZIP holds ${#members[@]} flash_fs.spin2 members (need exactly 1) or cannot be listed" >&2
    exit 3
fi
if ! unzip -p "$ZIP" "${members[0]}" > "$TMP" 2>/dev/null; then
    echo "ERROR  cannot extract ${members[0]} from $ZIP" >&2
    exit 3
fi
out="$(cmp - "$DRIVER" < "$TMP" 2>&1)"
if [[ $? -eq 0 ]]; then
    ok "$ZIP:${members[0]} is byte-identical"
else
    drift "$ZIP:${members[0]} differs from $DRIVER - cmp: ${out#cmp: }"
fi
if [[ -f "$DEMOCOPY" ]]; then
    out="$(cmp "$DEMOCOPY" "$DRIVER" 2>&1)"
    if [[ $? -eq 0 ]]; then
        ok "$DEMOCOPY is byte-identical"
    else
        drift "$DEMOCOPY differs from $DRIVER - cmp: ${out#cmp: }"
    fi
else
    skip "$DEMOCOPY is absent (not compared)"
fi

# ---- summary --------------------------------------------------------------------------

echo ""
if [[ $drifts -gt 0 ]]; then
    echo "RESULT: DRIFT ($drifts finding(s), $skips skipped)"
    exit 1
fi
echo "RESULT: CLEAN (no drift, $skips skipped)"
exit 0
