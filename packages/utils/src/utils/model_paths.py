"""Guard and fingerprints for model weight files.

Loading weights unpickles them, so a plugin must only load files from the server's model
folder, never a path or URL that arrived with a request.

A checkpoint replaced under the same name changes results without changing any parameter,
so the analyser keys its result cache and the run's provenance on the files' content
(`model_fingerprints`), not only on their paths.
"""
import hashlib
import os
import stat

MODELS_ROOT = "/models"

# (real path, size, mtime_ns) -> sha256: a file is hashed again only when it changed
_digests = {}


def checked_model_path(path, root: str = MODELS_ROOT) -> str:
    """Return `path` unchanged if it is an absolute path inside `root`, else raise ValueError.

    The check is lexical (normpath), so symlinks inside `root` keep working while `..`
    segments, relative paths and URLs are rejected.
    """
    value = str(path)
    normalized = os.path.normpath(value)
    if not os.path.isabs(value) or not normalized.startswith(root.rstrip("/") + "/"):
        raise ValueError(f"model file must be a path under {root}: {value!r}")
    return value


def model_files(parameters, root: str = MODELS_ROOT) -> list:
    """Every string in `parameters` (nested dicts and lists included) that is a path under `root`, sorted."""
    prefix = root.rstrip("/") + "/"
    found = set()

    def walk(value):
        if isinstance(value, str):
            if value.startswith(prefix):
                found.add(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    walk(parameters)
    return sorted(found)


def file_sha256(path) -> str:
    """SHA-256 of a regular file's content. Raises OSError if it can't be read."""
    info = os.stat(path)
    if not stat.S_ISREG(info.st_mode):
        raise OSError(f"not a regular file: {path}")
    key = (os.path.realpath(path), info.st_size, info.st_mtime_ns)
    digest = _digests.get(key)
    if digest is None:
        sha = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                sha.update(chunk)
        digest = _digests[key] = sha.hexdigest()
    return digest


def model_fingerprints(parameters, root: str = MODELS_ROOT) -> dict:
    """{path: sha256} for the model files `parameters` name; "" for one that can't be read or
    lies outside `root`. The first call per file reads it whole; later calls only stat it."""
    fingerprints = {}
    for path in model_files(parameters, root):
        try:
            fingerprints[path] = file_sha256(checked_model_path(path, root))
        except (OSError, ValueError):
            fingerprints[path] = ""
    return fingerprints
