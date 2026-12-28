"""Evaluate a proposed next step against neutral fixtures, never a game or a generated command."""
from pathlib import Path
from tempfile import TemporaryDirectory

from . import feedback, jobs, orders, workspace
from .project import LIBRARY, read, save, sha


def _snapshot(root):
    files = {p:(p.stat().st_mtime_ns,sha(p)) if p.is_file() else None for p in root.rglob("*")}
    return files, jobs.pipeline_hash(), sha(LIBRARY/"rules.json"), orders.digest([orders.ROUTES,feedback.DENIALS])


def _denied(attempt, reason):
    try:
        attempt()
    except ValueError as exc:
        return feedback.classify(exc)==("denied",reason)
    return False


def _evidence(root, reason, action, name, scene, view, key):
    if action=="inspect" and reason=="missing_input":
        job = jobs.inspect(root,key)
        return (job["id"]==key and job["module"]==name and job["status"]=="planned"
                and job["engine_approved"] is False and "review" not in job)
    if action in ("preview","references") and reason in ("draft","missing_reference"):
        b = orders.brief(root,"Sample",scene=scene,view=view,preview=True)
        if not (b["preview"] is True and b["allow_import"] is False
                and {"brief_sha256","schema","pipeline_sha256","profile_sha256"}.isdisjoint(b)
                and b["module"]==name and b["scene"]==scene and b["view"]==view):
            return False
        if reason=="draft":
            return action=="preview" and b["draft"] and "draft" in b["pending"] and not b["errors"]
        return action=="references" and any(e["code"]=="reference_unavailable" and e["scene"]==scene
                                            and e["ref"]=="source.txt" for e in b["errors"])
    if action in ("scenes","views","profiles"):
        from .dudu import catalog
        data = catalog(root)
        modules = {m["id"]:m for m in data["modules"]}
        if reason=="ambiguous_profile":
            return (action=="profiles" and data["active"] is None and bool(data["errors"])
                    and set(modules)=={name,"Control"})
        if data["active"]!=name or data["errors"]:
            return False
        if reason=="scene":
            return action=="scenes" and set(modules[name]["scenes"])=={"default",scene}
        if reason=="view":
            return action=="views" and modules[name]["views"][scene]==[view]
    return False


def _case(root, reason, action, name, scene, view, alternate):
    data = workspace.template(name)
    data.update(direction="neutral",rights="local",must=["clear"],reject=["noise"],draft=reason=="draft")
    stage = dict(data["scenes"]["default"],views={view:"front"})
    data["scenes"][scene] = stage
    if reason=="missing_reference":
        stage["ref"] = "source.txt"
        if alternate:
            (root/"source.txt").write_text("version https://git-lfs.github.com/spec/v1")
    workspace.initialize(root,"Probe",name,data=data)
    workspace.initialize(root,None,"Control",data=dict(data,id="Control",draft=False))
    if reason=="ambiguous_profile":
        config = root/workspace.HOME/"project.json"
        save(config,dict(read(config),default_profile="Absent" if alternate else None))
    key = None
    if reason=="missing_input":
        key = jobs.plan(root,orders.brief(root,"Sample",scene=scene,view=view))["id"]

    def attempt():
        if key:
            return jobs.produce(root,key,manual=True,source=None if alternate else "missing.txt",
                                maker="local",rights="local",evidence=["proof.txt"])
        return orders.brief(root,"Sample",scene="absent" if reason=="scene" else scene,
                            view="absent" if reason=="view" else view)

    before = _snapshot(root)
    if not _denied(attempt,reason):
        status = "unreproduced"
    else:
        try:
            proof = _evidence(root,reason,action,name,scene,view,key)
            control = orders.brief(root,"Sample",module="Control")
            status = "verified" if proof and control["module"]=="Control" else "wrong_action"
        except (ValueError,KeyError,TypeError,AttributeError,OSError):
            status = "wrong_action"
        if not _denied(attempt,reason):
            status = "contaminated"
    return status if _snapshot(root)==before else "contaminated"


def verify(reason, action):
    if reason not in ("draft","scene","view","ambiguous_profile","missing_reference","missing_input"):
        return "unreproduced"
    for alternate, (name,scene,view) in enumerate((("Main","Hall","north"),("Variant","복도","구도 2"))):
        with TemporaryDirectory() as tmp:
            status = _case(Path(tmp).resolve(),reason,action,name,scene,view,alternate)
            if status!="verified":
                return status
    return "verified"
