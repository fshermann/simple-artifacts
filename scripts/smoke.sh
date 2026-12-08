#!/usr/bin/env bash
# Requires a running server, owner token, Node and the installed CLI.
set -euo pipefail
: "${ARTIFACT_TOKEN:?Set the owner token first}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
slug="smoke-$(python -c 'import secrets; print(secrets.token_hex(5))')"
artifact new "$slug" --json
cd "$slug"
artifact publish --json > ../published.json
link=$(python -c 'import json; print(json.load(open("../published.json"))["share_url"])')
curl --fail --silent --show-error "$link" > ../view.html
python - <<'PY'
import json, re
html = open('../view.html', encoding='utf8').read()
snapshot = json.loads(re.search(r'id="artifact-data">(.*?)</script>', html)[1])
assert snapshot['datasets']['sales'], 'Configure the seeded sales database before running the smoke test'
PY
artifact refresh --json > /dev/null
artifact revoke --json > /dev/null
test "$(curl -s -o /dev/null -w '%{http_code}' "$link")" = 404
echo 'Verified: publish, public snapshot, manual refresh, revocation.'
