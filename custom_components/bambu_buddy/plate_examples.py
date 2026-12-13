"""Pictures the AI learns from: what this printer's bed looks like empty, occupied, with the laser platform...

One picture per printer and label, kept below the configuration folder. A folder "all" takes pictures that hold
for every printer; those may be put there by hand, named after their label ("laser_platform.jpg",
"cutting_mat_2.jpg").
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

FOLDER = ("bambu_buddy", "plate_examples")
SHARED = "all"
SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
# The most pictures sent along with one look, and of one kind: each one costs the model time and money.
MOST = 8
OF_A_KIND = 2
# Pictures the integration keeps by itself, per printer and kind: the newest few.
AUTO = "auto"
KEPT = 3

# Label -> what the model is told the picture shows.
LABELS = {
    "empty": "an empty bed: nothing lies on it",
    "occupied": "an occupied bed: something lies on it",
    "laser_platform": "the laser platform mounted as the bed",
    "cutting_mat": "the cutting mat mounted as the bed",
    "rotary": "the rotary attachment mounted on the bed",
    "none": "no plate mounted: the bare heat bed",
}


@dataclass(frozen=True)
class Example:
    label: str
    path: Path
    own: bool  # of this printer, not from the shared folder

    @property
    def says(self) -> str:
        where = "this same printer and camera" if self.own else "a printer of this kind, not this camera"
        return f"{LABELS[self.label]} ({where})"


def _safe(key: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in key) or "_"


def label_of(name: str) -> str | None:
    """The label a file name starts with, the longest that fits."""
    stem = Path(name).stem.lower()
    fits = [label for label in LABELS if stem == label or stem.startswith(f"{label}_") or stem.startswith(f"{label}-")]
    return max(fits, key=len) if fits else None


def folder(root: Path, key: str) -> Path:
    return root.joinpath(*FOLDER, _safe(key))


def save(root: Path, key: str, label: str, picture: bytes) -> Path:
    if label not in LABELS:
        raise ValueError(label)
    target = folder(root, key)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{label}.jpg"
    path.write_bytes(picture)
    return path


def save_auto(root: Path, key: str, label: str, picture: bytes, kept: int = KEPT) -> Path:
    """Keeps a picture the integration took by itself; of those only the newest `kept` stay."""
    if label not in LABELS:
        raise ValueError(label)
    target = folder(root, key)
    target.mkdir(parents=True, exist_ok=True)
    for number in range(kept, 0, -1):
        path = target / f"{label}_{AUTO}_{number}.jpg"
        if not path.exists():
            continue
        if number == kept:
            path.unlink()
        else:
            path.replace(target / f"{label}_{AUTO}_{number + 1}.jpg")
    path = target / f"{label}_{AUTO}_1.jpg"
    path.write_bytes(picture)
    return path


def forget(root: Path, key: str, label: str | None) -> int:
    """Removes the printer's picture for a label, or all of its pictures. How many went."""
    gone = 0
    target = folder(root, key)
    if not target.is_dir():
        return 0
    for path in sorted(target.iterdir()):
        if path.suffix.lower() in SUFFIXES and (label is None or label_of(path.name) == label):
            path.unlink()
            gone += 1
    return gone


def _in(target: Path, own: bool) -> list[Example]:
    """The folder's pictures: kind by kind, of each kind the newest few."""
    if not target.is_dir():
        return []
    kinds: dict[str, list[tuple[float, str, Path]]] = {}
    for path in target.iterdir():
        label = label_of(path.name) if path.suffix.lower() in SUFFIXES and path.is_file() else None
        if label is not None:
            kinds.setdefault(label, []).append((-path.stat().st_mtime, path.name, path))
    return [Example(label, path, own) for label in LABELS for _, _, path in sorted(kinds.get(label, []))[:OF_A_KIND]]


def examples(root: Path, key: str, most: int = MOST) -> list[Example]:
    """The printer's own pictures first, then the shared ones for labels it has none of."""
    own = _in(folder(root, key), True)
    have = {example.label for example in own}
    shared = [example for example in _in(folder(root, SHARED), False) if example.label not in have]
    return (own + shared)[:most]


def resolve(root: Path, identifier: str) -> Path | None:
    """ "<folder>/<file>" of a media id -> the picture, if it is one of ours."""
    parts = identifier.split("/")
    if len(parts) != 2 or any(part in ("", ".", "..") for part in parts):
        return None
    base = root.joinpath(*FOLDER).resolve()
    path = (base / parts[0] / parts[1]).resolve()
    if base not in path.parents or path.suffix.lower() not in SUFFIXES or not path.is_file():
        return None
    return path


def media_id(domain: str, root: Path, example: Example) -> str:
    return f"media-source://{domain}/{example.path.parent.name}/{example.path.name}"
