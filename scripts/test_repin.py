"""Tests for the loop shared by the update-*-urls.py scripts.

Run from the repository root, as CI does:
    uv run --with pytest pytest scripts/ -q
"""

import io
import json
import zipfile
from datetime import date

import pytest

import repin


@pytest.fixture
def feeds_file(tmp_path):
    path = tmp_path / "a.dmfr.json"
    feeds = [
        {"id": "f-a", "urls": {"static_current": "old-a"}, "tags": {"t": "a"}},
        {"id": "f-b", "urls": {"static_current": "old-b"}, "tags": {"t": "b"}},
        {"id": "f-untagged", "urls": {"static_current": "old"}},
    ]
    path.write_text(json.dumps({"feeds": feeds}))
    return path


def pins(path):
    return [f["urls"]["static_current"] for f in json.loads(path.read_text())["feeds"]]


def resolver(**answers):
    def resolve(feed, current_url):
        answer = answers[feed["tags"]["t"]]
        if isinstance(answer, Exception):
            raise answer
        return answer
    return resolve


def test_updates_every_tagged_feed_in_a_file(feeds_file):
    assert repin.run(feeds_file.parent, ["t"], resolver(a="new-a", b="new-b")) == 0
    assert pins(feeds_file) == ["new-a", "new-b", "old"]


def test_dry_run_and_no_change_write_nothing(feeds_file):
    before = feeds_file.read_bytes()
    assert repin.run(feeds_file.parent, ["t"], resolver(a="new-a", b="new-b"), dry_run=True) == 0
    assert repin.run(feeds_file.parent, ["t"], resolver(a="old-a", b="old-b")) == 0
    assert feeds_file.read_bytes() == before


def test_one_failed_lookup_does_not_block_the_others(feeds_file):
    assert repin.run(feeds_file.parent, ["t"], resolver(a=ValueError("x"), b="new-b")) == 0
    assert pins(feeds_file) == ["old-a", "new-b", "old"]


def test_fails_when_nothing_resolves(feeds_file):
    assert repin.run(feeds_file.parent, ["t"], resolver(a=ValueError("x"), b=ValueError("x"))) == 1


def test_stale_feed_fails_but_others_are_written(feeds_file):
    assert repin.run(feeds_file.parent, ["t"], resolver(a=repin.StaleFeed("x"), b="new-b")) == 1
    assert pins(feeds_file) == ["old-a", "new-b", "old"]


@pytest.mark.parametrize("folders, expected", [
    ([""], (date(2026, 12, 1), date(2027, 3, 31))),
    (["gtfs (4)/"], (date(2026, 12, 1), date(2027, 3, 31))),
    (["a/", "b/"], None),
    ([], None),
])
def test_service_window_reads_one_folder(folders, expected):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for folder in folders:
            for name in repin.REQUIRED_FILES:
                z.writestr(folder + name, "")
            z.writestr(folder + "calendar.txt", "service_id,start_date,end_date\nc,20261201,20270331\n")
    assert repin.service_window(buf.getvalue()) == expected
