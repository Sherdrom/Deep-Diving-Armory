#!/bin/sh
# After unzipping the proof, place the raw ZIP in the archive store or pass a staged HOME.
set -eo pipefail
cd "$(dirname "$0")"
if test "$#" -gt 0; then export HOME="$1"; fi
sh verify.sh | cmp - receipt.json
shasum -a 256 receipt.json
