"""DuDuArtStudio CLI and a separate read-only stdio service."""
import argparse
from contextlib import closing
import csv
from functools import wraps
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any
from uuid import uuid4

from . import jobs, orders, hosts, knowledge, feedback, improve, exchange, __version__
from .workspace import discover, initialize, settings, require_version, readable, HOME
from .project import LIBRARY, local, read, save, check


def catalog(root):
    cfg=settings(root)
    items=[]
    errors=[]
    for key,path in orders.modules(root).items():
        try:
            p=orders.profile(root,key)
            items.append(dict(id=key,title=p["title"],draft=p["draft"],scenes=list(p["scenes"]),
                              views={k:list(s.get("views",{})) for k,s in p["scenes"].items()},
                              file=str(path.relative_to(root)),profile_sha256=orders.digest(p)))
        except (ValueError, KeyError, OSError, TypeError, AttributeError) as e:
            errors.append(dict(profile=key,error=str(e)))
    try:
        active=orders.selection(root)["id"]
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as e:
        active=None
        errors.append(dict(error=str(e)))
    return dict(**cfg,root=str(root),installed=__version__,active=active,
                modules=items,kinds=list(orders.ROUTES),errors=errors)


def refresh(root):
    from .profile_report import generate
    try:
        return generate(root)
    except (OSError,KeyError,ValueError,TypeError,AttributeError) as e:
        print(f"프로필 설명서 갱신 실패. dudu report로 재시도하세요. {e}",file=sys.stderr)
        return dict(report=None)


def research(root,term,module,*,shared_only=False,kind=None,scene=None):
    check(term.strip(),"Specify a search term")
    rows = []
    if not shared_only:
        profile = orders.selection(root,module)
        check(scene is None or scene in profile["scenes"], "프로필에 없는 장면입니다. "+str(scene))
        rows = [r for r in profile["references"] if orders.applies(r,kind,scene)]
    for dept in read(LIBRARY/"departments.json").values():
        rows.extend(dict(ref,department=dept["name"]) for ref in dept["references"])
    with (LIBRARY/"sources.csv").open(encoding="utf-8-sig",newline="") as f:
        rows.extend(dict(id=r["ID"],department=r["분야"],title=r["자료"],url=r["주소"],lesson=r["적용"])
                    for r in csv.DictReader(f))
    return [r for r in rows if term.strip().casefold() in " ".join(v for v in r.values() if isinstance(v,str)).casefold()]


def parser():
    p=argparse.ArgumentParser(prog="dudu",description="DuDuArtStudio · 게임 프로젝트 아트 제작 및 검토")
    p.add_argument("--workspace",type=Path,help="게임 루트 (생략하면 현재 위치에서 탐색)")
    p.add_argument("--version",action="version",version=__version__)
    sub=p.add_subparsers(dest="cmd",required=True)
    knowledge.commands(sub)
    feedback.commands(sub)
    improve.commands(sub)
    exchange.commands(sub)
    sub.add_parser("audit",help="설명서와 작업 기록의 수집 누락을 읽기 전용으로 확인")
    sp=sub.add_parser("init",help="게임 루트에 첫 프로필 초안 생성")
    sp.add_argument("project_id")
    sp.add_argument("--profile",default="Main")
    sub.add_parser("add-profile",help="프로필 초안 추가").add_argument("name")
    sub.add_parser("report",help="오프라인 프로필 설명서 생성")
    sub.add_parser("decisions",help="게임별 검토 근거와 로컬 원본 검증 여부").add_argument("--profile")
    sp=sub.add_parser("studio",help="로컬 Studio 화면 실행")
    sp.add_argument("--port",type=int,default=0,help="루프백 포트. 기본값은 빈 포트 자동 선택")
    sp.add_argument("--no-browser",action="store_true")
    sub.add_parser("modules",help="프로필·장면과 작업 종류")
    sub.add_parser("doctor",help="설치 환경과 프로필 검사")
    sub.add_parser("use",help="다음 의뢰의 기본 프로필 선택").add_argument("profile",metavar="PROFILE")
    sp=sub.add_parser("research",help="참고 자료 찾기")
    sp.add_argument("term")
    scope=sp.add_mutually_exclusive_group()
    scope.add_argument("--profile")
    scope.add_argument("--shared-only",action="store_true",help="공통 자료만 검색")
    sp.add_argument("--kind",choices=orders.ROUTES)
    sp.add_argument("--scene")
    for cmd,helptext in [("brief","제작 명세 미리보기"),("plan","명세를 고정하고 작업 ID 발급"),
                         ("make","라디오 명세 확정 후 Blender 제작")]:
        sp=sub.add_parser(cmd,help=helptext)
        sp.add_argument("asset",help="에셋 이름. radio는 내장 원본 제작 지원")
        sp.add_argument("--kind",choices=orders.ROUTES)
        sp.add_argument("--profile",help="이번 의뢰에만 사용할 프로필")
        sp.add_argument("--scene",default="default")
        sp.add_argument("--view")
        sp.add_argument("--request",default="",help="작가에게 전달할 요청. 자동 생성기는 구조화한 설정만 적용")
        sp.add_argument("--knobs",type=int,choices=range(1,4))
        if cmd=="brief":
            sp.add_argument("--preview",action="store_true",help="초안과 미확정 조건 조회. 제작 지문 없음")
        else:
            sp.add_argument("--expect",help="brief의 brief_sha256과 일치할 때만 작업 시작")
            sp.add_argument("--parent",help="이전 작업 ID를 지정해 수정안으로 연결")
    for cmd in ("build","submit"):
        manual=cmd=="submit"
        sp=sub.add_parser(cmd,help="외부 제작물과 근거 접수" if manual else "고정한 명세로 제작 또는 소품 베이크")
        sp.add_argument("id")
        sp.add_argument("--source",required=manual,help="작업공간 상대 경로")
        sp.add_argument("--maker",required=manual,help="제작자 또는 모델 버전")
        sp.add_argument("--rights",required=manual)
        if manual:
            sp.add_argument("--evidence",action="append",required=True,help="상대경로, 여러 번 지정 가능")
    sub.add_parser("inspect",help="작업 상태와 무결성 확인").add_argument("id")
    sp=sub.add_parser("review",help="검토자가 후보의 채택 또는 수정 사유 기록")
    sp.add_argument("id")
    sp.add_argument("decision",choices=["approved","revise"])
    sp.add_argument("--reviewer",required=True)
    sp.add_argument("--note",required=True)
    sp=sub.add_parser("compare",help="명세·제작자·결과와 촬영 차이 확인")
    sp.add_argument("first")
    sp.add_argument("second")
    for cmd,helptext in [("jobs","전체 작업 상태"),("library","채택된 미술 기준작"),
                         ("gallery","현재 후보와 기준작을 로컬 HTML로 보기")]:
        sub.add_parser(cmd,help=helptext).add_argument("--profile")
    return p


def execute(a):
    cmd=a.cmd
    if cmd=="feedback":
        return feedback.execute(a)
    if cmd in ("improve","sync"):
        with closing(feedback.connect()) as db:
            return (improve if cmd=="improve" else exchange).execute(db,a)
    if cmd=="research" and a.shared_only:
        check(not (a.scene or a.kind),"공통 검색에서는 프로젝트 범위를 지정하지 마세요.")
        return research(None,a.term,None,shared_only=True)
    root=(a.workspace or Path.cwd()).resolve()
    check(root.is_dir(),"Use an existing workspace")
    if cmd=="init":
        path=initialize(root,a.project_id,a.profile)
        return dict(profile=str(path),**refresh(root),draft=True)
    detected=discover(root)
    check(a.workspace is None or root==detected,"--workspace에는 게임 루트를 지정하세요.")
    root=detected
    if cmd in ("modules","doctor"):
        result=catalog(root)
        if cmd=="doctor":
            try:
                result["blender"]=hosts.blender()[1]
            except (ValueError,OSError,subprocess.SubprocessError) as e:
                result.update(blender=None,blender_error=str(e))
            result["python"]=sys.version.split()[0]
            result["departments"]=list(read(LIBRARY/"departments.json"))
        return result
    if cmd=="research":
        readable(root)
        return research(root,a.term,a.profile,kind=a.kind,scene=a.scene)
    if not getattr(a,"preview",False):
        cfg=require_version(root)
    if cmd=="audit":
        from .audit import audit
        return audit(root)
    if cmd=="decisions":
        return jobs.decisions(root,orders.selection(root,a.profile)["id"])
    if cmd=="report":
        from .profile_report import generate
        return generate(root)
    if cmd=="add-profile":
        path=initialize(root,None,a.name)
        return dict(profile=str(path),**refresh(root),draft=True)
    if cmd=="studio":
        from .studio import run
        return run(root,a.port,not a.no_browser)
    if cmd=="use":
        cfg["default_profile"]=orders.profile(root,a.profile)["id"]
        save(local(root,HOME+"/project.json"),cfg)
        return dict(**cfg,**refresh(root))
    if cmd in ("lesson","lessons","propose"):
        return knowledge.execute(root,a)
    if cmd in ("brief","plan","make"):
        kind=a.kind or ("radio" if a.asset.lower()=="radio" else "prop")
        order=orders.brief(root,a.asset,module=a.profile,kind=kind,scene=a.scene,view=a.view,
                           request=a.request,knobs=a.knobs,preview=cmd=="brief" and a.preview)
        if cmd=="brief":
            return order if a.preview else dict(**order,brief_sha256=orders.digest(order))
        if a.expect is not None:
            check(orders.digest(order)==a.expect,"미리보기 후 명세가 변경됐습니다. 다시 확인하세요.")
        check(cmd!="make" or kind=="radio","Use plan and then build --source or submit for this kind")
        planned=jobs.plan(root,order,parent=a.parent)
        if cmd=="plan":
            return dict(**planned,**refresh(root))
        print("Job "+planned["id"],file=sys.stderr,flush=True)
        a.id=planned["id"]
    if cmd in ("make","build","submit"):
        args={} if cmd=="make" else dict(source=a.source,maker=a.maker,rights=a.rights,
                                         evidence=getattr(a,"evidence",()),manual=cmd=="submit")
        try:
            result=jobs.produce(root,a.id,**args)
        finally:
            report=refresh(root)
        return dict(**result,**report)
    if cmd=="inspect":
        return jobs.inspect(root,a.id)
    if cmd=="review":
        result=jobs.review(root,a.id,a.decision,a.reviewer,a.note)
        return dict(**result,**refresh(root))
    if cmd=="compare":
        return jobs.compare(root,a.first,a.second)
    module=orders.selection(root,a.profile)["id"] if cmd=="library" or a.profile else None
    items=[x for x in jobs.inventory(root) if not module or x.get("module")==module]
    if cmd=="gallery":
        from .gallery import publish
        return publish(root,items,module)
    return [x for x in items if cmd!="library" or x["status"]=="approved"]


def arguments():
    try:
        return parser().parse_args()
    except SystemExit as error:
        if error.code==2:
            feedback.record("cli","launch","denied","validation")
        raise


def main(args=None):
    sys.stdout.reconfigure(encoding="utf-8")
    args=args or arguments()
    if args.cmd!="sync":
        os.environ.pop("DUDU_GITHUB_TOKEN",None)
    operation="preview" if getattr(args,"preview",False) else args.cmd
    if operation=="studio":
        os.environ.pop("DUDU_INTENT",None)
    else:
        os.environ.setdefault("DUDU_INTENT",uuid4().hex)
    admin=operation in ("feedback","sync","improve")
    try:
        result=execute(args) if admin else feedback.observe("cli",operation,lambda:execute(args))
        if result is not None:
            print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    except (OSError,KeyError,ValueError,TypeError,AttributeError,RuntimeError,subprocess.SubprocessError,sqlite3.Error) as e:
        error=dict(status="error",reason=str(e))
        if not admin:
            error.update(improve.guidance(operation,feedback.classify(e)[1]))
        print(json.dumps(error,ensure_ascii=False))
        return 2
    return 0


def serve():
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    ap=argparse.ArgumentParser(prog="dudu-mcp")
    ap.add_argument("--workspace",type=Path,required=True)
    ap.add_argument("--profile",required=True)
    args=ap.parse_args()
    root=args.workspace.resolve()
    def connect():
        check(discover(root)==root,"Select a game root")
        return require_version(root)["project_id"],orders.profile(root,args.profile)["id"]
    project_id,module=feedback.observe("mcp","launch",connect)
    server=MCPServer("DuDuArtStudio · "+module)

    def scoped(fn):
        @wraps(fn)
        def invoke(*args,**kwargs):
            def call():
                if require_version(root)["project_id"] != project_id:
                    raise ToolError("Workspace changed")
                return fn(*args,**kwargs)
            op="preview" if kwargs.get("preview") else fn.__name__
            return feedback.observe("mcp",op,call)
        return invoke

    @server.tool()
    @scoped
    def brief(asset:str,kind:str,scene:str="default",view:str|None=None,request:str="",preview:bool=False) -> dict[str,Any]:
        """Read a project art brief, department procedures, required evidence and references."""
        try:
            return orders.brief(root,asset,module=module,kind=kind,scene=scene,view=view,request=request,preview=preview)
        except ValueError as e:
            raise ToolError(str(e)) from e

    @server.tool()
    @scoped
    def job(key:str) -> dict[str,Any]:
        """Read the immutable brief and state of an existing job within this profile."""
        folder=jobs.job_path(root,key)
        if not key.startswith(module.lower()+"-"):
            raise ToolError("Other profile")
        order=jobs.load_order(folder)
        check(order["module"]==module,"Other profile")
        return dict(brief=order,state=jobs.inspect(root,key))

    @server.tool()
    @scoped
    def sources(term:str) -> list[dict]:
        """Find studio and profile research by title or keyword."""
        return research(root,term,module)

    @server.tool()
    @scoped
    def library() -> list[dict]:
        """List only human-accepted art references belonging to this profile."""
        return [x for x in jobs.inventory(root) if x.get("module")==module and x["status"]=="approved"]

    server.run(transport="stdio")


if __name__=="__main__":
    sys.exit(main())
