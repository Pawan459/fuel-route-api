#!/bin/sh
# Needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID. The app itself: render.yaml.
set -e
cd "$(dirname "$0")"
rm -rf dist && mkdir dist
cp _worker.js ../docs/* dist/
npx -y wrangler@latest pages deploy --branch main
