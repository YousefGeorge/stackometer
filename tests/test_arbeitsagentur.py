"""Offline tests: no network, the HTTP session is faked."""

import base64

import pytest

from stackometer.boards import ArbeitsagenturBoard

SEARCH_ITEM = {
    "refnr": "10000-1184867112-S",
    "beruf": "Softwareentwickler/in",
    "titel": "Python Developer (m/w/d)",
    "arbeitgeber": "Beispiel GmbH",
    "aktuelleVeroeffentlichungsdatum": "2026-12-04",
    "arbeitsort": {"plz": "10115", "ort": "Berlin", "region": "Berlin", "land": "Deutschland"},
}
# Shape of a /pc/v6/jobs item (per bundesAPI docs and other v6 clients).
SEARCH_ITEM_V6 = {
    "referenznummer": "10000-1184867112-S",
    "stellenangebotsTitel": "Data Engineer (m/w/d)",
    "hauptberuf": "Informatiker/in",
    "firma": "Beispiel GmbH",
    "stellenlokationen": [{"adresse": {"plz": "80331", "ort": "München", "region": "BAYERN", "land": "DEUTSCHLAND"}}],
    "veroeffentlichungszeitraum": {"von": "2026-12-05"},
}
DETAILS = {
    "referenznummer": "10000-1184867112-S",
    "stellenangebotsTitel": "Senior Python Developer (m/w/d)",
    "stellenangebotsBeschreibung": "Wir suchen Erfahrung mit Python, Spark und Kubernetes.",
}


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    """Serves 2 search pages for the first Berufsfeld, then nothing; details by path."""

    def __init__(self, detail_status=200):
        self.headers = {}
        self.detail_status = detail_status
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        if url.endswith("/pc/v6/jobs"):
            page = params["page"]
            if params["berufsfeld"] != "Informatik":
                return FakeResponse(200, {"maxErgebnisse": 0})  # v6 leaves out the list on 0 hits
            items = [dict(SEARCH_ITEM_V6, referenznummer=f"r-{page}-{i}") for i in range(2)]
            return FakeResponse(200, {"ergebnisliste": items, "maxErgebnisse": 4})
        if "/pc/v4/jobdetails/" in url:
            return FakeResponse(self.detail_status, DETAILS if self.detail_status == 200 else None)
        if "/pc/v3/jobdetails/" in url:
            return FakeResponse(403)
        raise AssertionError(url)


def make_board(**kw):
    return ArbeitsagenturBoard(page_size=2, delay_seconds=0, **kw)


def test_normalize_prefers_details():
    p = make_board().normalize({"search": SEARCH_ITEM, "details": DETAILS}, fetched_at="2026-12-05T06:00:00+00:00")
    assert p.source == "arbeitsagentur"
    assert p.id == "10000-1184867112-S"
    assert p.title == "Senior Python Developer (m/w/d)"
    assert "Kubernetes" in p.description
    assert p.city == "Berlin"
    assert p.region == "Berlin"
    assert p.posted_at == "2026-12-04"
    assert p.url == "https://www.arbeitsagentur.de/jobsuche/jobdetail/10000-1184867112-S"


def test_normalize_without_details_falls_back_to_search():
    p = make_board().normalize({"search": SEARCH_ITEM, "details": None}, fetched_at="x")
    assert p.title == "Python Developer (m/w/d)"
    assert p.description is None


def test_normalize_v6_field_name_and_external_url():
    item = {k: v for k, v in SEARCH_ITEM.items() if k != "refnr"}
    item["referenznummer"] = "abc"
    item["externeUrl"] = "https://example.com/job"
    p = make_board().normalize({"search": item}, fetched_at="x")
    assert p.id == "abc" and p.url == "https://example.com/job"


def test_normalize_without_id_raises():
    with pytest.raises(ValueError):
        make_board().normalize({"search": {}}, fetched_at="x")


def test_fetch_pages_and_details():
    session = FakeSession()
    postings = list(make_board(session=session).run())
    assert [p.id for p in postings] == ["r-1-0", "r-1-1", "r-2-0", "r-2-1"]
    assert all(p.description for p in postings)
    code = base64.b64encode(b"r-1-0").decode()
    assert any(url.endswith(f"/pc/v4/jobdetails/{code}") for url in session.calls)


def test_limit():
    assert len(list(make_board(session=FakeSession(), limit=3).run())) == 3


def test_details_refused_keeps_postings_without_description():
    session = FakeSession(detail_status=403)
    postings = list(make_board(session=session).run())
    assert len(postings) == 4
    assert all(p.description is None for p in postings)
    # After the first failure it stops trying details instead of hammering the API.
    assert sum("jobdetails" in u for u in session.calls) == 2


def test_normalize_v6_search_item():
    p = make_board().normalize({"search": SEARCH_ITEM_V6, "details": None}, fetched_at="x")
    assert p.id == "10000-1184867112-S"
    assert p.title == "Data Engineer (m/w/d)"
    assert p.city == "München"
    assert p.region == "Bayern"
    assert p.posted_at == "2026-12-05"
    assert p.url.endswith("/jobdetail/10000-1184867112-S")
