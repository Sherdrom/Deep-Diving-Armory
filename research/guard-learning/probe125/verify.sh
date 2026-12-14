#!/bin/sh
set -eu
set -o pipefail
shasum -a 256 -c SHA256SUMS >&2
python3 -I -B source/check125.py dry | cmp - dry/receipt.json
for k in P1 P2; do
    python3 -I -B source/check125.py native "$k" | cmp - "native/$k/receipt.json"
done
python3 -I -B source/check125.py native
