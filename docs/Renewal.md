# DuDuArtStudio 2.1.0 · 의뢰에서 검수까지

**변경된 호출 규칙**　수정 시 `brief`와 `plan` 양쪽에 같은 부모 ID를 지정한다. 1.x에서 부모 없이 발급한 지문은 재사용할 수 없다. 프로젝트와 프로필의 schema 1, 이전 작업과 승인 원문은 유지한다. [이관 및 복귀](../PLUGIN.md) · [설계 근거](research/Art-Production-Renewal-Plan.md) · [검증 범위](STATE.md)

## 시각 기준에 맞는 자료를 선택할 때

모델·재질·셰이더를 처음 고르거나 근거가 바뀌었을 때, 제작에 앞서 출처를 구별하고 사용 범위와 입력 적합성, 보완 비용, 목표와의 차이를 확인한다. `research 검색어`는 등록 자료만 찾는다. 필요한 원문과 판단은 작업자가 확인한다. 단순 검색, 기술 점검과 기존 작업에는 새 조건을 요구하지 않는다.

2.1.0에서 `--requirements`로 넘기는 JSON에 다음 항목을 넣을 수 있다. Studio의 **자료 선택 근거**에는 research 값인 안쪽 객체만 입력한다. 다른 종류의 촬영·기능 조건이 있다면 그대로 유지한다.

~~~json
{
  "research": {
    "target": "야간에 얇은 물막의 반사 유지",
    "selection": "shader",
    "sources": [
      {"type":"internal","file":"refs/wet.md","use":"반사각 대조","rights":"내부 시안에 한정"}
    ],
    "fit": "법선 세기를 따로 입력할 수 있다.",
    "cost": "물막을 분리하고 측면을 다시 촬영한다.",
    "gap": "비스듬히 볼 때 반사가 약하다.",
    "apply": "물막과 바닥의 요철 세기를 분리한다.",
    "comparison": {"unavailable":"동일 광원에서 찍은 기준 화면이 없다."}
  }
}
~~~

- selection은 model, material, shader 중 하나다. 자료마다 type으로 official, third_party, internal을 구별한다. 위치는 게임 안의 file이나 인증정보 없는 HTTPS url 하나다. 도구는 URL에 접속하지 않는다.
- 비교할 수 있다면 comparison을 `{"reference":"refs/base.png","candidate":"refs/test.png","conditions":"52mm 정면 · 광원 A · 동일 표시 변환"}`처럼 쓴다. 두 PNG를 해독하고 파일 지문이 다른지 확인한다. 같은 조건인지, 출처와 사용 범위가 적절한지, 제작에 실제로 반영했는지는 직접 확인한다. 미비교 사유는 검토 항목에 남는다.
- 로컬 자료는 명세 입력 지문에 포함한다. 제작하기 전 자료가 바뀌면 멈춘다. 수정 시 생략하면 유지하고, CLI에서 JSON을 새로 주면 전체를 교체한다. `pack`은 허용한 입력을 `--include`로 지정한 경우에만 함께 보관한다.
- 진행 상태 하나는 `inspect ID`, 모든 작업의 무결성은 필터 없는 `jobs`로 확인한다. `jobs --asset`은 손상돼 이름을 확인할 수 없는 작업을 놓칠 수 있다. 프로필만 다시 읽을 때는 `modules`로 충분하다. 환경 변경과 최초 진단에는 `doctor`를 사용한다.

## 1. 무엇을 바꾸는지 먼저 확인한다

예시는 PowerShell 7, 프로젝트 루트, 확정한 프로필, 기존 작업 ID가 준비된 상태를 가정한다. `$id`에는 수정할 작업 ID를 넣는다. Studio 화면에서는 작업을 열고 수정안 만들기를 선택한다. 뒤로 돌아오면 직전 편집 내용이 유지된다.

~~~powershell
$dudu = "$env:LOCALAPPDATA\DuDuArtStudio\2.1.0\Scripts\dudu.exe"
$fields = @("Compass", "--parent", $id, "--request", "후면에서 고리 두께 확인")
$b = & $dudu brief @fields | ConvertFrom-Json
if ($LASTEXITCODE) { throw $b.reason }
$b.changes | ConvertTo-Json -Depth 10
$b.warnings
# 변경표와 자료를 확인한 뒤 실행한다.
& $dudu plan @fields --expect $b.brief_sha256
~~~

- 처음에는 프로젝트 기본값을 적용한다. 수정할 때는 직전 작업의 프로필·종류·장면·구도·요청·다이얼·별도 요구를 이어받는다. 직접 지정한 구도와 문구는 이전 값을 교체한다. 해제는 `--clear-view`, `--clear-request`, `--reset-knobs`다. 다이얼은 프로필 기본값으로 돌아간다. 구도 옵션 중복은 거부한다.
- 부모와 다른 대상·종류·장면·프로필은 거부한다. 같은 프로필의 방향이나 판본이 바뀌면 `--based-on $id`로 새 의뢰를 만든다. 출처와 변경표만 연결한다. 원하는 제작 조건을 다시 지정한다. `parent`와 동시에 쓸 수 없다.
- `brief --preview`는 초안 진단만 한다. 정식 확인값은 최종 명세, 부모 또는 출처의 고정 명세·결과·검토·추가 촬영, 입력 지문을 포함한다. 확인 뒤 근거가 바뀌면 `brief`부터 다시 실행한다. `plan`과 `make` 모두 출처가 있을 때 확인값이 필수다.
- 이전 작업을 다시 볼 때는 당시 명세와 당시 제작기를 구분한다. 프로필 설명서와 갤러리는 생성 당시의 기록이다. 설명서의 최근 작업은 프로필·장면·종류별 최신 한 건이다. 같은 이름의 물건과 UI는 각각 계획하고 `jobs --profile Main --asset Compass`로 나란히 찾는다.

## 2. 참고용 구도와 필수 촬영을 구분한다

`--view front`는 등록된 정면 자료를 참고한다. 같은 편집 원본에 여러 증거가 필수라면 게임 폴더에 다음처럼 requirements.json을 작성해 `brief`와 `plan`의 동일 인수에 `--requirements requirements.json`을 더한다. 예시는 장면에 front와 rear가 등록된 경우다. 수정에서 이 파일을 지정하면 조건 전체가 교체된다. 빈 객체 `{}`는 해제한다.

~~~json
{
  "captures": [
    {"role":"frame","view":"front","environment":"day","state":"idle"},
    {"role":"frame","view":"rear","environment":"night","state":"idle","lens_mm":75}
  ],
  "checks": ["사용 거리에서 고리가 배경과 구분되는지 확인"]
}
~~~

- 촬영별 역할·구도·환경·상태를 분리한다. 같은 네 값이 중복되면 어떤 사진을 요구하는지 다시 정한다. 초점거리 lens_mm는 선택이다. 이름만으로 임의의 카메라 파일을 해석하지 않는다.
- 내장 제작은 라디오의 구조화 설정과 고정 52mm 통제광으로 진행한다. 구도 설명과 자연어는 작업자에게 전달한다. A와 B는 같은 카메라에서 주광 세기만 달리한다. 장면 재현과 실제 사용성은 별도 검증한다.
- 정적 복제본은 렌더 대상 병합, 변환 적용, 하단 중앙 원점, 단일 재질, UV 재생성을 거친다. 원본 구조가 최종 결과에도 필요하면 requirements.json에 `"preserve":["parts","pivot"]` 등을 추가한다. 지원 키는 parts, pivot, materials, uv, animation, sockets, collision, lod, scale이다. 하나라도 필수면 내장 가공을 시작하지 않고 외부 제작물 접수를 안내한다. 편집 원본에서만 회전이 필요하면 checks에 확인 대상을 적고 정적 복제본은 따로 검토한다.
- `inspect`에서 내장 설정은 checks.settings, 실제 렌즈·조명은 checks.capture, 가공 전후는 checks.static에 있다. asset/report.json에서 부품별 변환·슬롯·UV·경계·부호 있는 부피와 재개방 결과를 확인한다. 단순 폐쇄형 반전은 경고한다. 열린 면·여러 셸·음수 스케일과 복합 형상은 직접 확인한다.

## 3. 실제 증거를 원본에 연결한다

외부 제출의 labels.json 예시다. 파일명은 경로를 뺀 이름을 쓴다. 선택 항목 camera, color_space, exposure는 문자열이다. 정보가 없으면 생략한다. 입력한 값은 제출자의 설명으로 취급한다.

~~~json
{
  "f.png":{"role":"frame","view":"front","environment":"day","state":"idle"},
  "r.png":{"role":"frame","view":"rear","environment":"night","state":"idle","camera":"75mm"}
}
~~~

~~~powershell
& $dudu submit $id --source src/compass.blend --maker "제작자" --rights "게임 내부 검토" --evidence f.png --evidence r.png --labels labels.json --preview f.png
& $dudu inspect $id
~~~

원본은 포함한 채 모든 PNG를 해독해 검사한다. 대표 지정이 없으면 증거로 제출한 순서 중 첫 PNG를 사용한다. 외부 파일 등록은 무결성만 확인한다. 이미 제작한 원본에는 같은 파일을 재제작하지 않고 추가 촬영을 연결할 수 있다. 다음 예시의 rear.json에는 r.png 항목만 넣는다. 해당 지정판으로 발급한 작업의 편집 원본 지문을 확인한다.

~~~powershell
$before = & $dudu inspect $id | ConvertFrom-Json
& $dudu capture $id --source-sha256 $before.source_sha256 --evidence r.png --labels rear.json --maker "촬영자" --rights "내부 확인"
& $dudu compare $id $next
& $dudu compare $id $next --pair inputs/f.png inputs/front.png
~~~

- `capture`는 PNG와 새 영수증을 captures 아래 별도 경로에 추가한다. 원래 결과와 승인 지문은 보존한다. 이전 승인이 추가 자료에 적용되지 않는다. 같은 조건을 두 번 접수하면 자동 대응을 중지한다.
- verification의 **미충족**은 필수 촬영 누락 등 확인된 위반이다. **미검증**은 자료가 불충분하거나 사람이 판단해야 할 항목이다. **충족**은 표시한 검사 범위에만 유효하다. 파일 접수와 실제 촬영의 적합성은 별도 항목이다. 기술 확인, 기준작 채택과 게임 적용은 각각 결정한다.
- compare의 files는 모든 등록 파일의 추가·삭제·변경을, pairs는 비교 쌍과 제외 이유를 담는다. coverage는 두 명세의 필수 촬영 조건을 합쳐 실제 계산한 범위를 센다. 같은 판본 A↔B 조명 시험과 서로 다른 판본 A↔A, B↔B를 구분한다. 등록 조건이 없는 옛 자료는 `--pair`로 두 경로를 지정한다. 서로 다른 조건이 명확한 경우에는 계산하지 않는다.
- 8비트 RGB·RGBA 단일 PNG의 원시 채널값을 비교한다. RGB와 알파의 평균 절대 차이는 0~255, changed_pct는 하나라도 값이 바뀐 픽셀 비율, change_pct는 RGB 최대 차이가 26 이상인 비율이다. 호환 필드 image_difference는 유효한 대표 한 쌍의 RGB만 표시한다. 색 관리와 노출, 노멀 방향, ORM 구성, 실제 배경과 크기, 영상 타이밍은 별도로 검토한다.

## 4. 선택한 작업만 보관하고 격리 복원한다

~~~powershell
$pack = & $dudu pack $id --include refs/front.json | ConvertFrom-Json
if ($LASTEXITCODE) { throw $pack.reason }
& $dudu restore $pack.package
~~~

- `pack`은 완료한 작업 한 건의 명세·당시 프로필·편집 원본·등록 증거·검사 결과·추가 촬영·검토 원문과 요약을 프로젝트의 DuDuArtArchive에 보관한다. 사내 권리·사용 범위와 프로젝트의 버전 관리 정책을 먼저 확인한다. 참조 원본은 허용된 파일만 `--include`에 반복 지정한다. 나머지는 상대경로와 지문만 남긴다. 편집 원본의 외부 의존성이나 미등록 파일은 수집하지 않는다.
- `restore`에 같은 게임 내부 보관본의 상대경로를 준다. Saved/DuDu/restored의 새로운 비활성 사본에서 확인하고, 운영 프로필·작업으로 자동 병합하지 않는다. 동일 대상 덮어쓰기, 경로 이탈, 링크, 누락, 변조, 다른 게임을 거부한다. 이전 기록에 당시 프로필 원문이 없으면 현재 프로필로 대체하지 않는다.
- integrity는 등록 파일 검증, complete는 당시 프로필과 명세에 지정한 참고 자료까지 포함하는지 나타낸다. review_verified는 원문·요약 일치, current는 현재 프로필·입력·판본과의 대조다. historical_reference는 신뢰하는 해당 프로젝트에 이미 검증된 동일 승인이 있을 때만 참이다. 지문만으로 승인자의 신원을 인증하지 않는다. feedback은 이 PC에서 찾은 수집 이력이다. 네트워크 동기화나 원격 배포가 발생하지 않는다.
