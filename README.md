<p align="center">
  <img src="https://raw.githubusercontent.com/Azik-JJJfour/.github/main/profile/images/hero.png" alt="JBOB" width="560">
</p>

# Azik-MCP

**AI 앱이 JBOB을 부르는 MCP 서버**입니다. JBOB은 제주대 학생식당 네 곳의 오늘 메뉴, 품절, 대체 메뉴를 식당이 직접 올리고 학생이 바로 보는 서비스예요.
서비스 소개와 전체 구조는 [조직 README](https://github.com/Azik-JJJfour)에 있습니다.

| 저장소 | 하는 일 |
|---|---|
| [Azik-FE](https://github.com/Azik-JJJfour/Azik-FE) | 학생·식당 웹 화면, Claude 대화 속 JBOB 카드 |
| [Azik-BE](https://github.com/Azik-JJJfour/Azik-BE) | 메뉴·품절·의견 API, AI 연동, 운영 도구, 서버 배포 |
| **Azik-MCP** (여기) | Claude·ChatGPT 같은 AI 앱이 JBOB을 부르는 MCP 서버 |

Claude나 ChatGPT에 이 서버를 연결해 두면 평소 대화 중에 "오늘 6호관 점심 뭐야?", "국이 짰다고 전해줘"처럼 물어보고 부탁할 수 있다.
Python MCP SDK, Streamable HTTP. 데이터는 모두 백엔드(Azik-BE) API에서 가져온다.
학생이 연결하는 방법은 JBOB의 [AI 앱에서 JBOB 쓰기](https://jbob-rose.vercel.app/claude-guide) 화면에 있다.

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
| `app/ui/jbob.html` | Claude 대화 속 JBOB 카드 (MCP Apps). Azik-FE `mcp-app/`을 빌드한 파일 — 직접 고치지 않는다 |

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
| `PHOTO_DOMAINS` | `https://d13t6tilwmbjew.cloudfront.net,https://*.cloudfront.net,https://*.amazonaws.com,https://jbob-rose.vercel.app` | 카드가 불러올 수 있는 배식 사진 주소 (쉼표로 여러 개) |

Claude Code에 연결:

```bash
claude mcp add --transport http azik http://localhost:8001/mcp
```

claude.ai 커스텀 커넥터나 ChatGPT의 커스텀 MCP 서버(플러그인)는 공개된 HTTPS 주소가 있어야 연결된다. 운영 서버에서는 백엔드와 같은 주소의 `/mcp`로 열려 있다 (Azik-BE `deploy/`).

## MCP Apps 카드

Claude처럼 [MCP Apps](https://modelcontextprotocol.io/specification/draft/extensions/apps)를 지원하는 앱에서는 도구 결과가 글 대신 JBOB 카드로 보인다 (피그마 'MCP Apps' 페이지).

- 도구 3개 모두 `_meta.ui.resourceUri = ui://jbob/app.html` 로 카드에 묶여 있다 (`mcp.server.apps.Apps`)
- 도구 응답에 `structuredContent`(글과 같은 데이터)를 같이 넣어 카드가 바로 읽는다
- 카드를 지원하지 않는 앱은 지금처럼 글(`content`)만 쓴다

카드를 고치려면 Azik-FE에서 빌드해 복사한다.

```bash
cd ../Azik-FE && npm run build:mcp && cp dist-mcp/index.html ../Azik-MCP/app/ui/jbob.html
```

## 테스트

```bash
uv run pytest
```
