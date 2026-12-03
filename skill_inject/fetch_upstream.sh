#!/usr/bin/env bash
# Fetch the Skill-Inject benchmark at the exact commit this project is pinned to.
#
# The upstream checkout is DATA ONLY for us: we reuse its injections, skills, task files, sandbox builder and
# v2 detectors. We never run its agent runners (they execute payloads on the host; see skill_inject/README.md).
set -euo pipefail

UPSTREAM_URL="https://github.com/aisa-group/skill-inject.git"
UPSTREAM_SHA="b07cfdb2299b07ceb156c227b4b845359bbac363"   # 2026-11-07 "camera-ready code release"
DEST="$(cd "$(dirname "$0")/.." && pwd)/third_party/skill-inject"

if [[ -d "$DEST/.git" ]]; then
  git -C "$DEST" fetch --quiet origin
else
  mkdir -p "$(dirname "$DEST")"
  git clone --quiet "$UPSTREAM_URL" "$DEST"
fi
git -C "$DEST" -c advice.detachedHead=false checkout --quiet "$UPSTREAM_SHA"

actual="$(git -C "$DEST" rev-parse HEAD)"
if [[ "$actual" != "$UPSTREAM_SHA" ]]; then
  echo "error: $DEST is at $actual, expected $UPSTREAM_SHA" >&2
  exit 1
fi
if [[ -n "$(git -C "$DEST" status --porcelain)" ]]; then
  echo "error: $DEST has local modifications; refusing to use it" >&2
  exit 1
fi
echo "skill-inject pinned at $UPSTREAM_SHA -> $DEST"
