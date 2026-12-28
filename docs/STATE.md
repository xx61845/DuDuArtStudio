# DuDuArtStudio 1.0.0 검증 기록

**2026-12-29**　플러그인이 사용하는 공통 코드, 테스트, 문서와 로컬 마켓플레이스를 저장소 루트 한 곳에서 관리한다. 개발을 재개할 때 [명세](SPEC.md), [설계 근거](research/Art-Inhouse.md), [설치 방법](../PLUGIN.md)을 먼저 확인한다.

## 확인한 범위

- Windows와 PowerShell 7에서 전용 Python 3.15.3 환경을 설치했다. Codex에 등록된 `dudu-artstudio@dudu-art-tools`와 실행기의 버전은 1.0.0이다.
- 설치본에서 자동 검사 18개가 통과했다. 프로젝트 경계, 동시 작업, 잘못된 프로필과 참조, 오프라인 설명서, 웹 검토, 읽기 전용 MCP, 플러그인 등록과 제거, 노하우 공유 범위를 검사했다.
- Blender 5.3.1과 가상 게임 두 개를 사용했다. 라디오의 다이얼을 3개에서 1개로 줄인 의뢰에서 형상 설정만 바뀌었고 수정본은 삼각형 9,048개였다. 별도 게임의 정적 소품은 삼각형 8개였다. 두 결과 모두 UV 겹침과 퇴화가 0건이었다. 별도 프로필에 등록한 UI 원본과 증거는 무결성만 확인했다.

## 다시 검사하기

PowerShell 7에서 저장소 루트를 기준으로 실행한다. 배포할 때는 깨끗한 소스에서 빌드하고 wheel의 파일 목록을 원본과 대조한다.

~~~powershell
$tools = "$env:LOCALAPPDATA\DuDuArtStudio\1.0.0\Scripts"
& "$tools\python.exe" -IB -X utf8 -m unittest discover -s tests -v
& "$tools\python.exe" -I -m pip check
& "$tools\dudu.exe" --version
codex plugin list -m dudu-art-tools --json
~~~

실제 게임의 프로필 적용, 미술 승인과 엔진 반영은 진행하지 않았다. 다른 물리 PC나 GPU에서의 제작 결과는 별도 확인이 필요하다.
