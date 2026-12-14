#!/bin/sh
set -eu
shasum -a 256 -c SHA256SUMS >&2
python3 -I -B source/audit122.py dry | cmp - dry/receipt.json
python3 -I -B source/audit122.py native
