from types import SimpleNamespace

from stackometer import wait_job


def test_find_run_takes_first_run_after_upload():
    runs = [SimpleNamespace(run_id=1, start_time=900), SimpleNamespace(run_id=3, start_time=1300),
            SimpleNamespace(run_id=2, start_time=1100)]
    w = SimpleNamespace(jobs=SimpleNamespace(list_runs=lambda job_id, start_time_from: runs))
    assert wait_job.find_run(w, 7, 1000).run_id == 2
    assert wait_job.find_run(w, 7, 2000) is None
