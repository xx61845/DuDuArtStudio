# 설계 결정과 근거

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
