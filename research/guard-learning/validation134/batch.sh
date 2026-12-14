#!/bin/sh
# Run only for a separately approved, pinned, unused review.
set -eu
cd "$(dirname "$0")"
HERE="$PWD"
R="$(cd ../probe129 && pwd)"
Z="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
mode=$1
out=$2
work=$3
window=$4
case "$mode" in
    test|prepare|finish)
        exec python3 -I -B -S "$HERE/series.py" "$mode" "$out" "$work" "$window"
        ;;
    native-window)
        pin=$(python3 -I -B -S - "$out" "$work" "$window" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import series as s
out,w=map(Path,sys.argv[1:3])
c,r,q=s.approved(sys.argv[3])
s.check_gate(out,c)
s.need(out.resolve()==out and out.parent==s.TEMP and str(w)==s.doc(out/'begin.json')['work']
       and not (out/'STOP.json').exists() and not (out/'finished.json').exists(),'wrong or closed')
s.ready(out,c,r,w/'evidence')
s.lock_checks(c,None,False)
s.need(s.doc(w/'evidence/offline.json')['passed'],'offline')
s.put(out/'native-start.json',dict(phase='build',pin=c['review']))
print(c['review'])
PY
)
        review="$Z/probe129-reviews/$pin.json"
        phase=build
        trap 'code=$?; if test "$code" -ne 0 && ! test -e "$out/STOP.json"; then printf "{\"phase\":\"%s\",\"code\":%s}\n" "$phase" "$code" > "$out/STOP.json"; fi' EXIT
        now() { python3 -I -B -S -c 'import time;print(time.time())'; }
        start=$(now)
        python3 -I -B "$R/resume.py" build "$Z" "$review" "$pin" "$work"
        built=$(now)
        phase=dry
        python3 -I -B "$R/resume.py" dry "$Z" "$review" "$pin" "$work"
        ready=$(now)
        phase=native
        python3 -I -B "$R/resume.py" native "$Z" "$review" "$pin" "$work"
        doneAt=$(now)
        python3 -I -B -S - "$out" "$start" "$built" "$ready" "$doneAt" <<'PY'
import json,sys
from pathlib import Path
a,b,c,d=map(float,sys.argv[2:])
with (Path(sys.argv[1])/'native-times.json').open('x') as f:
    json.dump(dict(build=b-a,dry=c-b,native=d-c,begin=a,end=d),f)
    f.write('\n')
PY
        ;;
    *) exit 2 ;;
esac
