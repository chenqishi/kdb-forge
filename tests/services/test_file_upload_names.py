import re
from unittest.mock import Mock

import pytest

from kdb.entrypoints.http.files.app import app
from kdb.shared.storage import transfers


@pytest.mark.parametrize(
    ("url", "content_type", "suffix"),
    [
        ("https://source.example/download?token=x.png", "application/octet-stream", ""),
        ("https://source.example/download", None, ""),
        ("https://source.example/download", "application/x-unknown-file-format", ""),
        ("https://source.example/download", "image/png; charset=binary", ".png"),
        ("https://example.com", "application/octet-stream", ""),
        ("https://source.example/archive.bin", "application/octet-stream", ".bin"),
        ("https://source.example/report.PDF?v=1", "application/octet-stream", ".pdf"),
    ],
)
def test_url_upload_object_name(monkeypatch, url, content_type, suffix):
    response = Mock(content=b"file contents", headers={"Content-Type": content_type})
    store = Mock()
    monkeypatch.setattr(transfers.requests, "get", Mock(return_value=response))
    monkeypatch.setattr(transfers, "get_minio_tools", lambda: store)

    result = app.test_client().post("/upload_from_url", json={"url": url, "bucket": "test"})

    assert result.status_code == 200
    key = store.upload_file.call_args.args[1]
    assert re.fullmatch(r"default/\d{8}/[a-f0-9]{32}" + re.escape(suffix), key)
    assert result.get_json()["file_path"] == "test/" + key
    media_type = (content_type or "application/octet-stream").split(";")[0]
    assert store.upload_file.call_args.kwargs["content_type"] == media_type
