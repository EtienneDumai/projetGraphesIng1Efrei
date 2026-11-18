"""Lecture des fichiers GTFS, en flux (stop_times.txt fait ~675 Mo)."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterator


def iter_rows(gtfs_dir: Path, name: str, required: bool = True) -> Iterator[dict[str, str]]:
    """Itère sur les lignes d'un fichier GTFS sous forme de dict, sans tout charger en mémoire."""
    path = Path(gtfs_dir) / name
    if not path.exists():
        if required:
            raise FileNotFoundError(f"Fichier GTFS manquant : {path}")
        return
    # utf-8-sig : certains exports IDFM commencent par un BOM.
    with open(path, newline="", encoding="utf-8-sig") as fh:
        yield from csv.DictReader(fh)


def parse_time(value: str) -> int:
    """'25:06:00' -> 90360. Les horaires GTFS peuvent dépasser 24:00:00 (service de nuit)."""
    h, m, s = value.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def format_time(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"
