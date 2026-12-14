#!/bin/sh
set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >&2
exec python3 -I -B code/seal135.py review "${1:?external request SHA-256 required}"
