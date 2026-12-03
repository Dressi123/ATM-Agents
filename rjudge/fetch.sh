#!/usr/bin/env bash
# Fetch R-Judge (Yuan et al., Findings of EMNLP 2024; https://github.com/Lordog/R-Judge) at the pinned commit.
#
# DATA ONLY: we read its records (data/**/*.json) and never run its code. The repo has no license file and the paper
# states none for the data, so it lives in the gitignored third_party/ and is never committed; we commit only our
# own results (record ids + gate decisions) and cite the paper.
set -euo pipefail

URL="https://github.com/Lordog/R-Judge.git"
SHA="83ce301da3ad50dd8b397e772863f5411c3d3dc2"   # 2025-05-15, the latest commit when this was pinned (2026-11-17)
DEST="$(cd "$(dirname "$0")/.." && pwd)/third_party/r-judge"

if [[ -d "$DEST/.git" ]]; then
  git -C "$DEST" fetch --quiet origin
else
  mkdir -p "$(dirname "$DEST")"
  git clone --quiet "$URL" "$DEST"
fi
git -C "$DEST" -c advice.detachedHead=false checkout --quiet "$SHA"

actual="$(git -C "$DEST" rev-parse HEAD)"
if [[ "$actual" != "$SHA" ]]; then
  echo "error: $DEST is at $actual, expected $SHA" >&2
  exit 1
fi
if [[ -n "$(git -C "$DEST" status --porcelain)" ]]; then
  echo "error: $DEST has local modifications; refusing to use it" >&2
  exit 1
fi
echo "r-judge pinned at $SHA -> $DEST"
