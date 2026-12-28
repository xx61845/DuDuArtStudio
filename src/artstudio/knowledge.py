"""Keep observations in the game. Only reviewed, packaged rules enter new briefs."""
from datetime import datetime, timezone
import os
import re
from uuid import uuid4

from .project import LIBRARY, check, identifier, local, read, save

FIELDS = {"condition": "조건", "observation": "관찰", "action": "조치", "result": "결과",
          "exception": "예외", "evidence": "근거", "author": "기록자"}
CATEGORIES = ("technical", "art", "project", "hypothesis")
TEXT = ("condition", "method", "exception", "proof")


def _line(value):
    check(isinstance(value, str) and value.strip() and value.isprintable(),
          "Expected non-empty single-line text")
    return value.strip()


def _validate(rule, departments):
    from .orders import ROUTES
    check(isinstance(rule, dict) and set(rule) == {
        "id", "version", "status", "category", "department", "kinds", "exclude", *TEXT
    }, "Unknown or missing rule fields")
    identifier(rule["id"])
    check(type(rule["version"]) is int and rule["version"] >= 1
          and rule["status"] in ("active", "retired", "candidate")
          and rule["category"] in ("technical", "art")
          and isinstance(rule["department"], str) and rule["department"] in departments,
          "Invalid rule metadata")
    for key in TEXT:
        _line(rule[key])
    for kinds in (rule["kinds"], rule["exclude"]):
        check(isinstance(kinds, list) and kinds and all(isinstance(k, str) and k in ROUTES for k in kinds)
              and len(kinds) == len(set(kinds)), "Provide valid target and counterexample kinds")
    check(set(rule["kinds"]).isdisjoint(rule["exclude"]), "Target and counterexample overlap")


def _catalog():
    rules = read(LIBRARY / "rules.json")
    departments = read(LIBRARY / "departments.json")
    check(isinstance(rules, list), "Expected a list of rules")
    latest = {}
    for rule in rules:
        _validate(rule, departments)
        if rule["status"] == "candidate":
            continue
        key = rule["id"].casefold()
        old = latest.get(key)
        check(not old or (old["id"] == rule["id"] and old["version"] < rule["version"]
                          and old["status"] == "retired"),
              "Order versions by ID and retire replaced rules before releasing them")
        latest[key] = rule
    return latest


def select(kind, departments):
    return [r for r in _catalog().values() if r["status"] == "active"
            and kind in r["kinds"] and r["department"] in departments]


def commands(sub):
    sp = sub.add_parser("lesson", help="프로필에 경험 기록")
    sp.add_argument("--profile")
    sp.add_argument("--category", choices=CATEGORIES, required=True)
    for key, label in FIELDS.items():
        sp.add_argument("--" + key, help=label, required=True)
    sp = sub.add_parser("lessons", help="프로필 경험 조회")
    sp.add_argument("--profile")
    sp.add_argument("--search", default="")
    sp = sub.add_parser("propose", help="공통 규칙 후보를 로컬에만 저장")
    sp.add_argument("--profile")
    for key in ("lesson", "rule", "department", *TEXT):
        sp.add_argument("--" + key, required=True)
    for key in ("kind", "exclude"):
        sp.add_argument("--" + key, action="append", required=True)


def _journal(path, entry=None):
    if not entry and not path.exists():
        return ""
    with path.open("a+b" if entry else "rb") as f:
        check(os.fstat(f.fileno()).st_nlink == 1, "Linked lesson journal")
        # Lock the same byte in every process, including when the journal is empty.
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX if entry else fcntl.LOCK_SH)
        original = f.read().decode("utf-8-sig")
        if entry:
            f.seek(0, os.SEEK_END)
            f.write((("\n\n" if original else "") + entry).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        return original


def execute(root, a):
    from .orders import selection
    from .workspace import HOME, require_version
    if a.cmd != "lessons":
        project_id = require_version(root)["project_id"]
    profile = selection(root, a.profile)
    pid = identifier(profile["id"])
    path = local(root, f"{HOME}/{pid}/lessons.md")
    if a.cmd == "lesson":
        key = uuid4().hex
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        lines = [f"## {key} · {a.category} · {now}", ""]
        lines.extend(f"    {label}　{_line(getattr(a, k))}" for k, label in FIELDS.items())
        _journal(path, "\n".join(lines) + "\n")
        return dict(id=key, profile=pid, path=str(path))

    notes = re.split(r"(?m)(?=^## )", _journal(path))
    if a.cmd == "lessons":
        return dict(profile=pid, entries=[note.strip() for note in notes
                                         if note.strip() and a.search.casefold() in note.casefold()])

    check(a.cmd == "propose" and re.fullmatch("[0-9a-f]{32}", a.lesson), "Invalid lesson ID")
    source = [s for s in notes if s.startswith(f"## {a.lesson} · ")]
    check(len(source) == 1, "Unknown or duplicate lesson in this profile")
    category = source[0].split(" · ", 2)[1]
    check(category in ("technical", "art"), "Keep project decisions and hypotheses local")
    rule_id = identifier(a.rule)
    previous = _catalog().get(rule_id.casefold())
    check(not previous or previous["id"] == rule_id, "Use the existing rule ID exactly")
    proposal = dict(id=rule_id, version=previous["version"] + 1 if previous else 1,
                    status="candidate", category=category, department=a.department,
                    kinds=a.kind, exclude=a.exclude, **{k: _line(getattr(a, k)) for k in TEXT})
    _validate(proposal, read(LIBRARY / "departments.json"))
    # Never copy the source note, attachments, or project paths into the proposal.
    project_name = re.compile(r"(?<![a-z0-9])" + re.escape(project_id) + r"(?![a-z0-9])", re.I)
    for value in [rule_id, *(proposal[k] for k in TEXT)]:
        check(not project_name.search(value) and not re.search(r"[/\\]", value),
              "Remove the project identifier and file paths before proposing a rule")
    target = local(root, "Saved/DuDu/proposals/" + uuid4().hex + ".json")
    save(target, proposal)
    return dict(path=str(target), proposal=proposal)
