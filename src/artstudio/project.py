"""A profile is data. It cannot supply executables, hooks or interpreter arguments."""
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
from uuid import uuid4

LIBRARY = Path(__file__).parent / "library"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return parse(path.read_text(encoding="utf-8-sig"),path.name)


def parse(text,name):
    def unique(items):
        obj = dict(items)
        check(len(obj) == len(items), f"Duplicate field in {name}")
        return obj
    return json.loads(text, object_pairs_hook=unique,
                      parse_constant=lambda x: check(False, f"Non-finite value: {x}"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    temp = path.with_name(f".{uuid4().hex}.tmp")
    temp.write_text(payload + "\n", encoding="utf8")
    temp.replace(path)


def local(root, name):
    check(isinstance(name, str) and name and "\\" not in name and ":" not in name
          and not PureWindowsPath(name).anchor and not any(
              x in ("", ".", "..") or re.match(r"(?i:aux|con|prn|nul|com[0-9]|lpt[0-9])(?:\.|$)",x) or x.endswith((" ", ".")) for x in name.split("/")),
          f"Expected a portable relative path: {name}")
    target = (root / name).resolve()
    check(target == root.resolve()/name and target.is_relative_to(root.resolve()), f"Linked or external path: {name}")
    return target


def identifier(name):
    check(isinstance(name, str) and re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,63}",name)
          and not re.fullmatch("(?i:aux|con|prn|nul|com[0-9]|lpt[0-9])",name), "Invalid profile or slot name")
    return name
