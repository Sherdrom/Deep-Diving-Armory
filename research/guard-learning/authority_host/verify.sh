#!/bin/sh
set -eu
python3 -I -B -S authority_host/verify.py
python3 -I -B -S validation_authority/test_reader.py samples >&2
