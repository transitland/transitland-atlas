"""Shared by the update-*-urls.py scripts, which re-pin feeds whose publisher
gives each new file its own URL.

Each script supplies the tags that opt a feed in and a function that asks its
portal which URL to pin; run() does the rest.
"""

import csv
import io
import json
import logging
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

REQUIRED_FILES = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt")


def _parse_date(value):
    return datetime.strptime(value.strip(), "%Y%m%d").date()


def service_window(data):
    """Return (first, last) service dates of a GTFS zip, or None if it is not GTFS.

    The window is the span of calendar.txt and the added dates in
    calendar_dates.txt. That is coarser than resolving every service day, but
    the question here is only whether a file is current, not which days run.
    """
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
        # Like Transitland, accept files that sit together in a folder.
        folders = {n.removesuffix("agency.txt") for n in names if n.split("/")[-1] == "agency.txt"}
        if len(folders) != 1:
            return None
        folder = folders.pop()
        if not all(folder + n in names for n in REQUIRED_FILES):
            return None

        def rows(name):
            if folder + name not in names:
                return []
            with z.open(folder + name) as f:
                return list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))

        dates = []
        for r in rows("calendar.txt"):
            dates += [_parse_date(r["start_date"]), _parse_date(r["end_date"])]
        for r in rows("calendar_dates.txt"):
            if (r.get("exception_type") or "").strip() == "1":
                dates.append(_parse_date(r["date"]))
    # A damaged upload fails in many ways besides BadZipFile: a CRC mismatch,
    # a truncated deflate stream, an unsupported compression method, a
    # malformed CSV or bad encoding. Any of them makes this file unusable, not
    # the dataset, so the caller can still fall back to an older upload.
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, OSError,
            csv.Error, UnicodeDecodeError, KeyError, ValueError):
        return None
    if not dates:
        return None
    return min(dates), max(dates)


def covers(window, today):
    return bool(window) and window[0] <= today <= window[1]


class StaleFeed(Exception):
    """The portal answered, but offers no file that is in service."""


def tagged_feeds(feeds_dir, tags):
    """Yield (path, document, feed) for every feed carrying all of the tags.

    A file that cannot be read or parsed is skipped rather than allowed to end
    the scan; one bad file should not strand every other feed.
    """
    for path in sorted(Path(feeds_dir).glob("*.dmfr.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            # ValueError covers JSONDecodeError and UnicodeDecodeError alike.
            logger.warning("%s: could not read (%s), skipping", path.name, e)
            continue
        for feed in doc.get("feeds", []):
            feed_tags = feed.get("tags") or {}
            if all(feed_tags.get(tag) for tag in tags):
                yield path, doc, feed


def write_feeds_file(path, doc):
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(feeds_dir, tags, resolve, dry_run=False):
    """Re-pin every feed carrying the tags; return the exit status.

    resolve(feed, current_url) returns the URL to pin, or current_url to leave
    the feed alone. It raises StaleFeed when the feed is left without a file in
    service, and anything else when the portal could not be used.

    The status is 1 when any feed is stale, since that needs a person, or when
    no tagged feed could be resolved, which means the portal or the script is
    broken. Otherwise it is 0, so that one failed lookup does not block the
    auto-PR for the other feeds.
    """
    # Several feeds can share one file, so collect edits and write each file once.
    # tagged_feeds yields the same document object for all feeds in a file.
    changed_docs = {}
    considered = resolved = updated = 0
    stale = []
    for path, doc, feed in tagged_feeds(feeds_dir, tags):
        considered += 1
        feed_id = feed.get("id", "?")
        current_url = (feed.get("urls") or {}).get("static_current")
        try:
            url = resolve(feed, current_url)
        except StaleFeed as e:
            logger.error("%s: %s, leaving as-is", feed_id, e)
            stale.append(feed_id)
            continue
        except Exception as e:
            # Deliberately broad: one bad payload should cost this feed only.
            logger.error("%s: could not resolve: %s", feed_id, e)
            continue
        resolved += 1
        if url == current_url:
            logger.info("%s: no change", feed_id)
            continue
        logger.info("%s: %s -> %s", feed_id, current_url, url)
        feed.setdefault("urls", {})["static_current"] = url
        changed_docs[path] = doc
        updated += 1

    for path, doc in changed_docs.items():
        if dry_run:
            logger.info("would write %s", path.name)
        else:
            write_feeds_file(path, doc)
            logger.info("wrote %s", path.name)

    logger.info("%d tagged feed(s), %d resolved, %d updated", considered, resolved, updated)
    if stale:
        logger.error("no current file for: %s", ", ".join(stale))
        return 1
    if considered and not resolved:
        logger.error("no tagged feed could be resolved")
        return 1
    return 0
