"""Dispatch the plugin to an installed, game-pinned CLI. Never run code from a game."""
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

from . import __version__, dudu, feedback
from .workspace import PLUGIN_OPERATIONS, discover, readable
from .project import check


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if os.environ.get("DUDU_FEEDBACK") != "off" and not os.environ.get("DUDU_FEEDBACK"):
        flag = Path(sys.prefix).parent/"missing-runner.flag"
        if flag.is_file() and feedback.record("launcher","launch","error","missing_runner"):
            try:
                flag.unlink(missing_ok=True)
            except OSError:
                pass
    a=dudu.arguments()
    if a.cmd in PLUGIN_OPERATIONS or getattr(a,"preview",False):
        return dudu.main(a)
    os.environ.pop("DUDU_GITHUB_TOKEN",None)
    started=monotonic()
    try:
        base=(a.workspace or Path.cwd()).resolve()
        root=discover(base)
        check(a.workspace is None or base==root,"--workspace에는 게임 루트를 지정하세요.")
        version=readable(root)["studio_version"]
        if version!=__version__:
            check(not (a.cmd=="lessons" and a.archive), f"지정판 {version}에서 보관본 조회를 지원하지 않습니다.")
        if version in ("1.0.0","1.1.0"):
            unsupported = (a.cmd in {"pack","restore","capture"} or hasattr(a,"requirements")
                           or getattr(a,"based_on",None) or (a.cmd=="brief" and a.parent)
                           or any(getattr(a,k,None) for k in ("representative","labels","pair"))
                           or (a.cmd=="jobs" and a.asset)
                           or (a.cmd in {"brief","make","plan"} and any(k in vars(a) and vars(a)[k] in ("",None)
                                                                       for k in ("view","knobs","request"))))
            check(not unsupported,f"지정판 {version}에서 지원하지 않는 옵션입니다. 2.0.0의 기능을 확인하세요.")
    except (OSError,ValueError,TypeError,KeyError) as exc:
        feedback.record("launcher",a.cmd,*feedback.classify(exc))
        print(json.dumps(dict(status="error",reason=str(exc)),ensure_ascii=False))
        return 2
    if version==__version__:
        return dudu.main(a)
    print(f"DuDu 실행기 {__version__} · 프로젝트 지정판 {version} 호출",file=sys.stderr)
    executable=Path(sys.prefix).parent/version/"Scripts"/"python.exe"
    command=[executable,"-IB","-X","utf8","-m","artstudio.dudu",*sys.argv[1:]]
    try:
        if version!="1.0.0" or a.cmd=="studio":
            return subprocess.call(command)
        # 1.0.0 predates local observations. Forward its original JSON intact.
        proc=subprocess.run(command,stdout=subprocess.PIPE)
    except OSError:
        feedback.record("launcher","launch","error","missing_runner",studio_version=version)
        print(json.dumps(dict(status="error",reason=f"Install DuDuArtStudio {version} on this PC.")))
        return 2
    sys.stdout.buffer.write(proc.stdout)
    try:
        data=json.loads(proc.stdout)
    except (ValueError,UnicodeError):
        data=None
    status=feedback.result(a.cmd,data)
    if a.cmd=="report" and status[0]=="success":
        # 1.0.0 did not include scene errors in its CLI result.
        status=("unknown","unknown")
    if proc.returncode:
        status=(feedback.classify(ValueError(data["reason"])) if proc.returncode==2 and isinstance(data,dict)
                and "reason" in data else ("error","unhandled"))
    feedback.record("launcher",a.cmd,*status,studio_version=version,
                    duration_ms=int(1000*(monotonic()-started)),job_id=data.get("id") if isinstance(data,dict) else None)
    return proc.returncode


if __name__=="__main__":
    sys.exit(main())
