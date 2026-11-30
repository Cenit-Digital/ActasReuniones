#!/usr/bin/env bash
set -euo pipefail

version=8.30.1
archive="gitleaks_${version}_linux_x64.tar.gz"
scratch=$(mktemp -d "${RUNNER_TEMP:-/tmp}/gitleaks.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
curl --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --silent --show-error --location \
  --retry 2 "https://github.com/gitleaks/gitleaks/releases/download/v$version/$archive" -o "$scratch/$archive"
(cd "$scratch" && echo "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb  $archive" | sha256sum --check --status)
tar -xzf "$scratch/$archive" -C "$scratch" gitleaks
case "${1:?expected affected or full}" in
  affected) "$scratch/gitleaks" dir --redact --no-banner . ;;
  full) "$scratch/gitleaks" git --redact --no-banner . ;;
  *) exit 2 ;;
esac
