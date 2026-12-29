# 설계 결정과 근거

## 2.1.0 신고와 선택 근거

2026-12-29 [실사용 개선 명세](../Feedback-2.1-Spec.md)에 따라 보완한다.

- [GitHub Issue Forms](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms)의 선택 항목과 기대·관찰 서술을 구분하는 방법을 참고했다. 고정 항목은 PC 단위로 집계하고 세부 상황은 게임에만 둔다. 1.1·2.0의 열 이름 없는 INSERT를 그대로 지원한다. [SQLite 트랜잭션](https://www.sqlite.org/lang_transaction.html)으로 새 표와 사건을 함께 관리한다. 파일과 DB 간 중단은 별도 대조가 필요하다.
- [W3C PROV-O](https://www.w3.org/TR/prov-o/)의 원본·파생 관계를 교훈에서 후보까지 명시한다. 같은 시각이나 같은 의뢰로 프로필·신고·해결을 추정하지 않는다. 프로필 단위 일지는 그대로 두고 별도 프로젝트 보관본은 조회와 대조에만 사용한다.
- [Blender 5.3의 렌더 슬롯 비교](https://docs.blender.org/manual/en/5.3/editors/image/introduction.html)와 [OpenColorIO의 표시 변환](https://opencolorio.readthedocs.io/en/v2.5.0/api/viewtransform.html)을 참고했다. 화면 비교 시 카메라, 조명과 표시 조건을 확인한다. 파일이 있다고 동일 조건이나 권리를 자동 판정할 수 없다. 조건이 다르면 미비교 사유를 남긴다.
- 설치판 2.0.0에서 작업 ID 조회는 자체 명세와 결과를 검증한다. 목록 필터는 전체 조회 뒤 적용하며 변조된 행을 놓칠 수 있다. 이름 필터를 전체 무결성 검사로 쓰지 않는다.

### 2.1의 오집계 방지

- 1.1.0과 2.0.0에서 기존 작업 키가 남은 이벤트를 조회해 누락을 검사한다. 새 신고에 이 키를 복사한 초기 구현은 모의 프로젝트에서 빠진 계획 실행을 정상으로 오인했다. 작업 연결은 게임 원문에만 보관하고 새 검사에서도 agent 행을 제외한다. 상세 신고에 게임의 지정판과 실행기 자체 명령의 판본을 구별한다.
- 상위 작업을 참조해도 수정 요청 전에 만든 자식일 수 있다. [수정 관계](https://www.w3.org/TR/prov-o/#wasRevisionOf)와 검토 시점을 구분하기 위해 부모의 검토 지문까지 일치한 자식만 후속 작업으로 센다. 지문이 없던 과거 자료는 소급하지 않는다.
- SQLite에 신고와 최초 기록을 같은 트랜잭션으로 쓴다. 게임의 신고 원문을 기록하고 디스크에 반영한 후 커밋한다. 중단되면 DB와 연결되지 않은 파일이 남을 수 있다. 파일을 찾았다는 이유로 재확인 상태를 바꾸지 않는다. 마지막 상태와 자료가 같은 연속 재확인은 거절한다. 공백 표시와 출처 구분을 기존 자동 개선에서도 유지한다.
- 프로필의 일지를 먼저 쓰고 별도 사본을 저장한다. 둘째 쓰기 실패는 표시된 일지와 보관본의 대조로 감지한다. 프로필의 옛 결정이나 규칙 후보를 새 프로필의 지시로 자동 해석하지 않는다. 지문은 대조용이며 작성자의 신원이나 진위를 보증하지 않는다.

## 2.0.0 제작·검수 리뉴얼

2026-12-29에 [계획서](Art-Production-Renewal-Plan.md) 순서로 수정 조건과 증거 경로를 먼저 복구했다. [버전 정책](https://semver.org/lang/ko/)을 검토한 결과 기존 `plan --parent` 호출만으로 수정하면 필수 확인이 빠진다. 부모를 포함한 새 `brief` 지문을 요구하는 변경은 기존 자동화를 중지시킬 수 있어 주 버전을 올린다. 게임 설정과 프로필은 schema 1을 유지하고 새 작업에만 당시 프로필과 근거 지문을 보존한다.

- [W3C PROV-O](https://www.w3.org/TR/prov-o/#wasRevisionOf)의 수정 관계와 별도 출처를 구분한다. 부모 없는 확인값 재사용, 웹의 구도 누락, 뒤로 가기 초기화는 실제 교차 실행으로 대조했다. 형제 작업의 공통 조건 비교에서 계보 자체는 제외한다.
- [PNG 알파](https://www.w3.org/TR/png-3/)와 [Pillow verify](https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.Image.verify)를 참고해 등록 시 스트림 검증 후 다시 열어 모든 프레임을 읽는다. 단일 RGB8·RGBA8만 원시 수치를 제공한다. [OpenImageIO](https://openimageio.readthedocs.io/en/latest/idiff.html)처럼 조건과 크기를 점검한다. 비교 시 해독을 쌍 단위로 처리하고 기존 파일 검사를 유지한다.
- [Blender Studio 작업 검토](https://studio.blender.org/tools/pipeline/workflow)를 참고해 의뢰와 실제 보고를 대조한다. Blender 5.3.1에서 원본이 가공되기 전과 출력 FBX를 재개방한 후를 측정한다. 면 방향은 자기 교차나 겹친 셸에 일반화하지 않는다. 원본 편집성과 정적 결과의 기능을 구별한다.
- [BagIt의 완전성 및 검증 구분](https://www.rfc-editor.org/rfc/rfc8493.html#section-3)을 참고했다. 보관본에는 활성 프로젝트 설정을 넣지 않는다. 원본·결정·출처가 같더라도 새 위치에 신뢰를 자동 부여하지 않는다. 추가 촬영은 기존 결과의 지문을 참조하며 원래의 승인 범위를 확장하지 않는다.
- 중립 게임을 사용한 [실측과 한계](../STATE.md)를 남긴다. 공통 점수·강제 직군 호출·새 관계 ID·전용 서버와 유료 호출은 도입하지 않는다.

## 게임이 자기 설정을 관리한다

프로필은 최초 생성 시 양식을 복사한다. 공통 양식을 바꿔도 진행 중인 게임의 미술 방향이 바뀌지 않도록 한다. 이는 [AYON의 프로젝트 초기화 방식](https://help.ayon.app/articles/3815114-project-anatomy)을 참고했다.

현재 게임 안에서 명시한 프로필, 게임의 기본 프로필, 유일한 프로필 순으로 선택한다. 잘못 지정했거나 선택이 모호하면 멈춘다. PC에 설치된 제작 도구와 게임이 지정한 `studio_version`이 일치해야 명세를 발급한다. 설치와 선택 절차는 [플러그인 안내](../../PLUGIN.md)에 둔다.

## 미리 본 명세와 확정한 작업을 연결한다

`brief`의 `brief_sha256`을 `plan --expect`에 전달하면 확인한 뒤 바뀐 조건을 발견할 수 있다. 수정안은 새 작업으로 발급하고 `--parent`로 원본 작업을 가리킨다. 수정 관계를 기록하는 방식은 [W3C PROV-O의 wasRevisionOf](https://www.w3.org/TR/prov-o/#wasRevisionOf)를 참고했다.

참조 파일이 비었거나 [Git LFS의 포인터](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage)만 있으면 원본을 요청한다. 프로필의 `Reviews`에는 검토 요약을 보관한다. `decisions`로 원본과 대조할 수 없는 기록은 기준작 목록에 넣지 않는다.

## 설명서는 명세를 만드는 코드로 생성한다

`report`는 `brief`와 같은 로직으로 해석한 조건과 최근 작업의 기록을 한 HTML 파일에 담는다. 브라우저가 [다른 로컬 파일의 읽기를 제한하는 경우](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS/Errors/CORSRequestNotHttp)에도 열람할 수 있도록 한다. 드롭다운 선택은 프로젝트 설정을 바꾸지 않는다. 설정을 편집한 뒤에는 설명서를 다시 만든다.

## 공통 규칙에는 적용 대상과 반례를 함께 둔다

관찰과 가설은 게임의 `lessons.md`에 남긴다. 기술·미술 분야의 공통 후보는 `propose`로 별도 작성하며 사람이 적용 조건, 예외, 근거와 공유 범위를 검토한다. 게임 자료를 자동 전송하지 않는다.

예를 들어 [정적 소품의 UV 검사](../../src/artstudio/library/rules.json)는 테크니컬 아트가 참여하는 소품과 라디오의 베이크 작업에 쓰인다. UI에는 적용하지 않으며 외부 제출물에 검사 증거가 없으면 미확인으로 둔다. 규칙을 바꿀 때는 적용할 의뢰와 제외할 의뢰를 함께 확인한다. 스킬도 실제로 선택한 프로필과 생성한 파일을 기준으로 평가한다. [OpenAI의 스킬 평가 방법](https://developers.openai.com/blog/eval-skills)을 참고했다.

## 1.1.0에서 개선할 수 있는 범위

2026-12-29에 [피드백 연구](Feedback-RD.md)의 첫 운영 범위를 확정했다. 이 PC에서 사용자가 허용한 것은 로컬 수집과 검증된 진단 안내의 적용·복귀다. 명령 거부가 정확한데도 다음 확인 방법이 빠질 수 있다. 실패한 작업에만 남는 기록을 보완하려고 사용자별 SQLite에 명령의 성공과 거부를 함께 남긴다. 여러 작업자가 동시에 실험에 들어가지 않도록 [SQLite의 BEGIN IMMEDIATE](https://www.sqlite.org/lang_transaction.html)로 실행권을 짧게 확보하고 실험과 통신 중에는 DB 잠금을 유지하지 않는다. 실패하면 원래 의뢰를 계속 처리하고 수집 공백을 표시한다.

실사용 AI는 정해진 조회 방법 중 하나만 제안할 수 있다. 검사기는 중립 프로젝트에서 거부와 증거를 재현하고 검증된 항목만 설치한다. [GitHub의 제한된 출력 방식](https://github.github.com/gh-aw/reference/safe-outputs/)과 [Google SRE의 단계적 배포](https://sre.google/workbook/canarying-releases/)를 참고해 영향 범위를 PC·버전·명령·증상으로 한정했다. 실행 중인 의뢰의 배정과 프로덕션 코드는 바꾸지 않는다. 시스템은 코드나 평가 기준 자체를 무인 수정하지 않는다. 새 의뢰에서 받은 지적과 파일 불일치는 해당 안내를 중지시키며 실제 오류가 사라졌다는 근거로 간주하지 않는다.

외부 전달은 [Issues API](https://docs.github.com/en/rest/issues/issues)와 [REST 호출 지침](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api)을 따른다. 전송 대기 자료의 원본은 로컬 사건 테이블이다. 응답 유실 시 서버의 제목과 구조화한 첫 보고 구간을 재확인한다. 로컬에서 같은 저장소로 가는 요청은 직렬화한다. 여러 PC가 동시에 생성한 이슈는 중복 번호로만 표시한다. 자유문과 첨부는 실험 입력에 포함하지 않는다.

상시 서버, 추가 모델 호출과 GPU 작업을 없애면서 검증 가능한 범위를 좁혔다. 여섯 가지 증상에 같은 예산의 첫 시도 비교를 적용한다. 표본이 적어 전략 변경은 보류한다. 새 유형의 코드 결함은 개발 세션이 검토한다. [운영 안내](../Feedback.md)에 적용·복구 조건을 정리했다.
