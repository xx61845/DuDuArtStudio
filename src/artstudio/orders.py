"""Map a project, scene and asset to a self-contained, data-only art brief."""
import hashlib
import json
import re
from urllib.parse import urlsplit

from .project import LIBRARY, check, identifier, local, read, sha
from . import __version__, knowledge
from .workspace import HOME, settings, require_version

ROUTES = {
    "concept": "concept",
    "radio": "concept environment material lighting technical",
    "prop": "concept environment material lighting technical",
    "character": "concept character material animation lighting technical",
    "environment": "concept environment material lighting technical",
    "material": "material lighting technical",
    "animation": "animation character technical",
    "lighting": "lighting environment technical",
    "vfx": "concept vfx lighting technical",
    "ui": "concept ui",
    "technical": "technical",
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def words(value):
    return isinstance(value, str) and bool(value.strip())


def lines(value):
    return isinstance(value, list) and bool(value) and all(words(x) for x in value)


def references(items):
    check(isinstance(items, list) and items, "References required")
    for ref in items:
        check(set(ref) == {"title", "url", "lesson"} and all(words(x) for x in ref.values())
              and urlsplit(ref["url"]).scheme == "https" and urlsplit(ref["url"]).hostname,
              "Expected title, HTTPS source and observation")


def validate_radio(spec):
    check(set(spec) == {"form", "body", "accent", "knobs"}
          and spec["form"] in ("home", "field", "graphic")
          and type(spec["knobs"]) is int and 1 <= spec["knobs"] <= 3
          and all(re.fullmatch("#[A-Fa-f0-9]{6}", spec[k]) for k in ("body", "accent")),
          "Expected radio form, 1..3 knobs and two #RRGGBB colours")


def modules(root):
    home = local(root, HOME)
    return {p.name: p/"profile.json" for p in sorted(home.iterdir()) if p.is_dir()}


def profile(root, name):
    identifier(name)
    matches = [n for n in modules(root) if n.casefold()==name.casefold()]
    check(len(matches)==1, "Unknown or duplicate profile: " + name)
    name = matches[0]
    path = local(root, f"{HOME}/{name}/profile.json")
    return validate_profile(read(path), name)


def validate_profile(data, name):
    check(isinstance(data,dict) and set(data)-{"routes","criteria"} ==
          {"schema","id","draft","title","direction","rights","must","reject","departments",
           "scenes","radio","references"} and type(data["schema"]) is int
          and data["schema"]==1 and data["id"]==name and type(data["draft"]) is bool, "Invalid profile or ID")
    ready = not data["draft"]
    check(words(data["title"]) and all(isinstance(data[k],str) and (not ready or words(data[k]))
          for k in ("direction","rights")) and all(lines(data[k]) or (not ready and data[k]==[])
          for k in ("must","reject")), "미술 방향·권리·필수 및 반려 조건이 필요합니다.")
    check(isinstance(data["departments"],dict)
          and data["departments"].keys()==read(LIBRARY/"departments.json").keys()
          and all(words(x) for x in data["departments"].values()), "Missing department rules")
    check(isinstance(data["scenes"],dict) and "default" in data["scenes"], "Missing default scene")
    for key, scene in data["scenes"].items():
        check(words(key) and isinstance(scene,dict) and
              set(scene)-{"views","ref"}=={"setup","subject","must","reject"}
              and words(scene["setup"]) and words(scene["subject"]) and lines(scene["must"])
              and lines(scene["reject"]) and isinstance(scene.get("views",{}),dict)
              and all(words(k) and words(v) for k,v in scene.get("views",{}).items()), "Incomplete scene")
        if "ref" in scene:
            check(words(scene["ref"]), "Missing scene reference")
    if data["references"] != []:
        references(data["references"])
    for kind, conditions in data.get("criteria",{}).items():
        check(kind in ROUTES and isinstance(conditions,dict) and set(conditions)=={"must","reject"}
              and all(lines(items) or items==[] for items in conditions.values()),
              "작업별 criteria에는 지원하는 종류와 must, reject 목록이 필요합니다.")
    for kind,teams in data.get("routes",{}).items():
        check(kind in ROUTES and lines(teams) and len(teams)==len(set(teams))
              and set(teams)<=data["departments"].keys(), "Invalid department route: "+kind)
    if data["radio"] is not None:
        validate_radio(data["radio"])
    return data


def selection(root, name=None):
    cfg = settings(root)
    if name is None:
        name = cfg["default_profile"]
    if name is None:
        items = modules(root)
        check(len(items)==1, "프로필을 지정하세요. --profile NAME")
        name = next(iter(items))
    return profile(root, name)


def evidence_sha(path):
    check(path.is_file() and path.stat().st_size, "누락되거나 비어 있는 원본입니다. "+path.name)
    with path.open("rb") as f:
        check(not f.read(80).startswith(b"version https://git-lfs.github.com/spec/"), "Git LFS 원본이 필요합니다.")
    return sha(path)


def brief(root, asset, *, module=None, kind="prop", scene="default", view=None,
          request="", knobs=None):
    check(words(asset) and kind in ROUTES, "Provide an asset and a supported kind")
    cfg = require_version(root)
    project = selection(root, module)
    check(not project["draft"], "초안입니다. 프로필의 방향·권리·조건을 검토한 뒤 draft를 false로 설정하세요.")
    check(scene in project["scenes"], "프로필에 없는 장면입니다. "+scene)
    stage = project["scenes"][scene]
    setup = stage["setup"]
    if view is not None:
        check(view in stage.get("views",{}), "장면에 없는 구도입니다. "+view)
        setup += " · " + stage["views"][view]
    stamps = {}
    if stage.get("ref"):
        stamps[stage["ref"]] = evidence_sha(local(root, stage["ref"]))
    rules = read(LIBRARY/"departments.json")
    route = {}
    for key in project.get("routes",{}).get(kind,ROUTES[kind].split()):
        item = rules[key]
        references(item["references"])
        check(words(item["name"]) and lines(item["tasks"]) and lines(item["evidence"]),
              "Invalid department: "+key)
        route[key] = dict(item, direction=project["departments"][key])
    check(kind=="radio" or knobs is None, "--knobs applies to the radio recipe only")
    recipe = None
    if kind == "radio":
        check(project["radio"] is not None, "This profile has no radio recipe")
        recipe = project["radio"].copy()
        if knobs is not None:
            recipe["knobs"] = knobs
        validate_radio(recipe)
    extra = project.get("criteria",{}).get(kind,{"must":[],"reject":[]})
    must = project["must"]+stage["must"]+extra["must"]
    reject = project["reject"]+stage["reject"]+extra["reject"]
    check(not set(must).intersection(reject), "필수 조건과 반려 조건에 같은 문장이 있습니다.")
    from .jobs import pipeline_hash
    return dict(schema=1, project_id=cfg["project_id"], studio_version=__version__, pipeline_sha256=pipeline_hash(),
                inputs=stamps, criteria=extra, rules=knowledge.select(kind,route), module=project["id"], profile_sha256=digest(project),
                title=project["title"], direction=project["direction"], rights=project["rights"],
                asset=asset, kind=kind, request=request, scene=scene, view=view,
                subject=stage["subject"], setup=setup, allow_import=False,
                must=must, reject=reject,
                references=project["references"], departments=route, radio=recipe,
                deliverables=(["분리된 편집 원본", "정적 FBX", "Base Color · Normal · ORM", "제어광 A/B"]
                              if kind in ("prop","radio") else ["편집 원본", "검토용 화면", "공정별 검토 증거"]))


def markdown(order):
    b = order
    rows = [f"# {b['module']} · {b['asset']}", "", b["direction"], "",
            f"**{b['subject']}**  ", b["setup"], b["request"], "",
            "작업 전 아래 근거의 적용 조건을 확인한다. 게임 연결은 읽기 전용이다. 자동 검사와 작품 승인을 구분한다.",
            "", b["rights"], "", "프로필 지문 " + b["profile_sha256"]]
    rows += ["", f"게임 {b['project_id']} · 프로필 {b['module']} · 장면 {b['scene']} · 구도 {b['view'] or '기본'} · DuDu {b['studio_version']}"]
    for rule in b.get("rules",[]):
        rows += ["", f"## {rule['id']} v{rule['version']} · {rule['condition']}", rule["method"], "제외 조건 · "+rule["exception"]]
    if b.get("parent"):
        rows += ["", "이전 작업 ID " + b["parent"]]
    if b["radio"]:
        r = b["radio"]
        rows += ["", f"원본 형상 {r['form']} · 독립 노브 {r['knobs']}개 · 본체 {r['body']} · 강조 {r['accent']}",
                 "조작 가능한 부품은 편집 원본에서 확인한다. 정적 FBX에는 회전 동작을 포함하지 않는다."]
    for label,key in (("필수 조건","must"),("반려 조건","reject"),("산출물","deliverables")):
        rows += ["","## "+label,""] + ["- "+x for x in b[key]]
    refs = b["references"].copy()
    for step in b["departments"].values():
        rows += ["","## "+step["name"],"",step["direction"],""]
        rows += ["- "+x for x in step["tasks"]] + ["- [ ] "+x for x in step["evidence"]]
        refs.extend(step["references"])
    rows += ["","## 참고할 제작 사례와 자료",""]
    rows += [f"- [{s['title']}]({s['url']}) · {s['lesson']}" for s in refs]
    return "\n".join(rows)+"\n"
