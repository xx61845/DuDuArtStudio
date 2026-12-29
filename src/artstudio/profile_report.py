"""Self-contained, read-only explanation of the resolved studio briefs."""
from datetime import datetime
import json
from uuid import uuid4

from . import jobs, orders
from .project import LIBRARY, check, local
from .workspace import HOME, settings, require_version

HEADER = "<!doctype html>\n<!-- DuDuArtStudio generated profile -->\n"
LABELS = {"prop": "소품", "radio": "라디오", "character": "캐릭터", "concept": "콘셉트",
          "environment": "환경", "material": "재질", "animation": "애니메이션",
          "lighting": "조명", "vfx": "시각 효과", "ui": "UI", "technical": "테크니컬 아트"}


def _recent(root, project_id, inventory):
    newest = {}
    invalid = 0
    for job in inventory:
        if job["status"] == "invalid":
            invalid += 1
            continue
        if job.get("project_id") != project_id:
            continue
        key = job["module"], job["scene"], job["kind"]
        if key in newest and newest[key]["created"] >= job["created"]:
            continue
        order = jobs.load_order(jobs.job_path(root, job["id"]))
        newest[key] = dict(id=job["id"], asset=job["asset"], status="failed" if job.get("failure") else job["status"],
                           created=job["created"], view=order.get("view"),
                           profile=order["profile_sha256"], version=order["studio_version"],
                           pipeline=order["pipeline_sha256"], inputs=order["inputs"],
                           must=order["must"], reject=order["reject"], setup=order["setup"],
                           rules=[f"{r['id']} · v{r['version']}" for r in order["rules"]],
                           checks=job.get("checks", {}).get("scope"), engine=job["engine_approved"],
                           verification=job.get("verification"), warnings=job.get("warnings",[]),
                           captures=order.get("requirements",{}).get("captures",[]),
                           review=job.get("review", {}).get("note"))
    return newest, invalid


def _explain(root, name, recent, errors, pipeline, cache):
    p = orders.profile(root, name)
    result = dict(id=name, title=p["title"], direction=p["direction"], rights=p["rights"],
                  draft=p["draft"], pending=orders.pending(p), references=p["references"],
                  fingerprint=orders.digest(p), scenes=[], teams={})
    for scene, stage in p["scenes"].items():
        stamps, base_errors = orders.scene_inputs(root,p,scene,None,cache)
        errors.extend(base_errors)
        views = {}
        for key, info in stage.get("views",{}).items():
            inputs = stamps
            if isinstance(info,dict):
                inputs, issues = orders.scene_inputs(root,p,scene,key,cache)
                errors.extend(e for e in issues if e not in errors)
            views[key] = dict(description=orders.view_text(info), inputs=inputs)
        choices = []
        for kind, label in LABELS.items():
            if kind == "radio" and p["radio"] is None:
                continue
            b, conflicts = orders.resolve(p,"설명서",kind,scene)
            errors.extend(e for e in conflicts if e not in errors)
            choices.append(dict(label=label, kind=kind, departments=list(b["departments"]),
                                rules=b["rules"], deliverables=b["deliverables"], radio=b["radio"], criteria=b["criteria"],
                                references=[i for i,r in enumerate(p["references"]) if orders.applies(r,kind,scene)],
                                latest=recent.get((name, scene, kind))))
            result["teams"].update(b["departments"])
        if base_errors and not p["draft"]:
            continue
        result["scenes"].append(dict(id=scene, subject=stage["subject"], setup=stage["setup"],
            views=views, inputs=stamps, pipeline=pipeline,
            must=p["must"]+stage["must"], reject=p["reject"]+stage["reject"], choices=choices))
    result["base"] = {key: len(p[key]) for key in ("must", "reject")}
    check(orders.profile(root,name)==p, "프로필 변경 감지. 다시 생성하세요.")
    return result


def snapshot(root, inventory=None):
    config = require_version(root)
    recent, invalid = _recent(root, config["project_id"], jobs.inventory(root) if inventory is None else inventory)
    profiles, errors = [], []
    names = orders.modules(root)
    default = config["default_profile"]
    if default is None and len(names)!=1:
        errors.append(dict(code="profile_selection",error="프로필을 지정하세요. --profile NAME"))
    if default and not any(n.casefold()==default.casefold() for n in names):
        errors.append(dict(code="profile_selection",profile=default,error="기본 프로필을 찾을 수 없습니다."))
    if invalid:
        errors.append(dict(code="invalid_jobs",error=f"검증할 수 없어 제외한 작업 {invalid}건"))
    pipeline, cache = jobs.pipeline_hash(), {}
    for name in names:
        try:
            profiles.append(_explain(root,name,recent,errors,pipeline,cache))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            reason = ("profile.json 또는 필수 자료가 없습니다." if isinstance(error,FileNotFoundError)
                      else getattr(error,"strerror",None) or str(error))
            errors.append(dict(code="invalid_profile",profile=name,error=reason))
    check(settings(root) == config and names == orders.modules(root), "프로젝트 설정이 바뀌었습니다. 다시 생성하세요.")
    return dict(project=config["project_id"], version=config["studio_version"],
                default=default, profiles=profiles, errors=errors, invalid=invalid)


def render(data):
    # Escaping '<' prevents profile text from closing the JSON script element.
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (LIBRARY/"profile.html").read_text(encoding="utf8")
    template = template.replace("<!--logo-->", (LIBRARY/"logo.svg").read_text(encoding="utf8"))
    return HEADER + template.replace("<!--data-->", payload)


def matches(page, expected):
    before, _, rest = page.partition("<time>")
    stamp, _, after = rest.partition("</time>")
    try:
        date = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    return (date.tzinfo is not None and date.isoformat(sep=" ",timespec="seconds")==stamp
            and before+"<time></time>"+after==expected)


def generate(root):
    target = local(root, HOME + "/index.html")
    data = snapshot(root)
    page = render(data)
    result = dict(report=str(target),errors=data["errors"])
    if target.exists():
        old = target.read_text(encoding="utf8")
        check(old.startswith(HEADER), "기존 index.html은 사용자 파일입니다. 원본을 다른 이름으로 보관하세요.")
        if matches(old,page):
            return result
    generated = datetime.now().astimezone().isoformat(timespec="seconds", sep=" ")
    tmp = target.with_suffix(f".{uuid4().hex}.tmp")
    try:
        tmp.write_text(page.replace("<time></time>", f"<time>{generated}</time>", 1), encoding="utf8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return result


def publish(root):
    generate(root)
    return local(root, HOME + "/index.html")
