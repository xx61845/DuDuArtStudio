"""Loopback Studio interface to the same sealed orders as the CLI."""
import logging
from pathlib import Path
import secrets
import shutil
import socket
from tempfile import TemporaryDirectory
import threading
from time import monotonic
import webbrowser

from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders, UploadFile
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Route
import uvicorn

from . import __version__, feedback, jobs, orders
from .dudu import refresh
from .workspace import require_version
from .project import LIBRARY, check, local, parse

STATIC = {"studio.css", "studio.js", "viewer.js", "viewer.vendor.js", "logo.svg"}
CSP = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
       "connect-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; "
       "base-uri 'none'; form-action 'none'")


def error(request, exc):
    request.scope["outcome"]=feedback.classify(exc)
    if isinstance(exc, HTTPException):
        return JSONResponse({"error": str(exc.detail)}, exc.status_code)
    return JSONResponse({"error": str(exc) or "작업 기록이나 입력값을 확인하세요."}, 400)


def new_brief(root, data):
    check(isinstance(data, dict) and "asset" in data and not set(data).difference(
        {"module","kind","asset","scene","view","request","knobs","parent","based_on","requirements","digest"}),
        "의뢰 필드를 확인하세요.")
    requirements = data.get("requirements")
    if isinstance(requirements, dict) and isinstance(requirements.get("research"), str):
        # Parse editor text here so duplicate JSON keys cannot disappear in the browser.
        try:
            requirements["research"] = parse(requirements["research"], "research")
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"자료 선택 근거의 JSON 형식을 확인하세요. {exc}") from exc
    brief = orders.brief(root,**{k:v for k,v in data.items() if k!="digest"})
    return brief, orders.digest(brief)


def prepare_files(form, folder, root, manual):
    maker, rights = form.get("maker"), form.get("rights")
    check(orders.words(maker) and orders.words(rights), "제작자와 사용 권한을 입력하세요.")
    evidence = form.getlist("evidence")
    check(bool(evidence) == manual, "접수할 검토 자료를 확인하세요.")
    names = []
    for part in [form.get("source"), *evidence]:
        check(isinstance(part, UploadFile) and part.size and part.filename and
              not any(c in part.filename for c in '/\\:<>"|?*') and
              all(ord(c) >= 32 for c in part.filename), "비어 있거나 유효하지 않은 파일입니다.")
        target = local(folder, part.filename)
        check(not target.exists(), "중복된 이름의 파일이 있습니다.")
        with target.open("xb") as stream:
            shutil.copyfileobj(part.file, stream)
        names.append(target.relative_to(root).as_posix())
    if not manual:
        check(Path(names[0]).suffix.lower() in (".blend", ".obj", ".fbx"), "BLEND, OBJ, FBX를 선택하세요.")
    result = dict(source=names[0], evidence=names[1:], maker=maker, rights=rights, manual=manual)
    if manual:
        result.update(preview=form.get("preview") or None, labels=parse(form.get("labels") or "{}","labels"))
    return result


def failure_help(folder, reason):
    clues = {
        "BLENDER_EXE": "Blender 5.3.1 이상 5.3 계열의 실행 파일 위치를 확인하세요.",
        "host memory": "사용 가능한 메모리를 확보한 뒤 새 의뢰로 다시 시작하세요.",
        "No renderable static mesh faces": "표시할 정적 메시가 없습니다. 면이 있고 렌더링 가능한 원본으로 다시 시도하세요.",
        "degenerate triangle": "면적이 없는 삼각형이나 잘못된 좌표를 원본에서 정리하세요.",
        "unresolved image": "누락된 재질 이미지를 원본에 포함해 주세요.",
        "expected Principled BSDF": "Principled BSDF가 재질 출력에 연결된 원본을 준비하세요.",
    }
    log = local(folder, "host.log")
    if log.is_file():
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 8192))
            reason += f.read().decode("utf8", "replace")
    return next((tip for text, tip in clues.items() if text in reason),
                "오류 기록과 입력 파일을 확인한 뒤 새 작업으로 시도하세요.")


def create_app(root, origin, stop=None):
    root = root.resolve()
    check(root.is_dir(), "작업공간을 확인하세요.")
    project_id = require_version(root)["project_id"]
    token = secrets.token_urlsafe(32)
    active = set()
    lock = threading.Lock()

    def index(request):
        page = (LIBRARY/"studio.html").read_text(encoding="utf8")
        return HTMLResponse(page.replace("__TOKEN__", token).replace("__VERSION__", __version__))

    def static(request):
        name = request.path_params["name"]
        if name not in STATIC:
            raise HTTPException(404)
        return FileResponse(LIBRARY/name)

    def catalog(request):
        profiles = [orders.profile(root, key) for key in orders.modules(root)]
        return JSONResponse(dict(modules=profiles, kinds=list(orders.ROUTES), workspace=project_id,
                                 active=orders.selection(root)["id"]))

    def state(item):
        key = item["id"]
        if item["status"] == "invalid":
            return item
        folder = jobs.job_path(root, key)
        item["running"] = key in active and item["status"] in ("planned", "incomplete")
        if item["running"]:
            item["phase"] = ("verify" if (folder/"asset/receipt.json").exists() else
                             "bake" if (folder/"input.json").exists() else
                             "source" if (folder/"radio.json").exists() else "start")
        if item.get("design"):
            item["preview"] = "design/preview.png"
        elif "checks" in item:
            checks = item["checks"]
            item["preview"] = "asset/A.png" if "triangles" in checks else checks.get("preview")
        return item

    def inventory(request):
        items = [state(item) for item in jobs.inventory(root)]
        return JSONResponse(sorted(items, key=lambda x: x.get("created", ""), reverse=True))

    def detail(request):
        key = request.path_params["key"]
        item, brief, result = jobs.snapshot(root,key)
        state(item)
        item.update(brief=brief, files=[])
        if item.get("failure"):
            item["failure"]["tip"] = failure_help(jobs.job_path(root,key), item["failure"]["reason"])
        if "maker" in item:
            result = jobs.with_captures(result,item["captures"])
            item.update(files=list(result["files"]), rights=result["rights"], finished=result["finished"])
        return JSONResponse(item)

    def file(request):
        key, name = request.path_params["key"], request.path_params["name"]
        folder = jobs.job_path(root, key)
        item, _, result = jobs.snapshot(root,key)
        if name not in {"brief.md", "brief.json"}:
            check(result and name in jobs.with_captures(result,item["captures"])["files"] and
                  name.startswith(("asset/", "design/", "inputs/", "captures/")), "이 작업의 검증된 파일이 아닙니다.")
        path = local(folder, name)
        if path.suffix.lower() == ".png":
            return FileResponse(path, media_type="image/png")
        return FileResponse(path, media_type="application/octet-stream", filename=path.name)

    def compare(request):
        a, b = request.path_params["a"], request.path_params["b"]
        pair = [request.query_params.get(k) for k in ("left","right")]
        result = jobs.compare(root, a, b, pair=pair if any(k is not None for k in pair) else None)
        check(result["before"]["module"] == result["after"]["module"], "같은 프로젝트의 작업을 선택하세요.")
        return JSONResponse(result)

    async def plan(request):
        data = parse(await request.body(),"brief")
        brief, digest = await run_in_threadpool(new_brief, root, data)
        if request.url.path == "/api/brief":
            return JSONResponse(dict(brief=brief, digest=digest, changes=brief.get("changes",{}),
                                     warnings=brief["warnings"]))
        check(digest == data.get("digest"), "조건이 바뀌었습니다. 의뢰서를 다시 확인하세요.")
        planned=await run_in_threadpool(jobs.plan, root, brief, expect=digest)
        request.scope["job_id"]=planned["id"]
        request.scope["outcome"]=feedback.result("plan",await run_in_threadpool(refresh,root))
        return JSONResponse(planned)

    async def review(request):
        data = await request.json()
        key = request.path_params["key"]
        check(isinstance(data, dict) and data.get("confirm") == key, "검토할 작업 ID를 다시 확인하세요.")
        result = await run_in_threadpool(jobs.review, root, key, data["decision"], data["reviewer"], data["note"])
        request.scope["job_id"]=key
        report=await run_in_threadpool(refresh,root)
        request.scope["outcome"]=feedback.result("review",dict(**result,**report))
        return JSONResponse(result)

    def finish(key, temp, args):
        def process():
            try:
                result=jobs.produce(root,key,**args)
            finally:
                report=refresh(root)
            return dict(**result,**report)
        try:
            feedback.observe("web","produce",process)
        except Exception:
            logging.exception("Studio job failed: %s", key)
        finally:
            active.discard(key)
            lock.release()
            if temp:
                temp.cleanup()

    async def produce(request):
        key = request.path_params["key"]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "다른 제작이 진행 중입니다. 완료된 뒤 저장된 의뢰에서 시작하세요.")
        temp = None
        try:
            job, order, _ = jobs.snapshot(root, key)
            check(job["status"] == "planned", "이미 시작한 작업입니다. 새 수정안을 만드세요.")
            args = {}
            async with request.form(max_files=16, max_fields=5) as form:
                mode = form.get("mode")
                if mode!="submit":
                    jobs.verification.guard_static(order)
                if mode == "radio":
                    check(job["kind"] == "radio" and set(form) == {"mode"}, "라디오 제작 조건을 확인하세요.")
                else:
                    check(mode == "submit" or (mode == "bake" and job["kind"] == "prop"), "제작 방식을 확인하세요.")
                    temp = TemporaryDirectory(dir=local(root, "Saved/DuDu"))
                    args = await run_in_threadpool(prepare_files, form, Path(temp.name), root, mode == "submit")
            active.add(key)
            return JSONResponse(dict(id=key), 202, background=BackgroundTask(finish, key, temp, args))
        except BaseException:
            lock.release()
            if temp:
                temp.cleanup()
            raise

    async def shutdown(request):
        if lock.locked() or not stop:
            raise HTTPException(409, "제작이 끝난 뒤 실행 창에서 종료하세요.")
        stop()
        return JSONResponse({"stopped": True})

    routes = [
        Route("/", index), Route("/static/{name}", static),
        Route("/api/catalog", catalog), Route("/api/jobs", inventory), Route("/api/job/{key}", detail),
        Route("/file/{key}/{name:path}", file), Route("/api/compare/{a}/{b}", compare),
        Route("/api/brief", plan, methods=["POST"]), Route("/api/plan", plan, methods=["POST"]),
        Route("/api/produce/{key}", produce, methods=["POST"]), Route("/api/review/{key}", review, methods=["POST"]),
        Route("/api/shutdown", shutdown, methods=["POST"]),
    ]
    app = Starlette(routes=routes, exception_handlers={
        e: error for e in (ValueError, TypeError, KeyError, AttributeError, OSError, HTTPException)
    })

    async def guarded(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        req = Request(scope)
        h = req.headers
        if req.url.path != "/api/shutdown":
            try:
                check(require_version(root)["project_id"] == project_id, "게임 연결이 변경됐습니다.")
            except (KeyError, TypeError, ValueError, OSError):
                return await JSONResponse({"error":"게임 연결을 다시 확인하세요."}, 409)(scope, receive, send)
        if (h.get("host") != origin.removeprefix("http://") or
                h.get("sec-fetch-site", "") not in ("", "same-origin", "none") and req.url.path != "/"):
            return await JSONResponse({"error": "로컬 주소에서 열어 주세요."}, 403)(scope, receive, send)
        if req.method == "POST":
            upload = req.url.path.startswith("/api/produce/")
            expected = "multipart/form-data" if upload else "application/json"
            if (h.get("origin") != origin or h.get("x-studio-token") != token or
                    h.get("content-type", "").split(";")[0] != expected):
                return await JSONResponse({"error": "연결이 변경되었습니다. 화면을 새로고침하세요."}, 403)(scope, receive, send)
            count = h.get("content-length", "")
            if not count.isdecimal() or len(count)>10 or int(count) > (512*1024**2 if upload else 65536):
                return await JSONResponse({"error": "요청 크기를 확인하세요. 파일은 합계 512MB 미만입니다."}, 413)(scope, receive, send)

        started=monotonic()
        async def secure_send(message):
            if message["type"] == "http.response.start":
                if req.url.path.startswith("/api/"):
                    action=req.url.path.split("/")[2]
                    if action in {"catalog","jobs","job","compare","brief","plan","produce","review"}:
                        result=scope.get("outcome",("success","ok") if message["status"]<400 else ("error","unhandled"))
                        await run_in_threadpool(feedback.record,"web","queue" if action=="produce" else action,*result,
                                                duration_ms=int((monotonic()-started)*1000),job_id=scope.get("job_id"))
                headers = MutableHeaders(scope=message)
                headers.update({"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
                                "Cross-Origin-Resource-Policy": "same-origin", "Referrer-Policy": "no-referrer",
                                "Cache-Control": "no-store"})
            await send(message)
        await app(scope, receive, secure_send)
    return guarded


def run(root, port, open_browser):
    check(0 <= port < 65536, "잘못된 포트 번호입니다.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
        sock.listen()
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        def stop():
            server.should_exit = True

        app = create_app(root, origin, stop)
        print(f"DuDu Art Studio    {origin}/\nWorkspace    {root}\nCtrl+C to stop", flush=True)
        if open_browser:
            threading.Thread(target=webbrowser.open, args=(origin+"/",), daemon=True).start()
        config = uvicorn.Config(app, host="127.0.0.1", proxy_headers=False, ws="none", access_log=False)
        server = uvicorn.Server(config)
        server.run(sockets=[sock])
