#!/bin/sh
# Usage: document-to-pdf FILE [FOLDER]. A private profile allows parallel conversions and keeps macros off.
set -eu
[ -f "${1:-}" ] || { echo "Usage: document-to-pdf FILE [FOLDER]" >&2; exit 2; }
target=${2:-$(mktemp -d)}
profile=$(mktemp -d)
trap 'rm -rf "$profile"' EXIT
timeout 180 soffice "-env:UserInstallation=file://$profile" --headless --norestore --convert-to pdf --outdir "$target" "$1" >&2
name=$(basename -- "$1")
result="$target/${name%.*}.pdf"
# LibreOffice reports success even when it could not read the file.
[ -s "$result" ] || { echo "This file could not be converted." >&2; exit 1; }
echo "$result"
