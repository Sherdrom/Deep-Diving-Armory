#!/bin/sh
set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >/dev/null
python3 -I -B source/check128.py dry | cmp - dry/receipt.json
for slot in P1 P2; do
  python3 -I -B source/check128.py native "$slot" | cmp - "native/$slot/receipt.json"
done
python3 -I -B source/check128.py native | cmp - native/receipt.json
python3 -I -B audit/records.py . audit/scope.json | cmp - audit/result.json
cmp native/receipt.json receipt.json
cat receipt.json
