#!/usr/bin/env -S uv run

"""
Re-pin feeds published on CKAN open data portals.

CKAN lists each dataset as a set of resources. Many publishers replace a
resource's file in place and its URL never changes, so nothing here is needed.
Others add a new resource for every release, or delete a resource and create
another, which leaves `static_current` on an old file or a 404.

A feed opts in by carrying both of these tags:

    "tags": {
      "ckan_host": "data.gov.lv",
      "ckan_dataset": "6d78358a-0095-4ce3-b119-6cde5d0ac54f"
    }

For each tagged feed this pins the dataset's most recently created zip
resource. Nothing is downloaded, so a dataset that also holds zips that are not
GTFS, or several separate feeds, cannot be enrolled.

A feed inside a nested archive keeps its `#path/to/feed.zip` suffix.

Two rules keep a bad resolve from being committed unattended:

  * `ckan_host` must be in PORTALS, and resource URLs must be https on a host
    in FILE_HOSTS. Feed files accept pull requests from forks, and catalogs can
    link anywhere, so neither should decide where this job sends requests or
    what it writes back. Adding a portal is deliberately a change to this file.

  * Recency is taken from `created`, never `last_modified`, which portals bump
    on old resources. The pin never moves to a resource older than itself.

See repin.run for the exit status.

Usage:
    uv run scripts/update-ckan-urls.py [--dry-run]
"""

import argparse
import logging
from pathlib import Path
from urllib.parse import urlsplit

import requests

import repin

REPO_ROOT = Path(__file__).parent.parent
FEEDS_DIR = REPO_ROOT / "feeds"

TAGS = ("ckan_host", "ckan_dataset")

# Allowed portals, and where each one's API lives.
PORTALS = {
    "dadosabertos.artesp.sp.gov.br": "https://dadosabertos.artesp.sp.gov.br",
    "dadosabertos.cm-porto.pt": "https://dadosabertos.cm-porto.pt",
    "data.gov.lv": "https://data.gov.lv/dati",
    "dati.regione.liguria.it": "https://dati.regione.liguria.it",
    "opendata.transport.vic.gov.au": "https://opendata.transport.vic.gov.au",
}
# Hosts a pinned file may be on. Liguria keeps its files apart from its catalog.
FILE_HOSTS = {*PORTALS, "srvcarto.regione.liguria.it"}
TIMEOUT = 120

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def _created_at(resource):
    """Recency key for a resource. CKAN timestamps are ISO 8601, so they sort as text."""
    return resource.get("created") or ""


def zip_resources(session, host, dataset):
    """Return the dataset's zip resources."""
    if host not in PORTALS:
        raise ValueError(f"{host} is not an allowed CKAN host")
    r = session.get(f"{PORTALS[host]}/api/3/action/package_show", params={"id": dataset}, timeout=TIMEOUT)
    r.raise_for_status()
    zips = []
    for res in r.json()["result"]["resources"]:
        url = urlsplit(res.get("url") or "")
        is_zip = (res.get("format") or "").lower() == "zip" or url.path.lower().endswith(".zip")
        if is_zip and url.scheme == "https" and url.netloc in FILE_HOSTS:
            zips.append(res)
    if not zips:
        raise ValueError(f"no zip resources in {host}/{dataset}")
    return zips


class Catalog:
    """Looks up each dataset once, so feeds that share one move or fail together."""

    def __init__(self, session):
        self.session = session
        self._answers = {}

    def zip_resources(self, host, dataset):
        key = (host, dataset)
        if key not in self._answers:
            try:
                self._answers[key] = zip_resources(self.session, host, dataset)
            except Exception as e:
                self._answers[key] = e
        answer = self._answers[key]
        if isinstance(answer, Exception):
            raise answer
        return answer


def resolve(catalog, host, dataset, current_url):
    """Return the URL to pin, which is current_url when nothing is newer."""
    pinned_url, _, member = (current_url or "").partition("#")
    zips = catalog.zip_resources(host, dataset)
    newest = max(zips, key=_created_at)
    if any(res["url"] == pinned_url and _created_at(res) >= _created_at(newest) for res in zips):
        return current_url
    return f"{newest['url']}#{member}" if member else newest["url"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="report without writing")
    args = ap.parse_args()

    session = requests.Session()
    session.headers["User-Agent"] = "transitland-atlas update-ckan-urls"
    catalog = Catalog(session)

    def target(feed, current_url):
        host, dataset = (feed["tags"][tag] for tag in TAGS)
        return resolve(catalog, host, dataset, current_url)

    return repin.run(FEEDS_DIR, TAGS, target, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
