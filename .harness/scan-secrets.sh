#!/usr/bin/env bash
set -euo pipefail

scanner=${1:?expected Gitleaks binary}
valid_commit() {
  [[ $1 =~ ^[0-9a-f]{40}$ ]] && git cat-file -e "$1^{commit}" 2>/dev/null
}

git rev-parse --verify 'HEAD^{commit}' > /dev/null
opciones=(--full-history --all --diff-filter=tuxdb)
"$scanner" dir --redact --no-banner .
case "${2:?expected affected or full}" in
  affected)
    if valid_commit "${BASE_SHA:-}" && valid_commit "${HEAD_SHA:-}"; then
      opciones=("$BASE_SHA..$HEAD_SHA")
    fi
    ;;
  full) ;;
  *) exit 2 ;;
esac
# Gitleaks 8.30.1 puede salir con éxito incluso cuando Git no consigue leer el parche.
git log --no-ext-diff -p -U0 "${opciones[@]}" > /dev/null
exec "$scanner" git --redact --no-banner --log-opts="${opciones[*]}" .
