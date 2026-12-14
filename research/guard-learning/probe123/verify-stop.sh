#!/bin/sh
# Read only. Run from the extracted evidence directory, using the original HOME.
set -eu
set -o pipefail
shasum -a 256 -c SHA256SUMS >&2
python3 -I -B source/audit123.py dry | cmp - dry/receipt.json
python3 -I -B reject123.py
