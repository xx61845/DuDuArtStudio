# 실사용 피드백 운영 안내

게임에서 아트를 의뢰하던 방식은 유지한다. 게임 AI가 명령을 실행하면 사용 결과가 이 PC에 남고, 작업 중 발견한 기능 누락·수동 우회는 AI가 따로 표시한다. 개발 세션에서는 “DuDuArtStudio의 실사용 피드백을 보고 반복된 문제부터 개선해 줘”라고 요청하면 된다. 다른 게임 세션에서 대화를 복사해 올 필요가 없다.

## 2.1에서 수동 우회 추적하기

`feedback`의 **executions**는 명령 실행만 세고, **reports**는 AI가 남긴 신고를 집계한다. **groups**는 호환성을 위해 두 종류를 함께 보여 주던 원래 형식이다. reports는 출처·판본·공정·증상·누락 항목·우회 방법별로 구분한다. 같은 의뢰의 반복 신고는 reports만 늘고 affected_intents는 그대로다. open_intents는 해결 확인이 없는 신고가 하나라도 있는 의뢰 수다. 행끼리 더하면 의뢰가 중복될 수 있다.

### ① 게임에서 발견한 문제를 남긴다

수집이 켜져 있고 게임을 찾을 수 있을 때, 게임 안에 기존 파일과 겹치지 않는 신고 자료를 준비한다. 아래는 예시다. evidence는 같은 게임에 존재하는 파일의 상대 경로다. 작업이 생겼다면 job에 ID를 넣는다. 해당 작업의 프로필과 명세 지문을 사용한다. job이 없으면 profile 또는 원래의 선택 순서를 쓴다. 비밀·대화·외부 전송용 문구는 넣지 않는다.

~~~json
{"profile":"Main","expected":"제작사가 배포한 참고 자료 구별","observed":"검색 결과에서 주체를 알기 어려움","evidence":"refs/sources.md"}
~~~

~~~powershell
$dudu = "$env:LOCALAPPDATA\DuDuArtStudio\2.1.0\Scripts\dudu.exe"
$env:DUDU_INTENT = [guid]::NewGuid().ToString()  # 새 의뢰에서 한 번
$case = & $dudu feedback --operation research --note missing_diagnostic --workaround manual_search --topic source_authority --context refs/report.json | ConvertFrom-Json
if ($LASTEXITCODE -or !$case.recorded) { throw "신고가 기록되지 않았습니다." }
& $dudu feedback --cases
& $dudu feedback --case $case.case_id
~~~

| topic | 확인할 항목 |
|---|---|
| profile_rules · view_conditions | 프로필 조건 · 구도 및 촬영 조건 |
| reference_scope · source_authority | 검색 범위 · 공식 배포 여부 |
| usage_rights · input_compatibility | 사용 범위 · 입력 호환성 |
| comparison_conditions · implementation_cost · other | 대조 조건 · 보완 비용 · 그 밖의 항목 |

신고 ID는 사건마다 달라진다. `--cases`는 게임 밖에서도 원문 없는 목록을 보여 준다. 원문은 해당 게임의 `Saved/DuDu/feedback/<신고 ID>/`에 보관한다. Saved를 정리하면 상세 조회가 불가능해질 수 있다. `--context`를 생략하면 기존처럼 게임 밖에서도 신고할 수 있다. 맥락 없는 신고에는 당시 게임을 임의로 연결하지 않는다. 재현했다면 새로 근거를 붙여 신고한다.

### ② 실제로 다시 확인한다

같은 게임에서 새 증거를 남긴 뒤 재확인 자료를 준비한다. 다음 예시에서 lesson과 proposal은 선택 항목이다. 연결할 때는 2.1의 `lesson` 응답 id와 `propose` 응답 proposal_id를 사용한다. 예시 문자열을 실제 값으로 바꾸거나 두 필드를 뺀다.

~~~json
{"observed":"출처 구분이 여전히 없어 제작사 문서와 대조했다.","evidence":"refs/recheck.md","lesson":"교훈 ID","proposal":"후보 ID"}
~~~

~~~powershell
& $dudu feedback --case $case.case_id --recheck persists --context refs/recheck.json
& $dudu feedback --case $case.case_id
~~~

- reported는 첫 신고, persists는 재현, inconclusive는 보류, resolved는 해결을 직접 확인했다는 신고자의 기록이다. 동일한 마지막 상태와 내용을 연속 입력하면 거부한다. 재발 시 같은 ID로 새 기록을 추가할 수 있다. 실행 성공이나 제안 작성만으로 상태가 바뀌지 않는다.
- history의 evidence_status가 matching이면 지문 일치, changed는 증거 변경, unverified는 대조 실패다. 신고 원문 자체의 변경·누락은 오류로 반환한다. 중앙 집계는 게임을 열지 않으므로 마지막 **신고 상태**만 보여 준다. 독립적인 해결 검증은 별도다.
- 게임을 지정한 상세 신고는 실행기가 처리하는 preview·research 등에 현재판을, 위임한 정식 명령에는 게임 지정판을 표시한다. 맥락 없는 신규 신고는 접수판으로 기록한다. 구판의 잘못된 안내는 해당 판본 CLI 또는 해당 게임의 상세 신고로 남긴다.
- `improve`의 development_review는 판본별 미해결 실사용 신고를 모은다. 다음 개발자가 재현할 대상이다. pending과 달리 자동 조치 후보에 넣지 않는다. 2.1 게임의 `audit`에서 reviews는 검토 결정과 해당 검토 지문을 담은 직계 수정본만 집계한다. 검토 전에 만든 작업과 별도 의뢰는 제외한다. without_revision은 확인 가능한 수정본이 없다는 뜻이다.

## 1. 실사용에서 일어나는 일

예를 들어 초안 단계에서 정식 명세가 거부됐다고 하자. 거부 자체는 정상이다. AI가 추가로 판단할 일은 **다음에 어떤 읽기 전용 조회를 안내하면 사용자가 막힌 이유를 확인할 수 있는가**다.

1. 허용한 PC에서는 오류에 `improvement_pending`과 선택 가능한 조치가 표시된다. 진행 중인 Codex가 원인을 판단하고 하나를 제안한다. 별도 모델을 호출하지 않는다.
2. 검사기가 임시 게임 두 개에서 같은 거부를 재현한다. 예를 들어 프로필 목록만 보면 미확정 조건을 알 수 없다. 이 제안은 기각한다. `brief --preview`가 초안에서 미확정 조건을 보여 주고 제작은 여전히 차단하는지 검사한다. 다른 프로필의 정상 동작과 파일·검사 규칙의 불변성도 확인한다.
3. 통과한 안내는 버전, 코드·규칙 지문, 증상, 조회 방법에 묶는다. 자동 적용 모드라면 **다음 새 의뢰**가 같은 증상으로 막혔을 때만 CLI 오류에 안내를 추가한다. 같은 의뢰를 재시도해도 도중에 실험 결과를 끼워 넣지 않는다. 이 안내는 작업 명세나 에셋을 수정하지 않는다.
4. 부정확한 안내를 받은 AI가 같은 의뢰에 `wrong_guidance`를 남기면 다음 확인 때 해당 안내를 철회한다. 설치 파일·조치 지문 불일치도 철회 조건이다. 수집 공백이 감지되면 자동 개선 전체를 끈다. 기술적 검증 통과와 실사용 해결은 따로 집계한다.

### 자동 개선의 경계

| 증상 | 검증하는 다음 조회 |
|---|---|
| 초안에서 정식 명세 요청 | 초안의 미확정 조건 |
| 프로필 선택 불가 | 프로필 목록과 활성 상태 |
| 없는 장면 또는 구도 | 해당 프로필의 장면 또는 해당 장면의 구도 |
| 명세에 필요한 원본 누락 | 미리보기의 참조 경로와 오류 |
| 제출·제작 시작 전 입력 누락 | 기존 작업 상태와 입력 경로 점검 |

다른 결함과 새 기능은 개발 세션에서 근거를 확인한다. 실제 게임 파일, 자유문, 코드 패치와 외부 이슈를 자동 실행하지 않는다. 기술 규칙의 변경과 미술적 판단은 [노하우 관리](../KNOWLEDGE.md)를 따른다. 자동 승인, 엔진 반영과 제작기 교체는 지원하지 않는다.

## 2. 개발 PC에서 상태 읽기

전체 집계와 개선 상태는 게임 폴더 밖에서도 조회한다. `audit`은 1.1.0 이상 게임에서 해당 지정판으로 실행한다.

~~~powershell
$dudu = "$env:LOCALAPPDATA\DuDuArtStudio\2.1.0\Scripts\dudu.exe"
& $dudu feedback
& $dudu improve
& $dudu --workspace $gameRoot audit
~~~

- `feedback`은 원인·공정·버전·출처별 사용 건수, 영향받은 의뢰 수, 판정 가능한 의뢰 수와 소요 시간을 표시한다. 같은 의뢰의 재시도는 발생 횟수에만 더한다. 같은 UUID를 지정한 호출만 같은 의뢰로 인식한다. 서로 다른 행의 영향 의뢰 수를 합산하면 중복될 수 있다.
- `improve`에서 pending은 실험 가능한 증상, trials는 시도와 판정, effects는 안내를 표시한 고유 의뢰와 이후의 재발·성공이다. 성공은 같은 작업 명령이 이후 성공한 관찰이다. 안내의 인과 효과나 미술 완성도를 보증하지 않는다.
- strategy는 처음 보는 증상별로 AI와 내장 절차에 첫 시도 한 번씩을 배정한 결과다. 둘이 같은 행동을 선택하면 같은 검증을 쓴다. 기각 후 정답을 알아낸 재시도는 첫 시도 성적에 넣지 않는다. 6개 증상만으로 장기 우위를 판단하기 어려워 현재는 관찰만 한다.
- `audit`은 오프라인 HTML의 본문과 다시 계산한 결과, 작업 원본과 DB 기록을 대조한다. 페이지의 생성 시각만 제외한다. 다른 PC에서 가져온 작업과 수집을 끈 동안 생성한 작업도 수집 공백으로 보일 수 있다. 1.0.0 시절의 작업은 별도 집계한다.

## 3. 권한과 중단

로컬 수집은 기본으로 켜지며 개선 권한은 설치한 PC의 버전별로 따로 정한다. 새 환경의 기본값은 `off`다. 사용자가 허용한 PC에서만 다음 설정을 적용한다.

~~~powershell
& $dudu improve --mode shadow
& $dudu improve --mode auto
& $dudu improve --rollback view
& $dudu improve --mode off
~~~

각 행은 독립적인 선택지다. shadow는 격리 검증, auto는 검증과 신규 의뢰의 안내 적용, rollback은 지정 증상의 안내 철회, off는 안내와 실험 중단이다. 기존 실험 기록은 남는다. 수집 장애가 있었다면 저장 공간·권한과 누락 근거를 확인한 뒤 명시적으로 모드를 다시 지정한다. 이미 철회한 안내는 자동 재사용하지 않는다.

**작업자 실행**　AI의 제안은 `improve --reason draft --suggest preview`처럼 보낸다. `improve --run`은 가장 많이 발생한 미처리 증상 하나를 검사한다. 동일 증상이 서로 다른 의뢰에서 두 번 이상 발생하면 미처리 건에 한해 별도 로컬 프로세스가 검사한다. 한 번에 하나만 실행권을 가지며 중단 후 60초가 지나면 다음 실행에서 회수한다. 증상마다 서로 다른 조치 두 개까지 시도하고 기각 원인을 남긴다. 실행기 자체가 고장 났거나 재현에 실패하면 시도를 중단한다. 상시 데몬, 추가 유료 모델, 자동 렌더링은 쓰지 않는다.

## 4. 기록 범위와 전달

- PC 사용자 영역의 `%LOCALAPPDATA%\DuDuArtStudio\feedback.sqlite3`에 기록한다. 시각, 소요 시간, 고정 코드, 임의 UUID와 작업 번호의 무작위 부분에서 만든 대조 지문을 남긴다. 원문 대화·로그, 프로젝트 이름, 경로, 화면, 제작물과 인증정보는 저장하지 않는다. 게임이 원래 남기는 작업 명세와 증거는 게임 폴더에 유지한다.
- 수집 중단은 호출 환경의 `DUDU_FEEDBACK=off`로 지정한다. 테스트에는 PC의 다른 절대 파일 경로를 이 변수에 지정하고 `DUDU_ORIGIN=synthetic`을 쓴다. replay, synthetic, canary는 실사용과 분리한다. 실험은 중립 입력만 사용한다.
- CLI에서는 새 의뢰마다 `$env:DUDU_INTENT=[guid]::NewGuid().ToString()`을 한 번 지정한다. 같은 의뢰에 대한 지적은 예를 들어 `feedback --operation brief --note wrong_guidance`로 남긴다. 이름, 맥락과 이유를 자유문으로 덧붙이지 않는다. 세부 교훈과 예외는 해당 프로필의 `lesson`에 둔다.
- 현재 플러그인이 1.0.0 실행기로 위임한 명령은 실행기에서 결과만 기록한다. 1.0.0의 이전 CLI를 직접 호출한 경우와 구버전 웹·MCP 내부의 개별 동작은 수집하지 못한다. 1.0.0 설명서의 오류 없는 CLI 응답은 미판정으로 둔다.

**여러 PC**　자동 전송은 없다. 전송 승인이 있는 환경에서만 해당 비공개 저장소의 Issues 권한으로 제한한 `DUDU_GITHUB_TOKEN`을 해당 프로세스에 제공한다. `sync --repo OWNER/REPO`는 조회만 한다. 게시할 때는 `DUDU_GITHUB_REPO`도 동일하게 지정하고 `--publish missing_feature`처럼 코드 하나를 선택한다. 첫 보고에는 명령, 허용된 증상 코드, 버전과 영향 의뢰 수 구간만 담는다. 프로젝트 식별자와 사건 UUID를 보내지 않는다. 실제 이슈 상태는 참고용이다. 미응답 후 재조회하고 같은 건은 중복 번호로 묶는다. 이슈와 PR 합계 1,000개를 넘기면 새 등록을 중단한다.

## 5. 프로젝트에서 자료가 늘어날 때

`references` 각 항목에 선택적으로 `kinds`와 `scenes` 배열을 추가한다. 둘 다 있으면 두 조건에 맞는 의뢰에만 포함된다. 범위가 없는 자료는 항상 유지한다. 아래는 프로필에 병합할 예시다. 실제 원본 지문과 기존 장면 필드는 유지한다.

~~~json
{
  "references": [
    {"title":"야간 재질", "url":"https://example.org/lighting", "lesson":"각도별 반사 확인",
     "kinds":["material"], "scenes":["default"]}
  ],
  "bindings": {
    "cam_a": {"ref":"Cameras/front.json","sha256":"여기에 파일의 소문자 SHA-256 값 64자리 입력"}
  }
}
~~~

장면의 `views`에 `{"front":{"camera":"cam_a","description":"정면"}}`을 넣는다. 기존 문자열 구도도 그대로 지원한다. 장면 전체가 쓰는 원본은 같은 형식으로 등록하고 그 장면의 `assets` 목록에 이름을 추가한다. 카메라별 파일을 나누면 특정 파일이 바뀌었을 때 이를 쓰는 구도만 재검토 대상으로 표시된다. 게임 밖의 경로와 연결된 경로는 거부한다. 엔진이 카메라를 바꿨더라도 원본 파일이 갱신되지 않으면 감지할 수 없다.

[설계 제안과 선행 연구](research/Feedback-RD.md) · [구현 결정](research/DECISIONS.md) · [검증 기록](STATE.md)
