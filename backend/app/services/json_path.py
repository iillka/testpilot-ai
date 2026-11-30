import json
import re
from typing import Any

MAX_PATH_LENGTH = 256
MAX_DEPTH = 20

_TOKEN = re.compile(
    r"""\.(?P<name>[A-Za-z_][A-Za-z0-9_-]*)      # .name
      | \[(?P<index>\d+)\]                      # [0]
      | \[(?P<quoted>"(?:[^"\\]|\\.)*")\]      # ["any name"]
    """,
    re.VERBOSE,
)

Segment = str | int


class PathError(ValueError):
    pass


def parse_path(path: str) -> list[Segment]:
    if not isinstance(path, str) or not path.startswith("$"):
        raise PathError("A path must start with $, e.g. $.email or $.items[0].id")
    if len(path) > MAX_PATH_LENGTH:
        raise PathError(f"A path can be at most {MAX_PATH_LENGTH} characters")
    segments: list[Segment] = []
    position = 1
    while position < len(path):
        match = _TOKEN.match(path, position)
        if match is None:
            raise PathError(f"Invalid path near {path[position:position + 15]!r}. Use .name, [0] or [\"name\"]")
        if match.group("name") is not None:
            segments.append(match.group("name"))
        elif match.group("index") is not None:
            segments.append(int(match.group("index")))
        else:
            segments.append(json.loads(match.group("quoted")))
        position = match.end()
    if len(segments) > MAX_DEPTH:
        raise PathError(f"A path can be at most {MAX_DEPTH} levels deep")
    return segments


_MISSING = object()


def resolve(document: Any, path: str) -> tuple[bool, Any]:
    current = document
    for segment in parse_path(path):
        if isinstance(segment, int):
            if not isinstance(current, list) or segment >= len(current):
                return False, None
            current = current[segment]
        else:
            if not isinstance(current, dict):
                return False, None
            current = current.get(segment, _MISSING)
            if current is _MISSING:
                return False, None
    return True, current
