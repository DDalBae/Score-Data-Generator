"""Keep writes outside source trees and local asset/reference stores."""
import os
from pathlib import Path

RESERVED_NAMES = frozenset({"omr_assets", "class_omr_v8", "omr_runs", "omr_factory_next"})


def extra_roots() -> tuple[Path, ...]:
    paths = tuple(Path(s) for s in os.environ.get("SDG_PROTECTED_ROOTS", "").split(os.pathsep) if s)
    if not all(p.is_absolute() for p in paths):
        raise ValueError("SDG_PROTECTED_ROOTS must contain absolute paths")
    return paths


def protected_output_roots(repository: Path) -> tuple[Path, ...]:
    roots = [repository.absolute(), *extra_roots()]
    module_root = Path(__file__).resolve().parents[3]
    if (module_root / "src" / "score_data_generator").is_dir():
        roots.append(module_root)
    roots.extend(repository.absolute().parent / name for name in sorted(RESERVED_NAMES))
    return tuple(dict.fromkeys(roots))
