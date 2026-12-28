"""Map a project, scene and asset to a self-contained, data-only art brief."""
import hashlib
import json
import re
from urllib.parse import urlsplit

from .project import LIBRARY, check, identifier, local, read, sha
from . import __version__, knowledge
from .workspace import HOME, settings, require_version, readable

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


def references(items, scenes=None):
    check(isinstance(items, list) and items, "References required")
    for ref in items:
        fields = {"title", "url", "lesson"}
        check(isinstance(ref,dict) and set(ref)-{"kinds","scenes"} == fields
              and all(words(ref[key]) for key in fields)
              and urlsplit(ref["url"]).scheme == "https" and urlsplit(ref["url"]).hostname,
              "Expected title, HTTPS source and observation")
        for key, allowed in (("kinds",ROUTES), ("scenes",scenes)):
            if key in ref:
                check(scenes is not None and lines(ref[key]) and set(ref[key]) <= allowed.keys(),
                      "Invalid reference filter: "+key)


def applies(ref, kind, scene):
    return ((kind is None or "kinds" not in ref or kind in ref["kinds"])
            and (scene is None or "scenes" not in ref or scene in ref["scenes"]))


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
    check(isinstance(data,dict) and set(data)-{"routes","criteria","bindings"} ==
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
    bindings = data.get("bindings", {})
    check(isinstance(bindings,dict), "Expected a binding map")
    for key, item in bindings.items():
        check(words(key) and isinstance(item,dict) and set(item)=={"ref","sha256"} and words(item["ref"])
              and isinstance(item["sha256"],str) and re.fullmatch("[0-9a-f]{64}",item["sha256"]),
              "Expected a local reference and SHA-256 for "+key)
    for key, scene in data["scenes"].items():
        check(words(key) and isinstance(scene,dict) and
              set(scene)-{"views","ref","assets"}=={"setup","subject","must","reject"}
              and words(scene["setup"]) and words(scene["subject"]) and lines(scene["must"])
              and lines(scene["reject"]) and isinstance(scene.get("views",{}),dict), "Incomplete scene")
        for name, view in scene.get("views",{}).items():
            check(words(name) and (words(view) or isinstance(view,dict) and set(view)=={"description","camera"}
                  and words(view["description"]) and words(view["camera"]) and view["camera"] in bindings),
                  f"Invalid view or camera: {key} · {name}")
        assets = scene.get("assets",[])
        check(assets==[] or lines(assets) and len(assets)==len(set(assets))
              and set(assets)<=bindings.keys(), "Invalid scene assets: "+key)
        if "ref" in scene:
            check(words(scene["ref"]), "Missing scene reference")
    if data["references"] != []:
        references(data["references"],data["scenes"])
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


def scene_inputs(root, project, scene, view, cache):
    stage = project["scenes"][scene]
    selected = stage.get("views",{}).get(view)
    items = {key:project["bindings"][key] for key in stage.get("assets",[])}
    if stage.get("ref"):
        items[None] = stage
    if isinstance(selected,dict):
        items[selected["camera"]] = project["bindings"][selected["camera"]]
    stamps, errors = {}, []
    for key, item in items.items():
        path = item["ref"]
        context = dict(profile=project["id"],scene=scene,ref=path)
        if key:
            context["binding"] = key
        if key and key not in stage.get("assets",[]):
            context["view"] = view
        try:
            if path not in cache:
                cache[path] = evidence_sha(local(root,path))
            stamps[path] = cache[path]
        except (OSError,ValueError) as error:
            errors.append(dict(context,code="reference_unavailable",error=getattr(error,"strerror",None) or str(error)))
            continue
        if key and item["sha256"] != stamps[path]:
            errors.append(dict(context,code="binding_changed",error=f"{key} 원본이 바뀌어 재검토가 필요합니다."))
    return stamps, errors


def view_text(info):
    return info if isinstance(info,str) else info["description"]+" · "+info["camera"]


def resolve(project, asset, kind, scene, view=None, request="", knobs=None):
    stage = project["scenes"][scene]
    setup = stage["setup"]
    if view is not None:
        check(view in stage.get("views",{}), "장면에 없는 구도입니다. "+view)
        setup += " · " + view_text(stage["views"][view])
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
    conflicts = []
    for text in sorted(set(must).intersection(reject)):
        sources = [("profile",project), ("scenes."+scene,stage), ("criteria."+kind,extra)]
        origins = {k:[name+"."+k for name, group in sources if text in group[k]] for k in ("must","reject")}
        item = dict(code="criteria_conflict",profile=project["id"],scene=scene,text=text,**origins,
                    error=f"필수 조건과 반려 조건에 같은 문장이 있습니다. {text}")
        if text in extra["must"] or text in extra["reject"]:
            item["kind"] = kind
        conflicts.append(item)
    return dict(criteria=extra, rules=knowledge.select(kind,route), module=project["id"],
                title=project["title"], direction=project["direction"], rights=project["rights"],
                asset=asset, kind=kind, request=request, scene=scene, view=view,
                subject=stage["subject"], setup=setup, allow_import=False,
                must=must, reject=reject,
                departments=route, radio=recipe,
                deliverables=(["분리된 편집 원본", "정적 FBX", "Base Color · Normal · ORM", "제어광 A/B"]
                              if kind in ("prop","radio") else ["편집 원본", "검토용 화면", "공정별 검토 증거"])), conflicts


def pending(project):
    return (["draft"] if project["draft"] else []) + [
        key for key in ("direction","rights","must","reject") if not (words(project[key]) or lines(project[key]))]


def brief(root, asset, *, module=None, kind="prop", scene="default", view=None,
          request="", knobs=None, preview=False):
    check(words(asset) and kind in ROUTES, "Provide an asset and a supported kind")
    cfg = readable(root) if preview else require_version(root)
    project = selection(root, module)
    check(preview or not project["draft"], "초안입니다. 프로필의 방향·권리·조건을 검토한 뒤 draft를 false로 설정하세요.")
    check(scene in project["scenes"], "프로필에 없는 장면입니다. "+scene)
    result, conflicts = resolve(project,asset,kind,scene,view,request,knobs)
    stamps, errors = scene_inputs(root,project,scene,view,{})
    result.update(project_id=cfg["project_id"],studio_version=__version__,inputs=stamps,
                  references=[r for r in project["references"] if applies(r,kind,scene)])
    errors.extend(conflicts)
    if preview:
        return dict(result,preview=True,draft=project["draft"],pending=pending(project),errors=errors,
                    project_version=cfg["studio_version"])
    if errors:
        raise ValueError(errors[0]["error"])
    from .jobs import pipeline_hash
    return dict(result,schema=1,profile_sha256=digest(project),pipeline_sha256=pipeline_hash())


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
