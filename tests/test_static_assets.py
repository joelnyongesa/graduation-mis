"""Static files must survive production collectstatic.

Production uses whitenoise's CompressedManifestStaticFilesStorage, which rewrites every URL in
CSS and JS files and fails the image build if one points at a missing file. Vendored libraries
often end with a source-map comment for a .map file we do not ship.
"""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"
SOURCE_MAP = re.compile(r"sourceMappingURL=([^\s*]+)")


def test_no_static_file_points_at_a_missing_source_map():
    missing = []
    for path in STATIC.rglob("*"):
        if path.suffix not in {".css", ".js"}:
            continue
        for target in SOURCE_MAP.findall(path.read_text(encoding="utf-8", errors="ignore")):
            if not (path.parent / target).exists():
                missing.append(f"{path.relative_to(STATIC)} -> {target}")

    assert missing == [], "remove the sourceMappingURL comment or vendor the map file"
