#!/bin/sh
# Reconstruct the full report from the durable outer archive. No game or model update.
set -eu
umask 077
cd "$(dirname "$0")/.."
py=${PYTHON:-python3}
outer=${1:-"$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-modules-20261216-4acbf74c.zip"}
work=$(mktemp -d "${TMPDIR:-/tmp}/intent-effects.XXXXXXXX")
echo "Review directory $work" >&2
check() {
    actual=$(shasum -a 256 "$1")
    test "${actual%% *}" = "$2" || { echo "SHA mismatch $1" >&2; exit 1; }
}
check "$outer" 9e0a24bb99ba55fdc5ab5300f04c1b645940906da582e96d9de2452e8c69692d
pin=92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7
unzip -p "$outer" evidence/patrol-modules-igm4acbf74c773d.zip > "$work/game.zip"
check "$work/game.zip" "$pin"
"$py" -I -B intent_effects/test_diagnose.py -v
"$py" -I -B intent_effects/diagnose.py "$work/game.zip" "$pin" > "$work/effects.json"
python3 -I -B -S validation_effects/audit.py "$work/game.zip" "$work/effects.json" > "$work/review.json"
check "$work/effects.json" abf90c37cec202b6c9016725e53399e58957d275927d246269e06a57c3e99ab0
cmp validation_effects/review.json "$work/review.json"
cat "$work/review.json"
