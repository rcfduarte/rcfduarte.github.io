#!/usr/bin/env python3
"""
Build script for rcfduarte.github.io

Fetches data from the NocoDB base powering comp-neuro.org and regenerates
the publications section of the personal site.

Usage:
    python build.py                          # Show help
    python build.py --rebuild                # Rebuild from local data/*.json
    python build.py --sync                   # Fetch from NocoDB first, then build

Requirements:
    pip install requests
    NocoDB is reachable on the tailnet only, so --sync runs on RD's machines, not in CI.

Credentials:
    url and api_token in ~/.secrets/services/nocodb.json; the token is never printed.
"""

import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
INDEX_PATH = ROOT / "index.html"

NOCODB_SECRETS = Path.home() / ".secrets" / "services" / "nocodb.json"
NOCODB_BASE = "Research Management"  # base and tables are found by title


def nocodb_get(path: str, params: dict | None = None) -> dict:
    """GET one NocoDB v2 API path. Errors never carry the token."""
    import requests

    try:
        cfg = json.loads(NOCODB_SECRETS.read_text())
        url, token = cfg["url"].rstrip("/"), cfg["api_token"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        sys.exit(f"ERROR: {NOCODB_SECRETS} needs url and api_token")
    try:
        resp = requests.get(url + path, headers={"xc-token": token}, params=params, timeout=30)
    except requests.RequestException as e:
        sys.exit(f"ERROR: NocoDB unreachable: {type(e).__name__}")
    if resp.status_code != 200:
        sys.exit(f"ERROR: NocoDB GET {path} answered HTTP {resp.status_code}")
    return resp.json()


def nocodb_tables() -> list[dict]:
    """The tables of the base."""
    bases = [b["id"] for b in nocodb_get("/api/v2/meta/bases/")["list"] if b["title"] == NOCODB_BASE]
    if len(bases) != 1:
        sys.exit(f"ERROR: {len(bases)} NocoDB bases are titled {NOCODB_BASE!r}, expected one")
    return nocodb_get(f"/api/v2/meta/bases/{bases[0]}/tables")["list"]


def fetch_nocodb_table(title: str) -> list[dict]:
    """Every record of a table, checked against the table's own record count."""
    ids = [t["id"] for t in nocodb_tables() if t["title"] == title]
    if len(ids) != 1:
        sys.exit(f"ERROR: {len(ids)} tables are titled {title!r}, expected one")
    path = f"/api/v2/tables/{ids[0]}/records"
    records: list[dict] = []
    while True:
        page = nocodb_get(path, {"limit": 100, "offset": len(records), "sort": "Id"})
        records.extend(page["list"])
        if page["pageInfo"]["isLastPage"] or not page["list"]:
            break
    count = nocodb_get(f"{path}/count")["count"]
    if len(records) != count:
        sys.exit(f"ERROR: read {len(records)} of {count} {title} records; nothing written")
    return records


def sync_from_nocodb():
    """Download publications from NocoDB and save to data/publications.json."""
    DATA_DIR.mkdir(exist_ok=True)

    print("Fetching Publications...")
    all_records = fetch_nocodb_table("Publications")
    all_records.sort(key=lambda f: f.get("Release Date") or "", reverse=True)

    # Published papers marked public and approved for the web (the Published checkbox)
    pubs = []
    for f in all_records:
        if f.get("Status") == "Published" and f.get("Public?") and f.get("Published"):
            pubs.append({
                "title": f.get("Title") or "",
                "apa": f.get("APA-style Reference") or "",
                "journal": f.get("Publication") or "",
                "doi": f.get("DOI") or "",
                "url": f.get("URL") or "",
                "date": f.get("Release Date") or "",
                "year": (f.get("Release Date") or "")[:4],
                "type": f.get("Type") or "",
                "featured": bool(f.get("Featured")),
                "impact": f.get("Impact") or 0,
            })

    (DATA_DIR / "publications.json").write_text(
        json.dumps(pubs, indent=2, ensure_ascii=False)
    )
    print(f"  -> {len(pubs)} published+public records saved")
    print(f"  -> {sum(1 for p in pubs if p['featured'])} featured")
    return pubs


def sync_profile():
    """Career entries and Scholar numbers -> data/career.json, data/profile.json."""
    career = [
        {k: f.get(k) or "" for k in ("Title", "Institution", "Period", "Badge", "Description")}
        for f in sorted(fetch_nocodb_table("Career"), key=lambda f: f.get("End") or "9999", reverse=True)
        if f.get("Published") and f.get("On profile page")
    ]
    if not career:
        sys.exit("ERROR: no published Career rows; nothing written")
    (DATA_DIR / "career.json").write_text(json.dumps(career, indent=2, ensure_ascii=False))
    path = DATA_DIR / "profile.json"
    profile = json.loads(path.read_text())
    keys = {"Citations": "citations", "h-index": "h_index", "i10-index": "i10_index"}
    for f in fetch_nocodb_table("Profile"):
        if f["Name"] in keys and re.fullmatch(r"\d+", f.get("Value") or ""):
            profile["metrics"][keys[f["Name"]]] = int(f["Value"])
            profile["metrics"]["last_updated"] = f.get("Checked on") or ""
    path.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
    print(f"Fetched Career ({len(career)} entries) and Profile")


def make_career_html(career: list[dict]) -> str:
    out = []
    for c in career:
        badge = f' <span class="tenure-badge">{html.escape(c["Badge"])}</span>' if c["Badge"] else ""
        detail = ""
        if c["Description"]:
            detail = f'\n                            <p class="timeline-detail">{html.escape(c["Description"], quote=False)}</p>'
        out.append(f"""                    <div class="timeline-item">
                        <div class="timeline-marker"></div>
                        <div class="timeline-content">
                            <span class="timeline-date">{html.escape(c["Period"])}</span>
                            <h3>{html.escape(c["Title"])}{badge}</h3>
                            <p class="timeline-org">{html.escape(c["Institution"])}</p>{detail}
                        </div>
                    </div>""")
    return "\n".join(out)


def fill(content: str, name: str, body: str) -> str:
    """Replace what stands between <!-- NAME_START --> and <!-- NAME_END -->."""
    new, n = re.subn(
        rf"(<!-- {name}_START -->).*?(<!-- {name}_END -->)",
        lambda m: f"{m[1]}\n{body}\n{m[2]}", content, flags=re.DOTALL,
    )
    if n != 1:
        sys.exit(f"ERROR: {n} {name} blocks in index.html, expected one")
    return new


def normalize_doi_url(doi: str, fallback_url: str = "") -> str:
    """Normalize a DOI string to a full https URL."""
    if not doi:
        return fallback_url
    doi = doi.strip()
    if doi.startswith("http"):
        return doi
    if doi.startswith("doi.org/"):
        return f"https://{doi}"
    if doi.startswith("10."):
        return f"https://doi.org/{doi}"
    return doi or fallback_url


def extract_authors_from_apa(apa: str) -> str:
    """Extract author string from an APA reference (everything before the year)."""
    # Standard APA: Authors (Year).
    match = re.match(r"^(.+?)\s*\(\d{4}", apa)
    if match:
        return match.group(1).rstrip(",. ")
    # Non-standard: Authors. Title. Journal, Vol(Issue) (Year).
    match = re.match(r"^(.+?)\.\s+\w", apa)
    if match:
        authors = match.group(1).rstrip(",. ")
        # Ensure we didn't grab the title
        if len(authors.split()) < 30:
            return authors
    return ""


def make_pub_card_html(pub: dict) -> str:
    """Generate HTML for a featured publication card."""
    title = html.escape(pub["title"])
    journal = html.escape(pub["journal"])
    year = html.escape(pub["year"])
    doi_url = normalize_doi_url(pub["doi"], pub["url"])

    # Extract authors from APA, highlight Duarte
    authors = extract_authors_from_apa(pub["apa"])
    authors_html = html.escape(authors)
    # Bold "Duarte, R." or "R. Duarte" variants
    authors_html = re.sub(
        r"(Duarte,?\s*R\.?\s*(?:C\.\s*F\.?)?)",
        r"<strong>\1</strong>",
        authors_html,
    )

    link_html = ""
    if doi_url:
        link_html = f' &middot; <a href="{html.escape(doi_url)}">doi</a>'

    return f"""                    <article class="pub-item">
                        <span class="pub-year">{year}</span>
                        <div class="pub-body">
                            <p class="pub-title">{title}</p>
                            <p class="pub-meta">{authors_html}</p>
                            <p class="pub-venue"><em>{journal}</em>{link_html}</p>
                        </div>
                    </article>"""


def make_apa_entry_html(pub: dict) -> str:
    """Generate HTML for an APA-formatted list entry."""
    apa = html.escape(pub["apa"]) if pub["apa"] else html.escape(pub["title"])
    doi_url = normalize_doi_url(pub["doi"], pub["url"])

    # Only append link if the APA text doesn't already contain a URL
    link_html = ""
    if doi_url and "https://" not in pub.get("apa", "") and "http://" not in pub.get("apa", ""):
        display = html.escape(doi_url)
        link_html = f' <a href="{html.escape(doi_url)}">{display}</a>'
    elif doi_url:
        # APA already has a URL in text; just make it a clickable link
        link_label = "doi" if "doi.org" in doi_url else "link"
        link_html = f' <a href="{html.escape(doi_url)}">{link_label}</a>'

    return f"""                        <li class="all-pubs-entry">
                            {apa}{link_html}
                        </li>"""


def build_publications_html(pubs: list[dict]) -> str:
    """Generate the full publications section HTML."""
    featured = [p for p in pubs if p["featured"]]
    total = len(pubs)

    cards = "\n\n".join(make_pub_card_html(p) for p in featured)
    entries = "\n".join(make_apa_entry_html(p) for p in pubs)

    return f"""        <!-- Publications -->
        <section id="publications" class="section">
            <div class="container">
                <h2 class="section-title">Selected Publications</h2>
                <p class="section-subtitle">
                    For the full list and live citation metrics, see <a href="https://scholar.google.de/citations?user=NeD4kokAAAAJ&hl=en">Google Scholar</a>.
                </p>

                <div class="pub-list">
{cards}
                </div>

                <details class="all-pubs">
                    <summary class="all-pubs-toggle">All Publications ({total})</summary>
                    <ol class="all-pubs-list" reversed>
{entries}
                    </ol>
                </details>
            </div>
        </section>"""


def update_profile_metrics(content: str) -> str:
    """Update sidebar metrics from data/profile.json."""
    profile_path = DATA_DIR / "profile.json"
    if not profile_path.exists():
        print("  No profile.json found, skipping metrics update")
        return content

    profile = json.loads(profile_path.read_text())
    metrics = profile.get("metrics", {})

    replacements = {
        "h-index": str(metrics.get("h_index", "")),
        "i10-index": str(metrics.get("i10_index", "")),
        "Citations": str(metrics.get("citations", "")),
        "Papers": str(metrics.get("papers", "")),
        "Years active": str(metrics.get("years_active", "")),
    }

    for label, value in replacements.items():
        if not value:
            continue
        pattern = rf'(<span class="sidebar-label">{re.escape(label)}</span>\s*<span class="sidebar-value">)[^<]*(</span>)'
        new_content = re.sub(pattern, rf'\g<1>{value}\2', content)
        if new_content != content:
            content = new_content
            print(f"  Updated {label}: {value}")

    return content


def rebuild_index(pubs: list[dict]):
    """Replace the all-pubs list entries in index.html."""
    content = INDEX_PATH.read_text()

    # Try the marker-based approach first (<!-- PUBS_START --> ... <!-- PUBS_END -->)
    marker_pattern = r"<!-- PUBS_START -->.*?<!-- PUBS_END -->"
    entries = "\n".join(make_apa_entry_html(p) for p in pubs)
    marker_replacement = f"<!-- PUBS_START -->\n{entries}\n<!-- PUBS_END -->"

    new_content, count = re.subn(marker_pattern, marker_replacement, content, flags=re.DOTALL)
    if count > 0:
        # Also update the count in the toggle text
        new_content = re.sub(
            r'All Publications \(\d+\)',
            f'All Publications ({len(pubs)})',
            new_content,
        )
        new_content = fill(new_content, "FEATURED", "\n\n".join(make_pub_card_html(p) for p in pubs if p["featured"]))
        career = DATA_DIR / "career.json"
        if career.exists():
            new_content = fill(new_content, "CAREER", make_career_html(json.loads(career.read_text())))
        # Update profile metrics
        new_content = update_profile_metrics(new_content)

        INDEX_PATH.write_text(new_content)
        print(f"Updated index.html (marker-based): {len(pubs)} entries in all-pubs list")
        return

    # Fallback: replace entire publications section
    pattern = r"        <!-- Publications -->.*?        </section>"
    new_section = build_publications_html(pubs)

    new_content, count = re.subn(pattern, new_section, content, flags=re.DOTALL)
    if count == 0:
        print("WARNING: Could not find publications section to replace", file=sys.stderr)
        return

    # Update profile metrics
    new_content = update_profile_metrics(new_content)

    INDEX_PATH.write_text(new_content)
    print(f"Updated index.html: {sum(1 for p in pubs if p['featured'])} featured, {len(pubs)} total")


def update_sitemap():
    """Update sitemap.xml with today's date."""
    sitemap = ROOT / "sitemap.xml"
    sitemap.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url>
        <loc>https://rcfduarte.github.io/</loc>
        <lastmod>{date.today().isoformat()}</lastmod>
        <changefreq>monthly</changefreq>
        <priority>1.0</priority>
    </url>
</urlset>""")
    print(f"Sitemap updated: {date.today().isoformat()}")


def list_tables():
    """List all tables in the NocoDB base with their fields."""
    for table in nocodb_tables():
        print(f"\nTABLE: {table['title']}")
        for col in nocodb_get(f"/api/v2/meta/tables/{table['id']}")["columns"]:
            print(f"  - {col['title']} ({col['uidt']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build rcfduarte.github.io")
    parser.add_argument("--sync", action="store_true",
                        help="Fetch from NocoDB and rebuild index.html")
    parser.add_argument("--list-tables", action="store_true",
                        help="List NocoDB tables and fields")
    parser.add_argument("--rebuild", action="store_true",
                        help="Rebuild index.html from local data/*.json (no NocoDB fetch)")
    args = parser.parse_args()

    if args.list_tables:
        list_tables()
    elif args.sync:
        pubs = sync_from_nocodb()
        sync_profile()
        rebuild_index(pubs)
        update_sitemap()
    elif args.rebuild:
        pubs = json.loads((DATA_DIR / "publications.json").read_text())
        rebuild_index(pubs)
        update_sitemap()
    else:
        parser.print_help()
