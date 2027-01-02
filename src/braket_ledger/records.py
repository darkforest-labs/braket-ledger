"""
Records: a timestamped JSON file, with raw arrays saved beside it.

Derived numbers are cheap to recompute; raw measurements are not. A record
written here always names the file its raw data lives in, so a later fix
to the analysis can be applied to every old run.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_record(
    results_dir: Path,
    stem: str,
    record: dict[str, Any],
    arrays: list[Any] | None = None,
    array_key: str = "shots_npy",
) -> Path:
    """Write `<stem>_<timestamp>.json`, plus the arrays as `.npy` or `.npz`.

    An existing record is never replaced: if the name is taken, `-2`, `-3`
    and so on is added to it.

    Arrays of equal shape and two or more dimensions are stacked into one
    `.npy`; otherwise each goes into a `.npz` under keys `t00`, `t01`, ...
    (hardware runs often keep a different number of shots per point). The record gains `timestamp_utc`
    and, when arrays are given, `array_key` naming the sibling file.
    Requires numpy only when arrays are passed.
    """
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    rec = dict(record)
    rec.setdefault("timestamp_utc", utc_stamp())
    name = f"{stem}_{rec['timestamp_utc'].replace(':', '-')}"
    out = results_dir / f"{name}.json"
    n = 2
    while out.exists():  # two records in one second: keep both
        out = results_dir / f"{name}-{n}.json"
        n += 1
    if arrays:
        import numpy as np

        # A stack of 1-D arrays would read back as one 2-D array, so those go in a .npz
        if len({tuple(np.shape(a)) for a in arrays}) == 1 and np.ndim(arrays[0]) >= 2:
            path = out.with_suffix(".shots.npy")
            np.save(path, np.stack(arrays))
        else:
            path = out.with_suffix(".shots.npz")
            np.savez(path, **{f"t{i:02d}": a for i, a in enumerate(arrays)})
        rec[array_key] = path.name
    out.write_text(json.dumps(rec, indent=2))
    return out


def load_arrays(record_path: Path, array_key: str = "shots_npy") -> list[Any]:
    """The raw arrays a record points to, one per point."""
    import numpy as np

    rec = json.loads(Path(record_path).read_text())
    path = Path(record_path).parent / rec[array_key]
    if path.suffix == ".npz":
        with np.load(path) as z:
            return [z[k] for k in sorted(z.files, key=lambda k: int(k[1:]))]  # t99 before t100
    arr = np.load(path)
    return [arr] if arr.ndim <= 2 else list(arr)
