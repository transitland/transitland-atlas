"""Tests for the OpenData Wrocław re-pinning helper. Nothing here touches the network.

Run from the repository root, as CI does:
    uv run --with pytest pytest scripts/ -q
"""

import importlib.util
import os

import pytest

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "update-opendata-wroclaw-urls.py")
_spec = importlib.util.spec_from_file_location("update_opendata_wroclaw_urls", _PATH)
ow = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ow)


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, ids):
        self.ids = ids

    def get(self, url, timeout=None):
        assert url == ow.LIST_API.format(dataset="6")
        return FakeResponse({"id": 6, "active": True, "pliki": self.ids})


def test_highest_id_wins_numerically():
    url = ow.latest_url(FakeSession(["99", "184", "182"]), "6")
    assert url == "https://open-data.cui.wroclaw.pl/hdb/download/184/"


@pytest.mark.parametrize("ids", [[], None, ["x"]])
def test_dataset_without_files_is_an_error(ids):
    with pytest.raises(ValueError):
        ow.latest_url(FakeSession(ids), "6")


def test_rejects_non_numeric_dataset():
    with pytest.raises(ValueError):
        ow.latest_url(FakeSession(["1"]), "6/../7")
