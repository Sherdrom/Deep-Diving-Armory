#!/bin/sh
set -eu
set -o pipefail
shasum -a 256 -c SHA256SUMS >&2
python3 -I -B source/inspect124.py dry | cmp - dry/receipt.json
for job in S1 S2; do
    python3 -I -B source/inspect124.py native "$job" | cmp - "native/$job/receipt.json"
done
python3 -I -B reject124.py
