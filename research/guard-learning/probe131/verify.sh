#!/bin/sh
set -eu
shasum -a 256 -c SHA256SUMS >&2
exec python3 -I -B code/inspect131.py
