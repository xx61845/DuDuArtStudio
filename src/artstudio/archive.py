"""Selected, project-owned artifacts. Restoring never writes to a live job or profile."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from . import audit, feedback, jobs, orders
from .project import check, identifier, local, read, save, sha
from .workspace import HOME, require_version


def _files(root):
    pending = [root]
    while pending:
        for item in pending.pop().iterdir():
            name = item.relative_to(root).as_posix()
            path = local(root, name)
            if path.is_dir():
                pending.append(path)
            else:
                check(path.is_file() and path.stat().st_nlink == 1, "링크나 특수 파일은 보관할 수 없습니다.")
                yield name


def _members(state, order, result):
    check(result is not None, "제작을 완료한 작업을 선택하세요.")
    key, module = state["id"], identifier(state["module"])
    names = ["order.json", "brief.json", "brief.md", "result.json", *result["files"]]
    if "requirements" in order:
        names.append("profile.json")
    for shot in state.get("captures", []):
        names.extend([f"captures/{shot['id']}/receipt.json", *shot["files"]])
    paths = []
    if "review" in state:
        names.append("review.json")
        paths.append(f"{HOME}/{module}/Reviews/{key}.json")
    return paths + [f"Saved/DuDu/jobs/{key}/{name}" for name in names]


def _review(root, copy, state):
    if "review" not in state:
        return None, False
    note, = jobs.decisions(copy, state["module"])
    check(note["verified"], "검토 원문과 요약, 권리 또는 결과물이 일치하지 않습니다.")
    if state["status"] == "approved":
        try:
            return True, note in jobs.decisions(root, state["module"])
        except (KeyError, OSError, TypeError, ValueError):
            return True, False
    return True, False


def _context(root, order, state):
    try:
        current = orders.digest(orders.profile(root, state["module"]))
        profile = "matching" if current == state["profile_sha256"] else "changed"
    except (KeyError, OSError, TypeError, ValueError):
        profile = "unavailable"
    inputs = {}
    for name, stamp in order["inputs"].items():
        try:
            inputs[name] = "matching" if orders.evidence_sha(local(root, name)) == stamp else "changed"
        except (OSError, ValueError):
            inputs[name] = "unavailable"
    status, events = audit._evidence()
    seen = events.get((feedback.job_key(state["id"]), state["studio_version"]), set())
    return dict(current=dict(profile=profile, inputs=inputs,
                             version_matches=state["studio_version"] == require_version(root)["studio_version"]),
                feedback=dict(status=status, local_events=sorted(seen)))


def _publish(root, source, key, paths, *, original=None):
    restoring = original is not None
    check(len(set(n.casefold() for n in paths)) == len(paths), "중복된 파일 이름입니다.")
    with TemporaryDirectory(prefix=".dudu-", dir=root) as tmp:
        new = Path(tmp)/"new"
        stamps = {}
        for name in paths:
            src = name if restoring else name.removeprefix("references/")
            path = local(source, src)
            check(path.is_file() and path.stat().st_nlink == 1, "보관 파일 누락 또는 링크입니다. " + src)
            dest = local(new, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with path.open("rb") as incoming, dest.open("xb") as outgoing:
                shutil.copyfileobj(incoming, outgoing)
            stamps[name] = sha(dest)
            if restoring:
                check(stamps[name] == original["files"][name], "보관 파일 지문 불일치: " + name)

        # Enable the live validators only in staging. A package must not be a runnable project.
        cfg = new/HOME/"project.json"
        check(not cfg.exists(), "보관 사본에 실행 가능한 프로젝트 설정이 있습니다.")
        save(cfg, require_version(root))
        state, order, result = jobs.snapshot(new, key)
        check(state["project_id"] == require_version(root)["project_id"], "다른 게임의 보관 자료입니다.")
        expected = _members(state, order, result)
        omitted = {}
        for name, stamp in order["inputs"].items():
            local(new, name)
            ref = "references/" + name
            if ref in stamps:
                check(stamps[ref] == stamp, "당시 참고 자료 지문과 다릅니다. " + name)
                expected.append(ref)
            else:
                omitted[name] = stamp
        check(sorted(expected) == sorted(stamps), "필수 파일 누락 또는 미등록 파일이 있습니다.")
        verified, trusted = _review(root, new, state)
        cfg.unlink()
        capture_count = len(state.get("captures", []))
        manifest = dict(schema=1, project_id=state["project_id"], job=key, profile=state["module"],
                        studio_version=state["studio_version"], status=state["status"], capture_count=capture_count,
                        omitted_inputs=omitted, files=stamps)
        check(not restoring or manifest == original, "보관 목록의 내용이 작업과 다릅니다.")
        save(new/"manifest.json", manifest)
        base = "Saved/DuDu/restored" if restoring else "DuDuArtArchive"
        name = base+"/"+key+"-"+orders.digest(manifest)[:12]
        target = local(root, name)
        check(not target.exists(), "이미 존재하는 보관·복원 위치입니다. " + name)
        details = _context(root, order, state)
        details["restored" if restoring else "package"] = name
        target.parent.mkdir(parents=True, exist_ok=True)
        new.rename(target)
    snapshot = "requirements" in order
    return dict(**details, job=key, studio_version=state["studio_version"], file_count=len(stamps),
                integrity=True, profile_snapshot=snapshot, omitted_inputs=omitted,
                complete=snapshot and not omitted, capture_count=capture_count,
                review_verified=verified, historical_reference=trusted,
                engine_approved=False)


def pack(root, key, *, include=()):
    require_version(root)
    state, order, result = jobs.snapshot(root, key)
    paths = _members(state, order, result)
    note = local(root, f"{HOME}/{state['module']}/Reviews/{key}.json")
    check(note.is_file() == ("review" in state), "검토 원문과 요약 중 하나가 없습니다.")
    for name in include:
        check(name in order["inputs"], "확정된 참고 자료만 지정하세요.")
        paths.append("references/"+name)
    return _publish(root, root, key, paths)


def restore(root, package):
    source = local(root, package)
    manifest = read(local(source, "manifest.json"))
    check(manifest["project_id"] == require_version(root)["project_id"], "다른 게임의 보관 자료입니다.")
    files = manifest["files"]
    check(isinstance(files, dict) and set(_files(source)) == files.keys() | {"manifest.json"},
          "보관 목록과 실제 파일이 일치하지 않습니다.")
    return _publish(root, source, manifest["job"], files, original=manifest)
