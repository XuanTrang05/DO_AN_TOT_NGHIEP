"""Request-local PDF copies and source proofs; no database or app startup.

All PDF readers in one explicit analysis receive the same private copy. The
caller must verify the original source again immediately before publication.
This is a content check, not a cross-filesystem/database atomic transaction.
"""

import hashlib
import os
from pathlib import Path
import tempfile


class CVSourceUnavailable(FileNotFoundError):
    """The original PDF is unavailable; stored text is not a substitute."""


class CVSourceChanged(RuntimeError):
    """The source/copy changed while an analysis was being prepared."""


def _content_proof(path):
    digest = hashlib.sha256()
    size = 0
    try:
        with open(path, "rb") as stream:
            before = os.fstat(stream.fileno())
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
            after = os.fstat(stream.fileno())
    except (FileNotFoundError, IsADirectoryError) as exc:
        raise CVSourceUnavailable() from exc
    if ((before.st_size, before.st_mtime_ns) !=
            (after.st_size, after.st_mtime_ns) or size != after.st_size):
        raise CVSourceChanged()
    return digest.hexdigest(), size


class CVSourceSnapshot:
    """Own one private copy, preserving the basename used by existing readers."""

    def __init__(self, source_path, cv_id):
        self._source = os.fspath(source_path)
        self._cv_id = cv_id
        self._temporary = tempfile.TemporaryDirectory(prefix="cv-analysis-source-")
        self.path = str(Path(self._temporary.name) / Path(self._source).name)
        try:
            try:
                with open(self._source, "rb") as original, open(self.path, "xb") as copy:
                    before = os.fstat(original.fileno())
                    for chunk in iter(lambda: original.read(1024 * 1024), b""):
                        copy.write(chunk)
                    after = os.fstat(original.fileno())
            except (FileNotFoundError, IsADirectoryError) as exc:
                raise CVSourceUnavailable() from exc
            if ((before.st_size, before.st_mtime_ns) !=
                    (after.st_size, after.st_mtime_ns)):
                raise CVSourceChanged()
            self._proof = _content_proof(self.path)
            self.verify_current()
        except Exception:
            self.close()
            raise

    def verify_current(self):
        """Fail closed for original replacement/deletion or copy mutation."""
        if _content_proof(self._source) != self._proof:
            raise CVSourceChanged()
        try:
            copied_proof = _content_proof(self.path)
        except CVSourceUnavailable as exc:
            raise CVSourceChanged() from exc
        if copied_proof != self._proof:
            raise CVSourceChanged()

    def metadata(self):
        return {"CVID": self._cv_id, "Kind": "PDF", "SHA256": self._proof[0],
                "SizeBytes": self._proof[1], "Verified": True}

    def close(self):
        self._temporary.cleanup()
