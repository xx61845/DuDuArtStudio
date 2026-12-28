"""Explicit, one-way summaries. GitHub issues never enter local execution or evaluation."""
from contextlib import closing
from http.client import HTTPSConnection, HTTPException
import json
import os
import re
import time
from uuid import uuid4

from . import __version__
from .feedback import OPERATIONS
from .project import check

CODES = ("missing_feature", "manual_conversion", "duplicate_input", "missing_diagnostic",
         "wrong_scope", "missing_view", "missing_runner", "version_mismatch")
BANDS = ("1", "2-4", "5-19", "20+")


def commands(sub):
    sp = sub.add_parser("sync", allow_abbrev=False, help="비공개 GitHub 이슈 상태 조회. --publish 사용 시에만 전송")
    sp.add_argument("--repo", required=True, metavar="OWNER/REPO")
    sp.add_argument("--publish", choices=CODES, help="현 버전 실사용 문제 한 종류를 구간 집계해 최대 한 건 등록")


def execute(db, a):
    return sync(db, a.repo, a.publish)


class _Limited(Exception):
    pass


def _request(path, data=None):
    # A fixed HTTPS origin and no redirects keep the token out of issue-supplied links.
    token = os.environ.get("DUDU_GITHUB_TOKEN", "")
    check(re.fullmatch(r"[\w.-]+", token, re.ASCII), "DUDU_GITHUB_TOKEN이 필요합니다.")
    headers = {"User-Agent": "DuDuArtStudio/" + __version__, "Authorization": "Bearer " + token,
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10",
               "Content-Type": "application/json"}
    with closing(HTTPSConnection("api.github.com", timeout=8)) as client:
        client.request("POST" if data else "GET", path, json.dumps(data) if data else None, headers)
        response = client.getresponse()
        exhausted = response.getheader("X-RateLimit-Remaining") == "0"
        if response.status in (403, 429) or exhausted:
            try:
                reset = int(response.getheader("X-RateLimit-Reset", "0")) if exhausted else 0
                after = int(response.getheader("Retry-After", "0"))
            except ValueError:
                raise _Limited(0) from None
            raise _Limited(max(reset, int(time.time()) + after + 1))
        check(response.status == (201 if data else 200), f"GitHub HTTP {response.status}")
        raw = response.read(8_000_001)
        check(len(raw) <= 8_000_000, "GitHub 응답 크기 초과")
        try:
            return json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError("GitHub 응답을 해석할 수 없습니다.") from None


def _accept(groups, issue):
    if not isinstance(issue, dict) or "pull_request" in issue:
        return
    title, body, number, state = (issue.get(k) for k in ("title", "body", "number", "state"))
    if not (isinstance(title, str) and type(number) is int and number > 0 and state in ("open", "closed")):
        return
    match = re.fullmatch(r"\[DuDu/1\] ([a-z_-]+) ([a-z_-]+) ([0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4})", title)
    if not match or match[1] not in OPERATIONS or match[2] not in CODES:
        return
    for band in BANDS:
        if body == "Affected requests (first report): " + band:
            group = groups.setdefault(title, dict(operation=match[1], reason=match[2], version=match[3],
                                                  requests=band, number=number, state=state, duplicates=[]))
            if number != group["number"] and number not in group["duplicates"]:
                group["duplicates"].append(number)
            return


def _exchange(db, repo, publish, lease):
    path = "/repos/" + repo
    meta = _request(path)
    check(isinstance(meta, dict) and meta.get("private") is True and meta.get("visibility") == "private"
          and meta.get("has_issues") is True and str(meta.get("full_name")).lower() == repo,
          "요청한 비공개 저장소와 Issues 설정을 확인하세요.")
    groups = {}
    # shortcut: stop before posting if the private tracker outgrows a full 1,000-item scan.
    for page in range(1, 12):
        rows = _request(path + f"/issues?state=all&sort=created&direction=asc&per_page=100&page={page}")
        check(isinstance(rows, list) and len(rows) <= 100 and (page <= 10 or not rows),
              "GitHub 이슈 목록을 모두 확인하지 못했습니다.")
        for issue in rows:
            _accept(groups, issue)
        if len(rows) < 100:
            break
    sent = None
    if publish:
        # The append-only event log is the outbox. Reconcile before every write, including after a crash.
        candidates = db.execute("""SELECT operation, count(DISTINCT intent_id) AS n FROM events
            WHERE origin='real' AND studio_version=? AND reason=? AND outcome IN ('partial','error','denied')
            GROUP BY operation ORDER BY n DESC, operation""", (__version__, publish)).fetchall()
        for operation, n in candidates:
            title = f"[DuDu/1] {operation} {publish} {__version__}"
            if not n or operation not in OPERATIONS or title in groups or db.execute(
                    "SELECT 1 FROM github_sent WHERE repo=? AND title=?", (repo, title)).fetchone():
                continue
            check(db.execute("SELECT 1 FROM github_sync WHERE repo=? AND lease=? AND until>?",
                             (repo, lease, time.time())).fetchone(), "동기화 시간이 만료됐습니다.")
            band = BANDS[(n >= 2) + (n >= 5) + (n >= 20)]
            issue = _request(path + "/issues", dict(title=title, body="Affected requests (first report): " + band))
            _accept(groups, issue)
            check(title in groups, "GitHub 등록 결과를 확인할 수 없습니다.")
            sent = groups[title]["number"]
            with db:
                db.execute("INSERT INTO github_sent VALUES (?,?,?)", (repo, title, sent))
            break
    return dict(status="synced", created=sent, advisory=list(groups.values()))


def sync(db, repo, publish=None):
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", repo),
          "OWNER/REPO 형식으로 입력하세요.")
    check(publish is None or publish in CODES, "허용되지 않은 문제 코드입니다.")
    repo = repo.lower()
    check(not publish or repo == os.environ.get("DUDU_GITHUB_REPO", "").lower(),
          "등록 대상이 DUDU_GITHUB_REPO와 일치해야 합니다.")
    now = int(time.time())
    lease = uuid4().hex
    # Hold no database write lock during network I/O. A killed worker's lease expires.
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS github_sent(repo, title, number, PRIMARY KEY(repo,title))")
        db.execute("CREATE TABLE IF NOT EXISTS github_sync(repo PRIMARY KEY, lease, until, failures)")
        db.execute("INSERT OR IGNORE INTO github_sync VALUES (?, '', 0, 0)", (repo,))
        until, failures = db.execute("SELECT until, failures FROM github_sync WHERE repo=?", (repo,)).fetchone()
        if until > now:
            return dict(status="deferred", retry_at=until)
        db.execute("UPDATE github_sync SET lease=?, until=? WHERE repo=?", (lease, now + 180, repo))
    retry = 0
    try:
        result = _exchange(db, repo, publish, lease)
        if result["created"]:
            retry = int(time.time()) + 2
        failures = 0
        return result
    except (_Limited, OSError, HTTPException) as exc:
        retry = int(time.time()) + 60 * 2**min(failures, 6)
        if isinstance(exc, _Limited):
            retry = max(retry, exc.args[0])
        failures += 1
        check(failures < 6, "GitHub 연결 또는 권한을 확인하세요.")
        return dict(status="deferred", retry_at=retry)
    finally:
        with db:
            db.execute("UPDATE github_sync SET lease='', until=?, failures=? WHERE repo=? AND lease=?",
                       (retry, failures, repo, lease))
