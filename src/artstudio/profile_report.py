"""Self-contained, read-only explanation of the resolved studio briefs."""
from datetime import datetime
import json
from uuid import uuid4

from . import jobs, orders
from .project import LIBRARY, check, local
from .workspace import HOME, settings

HEADER = "<!doctype html>\n<!-- DuDuArtStudio generated profile -->\n"
LABELS = {"prop": "소품", "radio": "라디오", "character": "캐릭터", "concept": "콘셉트",
          "environment": "환경", "material": "재질", "animation": "애니메이션",
          "lighting": "조명", "vfx": "시각 효과", "ui": "UI", "technical": "테크니컬 아트"}


def _recent(root, project_id):
    newest = {}
    invalid = 0
    for job in jobs.inventory(root):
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
                           review=job.get("review", {}).get("note"))
    return newest, invalid


def _explain(root, name, recent, errors):
    p = orders.profile(root, name)
    result = dict(id=name, title=p["title"], direction=p["direction"], rights=p["rights"],
                  draft=p["draft"], fingerprint=orders.digest(p), scenes=[])
    if p["draft"]:
        return result
    for scene, stage in p["scenes"].items():
        choices = []
        for kind, label in LABELS.items():
            if kind == "radio" and p["radio"] is None:
                continue
            try:
                b = orders.brief(root, "설명서", module=name, scene=scene, kind=kind)
            except (OSError, ValueError) as error:
                errors.append(f"{name} · {scene} · {getattr(error, 'strerror', None) or error}")
                break
            check(b["profile_sha256"] == result["fingerprint"], "프로필 변경 감지. 다시 생성하세요.")
            choices.append(dict(label=label, kind=kind, departments=list(b["departments"]),
                                rules=b["rules"], deliverables=b["deliverables"], radio=b["radio"], criteria=b["criteria"],
                                latest=recent.get((name, scene, kind))))
            result.setdefault("teams", {}).update(b["departments"])
            if len(choices) == 1:
                result["references"] = b["references"]
                result["scenes"].append(dict(id=scene, subject=b["subject"], setup=b["setup"],
                    views=stage.get("views") or None, inputs=b["inputs"], pipeline=b["pipeline_sha256"],
                    must=p["must"]+stage["must"], reject=p["reject"]+stage["reject"], choices=choices))
    result["base"] = {key: len(p[key]) for key in ("must", "reject")}
    return result


def publish(root):
    config = settings(root)
    target = local(root, HOME + "/index.html")
    recent, invalid = _recent(root, config["project_id"])
    profiles, errors = [], []
    for name in orders.modules(root):
        try:
            profiles.append(_explain(root, name, recent, errors))
        except FileNotFoundError:
            errors.append(f"{name} · profile.json 또는 필수 자료가 없습니다.")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"{name} · {getattr(error, 'strerror', None) or error}")
    check(settings(root) == config, "프로젝트 설정이 바뀌었습니다. 다시 생성하세요.")
    data = dict(project=config["project_id"], version=config["studio_version"],
                default=config["default_profile"], profiles=profiles, errors=errors, invalid=invalid)
    # Escaping '<' prevents profile text from closing the JSON script element.
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (LIBRARY/"profile.html").read_text(encoding="utf8")
    template = template.replace("<!--logo-->", (LIBRARY/"logo.svg").read_text(encoding="utf8"))
    page = HEADER + template.replace("<!--data-->", payload)
    if target.exists():
        old = target.read_text(encoding="utf8")
        check(old.startswith(HEADER), "기존 index.html은 사용자 파일입니다. 원본을 다른 이름으로 보관하세요.")
        before, _, rest = old.partition("<time>")
        if before + "<time></time>" + rest.partition("</time>")[2] == page:
            return target
    generated = datetime.now().astimezone().isoformat(timespec="seconds", sep=" ")
    tmp = target.with_suffix(f".{uuid4().hex}.tmp")
    try:
        tmp.write_text(page.replace("<time></time>", f"<time>{generated}</time>", 1), encoding="utf8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target
