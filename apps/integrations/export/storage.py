"""Where export files go: a local folder (`file:///…`) or Cloud Storage (`gs://bucket/prefix`)."""

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import url2pathname


class UnsupportedExportURI(ValueError):
    """EXPORT_URI is empty or uses a scheme other than file:// or gs://."""


def gcs_client() -> Any:
    """A Cloud Storage client using the runtime's credentials. Imported here: production only."""
    from google.cloud import storage

    return storage.Client()


def write_file(uri: str, relative_path: str, data: bytes) -> str:
    """Write `data` to `relative_path` under `uri`, replacing any file there. Returns its URI."""
    parts = urlsplit(uri)
    if parts.scheme == "file":
        root = Path(url2pathname(parts.path))
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"file://{target.as_posix()}"  # as_uri() would show "=" as %3D
    if parts.scheme == "gs" and parts.netloc:
        name = "/".join(p for p in (parts.path.strip("/"), relative_path) if p)
        blob = gcs_client().bucket(parts.netloc).blob(name)
        blob.upload_from_string(data, content_type="application/vnd.apache.parquet")
        return f"gs://{parts.netloc}/{name}"
    raise UnsupportedExportURI(f"EXPORT_URI must start with file:/// or gs://bucket, not {uri!r}")
