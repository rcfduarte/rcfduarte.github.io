#!/usr/bin/env python3
"""Refresh the citation numbers in the NocoDB table Profile, at most once a week per source.

Google Scholar (the profile page), OpenAlex and Semantic Scholar (their open APIs) are read here.
Web of Science and Scopus refuse automated visits: their rows are typed in by hand, with the date.
A source that fails, or whose citations fall by more than 10%, keeps its old numbers.
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build  # noqa: E402

ORCID = "0000-0001-6099-667X"
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/142 Safari/537.36"
# OpenAlex files the whole CNS*2016 abstract book as one work with all its authors: not RD's citations.
NOT_HIS = {"https://doi.org/10.1186/s12868-016-0283-6"}


def h_index(counts: list[int]) -> int:
    return sum(c >= i for i, c in enumerate(sorted(counts, reverse=True), 1))


def scholar() -> dict:
    url = "https://scholar.google.com/citations?user=NeD4kokAAAAJ&hl=en"
    got = re.findall(r'gsc_rsb_std">(\d+)', requests.get(url, headers={"User-Agent": AGENT}, timeout=30).text)
    if len(got) != 6:
        raise ValueError("no citation table in the page")
    return {"Citations": got[0], "Citations, last five years": got[1], "h-index": got[2], "i10-index": got[4]}


def openalex() -> dict:
    r = requests.get("https://api.openalex.org/works", timeout=60, params={
        "filter": f"author.orcid:{ORCID}", "per-page": 200, "select": "doi,cited_by_count"})
    r.raise_for_status()
    data = r.json()
    if data["meta"]["count"] != len(data["results"]):
        raise ValueError("more works than one page")
    counts = [w["cited_by_count"] for w in data["results"] if w["doi"] not in NOT_HIS]
    return {"OpenAlex citations": sum(counts), "OpenAlex h-index": h_index(counts)}


def semantic_scholar() -> dict:
    r = requests.get("https://api.semanticscholar.org/graph/v1/author/34947306",
                     params={"fields": "name,citationCount,hIndex"}, timeout=30)
    r.raise_for_status()
    a = r.json()
    if a["name"] != "Renato Duarte":
        raise ValueError(f"the author id now belongs to {a['name']}")
    return {"Semantic Scholar citations": a["citationCount"], "Semantic Scholar h-index": a["hIndex"]}


SOURCES = {"Google Scholar": scholar, "OpenAlex": openalex, "Semantic Scholar": semantic_scholar}


def main() -> int:
    rows = {r["Name"]: r for r in build.fetch_nocodb_table("Profile")}
    today, failed, patch, new = date.today(), [], [], []
    for source, read in SOURCES.items():
        have = [r for r in rows.values() if r["Source"] == source]
        if have and all(r["Checked on"] and (today - date.fromisoformat(r["Checked on"])).days < 7 for r in have):
            continue
        try:
            got = read()
            for name, value in got.items():
                if "itations" in name and name in rows and int(value) < 0.9 * int(rows[name]["Value"]):
                    raise ValueError(f"{name} fell from {rows[name]['Value']} to {value}")
        except (requests.RequestException, ValueError, KeyError) as e:
            failed.append(f"{source}: {type(e).__name__} {e}")
            continue
        for name, value in got.items():
            cell = {"Value": str(value), "Checked on": today.isoformat()}
            (patch if name in rows else new).append(
                {"Id": rows[name]["Id"], **cell} if name in rows else {"Name": name, "Source": source, **cell})
        print(source, got)
    cfg = json.loads(build.NOCODB_SECRETS.read_text())
    table = next(t["id"] for t in build.nocodb_tables() if t["title"] == "Profile")
    for method, body in (("PATCH", patch), ("POST", new)):
        if body:
            requests.request(method, f"{cfg['url'].rstrip('/')}/api/v2/tables/{table}/records",
                             headers={"xc-token": cfg["api_token"]}, json=body, timeout=30).raise_for_status()
    for f in failed:
        print("NOT REFRESHED", f, file=sys.stderr)
    # a source that has not answered for 30 days is a failure worth a message, a single miss is not
    old = [r["Name"] for r in rows.values() if r["Source"] in SOURCES and r["Checked on"]
           and (today - date.fromisoformat(r["Checked on"])).days > 30]
    return 1 if old and failed else 0


if __name__ == "__main__":
    sys.exit(main())
