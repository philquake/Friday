import json
import os
import tempfile


def write_json(path: str, data, **dump_kwargs) -> None:
    """Save JSON so a crash mid-write leaves the old file intact (write a temp file, then swap it in)."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, **dump_kwargs)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
