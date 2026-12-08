"""The Book ID: a sampled content fingerprint (ADR 0001).

SHA-256 over the file size plus its first, middle and last 1 MiB; files of 3 MiB or
less are hashed whole. One scheme for every size. The ID is for identity, not
integrity: an edit that keeps the size and touches only unsampled bytes keeps the ID.
"""

import hashlib
import os
from pathlib import Path

CHUNK = 1 << 20


def book_id(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        digest.update(f"{size}:".encode())
        if size <= 3 * CHUNK:
            digest.update(handle.read())
        else:
            for offset in (0, size // 2 - CHUNK // 2, size - CHUNK):
                handle.seek(offset)
                digest.update(handle.read(CHUNK))
    return digest.hexdigest()
