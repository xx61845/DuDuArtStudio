"""Local diagnostic trials. The only deployable artifact is a choice of read-only advice."""
from contextlib import closing
import os
import sqlite3
import subprocess
import sys
import time
from uuid import uuid4

from . import __version__, feedback, orders
from .project import check, LIBRARY, sha

# No command, model text or remote issue can be installed as a hint.
ACTIONS = {
    "preview": "brief --preview로 미확정 조건을 조회하세요. 제작과 승인은 계속 보류합니다.",
    "profiles": "modules의 프로필 목록을 보고 의뢰에 해당하는 --profile을 명시하세요.",
    "scenes": "modules의 scenes에서 현재 프로필의 장면 키를 확인하세요.",
    "views": "modules의 views에서 선택한 장면에 연결된 구도 키를 확인하세요.",
    "references": "같은 조건의 brief --preview에서 errors의 참조 경로와 누락 사유를 확인하세요.",
    "inspect": "inspect로 기존 작업 상태를 먼저 확인하고 제출할 원본과 증거 경로를 점검하세요.",
}
# Two plausible hypotheses per symptom. Verification uses independent game fixtures.
OPTIONS = {
    "draft": ("preview","profiles"),
    "ambiguous_profile": ("profiles","scenes"),
    "scene": ("scenes","profiles"),
    "view": ("views","scenes"),
    "missing_reference": ("references","inspect"),
    "missing_input": ("inspect","references"),
}
V = __version__


def _eligible(operation,reason):
    if reason=="missing_input":
        return operation in ("submit","build")
    return reason in OPTIONS and operation in ("brief","plan","make")


def commands(sub):
    p=sub.add_parser("improve",allow_abbrev=False,help="로컬 진단 개선 상태와 격리 검증")
    g=p.add_mutually_exclusive_group()
    g.add_argument("--mode",choices=("off","shadow","auto"),help="이 PC의 현재 버전에 적용할 권한")
    g.add_argument("--run",action="store_true",help="미처리 문제 하나를 중립 입력으로 검증")
    g.add_argument("--suggest",choices=sorted(ACTIONS),help="AI가 제안한 조회 방법을 독립 검증")
    g.add_argument("--rollback",choices=sorted(OPTIONS))
    p.add_argument("--reason",choices=sorted(OPTIONS))


def _setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS policy(
            version PRIMARY KEY, mode, since, first_event, owner, expires)""")
        db.execute("INSERT OR IGNORE INTO policy VALUES (?,'off',0,0,'',0)",(V,))
        db.execute("""CREATE TABLE IF NOT EXISTS trials(
            version, reason, action, source, evidence, created, digest, verdict, state, elapsed_ms, start_after, control,
            PRIMARY KEY(version,reason,action))""")
        db.execute("""CREATE TABLE IF NOT EXISTS exposures(
            version, reason, intent, operation, start_event, PRIMARY KEY(version,reason,intent))""")


def _bundle():
    files=sorted(LIBRARY.parent.glob("*.py"))+sorted(LIBRARY.glob("*.json"))
    return orders.digest({p.name:sha(p) for p in files})


def _stamp(bundle, reason, action):
    return orders.digest([V,bundle,reason,action,ACTIONS[action]])


def _policy(db):
    return db.execute("SELECT * FROM policy WHERE version=?",(V,)).fetchone()


def _pause(db, state, reason=None):
    db.execute("""UPDATE trials SET state=? WHERE version=? AND state IN ('active','shadow')
                  AND (? IS NULL OR reason=?)""",(state,V,reason,reason))


def _guard(db, policy, bundle):
    if policy["mode"]=="off":
        return
    if feedback.has_gap(policy["since"]) or db.execute("""SELECT 1 FROM events WHERE rowid>?
        AND studio_version=? AND origin='real' AND reason='collection_gap'""",(policy["first_event"],V)).fetchone():
        _pause(db,"collection_gap")
        db.execute("UPDATE policy SET mode='off',owner='' WHERE version=?",(V,))
        return
    for row in db.execute("SELECT * FROM trials WHERE version=? AND state IN ('shadow','active')",(V,)).fetchall():
        reason,action=row["reason"],row["action"]
        if (action not in OPTIONS.get(reason,()) or row["verdict"]!="verified"
                or _stamp(bundle,reason,action)!=row["digest"]):
            _pause(db,"integrity_failed",reason)
        elif db.execute("""SELECT 1 FROM exposures x JOIN events e ON e.intent_id=x.intent
             AND e.operation=x.operation AND e.studio_version=x.version
             WHERE x.version=? AND x.reason=? AND e.rowid>x.start_event AND e.origin='real'
             AND e.surface='agent' AND e.reason='wrong_guidance'""",(V,reason)).fetchone():
            _pause(db,"rolled_back",reason)


def _queue(db):
    result=[]
    for row in db.execute("""SELECT reason, operation, count(DISTINCT intent_id) n, min(rowid) first_id
            FROM events WHERE origin='real' AND surface='cli' AND outcome='denied' AND studio_version=?
            GROUP BY reason,operation ORDER BY n DESC,first_id""",(V,)):
        reason=row["reason"]
        if not _eligible(row["operation"],reason) or any(c["reason"]==reason for c in result):
            continue
        past=db.execute("SELECT action,verdict FROM trials WHERE version=? AND reason=?",(V,reason)).fetchall()
        if any(v!="wrong_action" for _,v in past):
            continue
        remaining=[a for a in OPTIONS[reason] if a not in {p[0] for p in past}]
        if remaining:
            result.append(dict(reason=reason,intents=row["n"],actions=remaining,evidence=row["first_id"]))
    return result


def _run(db,reason,suggest):
    from .probes import verify
    owner=uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        policy=_policy(db)
        now=int(time.time())
        if policy["mode"]=="off":
            return "off"
        if policy["expires"]>now:
            return "busy"
        item=next((i for i in _queue(db) if reason is None or i["reason"]==reason),None)
        if not item:
            return "idle"
        reason=item["reason"]
        action=suggest or item["actions"][0]
        check(action in item["actions"],"이미 검사했거나 대상에 없는 조치입니다.")
        db.execute("UPDATE policy SET owner=?,expires=? WHERE version=?",(owner,now+60,V))
    # An interrupted trial has no effect. A later worker can reclaim the lease.
    started=time.monotonic()
    bundle=_bundle()
    control=None
    try:
        verdict=verify(reason,action)
        check(verdict in ("verified","wrong_action","unreproduced","contaminated"),"Unknown verdict")
        if suggest and len(item["actions"])==2 and verdict in ("verified","wrong_action"):
            # Compare first attempts only, before a failed probe reveals the answer.
            control=verdict if action==OPTIONS[reason][0] else verify(reason,OPTIONS[reason][0])
            if control not in ("verified","wrong_action"):
                verdict="evaluator_error"
    except Exception:
        verdict="evaluator_error"
    elapsed=int(1000*(time.monotonic()-started))
    with db:
        db.execute("BEGIN IMMEDIATE")
        policy=_policy(db)
        if policy["owner"]!=owner or policy["expires"]<=time.time():
            return "expired"
        if bundle!=_bundle():
            verdict="contaminated"
        state="rejected"
        if verdict=="verified":
            state="active" if policy["mode"]=="auto" else "shadow"
        db.execute("INSERT INTO trials VALUES (?,?,?,?,?,?,?,?,?,?,(SELECT coalesce(max(rowid),0) FROM events),?)",(
            V,reason,action,"agent" if suggest else "local",item["evidence"],now,
            _stamp(bundle,reason,action),verdict,state,elapsed,control))
        db.execute("UPDATE policy SET owner='',expires=0 WHERE version=?",(V,))
        _guard(db,policy,bundle)
    return verdict


def _status(db):
    policy=_policy(db)
    experiments=[dict(r) for r in db.execute("""SELECT reason,action,source,verdict,state,elapsed_ms,evidence
        FROM trials WHERE version=? ORDER BY rowid""",(V,))]
    effects=[dict(r) for r in db.execute("""SELECT x.reason,count(DISTINCT x.intent) shown,
        count(DISTINCT CASE WHEN e.reason=x.reason THEN x.intent END) repeated,
        count(DISTINCT CASE WHEN e.outcome='success' THEN x.intent END) subsequent_success
        FROM exposures x LEFT JOIN events e ON x.version=e.studio_version AND e.operation=x.operation
        AND e.intent_id=x.intent AND e.origin='real' AND e.rowid>x.start_event
        WHERE x.version=? GROUP BY x.reason""",(V,))]
    pairs=db.execute("""SELECT verdict,control FROM trials WHERE version=? AND verdict IN ('verified','wrong_action')
        AND control IN ('verified','wrong_action')""",(V,)).fetchall()
    strategy=dict(distinct_cases=len(pairs),agent_first_pass=sum(a=="verified" for a,_ in pairs),
                  local_first_pass=sum(b=="verified" for _,b in pairs),mode="observation_only")
    review = [r for r in feedback.reports(db) if r["origin"] == "real" and r["open_intents"]]
    return dict(version=V,mode=policy["mode"],pending=_queue(db),trials=experiments,effects=effects,
                strategy=strategy,development_review=review)


def execute(db,a):
    check(not a.reason or a.suggest or a.run,"--reason에는 --suggest 또는 --run이 필요합니다.")
    check(not a.suggest or a.reason,"--suggest에는 --reason이 필요합니다.")
    _setup(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        bundle=_bundle()
        _guard(db,_policy(db),bundle)
        if a.mode:
            # Explicit policy change cancels any outstanding lease.
            db.execute("""UPDATE policy SET mode=?,since=?,first_event=(SELECT coalesce(max(rowid),0) FROM events),
                          owner='',expires=0 WHERE version=?""",(a.mode,time.time(),V))
            if a.mode=="auto":
                db.execute("""UPDATE trials SET state='active',start_after=(SELECT coalesce(max(rowid),0) FROM events)
                              WHERE version=? AND state='shadow'""",(V,))
            else:
                _pause(db,"shadow")
        if a.rollback:
            _pause(db,"rolled_back",a.rollback)
    verdict=_run(db,a.reason,a.suggest) if a.run or a.suggest else None
    return dict(_status(db),result=verdict)


def guidance(operation,reason,*,background=True):
    """Best effort. Never change a denial, a job or the selected production version."""
    if not _eligible(operation,reason) or os.environ.get("DUDU_ORIGIN","real")!="real":
        return {}
    try:
        intent=feedback.intent_id()
        with closing(feedback.connect()) as db, db:
            _setup(db)
            db.execute("BEGIN IMMEDIATE")
            policy=_policy(db)
            if policy["mode"]=="off":
                return {}
            _guard(db,policy,_bundle())
            if _policy(db)["mode"]=="off":
                return {}
            event=db.execute("""SELECT max(rowid) FROM events WHERE origin='real' AND surface='cli'
                AND studio_version=? AND intent_id=? AND operation=? AND reason=?""",(V,intent,operation,reason)).fetchone()[0]
            if not event:
                return {}
            row=db.execute("SELECT action,start_after FROM trials WHERE version=? AND reason=? AND state='active'",(V,reason)).fetchone()
            if row and policy["mode"]=="auto":
                if db.execute("SELECT 1 FROM events WHERE intent_id=? AND rowid<=?",(intent,row["start_after"])).fetchone():
                    return {}
                db.execute("INSERT OR IGNORE INTO exposures VALUES (?,?,?,?,?)",(V,reason,intent,operation,event))
                return dict(guidance=dict(code=row[0],text=ACTIONS[row[0]]))
            case=next((c for c in _queue(db) if c["reason"]==reason),None)
            if not case:
                return {}
        # Give the current Codex session first choice. Recurrent issues also get a local fallback.
        if background and case["intents"]>=2 and policy["expires"]<=time.time():
            subprocess.Popen([sys.executable,"-IB","-m","artstudio.dudu","improve","--run","--reason",reason],
                cwd=sys.prefix,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return dict(improvement_pending=dict(reason=reason,actions=case["actions"]))
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError,RuntimeError):
        return {}
