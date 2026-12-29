"""Local review board. No external requests or game writes."""
from base64 import b64encode
from html import escape
from urllib.parse import quote
from uuid import uuid4

from .jobs import job_path, load_order, with_captures
from .project import LIBRARY, identifier, local, read

FRAMES = {"design/preview.png":"대표 화면","asset/A.png":"기준광","asset/B.png":"약한 주광",
          "asset/basecolor.png":"기본색","asset/normal.png":"노멀","asset/orm.png":"ORM"}
LABELS = {"candidate":"검토 대기","revise":"수정 요청","approved":"작업 승인 기록","planned":"명세 확정",
          "invalid":"무결성 오류","incomplete":"진행 중 또는 중단"}


def render(root,items,portable=False):
    cards=[]
    for item in items:
        key=escape(item["id"])
        state=LABELS[item["status"]]
        if item["status"]=="invalid":
            cards.append(f'<article><h2>{key}</h2><p>{state} · {escape(item["reason"])}</p></article>')
            continue
        directory=job_path(root,item["id"])
        order=load_order(directory)
        links={"brief.md":"작업 명세"}
        frames=[]
        preview=False
        info=escape(order["subject"])
        if "maker" in item:
            files=with_captures(read(local(directory,"result.json")),item.get("captures",[]))["files"]
            for name,label in FRAMES.items():
                if name=="design/preview.png":
                    name=item["checks"].get("preview") or (name if name in files else "asset/A.png")
                if name not in files:
                    continue
                path=local(directory,name)
                src=("data:image/png;base64,"+b64encode(path.read_bytes()).decode() if portable
                     else "jobs/"+key+"/"+quote(name))
                if label==FRAMES["design/preview.png"]:
                    preview=True
                hidden="" if label==FRAMES["design/preview.png"] else " hidden"
                frames.append(f'<a href="{src}" data-view="{label}"{hidden} target="_blank">'
                              f'<img src="{src}" loading="lazy" alt="{escape(order["module"])} · {label}"></a>')
            if "asset/asset.fbx" in files:
                links["asset/asset.fbx"]="FBX"
                info=f'{item["checks"]["triangles"]:,} 삼각형'
            if item.get("design"):
                d=item["design"]
                info=f'{d["parts"]}개 부품 · 노브 {d["knobs"]}개 · '+info
                links["design/source.blend"]="Blender 원본"
            links["result.json"]="기록"
            if not portable:
                links.update({name:escape(name) for name in files if name not in links})
        actions="" if portable else " ".join(
            f'<a href="jobs/{key}/{quote(name)}">{title}</a>' for name,title in links.items())
        shape={"home":"탁상형 라디오","field":"휴대형 무전기","graphic":"공명 통신기"}
        asset=shape[order["radio"]["form"]] if order["radio"] else order["asset"]
        must="".join("<li>"+escape(line)+"</li>" for line in order["must"])
        reject="".join("<li>"+escape(line)+"</li>" for line in order["reject"])
        extra=escape(item.get("review",{}).get("note",""))
        summary=item.get("verification",{})
        info+=f' · {escape(order.get("view") or "기본")} · v{escape(order["studio_version"])}'
        if summary:
            info+="<br>"+escape(summary["summary"])
            extra+="".join("<p>"+escape(s)+"</p>" for s in summary["warnings"])
            states={"unmet":"미충족","unverified":"미검증","met":"충족"}
            extra+="".join("<p>"+escape(" · ".join((states[i["status"]],i["name"],i["reason"])))+"</p>"
                           for i in summary["items"])
        cards.append(f'''<article>
<div class="project">{escape(order["module"])}<small>{state}</small></div>
<div class="plate">{"".join(frames)}<span {"hidden" if preview else ""}>이 보기의 화면 없음</span></div>
<div class="body"><h2>{escape(asset)}</h2><p class="metric">{info}</p>
<p>{escape(order["direction"])}</p>
<details><summary>검토 기준</summary><b>필수 조건</b><ul>{must}</ul><b>반려 조건</b><ul>{reject}</ul>
{extra}<p class="metric">{key}</p></details><div class="links">{actions}</div></div></article>''')
    buttons="".join(f'<button type="button" aria-pressed="{str(i==0).lower()}">{title}</button>'
                    for i,title in enumerate(FRAMES.values()))
    template=(LIBRARY/"gallery.html").read_text(encoding="utf8")
    return template.replace("<!--buttons-->",buttons).replace("<!--cards-->","".join(cards) or "아직 등록된 작업이 없습니다.")


def publish(root,items,module):
    name="index" if not module else "gallery-"+identifier(module).upper()
    path=local(root,"Saved/DuDu/"+name+".html")
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix("."+uuid4().hex+".tmp")
    tmp.write_text(render(root,items),encoding="utf8")
    tmp.replace(path)
    return dict(gallery=str(path),jobs=len(items))
