"""Run job boards and write one JSON Lines file per board per day, optionally uploading it.

Examples:
    python -m stackometer.fetch --limit 20                # quick local test, no upload
    python -m stackometer.fetch --upload                  # what the daily GitHub job runs
    python -m stackometer.fetch --days 30 --resume        # continue today's stopped fetch
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from .boards import BOARDS
from .upload import upload_to_volume

log = logging.getLogger("stackometer.fetch")

DEFAULT_VOLUME = "/Volumes/stackometer/landing/raw"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--boards", nargs="+", default=list(BOARDS), choices=list(BOARDS))
    p.add_argument("--out", type=Path, default=Path("landing"), help="local output folder")
    p.add_argument("--days", type=int, default=1, help="postings published in the last N days")
    p.add_argument("--limit", type=int, default=None, help="stop after N postings per board (testing)")
    p.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    p.add_argument("--no-details", action="store_true", help="skip description fetch (faster test)")
    p.add_argument("--resume", action="store_true",
                   help="keep today's file, skip postings already in it and append the rest")
    p.add_argument("--upload", action="store_true", help="upload to the Databricks Volume")
    p.add_argument("--volume", default=DEFAULT_VOLUME, help="Volume folder to upload into")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    failed = False

    for name in args.boards:
        out_file = args.out / name / f"{day}.jsonl"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        done = _keep_complete_lines(out_file) if args.resume else set()
        if done:
            log.info("[%s] resuming: %d postings already in %s", name, len(done), out_file)
        board = BOARDS[name](
            days=args.days, limit=args.limit, delay_seconds=args.delay, fetch_details=not args.no_details,
            skip_ids=done,
        )
        count = with_desc = 0
        try:
            with open(out_file, "a" if args.resume else "w", encoding="utf-8") as fh:
                for posting in board.run():
                    fh.write(json.dumps(posting.to_dict(), ensure_ascii=False) + "\n")
                    count += 1
                    with_desc += bool(posting.description)
        except Exception:
            log.exception("[%s] fetch failed after %d postings", name, count)
            failed = True
        log.info("[%s] wrote %d postings (%d with description) to %s", name, count, with_desc, out_file)

        if args.upload and (count or done):
            upload_to_volume(out_file, f"{args.volume}/{name}/{day}.jsonl")

    return 1 if failed else 0


def _keep_complete_lines(path: Path) -> set[str]:
    """Drop a half-written last line (from a killed run) and return the ids already in the file."""
    if not path.exists():
        return set()
    ids: set[str] = set()
    good: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            ids.add(json.loads(line)["id"])
            good.append(line)
        except (ValueError, KeyError):
            continue
    path.write_text("".join(l + "\n" for l in good), encoding="utf-8")
    return ids


if __name__ == "__main__":
    sys.exit(main())
