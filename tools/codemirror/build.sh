#!/usr/bin/env bash
# Rebuild web/vendor/codemirror.js from the packages pinned in package-lock.json. Run from
# anywhere; needs node and npm.
# Downloads go into a throwaway folder with install scripts disabled.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/../../antsible/web/vendor/codemirror.js"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp "$here/package.json" "$here/package-lock.json" "$work/"
cd "$work"
# The lockfile pins every package, the ones these pull in too, with checksums; npm ci installs
# exactly that, or fails. To change a version: edit package.json, run
# `npm install --package-lock-only --ignore-scripts` here, and commit both files.
npm ci --ignore-scripts --no-audit --no-fund
NODE_PATH="$work/node_modules" ./node_modules/.bin/esbuild "$here/entry.js" --bundle --format=esm \
  --minify --legal-comments=eof --outfile="$out"
# The bundle's checksum goes beside the script, to compare a rebuild against what is committed.
sum="$(sha256sum "$out" | cut -d' ' -f1)"
echo "$sum  codemirror.js" > "$here/codemirror.js.sha256"
echo "Built $out"
echo "SHA-256 $sum"
