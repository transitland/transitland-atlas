#!/usr/bin/env -S uv run

"""
Re-pin feeds published on Slovakia's open data catalog (data.slovensko.sk).

The catalog gives every edition of a dataset a new download id, served at
/download?id=<uuid>. Old ids keep working and keep returning the old edition,
so a pinned URL goes stale without ever failing.

A feed opts in with one tag naming the catalog dataset:

    "tags": {
      "data_slovensko_sk_dataset": "ebeeedf1-aca2-451a-bdc0-35d536714888"
    }

For each tagged feed this asks the catalog's SPARQL endpoint for the dataset's
current download URL and pins it.

The host is fixed here rather than read from the feed, and a URL from the
catalog is accepted only in the expected form. Feed files accept pull requests
from forks, and the catalog allows links to other hosts, so neither should
decide where this job sends requests or what it writes back.

See repin.run for the exit status.

Usage:
    uv run scripts/update-data-slovensko-urls.py [--dry-run]
"""

import argparse
import logging
import re
from pathlib import Path

import requests

import repin

REPO_ROOT = Path(__file__).parent.parent
FEEDS_DIR = REPO_ROOT / "feeds"

TAG = "data_slovensko_sk_dataset"
SPARQL_API = "https://data.slovensko.sk/api/sparql"
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
DOWNLOAD_RE = re.compile(rf"https://data\.slovensko\.sk/download\?id={UUID}")
QUERY = """
PREFIX dcat: <http://www.w3.org/ns/dcat#>
SELECT DISTINCT ?url WHERE {{
  <https://data.gov.sk/set/{dataset}> dcat:distribution ?d .
  ?d dcat:downloadURL ?url
}}
"""
TIMEOUT = 120

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def latest_url(session, dataset):
    """Return the download URL of the dataset's current edition."""
    if not re.fullmatch(UUID, str(dataset)):
        raise ValueError(f"dataset id {dataset!r} is not a UUID")
    r = session.get(
        SPARQL_API,
        params={"query": QUERY.format(dataset=dataset)},
        headers={"Accept": "application/sparql-results+json"},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    urls = [b["url"]["value"] for b in r.json()["results"]["bindings"]]
    # With several files there is no telling which one is the feed.
    if len(urls) != 1:
        raise ValueError(f"expected one download URL, catalog lists {len(urls)}")
    if not DOWNLOAD_RE.fullmatch(urls[0]):
        raise ValueError(f"unexpected download URL {urls[0]!r}")
    return urls[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="report without writing")
    args = ap.parse_args()

    session = requests.Session()
    session.headers["User-Agent"] = "transitland-atlas update-data-slovensko-urls"

    def target(feed, current_url):
        return latest_url(session, feed["tags"][TAG])

    return repin.run(FEEDS_DIR, [TAG], target, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
