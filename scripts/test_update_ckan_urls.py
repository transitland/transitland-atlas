"""Tests for the CKAN re-pinning helpers. Nothing here touches the network.

Run from the repository root, as CI does:
    uv run --with pytest pytest scripts/ -q
"""

import importlib.util
import os

import pytest

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "update-ckan-urls.py")
_spec = importlib.util.spec_from_file_location("update_ckan_urls", _PATH)
ck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ck)

HOST = "data.gov.lv"
BASE = "https://data.gov.lv/dati/"


def res(name, created, **extra):
    return {"url": BASE + name, "created": created, "format": "ZIP", **extra}


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, resources):
        self.resources, self.requested = resources, []

    def get(self, url, **kwargs):
        self.requested.append(url)
        return FakeResponse({"result": {"resources": self.resources}})


def resolve(session, current_url, host=HOST):
    return ck.resolve(ck.Catalog(session), host, "d", current_url)


OLD = res("old.zip", "2026-10-01T00:00:00", last_modified="2026-12-31T00:00:00")
NEW = res("new.zip", "2026-12-01T00:00:00")


def test_pins_newest_by_creation_not_modification():
    assert resolve(FakeSession([OLD, NEW]), BASE + "old.zip") == BASE + "new.zip"


def test_newest_already_pinned_is_unchanged():
    assert resolve(FakeSession([OLD, NEW]), BASE + "new.zip") == BASE + "new.zip"


def test_pin_stands_on_a_tie():
    twin = res("twin.zip", NEW["created"])
    assert resolve(FakeSession([twin, NEW]), BASE + "new.zip") == BASE + "new.zip"


def test_withdrawn_pin_is_replaced():
    assert resolve(FakeSession([NEW]), BASE + "gone.zip") == BASE + "new.zip"


def test_nested_feed_keeps_its_path():
    assert resolve(FakeSession([NEW]), BASE + "gone.zip#2/g.zip") == BASE + "new.zip#2/g.zip"
    assert resolve(FakeSession([NEW]), BASE + "new.zip#2/g.zip") == BASE + "new.zip#2/g.zip"


def test_missing_timestamp_sorts_oldest():
    assert resolve(FakeSession([res("odd.zip", None), OLD]), None) == BASE + "old.zip"


def test_feeds_sharing_a_dataset_get_one_lookup():
    session = FakeSession([NEW])
    catalog = ck.Catalog(session)
    for n in "12":
        assert ck.resolve(catalog, HOST, "d", f"{BASE}gone.zip#{n}/g.zip") == f"{BASE}new.zip#{n}/g.zip"
    assert len(session.requested) == 1


def test_a_failed_lookup_is_not_retried_for_the_next_feed():
    session = FakeSession([])
    catalog = ck.Catalog(session)
    for _ in range(2):
        with pytest.raises(ValueError):
            ck.resolve(catalog, HOST, "d", None)
    assert len(session.requested) == 1


def test_host_outside_the_allowlist_is_never_contacted():
    session = FakeSession([])
    with pytest.raises(ValueError):
        resolve(session, None, host="attacker.example")
    assert session.requested == []


@pytest.mark.parametrize("url", [
    "https://attacker.example/gtfs.zip",
    "http://data.gov.lv/gtfs.zip",
    "https://data.gov.lv@attacker.example/gtfs.zip",
    "https://data.gov.lv/netex.xml.gz",
    None,
])
def test_resources_off_the_expected_host_or_not_zip_are_ignored(url):
    session = FakeSession([{"url": url, "created": "2026-12-01T00:00:00", "format": "XML"}])
    with pytest.raises(ValueError):
        resolve(session, None)
    assert len(session.requested) == 1
