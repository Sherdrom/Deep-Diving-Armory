#!/bin/sh
set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >/dev/null
exec python3 -I -B source/review121.py native
