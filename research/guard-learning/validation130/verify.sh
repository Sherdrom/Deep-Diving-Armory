#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 -I -B review.py verify </dev/null
