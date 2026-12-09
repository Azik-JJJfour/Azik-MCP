# J4 MCP 서버

제주대 학생식당 메뉴·품절을 Claude에서 물어볼 수 있게 해주는 MCP 서버 (Python MCP SDK, Streamable HTTP).
데이터는 모두 백엔드([Azik-BE](https://github.com/Azik-JJJfour/Azik-BE)) API에서 가져온다.

## 도구

| 도구 | 하는 일 | 호출하는 백엔드 API |
|---|---|---|
| `get_cafeterias` | 지금 운영 중인 식당, 품절 메뉴, 긴급공지 | `GET /api/menus` |
| `get_menu` | 식당 하나 또는 전체의 하루·주간 메뉴 | `GET /api/menus` |
| `send_feedback` | 식당 피드백 또는 서비스 건의 저장 | `GET /api/cafeterias`, `POST /api/feedbacks` |

## 파일

| 파일 | 내용 |
|---|---|
| `app/descriptions.py` | **Claude에게 보이는 문구 전부** (instructions, 도구·입력값 설명). 문구는 여기만 고친다 |
| `app/server.py` | 도구 3개, 입력값 검사, 에러 형식, 사용 로그 |
| `app/menu.py` | 식당·끼니 코드, 운영 시간, 응답 변환 |
| `app/backend.py` | 백엔드 API 호출 |

## 실행

[uv](https://docs.astral.sh/uv/)가 필요하다. 백엔드를 먼저 켠다 (`localhost:8000`).

```bash
uv run python -m app.server      # http://localhost:8001/mcp
```

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `BACKEND_URL` | `http://localhost:8000` | 백엔드 주소 |
| `HOST` | `127.0.0.1` | 배포할 때는 `0.0.0.0` |
| `PORT` | `8001` | |

Claude Code에 연결:

```bash
claude mcp add --transport http azik http://localhost:8001/mcp
```

claude.ai 커스텀 커넥터는 공개된 HTTPS 주소가 있어야 연결된다 (배포 후).

## 테스트

```bash
uv run pytest
```
