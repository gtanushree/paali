"""Audio objects, addressed by the SHA-256 of their bytes.

The log never holds audio, only these hashes, so the record proves which recording it was
made from. Local disk for the demo; the same interface fronts S3 (ap-south-1) in production.
"""

import hashlib
import re
from pathlib import Path

_HASH = re.compile(r"^[0-9a-f]{64}$")


class AudioStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def put(self, data: bytes, suffix: str = ".wav") -> str:
        digest = hashlib.sha256(data).hexdigest()
        path = self._path(digest, suffix)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        return digest

    def get(self, digest: str, suffix: str = ".wav") -> bytes | None:
        if not _HASH.match(digest):
            raise ValueError("not an audio hash")
        path = self._path(digest, suffix)
        return path.read_bytes() if path.exists() else None

    def _path(self, digest: str, suffix: str) -> Path:
        return self._root / digest[:2] / f"{digest}{suffix}"
