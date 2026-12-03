#!/usr/bin/env bash
# Copies the audited web client into the Capacitor shell. No build step, no bundler:
# what ships in the app is byte-identical to the audited pages in site/.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/mobile/capacitor/www"
mkdir -p "$out"
cp "$root/site/demo_portal.html" "$out/index.html"
cp "$root/site/login.html" "$out/login.html"
cp "$root/site/dashboard_fa.html" "$out/dashboard_fa.html"
echo "OK mobile/capacitor/www <- site/ ($(ls -1 "$out" | wc -l) files)"
