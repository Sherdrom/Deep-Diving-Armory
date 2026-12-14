#!/bin/sh
set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >/dev/null
for tag in eight nine clock reload
do
    python3 -I -B - "$tag" <<'PY'
import sys
from pathlib import Path
base=Path.cwd()
sys.path.insert(0,str(base/'source'))
import review116 as reader
tag=sys.argv[1]
reader.need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and tag in reader.CASES,'offline')
p=base/tag
sys.path.insert(0,str(p/'source'))
import plan116
plan116.bind(p,True)
import verify115 as v
sys.addaudithook(v.audit111.guard)
p=v.Evidence(p)
frozen=reader.read(base/'freeze.json')
for k,h in frozen['cases'][tag].items():reader.need(v.sha(p/k)==h,'case '+k)
for k,h in frozen['fixed'].items():reader.need(reader.sha(base/k)==h,'source '+k)
reader.verify(p,tag,v,plan116)
if tag=='reload':
    obj=reader.summary(base)
    # compare_file is imported by reader114, not re-exported by verify115.
    v.old.compare_file(base/'receipt.json',obj)
    sys.stdout.buffer.write(reader.encode(obj))
PY
done
