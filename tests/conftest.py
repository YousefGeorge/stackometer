"""Shared helpers for the tests that run Spark locally."""

import os
import re
import shutil
import subprocess

import pytest


def _java_major() -> int | None:
    """Major version of the java that Spark will use, or None if there is none."""
    home = os.environ.get("JAVA_HOME")
    java = os.path.join(home, "bin", "java") if home else shutil.which("java")
    if not java or not os.path.exists(java) and not shutil.which(java):
        return None
    try:
        out = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=30).stderr
    except OSError:
        return None
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out)
    if not m:
        return None
    major = int(m.group(1))
    return int(m.group(2)) if major == 1 else major  # "1.8" -> 8


def require_local_spark() -> None:
    """Skip the calling test module unless local Spark can run (pyspark, delta-spark, a recent Java)."""
    pytest.importorskip("pyspark")
    pytest.importorskip("delta")
    java = _java_major()
    if java is None or java < 17:
        pytest.skip(
            f"Spark 4 needs Java 17 or 21 (found: {java or 'none'}). "
            "Install one, e.g. `sudo apt install openjdk-21-jre-headless`, then re-run.",
            allow_module_level=True,
        )


@pytest.fixture(scope="session")
def spark():
    from stackometer.bronze_local import build_spark

    s = build_spark()
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()
