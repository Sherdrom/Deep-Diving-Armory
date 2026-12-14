#!/bin/sh
set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >/dev/null
for tag in a10 b10 a11 reload
do
    python3 -I -B source/review118.py "$tag"
done
