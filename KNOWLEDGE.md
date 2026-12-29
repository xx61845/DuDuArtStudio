# 게임에서 배운 방법을 다시 쓰기

**2.1.0**　새 교훈은 프로필 일지에 추가하고 `DuDuArtArchive/lessons/<ID>.json`에 최초 본문과 프로필 지문을 보관한다. `lessons --archive`는 프로젝트 전체, `lessons --archive --profile Main --search 조명`은 지정한 과거 프로필까지 조회한다. 현재 일지와 일치하면 matching, 변경은 changed, 부재는 missing, 열람 실패는 unreadable이다. errors에서 보관본 누락·손상을 확인한다. 일지와 보관본을 모두 지우면 이 방식으로 복구할 수 없다.

기존 일지의 수동 문구와 구판 교훈은 소급 복사하지 않는다. 새 `propose`는 후보 본문과 별도로 `DuDuArtArchive/lessons/proposals/<ID>.json`에 교훈과 후보의 연결 근거를 남긴다. 게임 내부에서만 보존한다. [신고 재확인](docs/Feedback.md)에는 대조 가능한 새 교훈과 해당 후보의 ID를 사용한다. 서버 전송이나 공통 승격은 일어나지 않는다.

게임의 관찰은 `DuDuArtStudioProfile/<프로필>/lessons.md`에 둔다. 다른 게임에 공유할 제안은 별도 파일로 만들고 사람이 검토한다. 이 과정에서 도구는 파일을 외부로 보내거나 작품을 승인하지 않는다.

## 1. 해당 게임에서 경험을 남긴다

아래는 가상 예시다. 게임 루트에서 설치한 CLI 경로를 `$dudu`에 지정한 뒤 해당 프로필 이름을 사용한다. 근거에는 실제로 확인한 자료의 위치와 판정자를 기록한다. 한 항목은 한 줄로 쓴다.

~~~powershell
$note = & $dudu lesson --profile Main --category technical `
  --condition "크기 기준이 다른 두 소품을 변환했다." `
  --observation "첫 출력에서 손잡이의 크기가 달라졌다." `
  --action "입력 단위를 확인하고 명시해 다시 변환했다." `
  --result "두 출력 모두 기준 치수와 일치했다." `
  --exception "원본 단위를 모르면 변경을 보류한다." `
  --evidence "검토 폴더의 두 치수 비교표" --author "검토 담당" | ConvertFrom-Json
& $dudu lessons --profile Main --search "치수"
~~~

| 분류 | 쓸 때 | 공통화 |
|---|---|---|
| `project` | 설정·취향·프로필의 특정 합격값 | 게임에만 보관 |
| `hypothesis` | 원인·효과가 아직 불확실함 | 확인 후 새 기록으로 남김 |
| `technical` | 중립적인 예제로 재현한 기술적 원인 | 변경 전 실패와 변경 후 통과를 대조 |
| `art` | 다른 예시에서도 확인한 미술 판단 | 별도 과제와 반례를 사람이 검토 |

기록은 자동으로 명세 지시가 되지 않는다. 작품에 계속 적용할 조건은 사용자의 판단에 따라 해당 프로필의 필수·반려 항목에 반영한다. 같은 파일을 사용하는 두 CLI는 [Windows 파일 잠금](https://docs.python.org/3/library/msvcrt.html#msvcrt.locking) 또는 [POSIX 파일 잠금](https://docs.python.org/3/library/fcntl.html#fcntl.flock)으로 접근을 조율하고 기존 본문 뒤에 덧붙인다. 저장소의 서로 다른 복제본에서 발생한 변경과 외부 편집기의 파일 교체는 병합 시 확인한다.

## 2. 공통 제안을 별도로 작성한다

~~~powershell
$candidate = & $dudu propose --profile Main --lesson $note.id `
  --rule static-dimensions --department technical --kind prop --kind radio --exclude ui `
  --condition "원본 단위가 확인된 정적 소품을 변환한다." `
  --method "동일한 단위에서 변환 전후의 세 축 길이를 비교한다." `
  --exception "화면 아이콘에는 적용하지 않는다. 단위가 불명확하면 재확인한다." `
  --proof "단위 오지정 예제의 실패와 수정 후 일치, 아이콘 명세에서 제외를 확인한다." | ConvertFrom-Json
$candidate.path
~~~

`Saved/DuDu/proposals/`에 검토용 JSON 한 건이 만들어진다. `--kind`와 `--exclude`는 각각 반복할 수 있고 양쪽에 같은 종류를 둘 수 없다. `--proof`는 사람이 검토할 근거다. 명령은 형식과 범위만 확인하며 재현 실험을 실행하지 않는다.

원본에서 분류만 가져오고 공통 문장은 새로 입력한다. 등록한 게임 식별자와 경로 구분자를 검사하지만 고유 디자인, 내부 코드명, 개인 정보, 권리 문제는 사람이 별도로 확인해야 한다. 원본과 대화, 검토 로그 및 게임 파일은 공통 저장소로 옮기지 않는다.

## 3. 검토한 규칙만 배포한다

1. 중립 자료로 적용할 과제와 제외할 과제를 직접 시험하고 결과를 검토한다. 자유문인 조건·예외는 담당자가 해석한다. 실행 시 도구가 자동으로 선택하는 범위는 작업 종류와 참여 부서다.
2. 채택한 변경만 공통 소스 `src/artstudio/library/rules.json`에 넣고 상태를 `active`로 설정한다. 같은 ID를 교체할 때 이전 항목을 `retired`로 바꾸고 더 높은 버전의 규칙을 뒤에 추가한다. 변경 이유는 검토 기록에 남긴다. 검토 중인 `candidate`는 명세에 적용되지 않는다.
3. 새 배포본에서 대상과 반례의 `brief` 결과를 비교한다. 예를 들어 기본 `static-bake-uv`는 테크니컬 아트가 참여하는 정적 소품과 라디오에만 해당한다. 단순 제출에는 베이크 검사 수치가 없어 미확인으로 본다.
4. 프로젝트가 새 버전을 채택한 뒤 발급한 명세에서 변경을 확인한다. 기존 명세는 당시 규칙을 보존한다. 이전 결정을 폐기해도 과거 기록을 다시 쓰지 않는다.
