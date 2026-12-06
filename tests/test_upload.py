from unittest.mock import MagicMock

from stackometer.upload import upload_to_volume


def test_upload_creates_parent_and_overwrites(tmp_path):
    f = tmp_path / "2026-12-05.jsonl"
    f.write_text('{"a": 1}\n')
    client = MagicMock()
    client.config.auth_type = "oauth-m2m"

    upload_to_volume(f, "/Volumes/stackometer/landing/raw/arbeitsagentur/2026-12-05.jsonl", client=client)

    client.files.create_directory.assert_called_once_with("/Volumes/stackometer/landing/raw/arbeitsagentur")
    path, fh = client.files.upload.call_args.args
    assert path == "/Volumes/stackometer/landing/raw/arbeitsagentur/2026-12-05.jsonl"
    assert client.files.upload.call_args.kwargs == {"overwrite": True}
