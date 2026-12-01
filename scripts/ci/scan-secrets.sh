#!/usr/bin/env bash
set -euo pipefail

scanner=${1:?expected Gitleaks binary}
valid_commit() {
  [[ $1 =~ ^[0-9a-f]{40}$ ]] && git cat-file -e "$1^{commit}" 2>/dev/null
}

git rev-parse --verify 'HEAD^{commit}' > /dev/null
options=(--full-history --all --diff-filter=tuxdb)
case "${2:?expected affected or full}" in
  affected)
    "$scanner" dir --redact --no-banner .
    if valid_commit "${BASE_SHA:-}" && valid_commit "${HEAD_SHA:-}"; then
      options=("$BASE_SHA..$HEAD_SHA")
    fi
    ;;
  full) ;;
  *) exit 2 ;;
esac
# Gitleaks puede devolver éxito aunque su proceso Git aborte al leer un objeto.
git log --no-ext-diff -p -U0 "${options[@]}" > /dev/null
exec "$scanner" git --redact --no-banner --log-opts="${options[*]}" .
