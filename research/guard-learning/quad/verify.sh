# From the unpacked joint evidence directory. No game, approvals or updates.
set -eu
ASSETS=${1:-"$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"}
BASELINE=${2:-"$ASSETS"}
PY=${PYTHON:-python3}
shasum -a 256 -c SHA256SUMS >/dev/null
"$PY" -I -B -S quad/proof.py trial "$ASSETS" "$(cat plan.sha256)" | cmp - proof.json
"$PY" -I -B -S quad/detail.py trial "$ASSETS" "$BASELINE" proof.json | cmp - detail.json
shasum -a 256 proof.json detail.json
