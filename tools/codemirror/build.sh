#!/usr/bin/env bash
# Rebuild web/vendor/codemirror.js from pinned packages. Run from anywhere; needs node and npm.
# Downloads go into a throwaway folder with install scripts disabled.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/../../src/ansible_log_viewer/web/vendor/codemirror.js"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cd "$work"
npm init -y >/dev/null
npm install --ignore-scripts --no-audit --no-fund --save-exact \
  codemirror@6.0.2 @codemirror/lang-yaml@6.1.3 @replit/codemirror-vim@6.4.0 esbuild@0.28.2 \
  @codemirror/state@6.7.6 @codemirror/view@6.44.2 @codemirror/commands@6.11.2 \
  @codemirror/language@6.13.1 @codemirror/search@6.7.3 @codemirror/lint@6.9.8 @lezer/highlight@1.2.5
NODE_PATH="$work/node_modules" ./node_modules/.bin/esbuild "$here/entry.js" --bundle --format=esm \
  --minify --legal-comments=eof --outfile="$out"
echo "Built $out"
