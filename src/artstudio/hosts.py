"""Trusted local Blender adapter. No command strings or executables from profiles."""
import os
from pathlib import Path
import re
import subprocess
import time

import psutil

from .project import check, local, read, save, sha
from .proof import material, pixels, stats

HERE = Path(__file__).parent
FILES = ("report.json","asset.fbx","basecolor.png","normal.png","orm.png","A.png","B.png")


def blender():
    exe = Path(os.environ.get("BLENDER_EXE",r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"))
    check(exe.is_absolute() and exe.is_file(),"Set BLENDER_EXE to the installed Blender executable")
    version = subprocess.check_output([exe,"--version"],text=True,timeout=20).splitlines()[0]
    m = re.search(r"Blender (\d+)\.(\d+)\.(\d+)",version)
    check(m and (5,3,1)<=tuple(map(int,m.groups()))<(5,4,0),"Requires Blender 5.3.1+ in 5.3")
    return exe,version


def invoke(args,folder,env=None):
    gib = 1024**3
    check(psutil.virtual_memory().available>=5*gib,"Insufficient host memory to launch")
    start = time.monotonic()
    with (folder/"host.log").open("wb") as log:
        with subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,
                              env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
            try:
                while proc.poll() is None:
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        if time.monotonic()-start>3600 or psutil.virtual_memory().available<4*gib:
                            raise RuntimeError("Host time or memory limit reached")
                        try:
                            check(psutil.Process(proc.pid).memory_info().rss<=24*gib,"Host RSS limit reached")
                        except psutil.NoSuchProcess:
                            pass
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    check(proc.returncode==0,f"Host failed ({proc.returncode}). See {folder/'host.log'}")
    return round(time.monotonic()-start,2)


def audit_asset(folder):
    report = read(local(folder,"report.json"))
    check(report["mesh"]["triangles"]>0 and report["uv"]["collapsed_triangles"]==0 and report["uv"]["overlap_faces"]==0 and
          report["mesh"]["uv_layers"]>0 and report["mesh"]["material_slots"]==1, "Check mesh and UVs")
    check(report["engine"]=="CYCLES_CPU" and 1<=report["threads"]<=8, "Unexpected renderer")
    check(abs(report["lights_A"]["Key"]["energy_w"]*report["key_ratio"]-report["key_energy_B_w"])<0.0001,
          "Uncontrolled key light")
    pair = [pixels(local(folder,k+".png")) for k in ("A","B")]
    check(list(pair[0].shape[1::-1])==report["resolution"] and all(p.std()>1 for p in pair), "Blank proof")
    difference = stats(*pair)
    check(difference["rgb_mad"]>0,"Lighting did not change")
    maps = material(folder,{"size":report["inputs"]["size"],
                           "maps":{n:n+".png" for n in ("basecolor","normal","orm")}})
    return dict(mesh=report["mesh"],uv=report["uv"],surface=maps,comparison=difference)


def verify(folder, spec):
    record = read(local(folder,"receipt.json"))
    check(record["inputs"]==spec,"Recipe changed")
    check(set(record["outputs"])==set(FILES),"Incomplete output list")
    for k in FILES:
        p = local(folder,k)
        check(p.stat().st_size>0 and sha(p)==record["outputs"][k],"Missing or changed "+k)
    return record


def bake(run,source,rights,*,settings):
    exe,version = blender()
    script = HERE/"blender.py"
    model = local(run,source)
    check(model.is_file() and model.suffix.lower() in (".blend",".obj",".fbx") and
          rights and rights.strip(),"Trusted source and --rights usage note required")
    spec = dict(settings=settings,runtime=version,adapter_sha256=sha(script),
                source=source,source_sha256=sha(model),rights=rights)
    folder = run/"asset"
    folder.mkdir()
    job = run/"input.json"
    save(job,dict(**settings,output=str(folder),source=str(model)))
    seconds = invoke([exe,"--background","--factory-startup","--disable-autoexec","--python-exit-code","7",
                      "--python",script,"--",job],run)
    check(spec["adapter_sha256"]==sha(script) and spec["source_sha256"]==sha(model),
          "Source changed while baking")
    results = audit_asset(folder)
    save(folder/"receipt.json",dict(inputs=spec,seconds=seconds,outputs={k:sha(folder/k) for k in FILES}))
    verify(folder,spec)
    return results
