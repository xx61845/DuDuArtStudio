"""Keep observations in the game. Only reviewed, packaged rules enter new briefs."""
from datetime import datetime, timezone
import os
import re
from uuid import uuid4

from .project import LIBRARY, check, identifier, local, read, save, sha
from .workspace import HOME, owned, require_version, settings

FIELDS = {"condition": "조건", "observation": "관찰", "action": "조치", "result": "결과",
          "exception": "예외", "evidence": "근거", "author": "기록자"}
CATEGORIES = ("technical", "art", "project", "hypothesis")
TEXT = ("condition", "method", "exception", "proof")
ARCHIVE = "DuDuArtArchive/lessons"
MARKER = " · DuDuArtArchive"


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
    sp.add_argument("--archive", action="store_true", help="삭제된 프로필을 포함한 게임의 교훈 보관본 대조")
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


def _notes(path):
    return [s.rstrip("\n") for s in re.split(r"(?m)(?=^## )", _journal(path).replace("\r\n", "\n"))]


def _file(root, folder, key):
    check(isinstance(key, str) and re.fullmatch("[0-9a-f]{32}", key), "Invalid lesson or proposal ID")
    path = owned(root, f"{folder}/{key}.json")
    check(path.is_file() and path.stat().st_nlink == 1, "Missing or linked lesson or proposal")
    return path


def _archived(root, project_id, key):
    from .orders import digest
    note = read(_file(root, ARCHIVE, key))
    check(isinstance(note, dict) and set(note) == {"id", "project_id", "profile", "profile_sha256",
                                                 "studio_version", "entry", "sha256"},
          "Invalid lesson archive")
    stamp = note.pop("sha256")
    check(note["project_id"] == project_id and note["id"] == key and stamp == digest(note)
          and isinstance(note["profile_sha256"], str) and re.fullmatch("[0-9a-f]{64}", note["profile_sha256"])
          and isinstance(note["studio_version"], str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", note["studio_version"])
          and isinstance(note["entry"], str) and note["entry"].startswith(f"## {key} · "),
          "Changed or unrelated lesson")
    identifier(note["profile"])
    return note


def _receipt(project_id, profile, lesson, entry, target):
    from .orders import digest
    return dict(project_id=project_id, profile=profile, lesson=lesson, entry_sha256=digest(entry),
                proposal=target.stem, proposal_sha256=sha(target))


def verify_links(root, profile, lesson, proposal=None):
    """Resolve links from the original game even after its working profile has gone."""
    try:
        project_id = settings(root)["project_id"]
        note = _archived(root, project_id, lesson)
        check(note["profile"] == profile, "Lesson belongs to another profile")
        if proposal is not None:
            target = _file(root, "Saved/DuDu/proposals", proposal)
            receipt = read(_file(root, ARCHIVE + "/proposals", proposal))
            check(receipt == _receipt(project_id, profile, lesson, note["entry"], target),
                  "Changed or unrelated proposal")
    except OSError as exc:
        raise ValueError("Cannot verify lesson or proposal") from exc


def _history(root, profile, search):
    from .orders import modules
    project_id = settings(root)["project_id"]
    entries, errors, notes, unreadable, expected = [], [], {}, set(), set()
    if profile is not None:
        identifier(profile)
    for pid in modules(root):
        if profile is not None and profile.casefold() != pid.casefold():
            continue
        try:
            journal = _notes(local(root, f"{HOME}/{identifier(pid)}/lessons.md"))
        except (OSError, ValueError):
            unreadable.add(pid)
            errors.append(dict(profile=pid, reason="journal_unreadable"))
            continue
        for entry in journal:
            match = re.match(r"## ([0-9a-f]{32}) · ", entry)
            if match:
                key = match[1]
                notes.setdefault((pid, key), []).append(entry)
                if entry.partition("\n")[0].endswith(MARKER):
                    expected.add(key)
    folder = owned(root, ARCHIVE)
    check(not folder.exists() or folder.is_dir(), "Invalid lesson archive directory")
    for path in sorted(folder.glob("*.json")):
        key = path.stem
        expected.discard(key)
        try:
            note = _archived(root, project_id, key)
        except (OSError, ValueError):
            errors.append(dict(id=key, reason="archive_invalid"))
            continue
        pid = note["profile"]
        if ((profile is not None and pid.casefold() != profile.casefold())
                or search.casefold() not in note["entry"].casefold()):
            continue
        matches = notes.get((pid, key))
        status = "unreadable" if pid in unreadable else "missing"
        if matches:
            status = "matching" if matches == [note["entry"]] else "changed"
        entries.append(dict(**note, journal=status))
    errors.extend(dict(id=key, reason="archive_missing") for key in sorted(expected))
    return dict(profile=profile, entries=entries, errors=errors)


def execute(root, a):
    from .orders import digest, selection
    if a.cmd == "lessons" and a.archive:
        return _history(root, a.profile, a.search)
    if a.cmd != "lessons":
        cfg = require_version(root)
        project_id = cfg["project_id"]
    profile = selection(root, a.profile)
    pid = identifier(profile["id"])
    path = local(root, f"{HOME}/{pid}/lessons.md")
    if a.cmd == "lesson":
        key = uuid4().hex
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        lines = [f"## {key} · {a.category} · {now}{MARKER}", ""]
        lines.extend(f"    {label}　{_line(getattr(a, k))}" for k, label in FIELDS.items())
        note = dict(id=key, project_id=project_id, profile=pid, profile_sha256=digest(profile),
                    studio_version=cfg["studio_version"], entry="\n".join(lines))
        archive = owned(root, f"{ARCHIVE}/{key}.json")
        check(not archive.exists(), "Duplicate lesson ID")
        # A failed second write is visible as a marked journal entry with no archive.
        _journal(path, note["entry"] + "\n")
        save(archive, dict(**note, sha256=digest(note)))
        return dict(id=key, profile=pid, path=str(path), archive=str(archive))

    notes = _notes(path)
    if a.cmd == "lessons":
        return dict(profile=pid, entries=[note.strip() for note in notes
                                         if note.strip() and a.search.casefold() in note.casefold()])

    check(a.cmd == "propose" and re.fullmatch("[0-9a-f]{32}", a.lesson), "Invalid lesson ID")
    source = [s for s in notes if s.startswith(f"## {a.lesson} · ")]
    check(len(source) == 1, "Unknown or duplicate lesson in this profile")
    if source[0].partition("\n")[0].endswith(MARKER) or local(root, f"{ARCHIVE}/{a.lesson}.json").exists():
        original = _archived(root, project_id, a.lesson)
        check(original["profile"] == pid and original["entry"] == source[0], "Lesson changed since recording")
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
        check(a.lesson not in value.casefold() and not project_name.search(value) and not re.search(r"[/\\]", value),
              "Remove lesson and project identifiers and file paths before proposing a rule")
    target = owned(root, "Saved/DuDu/proposals/" + uuid4().hex + ".json")
    receipt = owned(root, f"{ARCHIVE}/proposals/{target.name}")
    save(target, proposal)
    save(receipt, _receipt(project_id, pid, a.lesson, source[0], target))
    return dict(path=str(target), proposal=proposal, proposal_id=target.stem)
