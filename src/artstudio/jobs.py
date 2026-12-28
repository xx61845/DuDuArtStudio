"""One sealed brief per attempt. A technical pass creates a candidate, never a release."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import time
from uuid import uuid4

from . import hosts, __version__
from .workspace import HOME, settings, require_version
from .orders import evidence_sha
from .orders import digest, markdown, validate_radio, words
from .project import LIBRARY, check, local, read, save, sha
from .proof import pixels, stats


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def job_path(root, key):
    check(re.fullmatch(r"[a-z0-9_-]+-[a-f0-9]{12}",key), "Invalid job ID")
    return local(root,"Saved/DuDu/jobs/"+key)


def plan(root, order, *, parent=None):
    check("parent" not in order, "Pass the parent ID separately")
    check(order.get("schema")==1 and order.get("project_id")==require_version(root)["project_id"]
          and order.get("studio_version")==__version__, "명세의 게임 또는 제작 버전이 다릅니다.")
    verify_inputs(root,order)
    if parent is not None:
        check(words(parent), "Invalid parent ID")
        previous=inspect(root,parent)
        check(all(order[k]==previous[k] for k in ("project_id","module","asset","kind","scene")),
              "Parent must match module, asset, kind and scene")
        order=dict(order,parent=parent)
    key = order["module"].lower()+"-"+uuid4().hex[:12]
    folder = job_path(root,key)
    folder.mkdir(parents=True)
    (folder/"brief.md").write_text(markdown(order),encoding="utf8")
    save(folder/"brief.json",order)
    save(folder/"order.json",dict(id=key, created=now(), brief=digest(order), guide=sha(folder/"brief.md")))
    return dict(id=key, project_id=order["project_id"], module=order["module"], status="planned", brief=str(folder/"brief.md"))


def load_order(folder):
    return _read_order(folder)[0]


def _read_order(folder):
    header = read(local(folder,"order.json"))
    data = read(local(folder,"brief.json"))
    check(folder.name==header["id"] and digest(data)==header["brief"]
          and sha(local(folder,"brief.md"))==header["guide"] and data["allow_import"] is False,
          "Brief changed. Create a new plan")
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
                   ("jobs.py","radio.py","hosts.py","blender.py","proof.py","library/blender.json")})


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


def produce(root, key, *, source=None, rights=None, maker=None, evidence=(), manual=False):
    folder=job_path(root,key)
    order=load_order(folder)
    check(order["studio_version"]==require_version(root)["studio_version"],
          "지원되는 버전의 작업을 선택하세요.")
    verify_inputs(root,order)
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
        return _produce(root,folder,order,source,rights,maker,evidence,manual)
    except Exception as error:
        error.dudu_failed_job=key
        try:
            save(local(folder,"failure.json"),dict(reason=str(error) or type(error).__name__,time=now()))
        except (OSError,ValueError) as failure:
            error.add_note(f"Could not save failure record: {failure}")
        raise


def _produce(root,folder,order,source,rights,maker,evidence,manual):
    key=folder.name
    started=time.monotonic()
    design=None
    if source:
        inputs=folder/"inputs"
        inputs.mkdir()
        model=copy_input(root,source,inputs)
        for path in evidence:
            copy_input(root,path,inputs)
    else:
        design=generate(folder,order["radio"])
        model=folder/"design/source.blend"
        maker="DuDuArtStudio · procedural radio · "+design["version"]
        rights="DuDuArtStudio 자체 절차형 시험 모델. 프로젝트 채택 전."
    relative=model.relative_to(folder).as_posix()
    outputs=[model]
    if source:
        outputs=list(inputs.iterdir())
    else:
        outputs.extend([folder/"design/design.json",folder/"design/preview.png"])
    checks={"scope":"file integrity only"}
    if manual:
        for path in outputs:
            if path!=model and path.suffix.lower()==".png":
                pixels(path)
                checks["preview"]=path.relative_to(folder).as_posix()
                break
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
    folder=job_path(root,key)
    order,header=_read_order(folder)
    state=dict(project_id=order.get("project_id"),profile_sha256=order["profile_sha256"],
               studio_version=order.get("studio_version"),view=order.get("view"),id=key,module=order["module"], asset=order["asset"],kind=order["kind"],
               created=header["created"],parent=order.get("parent"),
               scene=order["scene"], status="planned",path=str(folder),engine_approved=False)
    path=local(folder,"result.json")
    if not path.exists():
        if (folder/"started.txt").exists():
            state["status"]="incomplete"
            failure=local(folder,"failure.json")
            if failure.is_file():
                record=read(failure)
                check(words(record["reason"]) and words(record["time"]), "Invalid failure record")
                state["failure"]=record
        return state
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
    return state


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


def compare(root,first,second):
    a,b=(inspect(root,key) for key in (first,second))
    check("maker" in a and "maker" in b,"Two completed jobs required")
    x,y=job_path(root,first),job_path(root,second)
    left,right=load_order(x),load_order(y)
    check(left["module"]==right["module"] and a["project_id"]==b["project_id"],
          "같은 게임과 프로필의 작업끼리만 비교할 수 있습니다.")
    # Lineage identifies the previous attempt, not a change to its production settings.
    diff=[k for k in left if k!="parent" and left[k]!=right[k]]
    result=dict(before=a,after=b,changed_brief=diff,same_brief=not diff,
                seconds_delta=round(b["seconds"]-a["seconds"],2))
    result["same_source"]=a["source_sha256"]==b["source_sha256"]
    if "triangles" in a["checks"] and "triangles" in b["checks"]:
        pair=(x/"asset/A.png",y/"asset/A.png")
    elif a["checks"].get("preview") and b["checks"].get("preview"):
        pair=(local(x,a["checks"]["preview"]),local(y,b["checks"]["preview"]))
    else:
        return result
    one,two=map(pixels,pair)
    if one.shape==two.shape:
        result["image_difference"]=stats(one,two)
    else:
        result["image_difference"]="different frame dimensions"
    return result
