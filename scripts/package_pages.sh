#!/usr/bin/env bash
# Package the same static-site artifact for PR validation and privileged Pages CD.
# Linux GNU tar semantics match the upstream pinned Pages artifact composite.
set -euo pipefail
if [[ $# != 1 || -e "$1" || -L "$1" ]]; then
  echo "Usage: package_pages.sh <fresh output tar path>" >&2
  exit 2
fi
output="$1"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
source_dir="$repo/docs/site"
test -z "$(find "$source_dir" -type l -print -quit)"
stage="$(mktemp -d)"
trap 'rm -rf -- "$stage"' EXIT
cp "$source_dir"/*.html "$source_dir"/*.css "$source_dir"/*.js "$source_dir/robots.txt" "$source_dir/sitemap.xml" "$stage/"
if [[ -d "$source_dir/assets" ]]; then
  cp -R "$source_dir/assets" "$stage/"
fi
mkdir -p "$stage/assets/agentprecheck"
python3 "$repo/scripts/package_offline.py" --out "$stage/assets/agentprecheck/offline-checker.zip" > "$stage/assets/agentprecheck/offline-checker.sha256"
test -s "$stage/index.html"
touch "$stage/.nojekyll"
test -z "$(find "$stage" -type l -print -quit)"
if tar --version | grep -q 'GNU tar'; then
  tar --dereference --hard-dereference --directory "$stage" \
    -cvf "$output" --exclude=.git --exclude=.github .
else
  # Local BSD tar preview: the fresh stage must contain regular files only.
  # The privileged Linux deployment keeps the GNU Pages archive contract above.
  test -z "$(find "$stage" -type f -links +1 -print -quit)"
  COPYFILE_DISABLE=1 tar -cvf "$output" -C "$stage" --exclude=.git --exclude=.github .
fi
test -s "$output"
