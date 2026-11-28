#!/usr/bin/env bash
#
# make_release.sh - prepare the assets of a GitHub release from the committed tree.
# Shell tools only (bash, awk, sed, grep, unzip, cmp).
#
# Checks, each a refusal when it fails:
#   1. the tag is vX.Y.Z and is the release version: the higher of LIB_VERSION in
#      flash_fs.spin2 (decimal digits: 210 is 2.1.0) and OBJECT_VERSION in
#      flash_fs_folders.spin2 (major * 10000 + minor * 100 + patch: 20101 is 2.1.1), compared
#      part by part; its major.minor must also be LIB_VERSION's
#   2. the newest CHANGELOG.md heading is "## <tag> (YYYY-MM-DD)" with a real date,
#      not the YYYY-MM-DD placeholder
#   3. the flash_fs.spin2 inside cgsm_flash_file_demo.zip is byte-identical to the root driver
#   4. the "Version.... X.Y.Z" line of flash_fs.txt is LIB_VERSION's, and that of
#      flash_fs_folders.txt is OBJECT_VERSION's: each is generated from its source
#
# Output, in the output directory:
#   release-notes.md           the body of the tag's CHANGELOG section, for the release page
#   assets/                    the release assets, each copied from the tree:
#                              flash_fs.spin2, flash_fs.txt, flash_fs_folders.spin2,
#                              flash_fs_folders.txt, flash_fs_folders_demo.spin2 and
#                              cgsm_flash_file_demo.zip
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
ZIP="$ROOT/cgsm_flash_file_demo.zip"
DRIVERTXT="$ROOT/flash_fs.txt"
OBJECTTXT="$ROOT/flash_fs_folders.txt"
ASSETS=("$DRIVER" "$DRIVERTXT" "$OBJECT" "$OBJECTTXT" "$ROOT/flash_fs_folders_demo.spin2" "$ZIP")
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

# ---- check 3: the demo zip's driver copy -------------------------------------------------

mapfile -t members < <(unzip -Z1 "$ZIP" 2>/dev/null | grep -E '(^|/)flash_fs\.spin2$' | grep -v -E '^__MACOSX/')
[[ ${#members[@]} -eq 1 ]] || refuse "$(basename "$ZIP") holds ${#members[@]} flash_fs.spin2 members (need exactly 1)"
unzip -p "$ZIP" "${members[0]}" | cmp -s - "$DRIVER" || refuse "$(basename "$ZIP"):${members[0]} differs from flash_fs.spin2"
echo "ok     $(basename "$ZIP") holds the current driver"

# ---- check 4: each interface document's version ------------------------------------------

# txt_version FILE - the X.Y.Z of the first "Version.... X.Y.Z" line of FILE, or nothing.
txt_version() {
    grep -E 'Version\.+[[:space:]]*[0-9]+\.[0-9]+\.[0-9]+' "$1" | head -n 1 | sed -nE 's/.*Version\.+[[:space:]]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/p'
}
drvtxtv="$(txt_version "$DRIVERTXT")"
[[ "$drvtxtv" == "$drvv" ]] || refuse "flash_fs.txt says Version ${drvtxtv:-(none)}, LIB_VERSION is $drvv: regenerate it from the driver"
objtxtv="$(txt_version "$OBJECTTXT")"
[[ "$objtxtv" == "$objn" ]] || refuse "flash_fs_folders.txt says Version ${objtxtv:-(none)}, OBJECT_VERSION is $objn: regenerate it from the object"
echo "ok     flash_fs.txt is $drvtxtv and flash_fs_folders.txt is $objtxtv"

# ---- output ---------------------------------------------------------------------------

mkdir -p "$OUT/assets" || refuse "cannot create $OUT/assets"
awk -v h="$heading" '
    $0 == h { inside = 1; next }
    inside && /^## / { exit }
    inside { print }
' "$CHANGELOG" | sed -e '/./,$!d' > "$OUT/release-notes.md"
[[ -s "$OUT/release-notes.md" ]] || refuse "the $TAG CHANGELOG section is empty"
for f in "${ASSETS[@]}"; do
    [[ -f "$f" ]] || refuse "release asset $(basename "$f") is missing"
    cp "$f" "$OUT/assets/" || refuse "cannot copy $(basename "$f") to $OUT/assets"
done
echo "ok     wrote $OUT/release-notes.md ($(wc -l < "$OUT/release-notes.md") lines) and ${#ASSETS[@]} assets in $OUT/assets:"
for f in "${ASSETS[@]}"; do echo "         $(basename "$f")"; done
