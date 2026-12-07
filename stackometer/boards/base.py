"""Common pieces every job board shares."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Iterator

log = logging.getLogger(__name__)


@dataclass
class Posting:
    """One job posting in the common schema shared by all boards.

    (source, id) is the unique key.
    """

    source: str
    id: str
    url: str | None
    title: str | None
    description: str | None
    city: str | None
    region: str | None  # region: German state of the work location, e.g. "Bayern"
    posted_at: str | None  # ISO date (YYYY-MM-DD) as published by the board
    fetched_at: str  # ISO timestamp (UTC) of when we fetched it

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class AbstractJobBoard(ABC):
    """Base class for a job board.

    A subclass handles everything specific to its board: how to page through
    the search, how to get the full description, and how to map the board's
    fields to the common ``Posting`` schema.
    """

    #: Short, stable name used as ``Posting.source`` and in file paths.
    name: str = ""

    @abstractmethod
    def fetch(self) -> Iterable[dict[str, Any]]:
        """Yield raw postings exactly as the board returns them."""

    @abstractmethod
    def normalize(self, raw: dict[str, Any], fetched_at: str) -> Posting:
        """Map one raw posting to the common schema."""

    def run(self) -> Iterator[Posting]:
        """Fetch and normalize. A posting that fails to normalize is skipped and logged."""
        for raw in self.fetch():
            try:
                yield self.normalize(raw, fetched_at=utc_now_iso())
            except Exception:  # noqa: BLE001 - one bad posting must not stop the run
                log.exception("[%s] could not normalize a posting, skipping it", self.name)
