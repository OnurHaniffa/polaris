import json
import os
from pathlib import Path

from django.conf import settings

GRADES_DIR = Path(settings.BASE_DIR) / "seed" / "grades"


def dump_golden(report: dict) -> str:
    """One JSON object per line inside each list, so a diff shows exactly which cell changed."""
    parts = []
    for key, value in report.items():
        if isinstance(value, list) and value:
            items = ",\n".join("    " + json.dumps(v, ensure_ascii=False) for v in value)
            parts.append(f'  "{key}": [\n{items}\n  ]')
        else:
            parts.append(f'  "{key}": {json.dumps(value, ensure_ascii=False)}')
    return "{\n" + ",\n".join(parts) + "\n}\n"


def assert_matches_golden(report: dict, name: str) -> None:
    """Compare with seed/grades/expected/<name>.json. UPDATE_GOLDEN=1 rewrites the file instead:
    do that only on purpose, and read the diff in the PR before committing it."""
    path = GRADES_DIR / "expected" / f"{name}.json"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        path.write_text(dump_golden(report), encoding="utf-8")
    assert report == json.loads(path.read_text(encoding="utf-8"))
