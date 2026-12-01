#!/usr/bin/env bash
set -euo pipefail

scanner=${1:?expected Gitleaks binary}
valid_commit() {
  [[ $1 =~ ^[0-9a-f]{40}$ ]] && git cat-file -e "$1^{commit}" 2>/dev/null
}

case "${2:?expected affected or full}" in
  affected)
    "$scanner" dir --redact --no-banner .
    if valid_commit "${BASE_SHA:-}" && valid_commit "${HEAD_SHA:-}"; then
      exec "$scanner" git --redact --no-banner --log-opts="$BASE_SHA..$HEAD_SHA" .
    fi
    ;;
  full) ;;
  *) exit 2 ;;
esac
exec "$scanner" git --redact --no-banner .
