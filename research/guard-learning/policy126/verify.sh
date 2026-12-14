#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 -I -B code/policy126/inspect126.py verify .
