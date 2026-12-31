#!/usr/bin/env sh
# Compiles the Tailwind classes used by cartograpy.mapper.WebApp into one minified stylesheet,
# embedded in the page when WebApp(css="inline"). Run after editing the WebApp templates.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
cd "$WORK"
npm init -y >/dev/null
npm install --no-audit --no-fund tailwindcss@4.3.5 @tailwindcss/cli@4.3.5 >/dev/null
sed "s#\.\./#$ROOT/#g" "$ROOT/tools/webapp.input.css" > input.css
npx @tailwindcss/cli -i input.css -o "$ROOT/cartograpy/mapper/templates/webapp.css" --minify
rm -rf "$WORK"
