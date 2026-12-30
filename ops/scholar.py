#!/usr/bin/env python3
"""Refresh the three Google Scholar numbers in the NocoDB table Profile, at most once a week."""

import json
import re
import sys
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build  # noqa: E402

URL = "https://scholar.google.com/citations?user=NeD4kokAAAAJ&hl=en"
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/142 Safari/537.36"

rows = {r["Name"]: r for r in build.fetch_nocodb_table("Profile")}
checked = min(r["Checked on"] or "2000-01-01" for r in rows.values())
if (date.today() - date.fromisoformat(checked)).days < 7:
    sys.exit(0)
got = re.findall(r'gsc_rsb_std">(\d+)', requests.get(URL, headers={"User-Agent": AGENT}, timeout=30).text)
if len(got) != 6:
    sys.exit("Scholar did not answer with its table")
new = dict(zip(("Citations", "h-index", "i10-index"), (got[0], got[2], got[4])))
if int(new["Citations"]) < 0.9 * int(rows["Citations"]["Value"]):
    sys.exit("citations fell by more than 10%, not written")
cfg = json.loads(build.NOCODB_SECRETS.read_text())
table = next(t["id"] for t in build.nocodb_tables() if t["title"] == "Profile")
body = [{"Id": rows[k]["Id"], "Value": v, "Checked on": date.today().isoformat()} for k, v in new.items()]
requests.patch(f"{cfg['url'].rstrip('/')}/api/v2/tables/{table}/records", headers={"xc-token": cfg["api_token"]}, json=body, timeout=30).raise_for_status()
print("Scholar:", new)
