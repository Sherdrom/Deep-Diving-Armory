#!/bin/sh
set -eu
set -o pipefail
shasum -a 256 -c SHA256SUMS >&2
python3 -I -B source/inspect124.py dry | cmp - dry/receipt.json
python3 -I -B source/inspect124.py native
