#!/usr/bin/env bash
#
# make_release.sh - prepare the assets of a GitHub release from the committed tree.
# Shell tools only (bash, awk, sed, grep, cmp, zip, unzip).
#
# Checks, each a refusal when it fails:
#   1. the tag is vX.Y.Z and is the release version: the higher of LIB_VERSION in
#      flash_fs.spin2 (decimal digits: 210 is 2.1.0) and OBJECT_VERSION in
#      flash_fs_folders.spin2 (major * 10000 + minor * 100 + patch: 20101 is 2.1.1), compared
#      part by part; its major.minor must also be LIB_VERSION's
#   2. the newest CHANGELOG.md heading is "## <tag> (YYYY-MM-DD)" with a real date,
#      not the YYYY-MM-DD placeholder
#   3. the "Version.... X.Y.Z" line of flash_fs.txt is LIB_VERSION's, and that of
#      flash_fs_folders.txt is OBJECT_VERSION's: each is generated from its source
#   4. each package's _README_.txt lists, under "Files:", exactly the files its zip holds
#   5. each zip, read back, holds every file byte-identical to its source in the tree
#
# Output, in the output directory:
#   release-notes.md           the body of the tag's CHANGELOG section, for the release page
#   assets/                    the release assets, two zips built from the tree:
#     cgsm_flash_file_demo.zip   the driver and Jon McPhalen's interactive demo:
#                                packages/cgsm_flash_file_demo/*, flash_fs.spin2, flash_fs.txt
#     flash_fs_folders.zip       the driver, the folder object and its demo:
#                                packages/flash_fs_folders/*, flash_fs.spin2, flash_fs.txt,
#                                flash_fs_folders.spin2, flash_fs_folders.txt,
#                                flash_fs_folders_demo.spin2
#                              each also with the audit and FSCK utilities, from the root:
#                                flash_fs_fsck_utility.spin2, flash_fs_audit.spin2,
#                                flash_fs_fsck.spin2
#                              each with CHANGELOG.md, copyright and LICENSE, under a folder
#                              of the zip's name
#   stage/                     the folders the zips were built from
#
# Usage: tools/make_release.sh <tag> [--out DIR]
#   <tag>       the release tag, e.g. v2.1.0
#   --out DIR   where to write the output (default: dist/ under the repo root)
#
# Exit: 0 ready, 1 a check refused, 2 usage error.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DRIVER="$ROOT/flash_fs.spin2"
OBJECT="$ROOT/flash_fs_folders.spin2"
CHANGELOG="$ROOT/CHANGELOG.md"
DRIVERTXT="$ROOT/flash_fs.txt"
OBJECTTXT="$ROOT/flash_fs_folders.txt"
PACKAGES="$ROOT/packages"
# Each zip: its name, then the tree files it takes beside packages/<name>/*, paths from the root
PAPERS=(CHANGELOG.md copyright LICENSE)
FLASH_ZIP=cgsm_flash_file_demo
UTILITIES=(flash_fs_fsck_utility.spin2 flash_fs_audit.spin2 flash_fs_fsck.spin2)
FLASH_FILES=(flash_fs.spin2 flash_fs.txt "${UTILITIES[@]}" "${PAPERS[@]}")
FOLDER_ZIP=flash_fs_folders
FOLDER_FILES=(flash_fs.spin2 flash_fs.txt flash_fs_folders.spin2 flash_fs_folders.txt
              flash_fs_folders_demo.spin2 "${UTILITIES[@]}" "${PAPERS[@]}")
OUT="$ROOT/dist"
TAG=""

usage() { echo "usage: tools/make_release.sh <tag> [--out DIR]" >&2; exit 2; }
refuse() { echo "REFUSED  $*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out) [[ $# -ge 2 ]] || usage; OUT="$2"; shift 2 ;;
        -*) usage ;;
        *) [[ -z "$TAG" ]] || usage; TAG="$1"; shift ;;
    esac
done
[[ -n "$TAG" ]] || usage

# ---- check 1: the tag against LIB_VERSION and OBJECT_VERSION ---------------------------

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

[[ "$TAG" =~ ^v([0-9]+)\.([0-9]+)\.([0-9]+)$ ]] || refuse "tag $TAG is not vX.Y.Z"
tagv="${TAG#v}"
tagmm="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}"
libv="$(sed -nE 's/^[[:space:]]*LIB_VERSION[[:space:]]*=[[:space:]]*([0-9]+).*/\1/p' "$DRIVER" | head -n 1)"
[[ -n "$libv" ]] || refuse "no LIB_VERSION constant in flash_fs.spin2"
objv="$(sed -nE 's/^[[:space:]]*OBJECT_VERSION[[:space:]]*=[[:space:]]*([0-9_]+).*/\1/p' "$OBJECT" | head -n 1)"
objv="${objv//_/}"
[[ -n "$objv" ]] || refuse "no OBJECT_VERSION constant in flash_fs_folders.spin2"
drvv="$((libv / 100)).$(((libv / 10) % 10)).$((libv % 10))"
objn="$((10#$objv / 10000)).$(((10#$objv / 100) % 100)).$((10#$objv % 100))"
relv="$(higher_version "$drvv" "$objn")"
[[ "$tagv" == "$relv" ]] || refuse "tag $TAG, but the release version is $relv (LIB_VERSION $libv is $drvv, OBJECT_VERSION $objv is $objn)"
[[ "$tagmm" == "${drvv%.*}" ]] || refuse "tag $TAG has major.minor $tagmm, but LIB_VERSION $libv is $drvv"
echo "ok     tag $TAG is the release version (LIB_VERSION $libv is $drvv, OBJECT_VERSION $objv is $objn)"

# ---- check 2: the newest CHANGELOG heading ----------------------------------------------

heading="$(grep -m 1 -E '^## ' "$CHANGELOG")"
[[ "$heading" =~ ^##\ (v[0-9]+\.[0-9]+\.[0-9]+)\ \((.*)\)$ ]] || refuse "newest CHANGELOG heading is not '## vX.Y.Z (date)': $heading"
[[ "${BASH_REMATCH[1]}" == "$TAG" ]] || refuse "newest CHANGELOG heading is ${BASH_REMATCH[1]}, not $TAG"
date="${BASH_REMATCH[2]}"
[[ "$date" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || refuse "the $TAG CHANGELOG heading has no date yet: ($date)"
echo "ok     CHANGELOG heading: $heading"

# ---- check 3: each interface document's version ------------------------------------------

# txt_version FILE - the X.Y.Z of the first "Version.... X.Y.Z" line of FILE, or nothing.
txt_version() {
    grep -E 'Version\.+[[:space:]]*[0-9]+\.[0-9]+\.[0-9]+' "$1" | head -n 1 | sed -nE 's/.*Version\.+[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p'
}
drvtxtv="$(txt_version "$DRIVERTXT")"
[[ "$drvtxtv" == "$drvv" ]] || refuse "flash_fs.txt says Version ${drvtxtv:-(none)}, LIB_VERSION is $drvv: regenerate it from the driver"
objtxtv="$(txt_version "$OBJECTTXT")"
[[ "$objtxtv" == "$objn" ]] || refuse "flash_fs_folders.txt says Version ${objtxtv:-(none)}, OBJECT_VERSION is $objn: regenerate it from the object"
echo "ok     flash_fs.txt is $drvtxtv and flash_fs_folders.txt is $objtxtv"

# ---- output: the release notes ---------------------------------------------------------

command -v zip >/dev/null 2>&1 || refuse "required tool missing: zip"
mkdir -p "$OUT/assets" "$OUT/stage" || refuse "cannot create $OUT/assets and $OUT/stage"
OUT="$(cd "$OUT" && pwd)"
rm -f "$OUT"/assets/*                   # only this run's assets are uploaded
awk -v h="$heading" '
    $0 == h { inside = 1; next }
    inside && /^## / { exit }
    inside { print }
' "$CHANGELOG" | sed -e '/./,$!d' > "$OUT/release-notes.md"
[[ -s "$OUT/release-notes.md" ]] || refuse "the $TAG CHANGELOG section is empty"
echo "ok     wrote $OUT/release-notes.md ($(wc -l < "$OUT/release-notes.md") lines)"

# ---- checks 4 and 5, per zip: build it, then read it back ------------------------------

# build_zip NAME FILE... - stage packages/NAME/* and each FILE (a path from the root) in
# $OUT/stage/NAME, check the staged README's file list (check 4), zip the folder to
# $OUT/assets/NAME.zip, and compare every member with its source (check 5).
build_zip() {
    local name="$1"; shift
    local stage="$OUT/stage/$name" zipfile="$OUT/assets/$name.zip"
    local -a sources=()
    local src base listed held member
    [[ -d "$PACKAGES/$name" ]] || refuse "packages/$name/ is missing"
    for src in "$PACKAGES/$name"/*; do [[ -f "$src" ]] && sources+=("$src"); done
    for src in "$@"; do sources+=("$ROOT/$src"); done
    rm -rf "$stage" && mkdir -p "$stage" || refuse "cannot create $stage"
    for src in "${sources[@]}"; do
        base="$(basename "$src")"
        [[ -f "$src" ]] || refuse "$name.zip: ${src#"$ROOT"/} is missing"
        [[ -e "$stage/$base" ]] && refuse "$name.zip: two sources are named $base"
        cp "$src" "$stage/" || refuse "cannot stage $base"
    done
    [[ -f "$stage/_README_.txt" ]] || refuse "packages/$name/_README_.txt is missing"
    listed="$(awk '/^Files:/ { inside = 1; next } inside && /^[[:space:]]*$/ { exit }
                   inside && /^  [^ ]/ { print $1 }' "$stage/_README_.txt" | sort)"
    held="$(cd "$stage" && ls -1 | grep -v -x '_README_.txt' | sort)"
    [[ "$listed" == "$held" ]] || refuse "packages/$name/_README_.txt lists files the zip does not hold, or misses one: listed [$(echo $listed)], held [$(echo $held)]"
    echo "ok     packages/$name/_README_.txt lists every other file of $name.zip"
    (cd "$OUT/stage" && zip -q -X -r "$zipfile" "$name") || refuse "cannot write $name.zip"
    [[ "$(unzip -Z1 "$zipfile" | grep -c -v '/$')" -eq ${#sources[@]} ]] || refuse "$name.zip holds other than its ${#sources[@]} files"
    for src in "${sources[@]}"; do
        member="$name/$(basename "$src")"
        unzip -p "$zipfile" "$member" | cmp -s - "$src" || refuse "$name.zip:$member differs from ${src#"$ROOT"/}"
    done
    echo "ok     $name.zip: ${#sources[@]} files, each byte-identical to the tree"
}

build_zip "$FLASH_ZIP" "${FLASH_FILES[@]}"
build_zip "$FOLDER_ZIP" "${FOLDER_FILES[@]}"
echo "ok     assets in $OUT/assets:"
for f in "$OUT"/assets/*; do echo "         $(basename "$f")"; done
