#!/bin/sh
set -eu
cd "$(dirname "$0")"
test "$#" -le 1
shasum -a 256 --quiet -c SHA256SUMS >&2
exec python3 -I -B review136.py "$PWD" "$@"
