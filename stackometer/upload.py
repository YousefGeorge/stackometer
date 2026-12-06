"""Upload a file to a Unity Catalog Volume with the Databricks SDK.

Authentication uses the SDK's unified auth, so the same code works everywhere:

- GitHub Actions: a service principal with OAuth M2M
  (DATABRICKS_HOST, DATABRICKS_CLIENT_ID, DATABRICKS_CLIENT_SECRET), or GitHub OIDC
  federation (DATABRICKS_AUTH_TYPE=github-oidc, DATABRICKS_HOST, DATABRICKS_CLIENT_ID)
  on Databricks editions that have account-level federation policies.
- Your own machine: a Databricks CLI profile (``databricks auth login``, picked with
  DATABRICKS_CONFIG_PROFILE) or a personal token (DATABRICKS_HOST + DATABRICKS_TOKEN).
"""

from __future__ import annotations

import logging
from pathlib import Path

from databricks.sdk import WorkspaceClient

log = logging.getLogger(__name__)


def upload_to_volume(local_file: Path, volume_path: str, client: WorkspaceClient | None = None) -> None:
    """Upload ``local_file`` to ``volume_path`` (e.g. /Volumes/stackometer/landing/raw/x/2026-12-05.jsonl)."""
    w = client or WorkspaceClient()
    parent = volume_path.rsplit("/", 1)[0]
    w.files.create_directory(parent)
    with open(local_file, "rb") as fh:
        w.files.upload(volume_path, fh, overwrite=True)
    log.info("Uploaded %s to %s (auth: %s)", local_file, volume_path, w.config.auth_type)
