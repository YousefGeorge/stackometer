"""Wait for the Databricks job run that the daily upload triggered.

The job (bronze_ingest -> silver_skills -> gold_demand) starts on a file arrival trigger, so
there is no run id to wait on. Instead this looks for the first run of the job that started
after ``--since`` (when the upload began), then waits until it ends.

Exit codes: 0 when the run succeeded or no run showed up within ``--appear-minutes`` (for
example when the fetch found no new postings), 1 when the run failed.

    python -m stackometer.wait_job --job-id 123 --since 1765000000000
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import timedelta

log = logging.getLogger("stackometer.wait_job")


def find_run(w, job_id: int, since_ms: int):
    """The oldest run of ``job_id`` that started at or after ``since_ms``, or None."""
    runs = [r for r in w.jobs.list_runs(job_id=job_id, start_time_from=since_ms)
            if (r.start_time or 0) >= since_ms]
    return min(runs, key=lambda r: r.start_time) if runs else None


def wait(w, job_id: int, since_ms: int, appear_minutes: float = 30, run_minutes: float = 180,
         poll_s: float = 30) -> int:
    deadline = time.monotonic() + appear_minutes * 60
    run = find_run(w, job_id, since_ms)
    while run is None:
        if time.monotonic() > deadline:
            log.warning("No run of job %s started within %s minutes, nothing to wait for",
                        job_id, appear_minutes)
            return 0
        time.sleep(poll_s)
        run = find_run(w, job_id, since_ms)

    log.info("Waiting for run %s (%s)", run.run_id, run.run_page_url)
    done = w.jobs.wait_get_run_job_terminated_or_skipped(
        run_id=run.run_id, timeout=timedelta(minutes=run_minutes))
    state = done.state.result_state.value if done.state and done.state.result_state else "UNKNOWN"
    log.info("Run %s finished: %s", run.run_id, state)
    return 0 if state == "SUCCESS" else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--job-id", type=int, required=True)
    p.add_argument("--since", type=int, required=True, help="epoch milliseconds")
    p.add_argument("--appear-minutes", type=float, default=30)
    p.add_argument("--run-minutes", type=float, default=180)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from databricks.sdk import WorkspaceClient
    return wait(WorkspaceClient(), args.job_id, args.since, args.appear_minutes, args.run_minutes)


if __name__ == "__main__":
    sys.exit(main())
