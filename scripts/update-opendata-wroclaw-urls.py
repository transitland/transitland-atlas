#!/usr/bin/env -S uv run

"""
Re-pin feeds published on the OpenData Wrocław portal (open-data.cui.wroclaw.pl).

Wrocław publishes its public transport GTFS as a series of files in one
dataset. Every upload is a new file with its own numeric id, served at
/hdb/download/<id>/, and each covers only about two weeks of service. There is
no "latest" link, so a pinned URL goes stale within a fortnight.

A feed opts in with one tag naming the portal dataset:

    "tags": {
      "opendata_wroclaw_dataset": "6"
    }

For each tagged feed this lists the dataset's files from
https://api.open-data.cui.wroclaw.pl/od2/<dataset>/ and pins the newest (the
ids are assigned in upload order).

The host is fixed here rather than read from the feed. Feed files accept pull
requests from forks, so a tag naming a host would let a contributor choose
where this job sends requests and whose answer it writes back.

See repin.run for the exit status.

Usage:
    uv run scripts/update-opendata-wroclaw-urls.py [--dry-run]
"""

import argparse
import logging
import re
from pathlib import Path

import requests

import repin

REPO_ROOT = Path(__file__).parent.parent
FEEDS_DIR = REPO_ROOT / "feeds"

TAG = "opendata_wroclaw_dataset"
LIST_API = "https://api.open-data.cui.wroclaw.pl/od2/{dataset}/"
DOWNLOAD_URL = "https://open-data.cui.wroclaw.pl/hdb/download/{file_id}/"
TIMEOUT = 120

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def latest_url(session, dataset):
    """Return the download URL of the dataset's newest (highest id) file."""
    if not re.fullmatch(r"\d+", str(dataset)):
        raise ValueError(f"dataset id {dataset!r} is not numeric")
    r = session.get(LIST_API.format(dataset=dataset), timeout=TIMEOUT)
    r.raise_for_status()
    ids = [int(x) for x in r.json().get("pliki") or [] if str(x).isdigit()]
    if not ids:
        raise ValueError(f"dataset {dataset} lists no files")
    return DOWNLOAD_URL.format(file_id=max(ids))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="report without writing")
    args = ap.parse_args()

    session = requests.Session()
    session.headers["User-Agent"] = "transitland-atlas update-opendata-wroclaw-urls"

    def target(feed, current_url):
        return latest_url(session, feed["tags"][TAG])

    return repin.run(FEEDS_DIR, [TAG], target, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
