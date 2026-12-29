#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE="${1:-../analytics-engineering/semantic_layer/workspace}"
DEST="${2:-workspace/semantic_layer}"

[ -d "$SOURCE" ] || { echo "[error] Missing package source directory: ${SOURCE}" >&2; exit 1; }

shopt -s nullglob
packages=("$SOURCE"/*/publisher.json)
[ "${#packages[@]}" -gt 0 ] || { echo "[error] No packages (publisher.json) found under ${SOURCE}" >&2; exit 1; }

mkdir -p "$DEST"

rsync -a --delete \
  "${SOURCE}/" \
  "${DEST}/"

echo "[sync] Copied ${#packages[@]} semantic package(s) to ${DEST}"
