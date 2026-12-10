# MCP 설계안

## 초안 (최종안 아님)

### MCP 구조

**같은 코드베이스에 엔드포인트만 2개**로 (서버 프로세스는 1개)

```text
[Claude 등 클라이언트]
   ├─ /public/mcp  (인증 없음)  ─┐
   └─ /owner/mcp   (OAuth)    ─┤  MCP 앱 (도커 1개)
                                    └→ 웹앱 백엔드 API → DB
```

### 툴 목록

**public (손님용, 모두 읽기 전용)**

- `search_items(item_name, location?)`: 이 물건이 어느 가게에 몇 개 남았는지 조회.
- `search_stores(location?, keyword?)`: 근처 가게 목록
- `get_store_detail(store_id)`: 영업시간, 위치, 현재 재고

**owner (사장님용)**

- `get_my_store()`: 내 가게 정보와 재고 요약
- `update_stock(item_id, quantity)`: 재고 수량 설정
- `add_item(name, quantity, price?)` / `remove_item(item_id)`
- `update_store_info(hours?, phone?, description?)`
- `set_store_status(open | closed)`: 임시 휴무 등

→ 툴 개수는 **각 엔드포인트당 5~6개 이하 유지하는 것이 좋음(그 이상일 경우 LLM이 선택하기 어려울 수 있음)**

### 전체 구조

![구조도](images/mcp-draft-structure.png)

### 사장님 인증인가 흐름

1. 사장님이 Claude에 `/owner/mcp`를 연결합니다.
2. MCP 서버가 **401**과 함께 "인증은 여기서 받으세요"라는 메타데이터 위치를 알려줍니다.
3. Claude가 인가 서버를 찾아서 **브라우저로 우리 웹앱 로그인 페이지**를 엽니다.
4. 사장님이 로그인하고 동의 화면에서 "Claude가 내 가게 재고를 조회·수정합니다"를 승인합니다.
5. 웹앱이 code를 담아 Claude로 리다이렉트하고, Claude는 code를 토큰으로 교환합니다(PKCE).
6. 이후 Claude는 그 토큰을 실어 `/owner/mcp`를 호출하고, MCP는 토큰으로 사장님과 가게를 식별합니다.

### 구현해야 할 것

- **MCP 쪽:** `/.well-known/oauth-protected-resource` 메타데이터(SDK가 생성)와 토큰 검증
- **인가 서버 쪽:**
    - `/.well-known/oauth-authorization-server` 메타데이터
    - `/authorize`: 웹앱 로그인 페이지로 보내고, 로그인 후 동의 화면을 띄우기
    - `/token`: code를 토큰으로 교환하고, 리프레시 토큰도 처리
    - `/register`: Claude 같은 클라이언트가 자기 자신을 등록하는 엔드포인트(Dynamic Client Registration)

## 최종 설계

![구조도](images/mcp-structure.png)

| ID | 도구 | 하는 일 | 읽기/쓰기 | 호출하는 백엔드 API |
| --- | --- | --- | --- | --- |
| M1 | `get_cafeterias` | 지금 운영 중인 식당, 품절 메뉴, 긴급공지 | 읽기 | `GET /cafeterias?at=` |
| M2 | `get_menu` | 식당 하나 또는 전체의 하루·주간 메뉴 (사진·가격·품절·태그) | 읽기 | `GET /cafeterias/{id}/menus?date=&range=&meal=` |
| M3 | `send_feedback` | 식당 피드백 또는 서비스 건의를 건의함에 저장 | 쓰기 | `POST /feedback` |

## **추천 · 개인화 질문**

"오늘 메뉴 중 다이어트에 좋은 거 뭐야?" 같은 질문은 추천 도구를 따로 만들지 않는다. MCP는 메뉴 데이터를 주고, 조건 해석과 추천은 Claude가 한다. 다이어트, 매운 것 못 먹음, 든든한 것처럼 학생 조건이 매번 달라서 서버 규칙으로 고정하기 어렵기 때문이다.

1. Claude가 질문에서 날짜·끼니·조건을 뽑는다. 날짜가 없으면 오늘, 끼니가 없으면 지금 시각 기준 다음 끼니로 본다.
2. `get_menu`를 cafeteria_id 없이 호출해 그날 모든 식당 메뉴를 한 번에 받는다.
3. 품절 메뉴와 운영이 끝난 식당은 빼고, 메뉴명과 `tags`로 조건에 맞는 메뉴를 고른다.
4. 1~3개를 식당·끼니와 이유를 붙여 추천하고, 관련 긴급공지가 있으면 함께 알린다.

| 학생 질문 | Claude가 뽑는 조건 | 쓰는 데이터 |
| --- | --- | --- |
| "오늘 메뉴 중 다이어트할 때 먹기 좋은 거 뭐야?" | 오늘, 다음 끼니, 저지방·채소 위주 | get_menu 전체 → 메뉴명 + tags |
| "매운 거 못 먹는데 점심 뭐 먹지?" | 오늘 점심, 매운맛 제외 | get_menu(meal=lunch) → tags에 매운맛 없는 메뉴 |
| "오늘 저녁 제일 든든한 데 어디야?" | 오늘 저녁, 고기·밥 양 | get_menu(meal=dinner) → tags |
| "이번 주에 돈가스 나오는 날 있어?" | 이번 주, 메뉴명 검색 | get_menu(range=week) |
| "지금 가서 바로 먹을 수 있는 데?" | 지금, 운영 중 + 품절 아님 | get_cafeterias |

MCP 서버의 instructions(연결 시 Claude에게 전달되는 안내문)에 아래 규칙을 넣는다.

```
이 서버는 제주대 학생식당 메뉴·품절·공지만 다룬다.
추천은 get_menu 결과에 있는 메뉴 안에서만 하고, 없는 메뉴를 만들지 않는다.
품절 메뉴와 운영이 끝난 식당은 추천하지 않는다.
칼로리·영양 수치는 데이터에 없으므로 숫자로 말하지 않고, "메뉴 구성으로 본 판단"이라고 밝힌다.
학식과 관계없는 질문에는 도구를 호출하지 않는다.
```

태그가 없으면 다이어트 추천은 메뉴 이름만 보고 하는 추측이 된다. 그래서 태그를 누가 붙일지 정해야 한다(미정 사항 참고).

## 공통규칙

모든 시각은 KST(+09:00) ISO 8601로 주고받고, 코드값은 아래 표를 백엔드·웹·MCP가 같이 쓴다.

| 구분 | 코드 | 의미 |
| --- | --- | --- |
| 식당 | `faculty_hall` | 교수회관 (점심만) |
| 식당 | `bldg6` | 6호관 |
| 식당 | `bldg1` | 1호관 (확정 시 추가) |
| 끼니 | `breakfast_simple` | 간편식 (천원의 아침밥) |
| 끼니 | `breakfast` · `lunch` · `dinner` | 조식 · 중식 · 석식 |
| 메뉴 상태 | `on_sale` · `sold_out` | 판매중 · 품절 (수량은 다루지 않음) |

**에러 형식:** 도구는 예외를 던지지 않고 `isError: true`와 함께 아래 본문을 돌려준다. Claude가 `message`를 학생에게 그대로 설명할 수 있게 한국어로 쓴다.

```json
{"error": {"code": "UNKNOWN_CAFETERIA", "message": "'2호관'은 아직 지원하지 않는 식당이에요. 지금은 교수회관·6호관만 볼 수 있어요."}}
```

| 코드 | 언제 |
| --- | --- |
| `UNKNOWN_CAFETERIA` | 없는 cafeteria_id |
| `INVALID_DATE` | 날짜 형식 오류 |
| `NO_MENU` | 그날 등록된 메뉴 없음 (휴무 포함) |
| `NOT_CONFIRMED` | send_feedback에서 confirmed가 false |
| `CONTENT_TOO_LONG` | 피드백 500자 초과 |
| `RATE_LIMITED` | 호출 한도 초과 |
| `UPSTREAM_ERROR` | 백엔드 API 응답 실패 |
| `SAVE_UNKNOWN` | 피드백을 보냈지만 응답이 늦어 접수 여부를 모름 (중복을 막으려고 다시 보내지 않게 한다) |

**로그(B3 연동):** 모든 호출마다 도구 이름, 입력값, 응답 코드, 소요 시간, 시각을 사용 로그로 남긴다. 피드백 본문은 건의함에만 저장하고 로그에는 남기지 않는다.

**보안:** 인증 없는 공개 서버이므로 쓰기 도구는 `send_feedback` 하나로 제한한다. IP당 분당 호출 수와 하루 피드백 건수에 상한을 둔다(값은 미정).

## 사용 시나리오와 테스트

시연은 6호관 간편식(천원의 아침밥) 품절 장면으로 한다. 식당이 품절 버튼을 누르면 즉시 Claude 답변이 바뀌는 것을 보여준다.

| 학생 질문 | 호출 도구 | 기대 답변 |
| --- | --- | --- |
| "지금 6호관 가도 간편식 있어?" | get_cafeterias | 품절 여부 + 마지막 업데이트 시각 |
| "오늘 1호관 점심 뭐야?" | get_menu | 메뉴 + 사진 + "13:13 기준 떡갈비 품절 → 돈가스" |
| "다이어트 중인데 오늘 어디가 나아?" | get_menu (cafeteria_id 생략) | 메뉴 비교 추천 (칼로리 수치는 만들지 않음) |
| "이번 주 6호관 메뉴 알려줘" | get_menu (range=week) | 월~금 메뉴 |
| "1호관 돈가스 5개 줬으면 한다고 전해줘" | send_feedback (확인 후) | 초안 보여주고 동의 후 접수 번호 |
| "MCP에서 사진 보기 불편해" | send_feedback (type=service) | 서비스 건의로 접수 |
| "내일 날씨 어때?" | 없음 | 학식 외 질문은 도구를 호출하지 않음 |
