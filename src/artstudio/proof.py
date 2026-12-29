"""Display-referred differences, material channel checks and evidence provenance."""
import math
from pathlib import Path

import numpy as np
from PIL import Image

from .project import check, local, read, sha


def material(root, spec):
    """RGB8 tangent-space convention is declared separately; Y direction needs a known relief."""
    side = spec["size"]
    result, flags = {}, []
    for kind, path in spec["maps"].items():
        p = local(root,path)
        with p.open("rb") as source:
            head = source.read(26)
        with Image.open(p) as im:
            check(im.format == "PNG" and im.mode == "RGB" and head[24:26]==bytes([8,2])
                  and "transparency" not in im.info, "Use truecolour RGB8 PNG: "+path)
            check(im.size==(side,side), "Wrong dimensions: "+path)
            im.verify()
        with Image.open(p) as im:
            hist = np.asarray(im.histogram(),dtype=np.int64).reshape(3,256)
            report = {"sha256":sha(p),"encoding":"sRGB" if kind=="basecolor" else "data","size":side}
            result[kind] = report
            for label,h in zip("RGB",hist):
                lo,hi = np.flatnonzero(h)[[0,-1]]
                report[label] = dict(min=int(lo),max=int(hi),
                    floor_pct=round(100*int(h[lo])/side**2,4),
                    endpoint_pct=round(100*int(h[0]+h[255])/side**2,4))
            if kind=="normal":
                check(not hist[2,:128].any(), "Negative tangent Z: "+path)
                error = 0
                for y in range(0,side,128):
                    strip = im.crop((0,y,side,min(y+128,side)))
                    n = np.asarray(strip,dtype=np.float32)/127.5-1
                    length = np.sqrt(np.einsum("ijk,ijk->ij",n,n))
                    error = max(error,float(np.abs(length-1).max()))
                check(error<=math.sqrt(3)/255+1e-6, f"Non-unit RGB8 normals ({error:.5f}): {path}")
                report["max_length_error"] = round(error,7)
            if kind=="orm" and spec.get("dielectric") and report["B"]["max"]:
                flags.append("unexpected metallic signal")
            if kind=="mask" and "water" in spec:
                rule = spec["water"]
                channel = report[rule["channel"]]
                if channel["min"]>0 and channel["floor_pct"]>=rule["floor_pct"]:
                    flags.append("wet floor plateau")
                if channel["endpoint_pct"]>=rule["endpoint_pct"]:
                    flags.append("mask endpoint concentration")
    return dict(status="review" if flags else "pass",maps=result,findings=flags)


def pixels(path):
    with Image.open(path) as im:
        check(im.format=="PNG" and im.mode in ("RGB","RGBA"), "Use an RGB or RGBA PNG")
        return np.asarray(im.convert("RGB"))


def stats(a,b,threshold=26,*,details=False):
    check(a.shape==b.shape and a.size>0,"Unmatched or empty frames")
    d = np.subtract(a,b,dtype=np.int16)
    np.abs(d,out=d)
    rgb = d[:,:,:3]
    peak = rgb.max(2)
    result = dict(rgb_mad=round(float(rgb.mean()),9 if details else 3),
                  change_pct=round(float((peak>=threshold).mean())*100,4))
    if details:
        alpha = None
        if d.shape[2]==4:
            alpha = round(float(d[:,:,3].mean()),9)
            np.maximum(peak,d[:,:,3],out=peak)
        changed = int(np.count_nonzero(peak))
        result.update(alpha_mad=alpha,changed_pct=round(100*changed/peak.size,9),
                      changed_pixels=changed,width=a.shape[1],height=a.shape[0])
    return result


def region(frame,box):
    l,t,r,b = box
    check(all(type(i) is int for i in box) and 0<=l<r<=frame.shape[1] and 0<=t<b<=frame.shape[0],
          "ROI outside registered frame")
    codes = np.einsum("ijk,k->ij",frame[t:b,l:r],np.asarray([.2126,.7152,.0722],dtype=np.float32))
    return float(np.median(codes))


def changed_controls(a,b):
    return {key for key in a.keys() | b.keys() if a.get(key)!=b.get(key)}


def pair(root,spec):
    images, meta, mips = {}, {}, {}
    expected = dict(spec.get("expected",{}))
    for key,source in spec.get("provenance",{}).items():
        expected[key] = sha(local(root,source))
    controlled = set(spec["variable"])
    def fields(record):
        values = {}
        for path in [*spec["locked"],*spec["variable"]]:
            value = record
            for key in path.split("."):
                value = value[key]
            check(value is not None,"Missing comparison control "+path)
            values[path] = value
        for key,value in expected.items():
            check(values[key]==value,"Re-register changed source or camera: "+key)
        for group in spec.get("closed_groups",[]):
            value = record
            for key in group.split("."):
                value = value[key]
            known = {path[len(group)+1:].split(".")[0] for path in values if path.startswith(group+".")}
            check(set(value)==known,"Unregistered control in "+group)
        return values
    for key in ("a","b","reset"):
        if key not in spec:
            continue
        path = local(root,spec[key])
        m = read(local(root,Path(spec[key]).with_suffix(".json").as_posix()))
        if spec.get("shot_from_filename"):
            check(m["shot"]==path.stem,"Frame label mismatch")
        if spec.get("monitor_mips"):
            mips[key] = {k:v["current"] for k,v in m["mips"].items()}
        check(sha(path)==m["image_sha256"],"Evidence changed: "+spec[key])
        rgb = pixels(path)
        check(rgb.shape[:2]==(m["height"],m["width"]), "Wrong resolution")
        images[key],meta[key] = rgb,fields(m)
    diff = changed_controls(meta["a"],meta["b"])
    check(diff==controlled, "Comparison changed unexpected controls: "+str(sorted(diff^controlled)))
    metrics = stats(images["a"],images["b"])
    flags,values = [],{}
    if mips:
        for k in mips.keys()-{"a"}:
            delta = sorted(t for t in mips[k].keys()|mips["a"].keys() if mips[k].get(t)!=mips["a"].get(t))
            metrics[k+"_mip_changes"] = delta
            if delta:
                flags.append(k+" texture residency changed")
    if "reset" in images:
        check(meta["a"]==meta["reset"],"Failed reset")
        metrics["reset"] = stats(images["a"],images["reset"])
    if "max_mad" in spec and metrics["rgb_mad"]>spec["max_mad"]:
        flags.append("repeatability")
    for label,rule in spec.get("regions",{}).items():
        y = {k:region(frame,rule["box"]) for k,frame in images.items()}
        signal = y["b"]-y["a"]
        noise = abs(y["a"]-y["reset"]) if "reset" in y else None
        if rule.get("direction"):
            check(rule["direction"] in (-1,1),"Invalid direction")
            if noise is None:
                flags.append(label+" needs matched reset")
            elif signal*rule["direction"]<=noise:
                flags.append(label)
        values[label] = {k:round(v,2) if v is not None else None for k,v in dict(**y,delta=signal,drift=noise).items()}
    return dict(status="review" if flags else "pass",metrics=metrics,regions=values,findings=flags)
