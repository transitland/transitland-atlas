"""Tests for the data.slovensko.sk re-pinning helpers. Nothing here touches the network.

Run from the repository root, as CI does:
    uv run --with pytest pytest scripts/ -q
"""

import importlib.util
import os

import pytest

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "update-data-slovensko-urls.py")
_spec = importlib.util.spec_from_file_location("update_data_slovensko_urls", _PATH)
ds = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ds)

DATASET = "ebeeedf1-aca2-451a-bdc0-35d536714888"
OLD = "https://data.slovensko.sk/download?id=c4918871-2860-4e6f-bf67-55e5c902785d"
NEW = "https://data.slovensko.sk/download?id=65f12583-ddfc-4363-a82f-371cf62dd4ec"


class FakeResponse:
    def __init__(self, urls):
        self.urls = urls

    def raise_for_status(self):
        pass

    def json(self):
        return {"results": {"bindings": [{"url": {"value": u}} for u in self.urls]}}


class FakeSession:
    def __init__(self, urls):
        self.urls = urls

    def get(self, url, **kwargs):
        assert url == ds.SPARQL_API
        return FakeResponse(self.urls)


def test_returns_the_published_url():
    assert ds.latest_url(FakeSession([NEW]), DATASET) == NEW


@pytest.mark.parametrize("urls", [
    [],
    [OLD, NEW],
    ["https://example.com/gtfs.zip"],
    [NEW + "&next=https://example.com"],
])
def test_unexpected_catalog_answers_are_errors(urls):
    with pytest.raises(ValueError):
        ds.latest_url(FakeSession(urls), DATASET)


def test_dataset_id_must_be_a_uuid():
    with pytest.raises(ValueError):
        ds.latest_url(FakeSession([NEW]), "x> ?p ?o . <y")
