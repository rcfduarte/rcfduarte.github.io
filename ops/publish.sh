#!/usr/bin/env bash
# Daily: NocoDB -> page. Commits and pushes only when the page itself changed; GitHub Pages then serves it.
# Refuses when publications fall by more than 20%, a block is missing, or the tree is not clean.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(git branch --show-current)" = master ] || { echo "not on master"; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "uncommitted changes, nothing done"; exit 1; }
git pull -q --ff-only
trap 'git checkout -q -- . ' ERR
count() { python3 -c 'import json;print(len(json.load(open("data/publications.json"))))'; }
before=$(count)
python3 ops/metrics.py || echo "some citation numbers not refreshed; the old ones stay"
python3 build.py --sync
after=$(count)
if [ $((after * 5)) -lt $((before * 4)) ]; then echo "publications fell from $before to $after, refused"; false; fi
if git diff --quiet -- index.html publications.bib; then git checkout -q -- .; echo "page unchanged"; exit 0; fi
git add index.html publications.bib data sitemap.xml
git commit -qm "Update from NocoDB ($(date +%F))"
git push -q origin master
echo "published: $after publications"
