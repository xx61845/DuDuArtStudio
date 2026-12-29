"""Map a project, scene and asset to a self-contained, data-only art brief."""
import hashlib
import json
import re
from urllib.parse import urlsplit

from .project import LIBRARY, check, identifier, local, read, sha
from .evidence import IDENTITY, identity, register
from . import __version__, knowledge
from .workspace import HOME, owned, settings, require_version, readable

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


PRESERVE = {"parts","pivot","materials","uv","animation","sockets","collision","lod","scale"}
_UNSET = object()


def research_files(study):
    fields = {"target","selection","fit","cost","gap","apply"}
    check(isinstance(study,dict) and study.keys()==fields | {"sources","comparison"}
          and all(words(study[k]) for k in fields) and study["selection"] in ("model","material","shader"),
          "자료 선택에는 target, selection, fit, cost, gap, apply, sources, comparison이 필요합니다.")
    check(isinstance(study["sources"],list) and study["sources"], "선택 근거가 된 출처를 기록하세요.")
    files = []
    for source in study["sources"]:
        check(isinstance(source,dict) and source.keys() in ({"type","use","rights","url"},{"type","use","rights","file"})
              and all(words(v) for v in source.values()) and source["type"] in ("official","third_party","internal"),
              "출처마다 type, use, rights 및 url 또는 file을 지정하세요.")
        if "url" in source:
            url = urlsplit(source["url"])
            check(url.scheme=="https" and url.hostname and url.username is None, "인증 정보 없는 HTTPS 주소가 필요합니다.")
        else:
            files.append(source["file"])
    comparison = study["comparison"]
    check(isinstance(comparison,dict) and all(words(v) for v in comparison.values())
          and comparison.keys() in ({"unavailable"},{"reference","candidate","conditions"}),
          "비교 화면 두 장과 공통 조건 또는 미비교 사유를 지정하세요.")
    pair = [] if "unavailable" in comparison else [comparison["reference"],comparison["candidate"]]
    check(all(name.lower().endswith(".png") for name in pair), "비교 화면은 PNG로 지정하세요.")
    return files + pair, pair


def validate_requirements(data, stage, kind):
    check(isinstance(data, dict) and data.keys() <= {"preserve","captures","checks","research"}, "requirements 필드를 확인하세요.")
    for key in ("preserve","checks"):
        values = data.get(key,[])
        check(values == [] or lines(values) and len(values)==len(set(values)), key+" 항목을 확인하세요.")
    if data.get("preserve"):
        check(kind in ("prop","radio") and set(data["preserve"]) <= PRESERVE,
              "정적 FBX 보존 요구를 확인하세요. "+", ".join(sorted(PRESERVE)))
    seen = set()
    shots = data.get("captures",[])
    check(isinstance(shots,list), "captures 목록이 필요합니다.")
    for shot in shots:
        check(isinstance(shot,dict) and shot.keys()-{"lens_mm"} == set(IDENTITY),
              "촬영마다 role, view, environment, state를 지정하세요.")
        key = identity({k:shot[k] for k in IDENTITY})
        check(shot["view"] in stage.get("views",{}), "장면에 없는 구도입니다. "+shot["view"])
        if "lens_mm" in shot:
            mm = shot["lens_mm"]
            check(type(mm) in (int,float) and 0 < mm < float("inf"), "렌즈 초점거리를 확인하세요.")
        check(key not in seen, "중복 촬영 조건입니다.")
        seen.add(key)
    return research_files(data["research"]) if "research" in data else ([],[])


def warnings(order):
    result = []
    req = order.get("requirements",{})
    if "research" in req:
        comparison = req["research"]["comparison"]
        if "unavailable" in comparison:
            result.append("화면 미비교 · "+comparison["unavailable"])
        result.append("출처·사용 범위와 실제 반영 결과, 동일 조건에서의 시각적 차이는 직접 확인하세요.")
    if order["kind"] in ("prop","radio"):
        result.append("내장 정적 FBX는 변환 적용·메시 병합·하단 중앙 원점·단일 재질·UV 재생성을 거칩니다. "
                      "독립 회전과 애니메이션은 제외하며 소켓·리깅·충돌·LOD 보존은 확인하지 않습니다.")
        if req.get("preserve"):
            result.append("필수 보존 항목이 있어 내장 가공을 중단합니다. 외부 원본과 증거를 submit으로 접수하세요.")
        if order.get("view") or req.get("captures"):
            result.append("구도 자료는 참고용입니다. 내장은 고정 52mm 통제광으로만 촬영합니다. 지정 촬영 증거는 별도로 제출하세요.")
    if order["request"]:
        result.append("요청 문구는 작업자에게 전달합니다. 자동 적용 여부는 직접 확인하세요.")
    return result


def changes(old, new):
    a,b = old["inputs"],new["inputs"]
    fields = ("profile_sha256","direction","must","reject","rights","setup","view","request","radio","requirements")
    return dict(values={k:[old.get(k),new.get(k)] for k in fields if old.get(k)!=new.get(k)},
                added=sorted(b.keys()-a.keys()),removed=sorted(a.keys()-b.keys()),
                changed=sorted(k for k in a.keys() & b.keys() if a[k]!=b[k]))


def brief(root, asset, *, module=None, kind=None, scene=None, view=_UNSET, request=_UNSET,
          knobs=_UNSET, preview=False, parent=None, based_on=None, requirements=_UNSET):
    from . import jobs
    cfg = readable(root) if preview else require_version(root)
    check(words(asset) and len(asset.strip())<=160, "Provide an asset and a supported kind")
    asset = asset.strip()
    check(parent is None or based_on is None, "수정과 새 기준의 별도 의뢰 중 하나만 선택하세요.")
    origin = parent if parent is not None else based_on
    prior = {}
    if origin is not None:
        check(words(origin), "Invalid parent ID")
        state, old, receipt = jobs.snapshot(root, origin)
        if module is None:
            module = old["module"]
        if kind is None:
            kind = old["kind"]
        if scene is None:
            scene = old["scene"]
        if parent:
            prior = old
    if kind is None:
        kind = "radio" if asset.lower()=="radio" else "prop"
    if scene is None:
        scene = "default"
    check(kind in ROUTES and words(scene), "Provide a supported kind and scene")
    project = selection(root, module)
    if origin is not None:
        check((project["id"],asset,kind,scene)==tuple(old[k] for k in ("module","asset","kind","scene")),
              "이전 작업의 프로필·대상·종류·장면과 일치해야 합니다.")
        check(not parent or old["profile_sha256"]==digest(project),
              "프로필 기준이 다릅니다. --based-on으로 별도 의뢰를 확인하세요.")
    if view is _UNSET:
        view = prior.get("view")
    if view=="":
        view = None
    check(view is None or words(view), "구도를 확인하세요.")
    if request is _UNSET:
        request = prior.get("request","")
    check(isinstance(request,str) and len(request)<=4000, "요청은 4,000자 이내로 작성하세요.")
    if knobs is _UNSET:
        knobs = (prior.get("radio") or {}).get("knobs")
    if requirements is _UNSET:
        requirements = prior.get("requirements",{})
    check(preview or not project["draft"], "초안입니다. 프로필의 방향·권리·조건을 검토한 뒤 draft를 false로 설정하세요.")
    check(scene in project["scenes"], "프로필에 없는 장면입니다. "+scene)
    result, conflicts = resolve(project,asset,kind,scene,view,request,knobs)
    files, pair = validate_requirements(requirements,project["scenes"][scene],kind)
    result["requirements"] = requirements
    cache = {}
    stamps, errors = scene_inputs(root,project,scene,view,cache)
    for extra in dict.fromkeys(c["view"] for c in requirements.get("captures",[]) if c["view"]!=view):
        inputs, issues = scene_inputs(root,project,scene,extra,cache)
        stamps.update(inputs)
        errors.extend(e for e in issues if e not in errors)
    for name in dict.fromkeys(files):
        try:
            path = owned(root,name)
            check(path.is_file() and path.stat().st_nlink==1, "자료 누락 또는 링크입니다. "+name)
            check(not path.is_relative_to(root/HOME) or path.is_relative_to(root/HOME/project["id"]),
                  "같은 게임과 프로필의 자료를 지정하세요.")
            if name not in stamps:
                stamps[name] = evidence_sha(path)
            if name in pair:
                register(root,[name],name)
        except (ValueError,OSError) as error:
            errors.append(dict(code="research_unavailable",ref=name,error=str(error)))
    if pair and all(name in stamps for name in pair):
        check(stamps[pair[0]]!=stamps[pair[1]], "서로 다른 기준 화면과 후보 화면을 지정하세요.")
    result.update(project_id=cfg["project_id"],studio_version=__version__,inputs=stamps,
                  references=[r for r in project["references"] if applies(r,kind,scene)])
    if not preview:
        result["profile_sha256"] = digest(project)
    if origin is not None:
        result["parent" if parent else "based_on"] = origin
        if not preview:
            result["basis"] = dict(brief=digest(old),result=digest(receipt) if receipt else None,
                                   review=digest(state["review"]) if "review" in state else None,
                                   captures=digest(state.get("captures",[])))
            result["changes"] = changes(old,result)
    result["warnings"] = warnings(result)
    errors.extend(conflicts)
    if preview:
        return dict(result,preview=True,draft=project["draft"],pending=pending(project),errors=errors,
                    project_version=cfg["studio_version"])
    if errors:
        raise ValueError(errors[0]["error"])
    return dict(result,schema=1,pipeline_sha256=jobs.pipeline_hash())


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
    if b.get("based_on"):
        rows += ["","새 기준 의뢰의 출처 " + b["based_on"]]
    if b.get("requirements"):
        rows += ["","## 별도 요구",json.dumps(b["requirements"],ensure_ascii=False,indent=2)]
    rows.extend("- "+w for w in b.get("warnings",[]))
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
