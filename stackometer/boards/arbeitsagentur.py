"""Bundesagentur für Arbeit (Jobbörse) via the unofficial jobsuche REST API.

Docs (community): https://github.com/bundesAPI/jobsuche-api

Flow:
1. Search ``/pc/v6/jobs`` for IT postings published in the last N days, page by page.
2. For each posting, fetch the details (``/pc/v4/jobdetails/{base64(refnr)}``) for the full
   description. If that endpoint is refused, ``/pc/v3`` is tried, and if every details
   endpoint fails the posting is still kept, without a description.
"""

from __future__ import annotations

import base64
import logging
import time
from urllib.parse import quote
from typing import Any, Iterator

import requests

from .base import AbstractJobBoard, Posting

log = logging.getLogger(__name__)

BASE_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
SEARCH_PATH = "/pc/v6/jobs"
DETAIL_PATHS = ("/pc/v4/jobdetails/{code}", "/pc/v3/jobdetails/{code}")
PUBLIC_URL = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}"
API_KEY = "jobboerse-jobsuche"  # public client id used by the BA web app

# BA "Berufsfeld" filters that make up the IT occupations (KldB group 43).
# A field that returns 0 results is logged as a warning so it can be corrected here.
DEFAULT_BERUFSFELDER = (
    "Informatik",
    "Softwareentwicklung und Programmierung",
    "IT-Systemanalyse, -Anwendungsberatung und -Vertrieb",
    "IT-Netzwerktechnik, -Administration, -Organisation",
)

RETRY_STATUS = {429, 500, 502, 503, 504}


def _first(d: dict[str, Any], *keys: str) -> Any:
    """Return the first non-empty value among keys (the API renamed fields between versions)."""
    for key in keys:
        value = d.get(key)
        if value not in (None, ""):
            return value
    return None


class ArbeitsagenturBoard(AbstractJobBoard):
    name = "arbeitsagentur"

    def __init__(
        self,
        days: int = 1,
        berufsfelder: tuple[str, ...] | list[str] = DEFAULT_BERUFSFELDER,
        page_size: int = 100,
        max_pages: int = 100,
        delay_seconds: float = 1.0,
        limit: int | None = None,
        fetch_details: bool = True,
        session: requests.Session | None = None,
        skip_ids: set[str] | None = None,
    ) -> None:
        self.days = days
        self.berufsfelder = list(berufsfelder)
        self.page_size = page_size
        self.max_pages = max_pages
        self.delay_seconds = delay_seconds
        self.limit = limit
        self.fetch_details = fetch_details
        self.skip_ids = skip_ids or set()  # already fetched: no detail request, not yielded
        self.session = session or requests.Session()
        self.session.headers.update(
            {"X-API-Key": API_KEY, "User-Agent": "stackometer/0.1 (personal research)"}
        )
        self._detail_path: str | None = None  # remembered once one works
        self._details_disabled = False

    # ---------------------------------------------------------------- HTTP

    def _get(self, path: str, params: dict[str, Any] | None = None) -> requests.Response:
        """GET with polite pacing and a simple exponential backoff on 429/5xx."""
        url = BASE_URL + path
        for attempt in range(5):
            time.sleep(self.delay_seconds)
            try:
                resp = self.session.get(url, params=params, timeout=60)
            except requests.RequestException as exc:
                wait = 2 ** (attempt + 1)
                log.warning("Request error %s (%s); retrying in %ss", url, exc, wait)
                time.sleep(wait)
                continue
            if resp.status_code in RETRY_STATUS:
                wait = 2 ** (attempt + 1)
                log.warning("HTTP %s for %s; retrying in %ss", resp.status_code, url, wait)
                time.sleep(wait)
                continue
            return resp
        resp.raise_for_status()  # last response was a retryable error
        raise RuntimeError(f"Giving up on {url}")

    # ---------------------------------------------------------------- search

    def _search(self) -> Iterator[dict[str, Any]]:
        seen: set[str] = set()
        for feld in self.berufsfelder:
            found_for_feld = 0
            for page in range(1, self.max_pages + 1):
                params = {
                    "berufsfeld": feld,
                    "veroeffentlichtseit": self.days,
                    "angebotsart": 1,  # 1 = Arbeit (no Ausbildung / Selbständigkeit)
                    "page": page,
                    "size": self.page_size,
                }
                resp = self._get(SEARCH_PATH, params)
                resp.raise_for_status()
                data = resp.json()
                # v6 uses "ergebnisliste" (left out when there are 0 hits); v4 used "stellenangebote".
                items = data.get("ergebnisliste") or data.get("stellenangebote") or []
                if page == 1:
                    log.info(
                        "[%s] Berufsfeld %r: %s results", self.name, feld, data.get("maxErgebnisse")
                    )
                    if int(data.get("maxErgebnisse") or 0) and not items:
                        log.warning("[%s] results reported but no job list found; response keys: %s",
                                    self.name, sorted(data))
                    elif items and not _first(items[0], "referenznummer", "refnr"):
                        log.warning("[%s] job has no reference number; job keys: %s",
                                    self.name, sorted(items[0]))
                for item in items:
                    refnr = _first(item, "referenznummer", "refnr")
                    if not refnr or refnr in seen:
                        continue
                    seen.add(refnr)
                    found_for_feld += 1
                    yield item
                    if self.limit is not None and len(seen) >= self.limit:
                        return
                total = int(data.get("maxErgebnisse") or 0)
                if not items or page * self.page_size >= total:
                    break
            if found_for_feld == 0:
                log.warning("[%s] Berufsfeld %r returned no new postings", self.name, feld)

    # ---------------------------------------------------------------- details

    def _details(self, refnr: str) -> dict[str, Any] | None:
        if self._details_disabled:
            return None
        code = base64.b64encode(refnr.encode("utf-8")).decode("ascii")
        paths = [self._detail_path] if self._detail_path else list(DETAIL_PATHS)
        for path in paths:
            resp = self._get(path.format(code=code))
            if resp.status_code == 200:
                self._detail_path = path
                return resp.json()
            if resp.status_code == 404:  # posting withdrawn in the meantime
                return None
            log.warning("[%s] details %s -> HTTP %s", self.name, path, resp.status_code)
        if self._detail_path is None:
            log.error("[%s] no details endpoint works; continuing without descriptions", self.name)
            self._details_disabled = True
        return None

    # ---------------------------------------------------------------- AbstractJobBoard

    def fetch(self) -> Iterator[dict[str, Any]]:
        for n, item in enumerate(self._search(), start=1):
            refnr = _first(item, "referenznummer", "refnr")
            if refnr in self.skip_ids:
                continue
            details = self._details(refnr) if self.fetch_details else None
            if n % 100 == 0:
                log.info("[%s] fetched %d postings", self.name, n)
            yield {"search": item, "details": details}

    def normalize(self, raw: dict[str, Any], fetched_at: str) -> Posting:
        search = raw.get("search") or {}
        details = raw.get("details") or {}

        refnr = _first(search, "referenznummer", "refnr") or _first(details, "referenznummer", "refnr")
        if not refnr:
            raise ValueError("posting has no reference number")

        city = _city(search) or _city(details)
        region = _region(search) or _region(details)
        posted = search.get("veroeffentlichungszeitraum") or {}

        return Posting(
            source=self.name,
            id=refnr,
            url=_first(search, "externeURL", "externeUrl") or PUBLIC_URL.format(refnr=quote(refnr, safe="")),
            title=_first(details, "stellenangebotsTitel", "titel")
            or _first(search, "stellenangebotsTitel", "titel", "hauptberuf", "beruf"),
            description=_first(details, "stellenangebotsBeschreibung", "stellenbeschreibung")
            or _first(search, "stellenangebotsBeschreibung", "stellenbeschreibung"),
            city=city,
            region=region,
            posted_at=_first(posted, "von")
            or _first(search, "aktuelleVeroeffentlichungsdatum", "veroeffentlichungsdatum")
            or _first(details, "aktuelleVeroeffentlichungsdatum", "ersteVeroeffentlichungsdatum"),
            fetched_at=fetched_at,
        )


# The search API names states with enum constants (stellenlokationen[].adresse.region).
STATES = {
    "BADEN_WUERTTEMBERG": "Baden-Württemberg", "BAYERN": "Bayern", "BERLIN": "Berlin",
    "BRANDENBURG": "Brandenburg", "BREMEN": "Bremen", "HAMBURG": "Hamburg", "HESSEN": "Hessen",
    "MECKLENBURG_VORPOMMERN": "Mecklenburg-Vorpommern", "NIEDERSACHSEN": "Niedersachsen",
    "NORDRHEIN_WESTFALEN": "Nordrhein-Westfalen", "RHEINLAND_PFALZ": "Rheinland-Pfalz",
    "SAARLAND": "Saarland", "SACHSEN": "Sachsen", "SACHSEN_ANHALT": "Sachsen-Anhalt",
    "SCHLESWIG_HOLSTEIN": "Schleswig-Holstein", "THUERINGEN": "Thüringen",
}


def _region(d: dict[str, Any]) -> str | None:
    """German state of the first work location, or None (abroad, missing, unknown value)."""
    locs = [(loc or {}).get("adresse") or {} for loc in d.get("stellenlokationen") or []]
    locs += [d.get("arbeitsort") or {}] + list(d.get("arbeitsorte") or [])
    for loc in locs:
        value = (loc or {}).get("region")
        if value:
            return STATES.get(str(value).upper().replace("-", "_"))
    return None


def _city(d: dict[str, Any]) -> str | None:
    """City from the v6 (stellenlokationen[].adresse), v4 search (arbeitsort) or details (arbeitsorte) shape."""
    for loc in d.get("stellenlokationen") or []:
        ort = ((loc or {}).get("adresse") or {}).get("ort")
        if ort:
            return ort
    ort = (d.get("arbeitsort") or {}).get("ort")
    if ort:
        return ort
    for loc in d.get("arbeitsorte") or []:
        if (loc or {}).get("ort"):
            return loc["ort"]
    return None
