#!/bin/sh
set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >/dev/null
python3 -I -B -S code/continuation.py | cmp - hop.json
python3 -I -B -S code/read_pair.py request.json | python3 -I -B -S code/recheck.py verify
