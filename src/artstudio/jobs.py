"""One sealed brief per attempt. A technical pass creates a candidate, never a release."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import time
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import evidence as images, hosts, orders, verification, __version__
from .workspace import HOME, settings, require_version
from .orders import evidence_sha
from .orders import digest, markdown, validate_radio, words
from .project import LIBRARY, check, local, read, save, sha
from .proof import pixels


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def job_path(root, key):
    check(re.fullmatch(r"[a-z0-9_-]+-[a-f0-9]{12}",key), "Invalid job ID")
    return local(root,"Saved/DuDu/jobs/"+key)


def plan(root, order, *, expect=None):
    check(order.get("schema")==1 and order.get("project_id")==require_version(root)["project_id"]
          and order.get("studio_version")==__version__, "명세의 게임 또는 제작 버전이 다릅니다.")
    check(not (order.get("parent") or order.get("based_on")) or expect,
          "수정 전 같은 출처로 brief를 다시 확인하고 --expect를 지정하세요.")
    check(expect is None or digest(order)==expect,"의뢰 조건이 바뀌었습니다. 출처를 포함해 brief를 다시 확인하세요.")
    profile = orders.profile(root,order["module"])
    current = orders.brief(root,order["asset"],module=order["module"],kind=order["kind"],scene=order["scene"],
                           view=order["view"],request=order["request"],knobs=(order["radio"] or {}).get("knobs"),
                           parent=order.get("parent"),based_on=order.get("based_on"),requirements=order["requirements"])
    check(digest(current)==digest(order) and digest(profile)==order["profile_sha256"],
          "저장 직전 명세 또는 근거가 변경됐습니다. 다시 확인하세요.")
    key = order["module"].lower()+"-"+uuid4().hex[:12]
    folder = job_path(root,key)
    folder.mkdir(parents=True)
    (folder/"brief.md").write_text(markdown(order),encoding="utf8")
    save(folder/"brief.json",order)
    save(folder/"profile.json",profile)
    save(folder/"order.json",dict(id=key, created=now(), brief=digest(order), guide=sha(folder/"brief.md")))
    return dict(id=key, project_id=order["project_id"], module=order["module"], status="planned",
                studio_version=__version__, brief=str(folder/"brief.md"),warnings=order["warnings"])


def load_order(folder):
    return _read_order(folder)[0]


def _read_order(folder):
    header = read(local(folder,"order.json"))
    data = read(local(folder,"brief.json"))
    check(folder.name==header["id"] and digest(data)==header["brief"]
          and sha(local(folder,"brief.md"))==header["guide"] and data["allow_import"] is False,
          "Brief changed. Create a new plan")
    if "requirements" in data:
        check(digest(read(local(folder,"profile.json")))==data["profile_sha256"], "작업 당시 프로필이 변경됐습니다.")
    root=folder.parents[3]  # Saved/DuDu/jobs/<id>
    check(data.get("schema")==1 and data["project_id"]==settings(root)["project_id"]
          and folder.name.startswith(data["module"].lower()+"-"), "다른 프로젝트의 작업입니다.")
    return data,header


def verify_inputs(root,order):
    for rel,stamp in order["inputs"].items():
        check(evidence_sha(local(root,rel))==stamp, "명세 확정 후 참조가 변경됐습니다. 새 작업이 필요합니다.")
    check(order["pipeline_sha256"]==pipeline_hash(), "명세 확정 후 제작 또는 검사 코드가 바뀌었습니다.")


def pipeline_hash():
    return digest({file:(LIBRARY.parent/file).read_text(encoding="utf8") for file in
                   ("jobs.py","orders.py","radio.py","hosts.py","blender.py","proof.py","evidence.py",
                    "verification.py","library/blender.json")})


def generate(folder, recipe):
    validate_radio(recipe)
    blender,version = hosts.blender()
    script = hosts.HERE/"radio.py"
    source = folder/"design"
    source.mkdir()
    args = folder/"radio.json"
    save(args,dict(recipe,output=str(source)))
    stamp=sha(script)
    hosts.invoke([blender,"--background","--factory-startup","--disable-autoexec",
                  "--python-exit-code","7","--python",script,"--",args], folder)
    (folder/"host.log").rename(folder/"radio.log")
    check(sha(script)==stamp, "Radio builder changed during creation")
    actual = read(source/"design.json")
    check(all(actual[k]==v for k,v in recipe.items()) and actual["parts"]>recipe["knobs"]
          and len(set(actual["controls"]))==recipe["knobs"] and actual["axis"]=="Y",
          "Design does not match requested controls")
    check(pixels(source/"preview.png").std()>1,"Missing preview content")
    return dict(version=version, builder_sha256=stamp, **actual)


def copy_input(root, name, folder):
    src=local(root,name)
    check(src.is_file() and src.stat().st_size>0, "Missing or empty input: "+name)
    target = folder/src.name
    check(not target.exists(), "Duplicate input name: "+src.name)
    checksum=evidence_sha(src)
    shutil.copyfile(src,target)
    check(checksum==sha(target)==sha(src), "Input changed during copy")
    return target


def produce(root, key, *, source=None, rights=None, maker=None, evidence=(), manual=False, preview=None, labels=None):
    folder=job_path(root,key)
    order=load_order(folder)
    check(order["studio_version"]==require_version(root)["studio_version"],
          "지원되는 버전의 작업을 선택하세요.")
    verify_inputs(root,order)
    if not manual:
        check(not evidence and preview is None and labels is None,"촬영 자료는 submit 또는 capture로 접수하세요.")
        verification.guard_static(order)
    if source:
        check(words(rights) and words(maker), "Provide --rights and --maker for external inputs")
        check(local(root,source).is_file(),"Missing input file")
    if manual:
        check(source and evidence,"Submit an editable source and at least one evidence file")
    elif source:
        check(order["kind"]=="prop" and Path(source).suffix.lower() in (".blend",".fbx",".obj"),
              "Use a self-contained static prop, or submit the source and evidence")
    else:
        check(order["kind"]=="radio","Automatic generation supports radio. Use submit or a static prop source")
        check(not maker and not rights,"Generated samples record their actual builder automatically")
    lock=folder/"started.txt"
    check(not any((folder/name).exists() for name in ("started.txt","result.json","failure.json","review.json")),
          "This attempt already started. Use a new plan for the next revision")
    with lock.open("x",encoding="utf8") as log:
        log.write(now())
    try:
        return _produce(root,folder,order,source,rights,maker,evidence,manual,preview,labels)
    except Exception as error:
        error.dudu_failed_job=key
        try:
            save(local(folder,"failure.json"),dict(reason=str(error) or type(error).__name__,time=now()))
        except (OSError,ValueError) as failure:
            error.add_note(f"Could not save failure record: {failure}")
        raise


def _produce(root,folder,order,source,rights,maker,evidence,manual,preview,labels):
    key=folder.name
    started=time.monotonic()
    design=None
    if source:
        inputs=folder/"inputs"
        inputs.mkdir()
        model=copy_input(root,source,inputs)
        outputs=[model]+[copy_input(root,path,inputs) for path in evidence]
    else:
        design=generate(folder,order["radio"])
        model=folder/"design/source.blend"
        outputs=[model,folder/"design/design.json",folder/"design/preview.png"]
        maker="DuDuArtStudio · procedural radio · "+design["version"]
        rights="DuDuArtStudio 자체 절차형 시험 모델. 프로젝트 채택 전."
    relative=model.relative_to(folder).as_posix()
    checks={"scope":"file integrity only"}
    if manual:
        files=[p.relative_to(folder).as_posix() for p in outputs]
        checks.update(images.register(folder,files,relative,preview=preview,labels=labels))
    if not manual:
        baked=hosts.bake(folder,relative,rights,settings=read(LIBRARY/"blender.json"))
        mesh=baked["mesh"]
        check(baked["surface"]["status"]=="pass", "Material requires review")
        if design:
            check(mesh["components_input"]==design["parts"],"Lost a source component")
            check(all(abs(cm*10-mm)<.1 for cm,mm in zip(mesh["dimensions_cm"],design["dimensions_mm"])),
                  "Source and bake dimensions differ")
        checks={"scope":"static mesh, UV, PBR, controlled lighting",
                "triangles":mesh["triangles"],"dimensions_cm":mesh["dimensions_cm"],
                "lighting":baked["comparison"],"uv_overlap":baked["uv"]["overlap_faces"],
                "uv_collapsed":baked["uv"]["collapsed_triangles"]}
        checks.update({k:baked[k] for k in ("capture","settings","static")})
        if design:
            check(set(design["controls"]) <= set(baked["source_names"]), "Missing control in reopened source")
            checks["controls"]=design["controls"]
        outputs.extend(folder/"asset"/f for f in (*hosts.FILES,"receipt.json"))
    check(load_order(folder)==order, "Order changed while processing")
    verify_inputs(root,order)
    record=dict(studio_version=__version__,id=key, brief=digest(order), maker=maker, source=relative, origin=source,
                rights=rights, design=design, checks=checks, finished=now(),
                seconds=round(time.monotonic()-started,2),
                files={p.relative_to(folder).as_posix():sha(p) for p in outputs})
    save(folder/"result.json",record)
    return inspect(root,key)


def inspect(root,key):
    return snapshot(root,key)[0]


def snapshot(root,key):
    folder=job_path(root,key)
    order,header=_read_order(folder)
    state=dict(project_id=order.get("project_id"),profile_sha256=order["profile_sha256"],
               studio_version=order.get("studio_version"),view=order.get("view"),id=key,module=order["module"], asset=order["asset"],kind=order["kind"],
               created=header["created"],parent=order.get("parent"),
               scene=order["scene"], status="planned",path=str(folder),engine_approved=False)
    state.update(warnings=order.get("warnings",[]),based_on=order.get("based_on"))
    if state["parent"] and "basis" in order:
        state["parent_review_sha256"] = order["basis"]["review"]
    path=local(folder,"result.json")
    if not path.exists():
        if (folder/"started.txt").exists():
            state["status"]="incomplete"
            failure=local(folder,"failure.json")
            if failure.is_file():
                record=read(failure)
                check(words(record["reason"]) and words(record["time"]), "Invalid failure record")
                state["failure"]=record
        return state,order,None
    result=read(path)
    check(result["id"]==key and result["brief"]==digest(order) and result["source"] in result["files"],
          "Invalid job receipt")
    for name,stamp in result["files"].items():
        check(sha(local(folder,name))==stamp,"Modified artifact: "+name)
    review=local(folder,"review.json")
    state.update(status="candidate",maker=result["maker"],checks=result["checks"],
                 source=result["source"],seconds=result["seconds"],design=result["design"],
                 source_sha256=result["files"][result["source"]])
    if review.is_file():
        decision=read(review)
        check(decision["result"]==sha(path) and decision["decision"] in ("approved","revise"),
              "Review does not match this take")
        state.update(status=decision["decision"],review=decision)
    state["captures"]=captures(folder,state)
    state["verification"]=verification.assess(order,with_captures(result,state["captures"]))
    if state["captures"]:
        state["verification"]["warnings"].append("추가 촬영은 원래 결과의 검토와 승인 범위에 포함되지 않습니다.")
    return state,order,result


def captures(folder,state):
    records=[]
    base=local(folder,"captures")
    if not base.exists():
        return records
    stamp=sha(local(folder,"result.json"))
    for path in sorted(base.iterdir()):
        check(re.fullmatch("[a-f0-9]{32}",path.name), "추가 촬영 기록 경로를 확인하세요.")
        prefix=f"captures/{path.name}/"
        data=read(local(folder,prefix+"receipt.json"))
        check(data["id"]==path.name and data["job"]==state["id"] and data["result"]==stamp
              and data["source_sha256"]==state["source_sha256"] and words(data["maker"])
              and words(data["rights"]) and data["files"] and data["files"].keys()==data["labels"].keys(),
              "촬영 기록과 확정 원본이 다릅니다.")
        check(set(p.name for p in path.iterdir())=={"receipt.json",*(Path(n).name for n in data["files"])},
              "추가 촬영 자료 목록이 다릅니다.")
        for name,h in data["files"].items():
            images.identity(data["labels"][name])
            check(name==prefix+Path(name).name and name.lower().endswith(".png") and sha(local(folder,name))==h,
                  "추가 촬영 자료가 변경됐습니다.")
        records.append(data)
    return records


def with_captures(result,records):
    if not records:
        return result
    files=result["files"].copy()
    labels=result["checks"].get("labels",{}).copy()
    for data in records:
        files.update(data["files"])
        labels.update(data["labels"])
    return dict(result,files=files,checks=dict(result["checks"],labels=labels))


def capture(root,key,*,source_sha256,evidence,labels,maker,rights):
    state,order,result=snapshot(root,key)
    check(result and state["studio_version"]==require_version(root)["studio_version"]
          and state["source_sha256"]==source_sha256,"현재판 작업의 확정 원본 지문을 확인하세요.")
    check(evidence and words(maker) and words(rights),"제작자, 권리와 촬영 자료가 필요합니다.")
    folder=job_path(root,key)
    token=uuid4().hex
    prefix=f"captures/{token}/"
    target=local(folder,prefix.rstrip("/"))
    stamp=sha(folder/"result.json")
    with TemporaryDirectory(dir=folder) as tmp:
        batch=Path(tmp)/"batch"
        batch.mkdir()
        names=[copy_input(root,path,batch).name for path in evidence]
        check(all(n.lower().endswith(".png") for n in names) and isinstance(labels,dict) and set(names)==set(labels),
              "추가 촬영은 모든 PNG에 촬영 조건을 지정하세요.")
        images.register(batch,names,None,labels=labels)
        validate_views(folder,order,labels)
        save(batch/"receipt.json",dict(id=token,job=key,source_sha256=source_sha256,result=stamp,
             maker=maker,rights=rights,created=now(),labels={prefix+n:labels[n] for n in names},
             files={prefix+n:sha(batch/n) for n in names}))
        check(read(local(folder,"result.json"))==result and sha(folder/"result.json")==stamp
              and sha(local(folder,result["source"]))==source_sha256,"제출 도중 원본이 바뀌었습니다.")
        target.parent.mkdir(exist_ok=True)
        batch.rename(target)
    return inspect(root,key)


def validate_views(folder,order,labels):
    views=read(local(folder,"profile.json"))["scenes"][order["scene"]].get("views",{})
    for label in labels.values():
        check(not views or label["view"] in views,"장면에 없는 구도입니다. "+label["view"])


def review(root,key,decision,reviewer,note):
    check(decision in ("approved","revise") and words(reviewer) and words(note),
          "A named reviewer and rationale are required")
    folder=job_path(root,key)
    state=inspect(root,key)
    check(state["status"]=="candidate" and state["project_id"]==require_version(root)["project_id"],
          "Review only a new candidate in this game")
    doc=dict(decision=decision,reviewer=reviewer,note=note,time=now(),
             scope="studio art reference",result=sha(folder/"result.json"))
    profile_root=local(root,HOME+"/"+state["module"])
    check(profile_root.is_dir(), "검토 결정을 보존할 프로필 경로가 없습니다.")
    path=local(profile_root,"Reviews/"+key+".json")
    check(not path.exists(),"검토 기록이 이미 있습니다.")
    receipt=read(local(folder,"result.json"))
    with (folder/"review.json").open("x",encoding="utf8") as f:
        f.write(json.dumps(doc,ensure_ascii=False,indent=2)+"\n")
    result=inspect(root,key)
    try:
        save(path,dict(project_id=state["project_id"],profile=state["module"],job=key,
                       scene=state["scene"],asset=state["asset"],kind=state["kind"],review=doc,
                       rights=receipt["rights"],brief=receipt["brief"],source=receipt["source"],
                       source_sha256=state["source_sha256"]))
    except OSError as e:
        result["archive_error"]=str(e)
    return result


def decisions(root, profile):
    """Portable decision notes do not confer approval on an unverified local file."""
    records=[]
    folder=local(root,f"{HOME}/{profile}/Reviews")
    for path in sorted(folder.glob("*.json")):
        note=read(local(folder,path.name))
        check(note["job"]==path.stem and note["project_id"]==settings(root)["project_id"]
              and note["profile"]==profile, "다른 프로필의 검토 기록입니다.")
        try:
            item=inspect(root,path.stem)
            proof=read(local(job_path(root,path.stem),"result.json"))
            check(item["module"]==profile and item["review"]==note["review"]
                  and item["source_sha256"]==note["source_sha256"]
                  and proof["brief"]==note["brief"] and proof["rights"]==note["rights"]
                  and item["source"]==note["source"] and all(item[k]==note[k] for k in ("asset","scene","kind")),
                  "검토 기록 불일치")
            note["verified"]=True
        except (OSError,ValueError,KeyError,TypeError):
            note["verified"]=False
        records.append(note)
    return records


def inventory(root):
    for path in sorted(local(root,"Saved/DuDu/jobs").glob("*/order.json")):
        try:
            yield inspect(root,path.parent.name)
        except (OSError,ValueError,KeyError,TypeError,AttributeError) as e:
            yield dict(id=path.parent.name,status="invalid",reason=str(e))


def library(root, module):
    return [inspect(root,n["job"]) for n in decisions(root,module)
            if n["verified"] and n["review"]["decision"]=="approved"]


def compare(root,first,second,*,pair=None):
    a,left,one = snapshot(root,first)
    b,right,two = snapshot(root,second)
    check(one and two,"Two completed jobs required")
    check(left["module"]==right["module"] and a["project_id"]==b["project_id"],
          "같은 게임과 프로필의 작업끼리만 비교할 수 있습니다.")
    metadata={"parent","based_on","basis","changes","warnings"}
    diff=sorted(k for k in (left.keys() | right.keys())-metadata
                if k not in left or k not in right or left[k]!=right[k])
    result=dict(before=a,after=b,changed_brief=diff,same_brief=not diff,
                same_source=a["source_sha256"]==b["source_sha256"],
                seconds_delta=round(b["seconds"]-a["seconds"],2))
    one,two = with_captures(one,a["captures"]),with_captures(two,b["captures"])
    result.update(images.compare(job_path(root,first),job_path(root,second),one,two,pair=pair))
    required={tuple(s[k] for k in images.IDENTITY) for order in (left,right)
              for s in order.get("requirements",{}).get("captures",[])}
    covered=set()
    for row in result["pairs"]:
        if row["metrics"]:
            a=one["checks"].get("labels",{}).get(row["left"])
            b=two["checks"].get("labels",{}).get(row["right"])
            if a and b and images.identity(a)==images.identity(b):
                covered.add(images.identity(a))
    result["coverage"]=dict(required=len(required),compared=len(covered & required),
                            missing=[" · ".join(k) for k in sorted(required-covered)])
    return result
