#!/bin/sh
set -eu
root="${TANGLED_DATA_DIR:-./backend/data}"
destination="${1:-./backups}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$destination"
# chroma/ and uploads/ only exist after the first upload, so archive what is there.
items=""
for item in tangled.db chroma uploads; do
    if [ -e "$root/$item" ]; then
        items="$items $item"
    fi
done
if [ -z "$items" ]; then
    echo "Nothing to back up in $root" >&2
    exit 1
fi
# shellcheck disable=SC2086
tar -czf "$destination/tangled-$timestamp.tar.gz" -C "$root" $items
echo "Created $destination/tangled-$timestamp.tar.gz"
