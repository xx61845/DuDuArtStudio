# DuDuArtStudio 2.1

**[실사용 피드백](docs/Feedback.md) · [제작·검수](docs/Renewal.md)**　수동 우회가 필요했다면 신고 ID로 원인과 재확인을 추적한다. 2.1.0을 채택한 게임은 교훈을 프로필 밖에서도 대조하고, 모델·재질·셰이더를 선택한 근거를 Studio에서 확인한다. 게임의 지정판은 설치와 별도로 관리한다.

게임 프로젝트에서 Codex와 함께 미술 방향을 관리하고 의뢰서를 확정한다. 편집 가능한 라디오 시안 생성, 기존 정적 소품 가공, 외부 원본과 검수 자료 등록, 작업 비교를 지원한다. 사람은 프로필 설명서를 열어 어떤 제작 기준이 적용되는지 확인할 수 있다.

**[설치 및 버전 선택](PLUGIN.md) · [노하우의 기록과 공유 검토](KNOWLEDGE.md) · [개발 명세](docs/SPEC.md) · [설계 근거](docs/research/Art-Inhouse.md)**

**[피드백과 자동 개선](docs/Feedback.md)**　게임 원본과 대화를 제외하고 실행 결과를 PC에 기록한다. 허용한 PC에서는 AI가 제안한 진단 안내를 중립 프로젝트에서 검증하고 다음 의뢰부터 적용한다.

## 시작하기

1. 이 폴더를 유지할 위치에 두고 PowerShell 7에서 `& .\install.ps1 -RegisterPlugin`을 실행한다. 설치 안내에서 지원 환경을 확인한다.
2. 게임 폴더에서 새 Codex 세션을 열어 “DuDuArtStudio로 이 게임의 아트 프로필을 찾아줘. 아직 초기화하지 말고 현재 상태만 알려줘.”라고 요청한다.
3. 처음이면 “이 게임 루트에 Main 프로필 초안을 만들어줘. 확정된 자료를 근거로 방향과 검토 조건을 작성하고 미확정 항목을 정리해줘.”라고 요청한다.
4. 초안에서도 설명서에서 프로필, 장면, 구도와 작업 종류를 선택해 충돌과 미확정 조건을 확인할 수 있다. 사용자가 제작 기준과 자료 사용 범위를 확인한 후 초안의 `draft`를 `false`로 바꾸고 설명서를 새로 만든다. 게임의 `DuDuArtStudioProfile/index.html`을 연다. 설정 변경은 원본 JSON에서 한다. 화면의 선택은 열람 범위다.
5. 예를 들어 “야간 장면의 나침반 UI 의뢰서를 작성하고 최소 크기에서 확인할 항목을 정리해줘. 제작과 승인은 보류해.”라고 요청한다. 사용자가 제공하지 않은 수치와 미술 기준은 추정으로 구분한다.

## 게임과 프로필의 경계

`DuDuArtStudioProfile/project.json`은 게임 ID와 기본 프로필, 채택한 도구 버전을 저장한다. 그 아래 `Main/profile.json`처럼 이름이 같은 폴더와 ID를 사용한다. ID는 영문자로 시작하는 64자 이내의 영문, 숫자, 밑줄, 하이픈으로 정한다. 한글 제목은 title에 쓴다. Unreal 프로젝트는 .uproject 파일명과 게임 ID를 맞춘다. 명령에 지정한 프로필, 프로젝트 기본값, 유일한 프로필 순으로 선택한다. 지정 오류나 모호한 선택은 자동 대체하지 않는다.

초기화 시 기본 장면과 9개 분야의 양식을 만든다. 같은 미술 방향의 카메라 차이는 `scenes.장면키.views`의 구도별 설명으로 표현한다. 새 프로필은 제작 기준이 크게 달라지는 경우에 추가한다. 참조 목록 `references`에는 title, url(HTTPS), lesson을 기록한다. 특정 장면에 필요한 로컬 원본은 `ref`에 게임 루트 기준 상대경로로 지정한다.

| 설정 | 사용 기준 |
|---|---|
| direction, rights | 화면 목표와 자료 사용 조건을 확인한다. |
| must, reject | 모든 작업에 적용할 필수·반려 기준만 넣는다. |
| scenes | 장면마다 subject, setup, must, reject를 둔다. default는 필수다. |
| criteria | 종류별 must와 reject를 더한다. 예를 들어 라디오 조작부 조건은 UI에 적용하지 않는다. |
| departments, routes | 기본 전문 분야의 역할과 선택적 작업 경로다. 코드 실행 권한을 부여하지 않는다. |
| radio | 지원하지 않으면 null을 유지한다. home, field, graphic 형상과 1~3개 다이얼을 지원한다. |

초안에 병합할 수 있는 예시는 아래와 같다. 기존 장면과 부서별 조건은 유지한다.

~~~json
{
  "direction": "형태와 명암으로 길을 찾을 수 있는 관측소",
  "rights": "직접 설계한 연습용 시안에 한정",
  "must": ["사용 거리에서 기능이 구분된다."],
  "reject": ["필요한 정보를 색상에만 의존한다."],
  "criteria": {
    "radio": {"must": ["주파수 눈금이 읽힌다."], "reject": ["노브가 눈금을 가린다."]},
    "ui": {"must": ["최소 표시 크기에서 읽힌다."], "reject": ["윤곽이 배경과 섞인다."]}
  },
  "radio": {"form":"home", "knobs":3, "body":"#206064", "accent":"#E5B34B"}
}
~~~

## CLI로 직접 확인하기

설치 후 게임 루트에서 실행한다. `init`은 최초 한 번만 필요하다. 하위 폴더에서 기존 설정을 찾을 수 있다. 명시할 때는 명령 앞에 `--workspace <게임루트>`를 넣는다. 아래는 2.1.0을 직접 호출하는 예시다. 플러그인은 프로젝트가 채택한 버전을 확인해 선택한다.

~~~powershell
$dudu = "$env:LOCALAPPDATA\DuDuArtStudio\2.1.0\Scripts\dudu.exe"
& $dudu init Sample --profile Main
& $dudu doctor
& $dudu brief Compass --kind ui --preview
# 프로필 내용을 채우고 검토한 후 draft를 false로 저장한다.
& $dudu report
$spec = @("Compass","--kind","ui","--profile","Main","--request","최소 크기에서 확인")
$b = & $dudu brief @spec | ConvertFrom-Json
if ($LASTEXITCODE) { throw $b.reason }
$b.warnings
& $dudu plan @spec --expect $b.brief_sha256
& $dudu jobs
& $dudu audit
~~~

- `brief 에셋 --preview`는 미확정 조건과 충돌을 보여 준다. `plan`용 지문은 발급하지 않는다. `research 검색어`는 현재 프로필과 공통 자료를 함께 검색한다. `--kind ui --scene default`로 범위를 좁히거나 `--shared-only`로 공통 자료만 찾는다.
- `add-profile NAME`으로 새 초안을 만든다. `use NAME`은 프로젝트에 저장되는 기본값을 변경한다. 한 번만 적용할 때는 `--profile NAME`을 쓴다.
- 수정은 `brief`와 `plan` 또는 `make` 양쪽에 같은 `--parent ID`를 지정하고 정식 확인값을 `--expect`로 전달한다. 생략한 제작 조건은 직전 명세를 따른다. 별도 의뢰는 `--based-on ID`로 출처만 기록한다. 확정 작업은 `Saved/DuDu/jobs`에 있다.
- `make radio --knobs 1`은 지원되는 프로필에서 Blender를 실행한다. 가공할 원본은 `plan` 후 `build ID --source model.blend --maker NAME --rights TEXT`로 지정한다. Blender 5.3.1 이상 5.4 미만과 독립적으로 열 수 있는 신뢰된 입력이 필요하다. 실행 위치는 PC의 `BLENDER_EXE` 환경변수로 지정할 수 있다.
- 다른 원본은 `submit ID --source icon.svg --evidence icon.png --maker NAME --rights TEXT`로 접수한다. 제출 자료의 무결성만 검사한다. 자연어 요청은 명세에 남고 제작기는 구현된 설정만 자동 적용한다.
- `inspect ID`, `compare ID ID`, `studio`에서 결과를 확인한다. `review`는 사용자의 직접 검토용이다. 기술 통과, 기준작 승인과 엔진 반영은 구별한다. 엔진 임포트를 제공하지 않는다.
- `decisions --profile Main`은 프로필의 Reviews 기록을 원본과 대조한다. 다른 PC에 작업물이 누락된 경우 verified가 false다. 검증되지 않은 기록은 library에 기준작으로 등록되지 않는다. `Saved`가 Git 제외 대상이라면 원본과 증거 자료를 허용된 저장소에서 별도로 보존해야 한다.
- MCP는 같은 가상환경의 `dudu-mcp.exe --workspace <게임루트> --profile Main`으로 실행한다. 명시한 범위에 한정한 조회 전용 도구다.

## 유지보수

이 디렉터리에는 공통 코드와 중립 예제만 보관한다. 개별 게임의 프로필, 제작물과 리뷰는 각 게임에서 관리한다. 공유 검토 후 변경한 규칙 및 코드는 새로운 버전으로 배포한다. 테스트는 CLI를 설치한 환경에서 이 디렉터리를 기준으로 `python -I -B -m unittest discover -s tests -v`를 사용한다. 실제 Codex CLI와 mcp, studio 의존성이 있어야 모든 항목을 실행할 수 있다.

정적 뷰어에는 three.js r188, fflate 0.8.4와 earcut 3.0.2가 포함된다. 해당 저작권과 라이선스 고지는 `src/artstudio/library/viewer.vendor.js`에 보존한다.
