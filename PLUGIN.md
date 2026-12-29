# Windows에서 Codex에 DuDuArtStudio 연결하기

플러그인이 제공하는 스킬은 `dudu-artstudio:dudu-art-production` 하나다. 현재 게임의 아트 프로필을 확인하고 PC에 설치한 CLI로 명세를 만든다. 스킬이 다른 게임의 경로, 스타일, 자료를 기본값으로 가지고 다니지 않는다.

## 1. PC마다 한 번 설치

Windows PowerShell 5.1에서는 로컬 스크립트 실행이 제한될 수 있다. 아래 명령은 PowerShell 7(`pwsh`)에서 사용한다. Python 3.11 이상, `codex plugin`을 지원하는 Codex CLI와 패키지 설치에 필요한 네트워크가 필요하다. 원본을 장기 보관할 폴더에 두고 이 파일과 같은 위치에서 실행한다.

~~~powershell
& .\install.ps1 -RegisterPlugin
codex plugin list -m dudu-art-tools --json
~~~

- 원하는 Python을 지정하려면 `-Python` 뒤에 실행 파일 경로를 준다. `-RegisterPlugin`을 빼면 CLI만 설치하고 Codex 설정은 변경하지 않는다.
- 배포본의 `dist`에 wheel이 있으면 그대로 설치한다. 소스 복제본에서 해당 파일이 없으면 먼저 wheel을 만든다. 가상환경 경로는 `$env:LOCALAPPDATA\DuDuArtStudio\<버전>`이다. 시스템 Python과 PATH를 바꾸지 않는다.
- 등록하면 현재 Codex 환경의 마켓플레이스에 이 폴더를 연결하고 설치 캐시에 플러그인을 복사한다. 마켓플레이스 이름이 같고 위치가 다른 경우 기존 연결을 먼저 점검한다.
- 목록에서 `dudu-artstudio@dudu-art-tools`의 버전과 `enabled`를 확인한다. 현재 프로젝트의 설정이나 관리자 정책도 적용될 수 있다. 새 Codex 세션을 연다.

## 2. 게임 폴더에서 사용

아트 의뢰 전에 스킬을 명시해 “현재 게임에서 적용할 프로필과 미검증 조건을 읽기 전용으로 알려 줘”라고 요청한다. 프로필이 없다면 프로젝트 루트와 ID를 먼저 확인한 뒤 최초 설정을 의뢰한다. 초안에는 확인한 미술 방향, 자료 사용 조건, 필수 조건과 반려 기준을 입력한다.

자연어 의뢰의 누락을 줄이려면 기존 게임 루트의 `AGENTS.md`와 충돌하지 않는지 확인한 뒤 이 문장을 추가할 수 있다. 설치 도구는 게임 지침을 자동으로 편집하지 않는다.

> 게임 아트의 제작·수정·검수 요청에는 DuDuArtStudio의 dudu-art-production 스킬로 현재 프로젝트와 프로필을 먼저 확인한다. 프로필 선택이 모호하면 확인하고, 검토자의 승인과 엔진 반영은 구분한다. 일반 프로그래밍 요청에는 적용하지 않는다.

설치 후 직접 진단할 때는 이 문서가 있는 폴더에서 다음 두 명령을 실행할 수 있다. 다음으로 게임 루트에서 `& $dudu doctor`를 실행하면 프로젝트의 채택 버전과 활성 프로필, Blender 상태를 볼 수 있다.

~~~powershell
$dudu = (Resolve-Path -LiteralPath '.\plugins\dudu-artstudio\skills\dudu-art-production\scripts\dudu.ps1').Path
& $dudu --version
~~~

프로필이 존재하는 게임의 하위 폴더에서도 자동 탐색한다. 게임 루트 경로를 직접 줄 때는 `& $dudu --workspace $gameRoot doctor`처럼 명령 앞에 지정한다. 별도 가상환경 활성화가 필요 없다. 설명서 재생성에는 `& $dudu report`를 사용한다.

## 3. 업데이트와 복구

1. 공통 배포본과 프로젝트별 변경을 비교한다. 새 코드에는 새 버전 번호를 부여한다. 템플릿, 설치 캐시 또는 기존 가상환경을 직접 수정하지 않는다.
2. 기존 게임의 채택 버전은 유지한 채 새 배포본을 먼저 설치한다. 동일한 위치에서 갱신하면 설치 명령을 다시 실행한다. 다른 위치를 쓰려면 아래의 플러그인 제거 명령으로 이전 마켓플레이스 연결을 먼저 해제한다.
3. 2.1.0 플러그인은 `doctor`, `modules`, `brief 에셋 --preview`, `research`, `feedback`, `improve`를 자체 버전으로 실행한다. `doctor`의 installed와 studio_version, 초안의 project_version을 구분한다. 정식 명세·제작·검토·교훈·보고서는 게임에 지정한 1.0.0, 1.1.0, 2.0.0, 2.1.0 CLI가 실행한다. 지정판이 없으면 해당 배포본에서 `& .\install.ps1`로 CLI만 추가 설치한다. 구판 게임도 상세 신고를 만들 수 있다. 자료 선택 항목을 담은 정식 명세, 교훈 보관과 수정 후속 집계는 2.1.0 채택 후 사용한다.
4. 2.x에서는 [수정 의뢰 작성법](docs/Renewal.md)에 따라 자동화의 `brief`부터 부모를 지정한다. 1.x의 부모 없는 확인값은 수정에 재사용할 수 없다. 먼저 허가된 게임 사본에서 project.json의 studio_version을 2.1.0으로 바꿔 `doctor`, `report`, `inspect`, 신규 의뢰와 수정을 확인한다. 프로필과 프로젝트의 schema 1은 유지한다.
5. 진행 중인 구판 작업은 발급한 버전에서 완료한다. 새 판본은 과거 작업을 조회하되 과거 명세와 리뷰를 새로 쓰지 않는다. 실제 게임 변경은 권한을 받은 뒤 진행한다. 복귀하려면 새 작업과 추가 자료를 별도로 보관하고 원래 설정 및 실행기를 선택한 후 해당 판본에서 보고서를 다시 만든다. 이전 설정의 사본을 확인하고 신규 기록을 삭제하지 않는다. 1.x에서는 2.0으로 발급한 작업을 처리하지 않는다.


[피드백과 자동 개선](docs/Feedback.md)은 PC에 저장된다. 외부 동기화 권한은 플러그인에 포함하지 않는다. 로컬 수집을 중지하려면 호출 환경에서 `$env:DUDU_FEEDBACK='off'`를 설정한다.

이 마켓플레이스와 플러그인만 제거하는 명령은 아래와 같다. 게임 파일과 버전별 Python 환경은 유지된다.

~~~powershell
codex plugin remove dudu-artstudio@dudu-art-tools
codex plugin marketplace remove dudu-art-tools
~~~

[OpenAI의 로컬 마켓플레이스와 캐시](https://developers.openai.com/plugins/build/plugins) · [스킬 선택 방식](https://learn.chatgpt.com/docs/build-skills) · [프로젝트 지침](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
