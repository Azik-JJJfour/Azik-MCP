"""제주대 학생식당 MCP 서버. 실행: uv run python -m app.server"""
import functools
import json
import logging
import os
import time
from datetime import date as Date
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

from mcp.server.apps import Apps, ResourceCsp
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from app import backend
from app import descriptions as d
from app.errors import AzikError
from app.menu import CAFETERIAS, KST, MEALS, to_current, to_day

log = logging.getLogger("azik.mcp")

# MCP Apps: Claude 같은 호스트가 도구 결과를 대화 속 카드(ui://)로 보여준다.
# 카드 HTML은 Azik-FE 의 mcp-app/ 을 빌드한 파일이다 (npm run build:mcp → app/ui/jbob.html 로 복사).
# 카드를 지원하지 않는 앱은 지금처럼 글(content)만 읽는다.
# 호스트(Claude 등)는 카드 화면과 CSP를 이 주소로 받아 두므로, CSP를 바꾸면 이름도 바꿔야 새 설정을 다시 받는다
UI_URI = "ui://jbob/app-v2.html"
# 예전 카드 주소. 호스트가 도구 목록을 저장해 두어 다시 연결하기 전까지 이 주소를 찾으므로 같은 카드를 계속 내준다
OLD_UI_URIS = ["ui://jbob/app.html"]
apps = Apps()


def now_kst() -> datetime:
    return datetime.now(KST)


# ---- 공통: 응답 포장, 에러, 사용 로그 ----

def _result(body: dict, is_error: bool = False) -> CallToolResult:
    text = json.dumps(body, ensure_ascii=False)
    # structured_content 는 카드가 읽는 같은 데이터 (글을 다시 해석하지 않게)
    return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=body, is_error=is_error)


def tool(description: str, annotations: ToolAnnotations):
    """도구로 등록한다. AzikError는 정해진 에러 형식으로 돌려주고, 호출마다 로그를 한 줄 남긴다.
    모든 도구는 JBOB 카드(UI_URI)에 묶인다."""

    def decorator(fn):
        @functools.wraps(fn)
        async def wrapper(**kwargs) -> CallToolResult:
            started, code = time.perf_counter(), "INTERNAL_ERROR"
            try:
                body = await fn(**kwargs)
                code = "OK"
                return _result(body)
            except AzikError as e:
                code = e.code
                return _result({"error": {"code": e.code, "message": e.message}}, is_error=True)
            finally:
                log.info(json.dumps({
                    "time": now_kst().isoformat(timespec="seconds"),
                    "tool": fn.__name__,
                    # 피드백 본문은 건의함에만 저장하고 로그에는 남기지 않는다
                    "input": {k: v for k, v in kwargs.items() if k != "content"},
                    "code": code,
                    "ms": round((time.perf_counter() - started) * 1000),
                }, ensure_ascii=False))

        return apps.tool(resource_uri=UI_URI, description=description, annotations=annotations, structured_output=False)(wrapper)

    return decorator


def Choice(description: str, values):
    """선택지는 스키마로 Claude에게 알려주되 검사는 아래 _check_*가 한다 (그래야 우리 에러 형식으로 답할 수 있다)."""
    return Field(description=description, json_schema_extra={"enum": list(values)})


# ---- 입력값 검사 ----

def _check_cafeteria(value: str):
    if value and value not in CAFETERIAS:
        names = "·".join(CAFETERIAS.values())
        raise AzikError("UNKNOWN_CAFETERIA", f"'{value}'은(는) 아직 지원하지 않는 식당이에요. 지금은 {names}만 볼 수 있어요.")


def _check_choice(name: str, value: str, allowed):
    if value and value not in allowed:
        raise AzikError("INVALID_INPUT", f"{name} 값 '{value}'은(는) 쓸 수 없어요. 가능한 값: {', '.join(allowed)}")


def _parse(parser, value: str, example: str):
    try:
        return parser(value)
    except ValueError:
        raise AzikError("INVALID_DATE", f"'{value}'은(는) 날짜 형식이 올바르지 않아요. {example}처럼 써 주세요.") from None


# ---- 도구 ----

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


@tool(d.GET_CAFETERIAS, READ_ONLY)
async def get_cafeterias(at: Annotated[str, Field(description=d.AT)] = "") -> dict:
    now = now_kst()
    if at:
        now = _parse(datetime.fromisoformat, at, "2026-12-08T13:13:00+09:00")
        now = now.astimezone(KST) if now.tzinfo else now.replace(tzinfo=KST)
    data = await backend.get_menus(date=now.date().isoformat())
    day = to_day(data["days"][0], now)
    return {
        "at": now.isoformat(timespec="seconds"),
        "cafeterias": [to_current(c, now) for c in day["cafeterias"]],
    }


@tool(d.GET_MENU, READ_ONLY)
async def get_menu(
    cafeteria_id: Annotated[str, Choice(d.CAFETERIA_ID, CAFETERIAS)] = "",
    date: Annotated[str, Field(description=d.DATE)] = "",
    range: Annotated[str, Choice(d.RANGE, ["day", "week"])] = "day",
    meal: Annotated[str, Choice(d.MEAL, MEALS)] = "",
) -> dict:
    _check_cafeteria(cafeteria_id)
    _check_choice("range", range, ["day", "week"])
    _check_choice("meal", meal, MEALS)
    now = now_kst()
    day = _parse(Date.fromisoformat, date, "2026-12-08") if date else now.date()

    if range == "week":
        monday = day - timedelta(days=day.weekday())
        params = {"from": monday.isoformat(), "to": (monday + timedelta(days=6)).isoformat()}
    else:
        params = {"date": day.isoformat()}
    if meal:
        params["meal_type"] = meal

    data = await backend.get_menus(**params)
    days = [to_day(x, now, cafeteria_id or None) for x in data["days"]]
    if not any(c["meals"] for x in days for c in x["cafeterias"]):
        raise AzikError("NO_MENU", "그날 등록된 메뉴가 없어요. 휴무이거나 아직 메뉴가 올라오지 않았을 수 있어요.")
    return {"now": now.isoformat(timespec="seconds"), "days": days}


@tool(d.SEND_FEEDBACK, WRITE)
async def send_feedback(
    type: Annotated[str, Choice(d.TYPE, ["cafeteria", "service"])],
    content: Annotated[str, Field(description=d.CONTENT)],
    confirmed: Annotated[bool, Field(description=d.CONFIRMED)] = False,
    cafeteria_id: Annotated[str, Choice(d.FEEDBACK_CAFETERIA_ID, CAFETERIAS)] = "",
    meal: Annotated[str, Choice(d.FEEDBACK_MEAL, MEALS)] = "",
) -> dict:
    content = content.strip()
    if type not in ("cafeteria", "service"):
        raise AzikError("INVALID_INPUT", "type은 cafeteria(식당 피드백) 또는 service(서비스 건의)여야 해요.")
    _check_cafeteria(cafeteria_id)
    _check_choice("meal", meal, MEALS)
    if type == "cafeteria" and not cafeteria_id:
        raise AzikError("INVALID_INPUT", "어느 식당에 대한 피드백인지 알려 주세요.")
    if not content:
        raise AzikError("INVALID_INPUT", "보낼 내용이 비어 있어요.")
    if len(content) > 500:
        raise AzikError("CONTENT_TOO_LONG", f"피드백은 500자까지 보낼 수 있어요. 지금은 {len(content)}자예요.")
    if not confirmed:
        raise AzikError("NOT_CONFIRMED", "아직 보내지 않았어요. 이 내용으로 보내도 될지 먼저 확인해 주세요.")

    body = {"kind": type, "content": content, "source": "mcp"}
    if type == "cafeteria":
        cafeterias = await backend.get_cafeterias()
        ids = {c["name"]: c["id"] for c in cafeterias}
        if CAFETERIAS[cafeteria_id] not in ids:
            raise AzikError("UNKNOWN_CAFETERIA", f"{CAFETERIAS[cafeteria_id]}은(는) 아직 서비스에 등록되지 않았어요.")
        body["cafeteria_id"] = ids[CAFETERIAS[cafeteria_id]]
        if meal:
            body["meal_type"] = meal
    saved = await backend.post_feedback(body)
    # 백엔드의 status는 돌려주지 않는다 (차단된 의견인지 알 수 없게 하는 것이 백엔드 방침)
    return {"receipt_id": saved["id"], "message": "건의함에 접수됐어요."}


# ---- 카드 화면과 서버 ----

# 배식 사진은 백엔드가 CDN 주소(PHOTO_BASE_URL, https://{배포}.cloudfront.net/...)로 주고, CDN이 없으면 S3 주소
# (https://{버킷}.s3.{지역}.amazonaws.com/...)로 준다. 카드가 이 두 곳의 사진만 불러오게 허용한다
# 와일드카드를 지원하지 않는 호스트도 있어 실제 사진 CDN 주소를 맨 앞에 그대로 적는다.
# 교수회관 고정 메뉴 사진은 웹 화면(jbob-rose.vercel.app/menu/faculty/)에 있는 것을 쓴다
PHOTO_DOMAINS = os.environ.get(
    "PHOTO_DOMAINS",
    "https://d13t6tilwmbjew.cloudfront.net,https://*.cloudfront.net,https://*.amazonaws.com,https://jbob-rose.vercel.app",
).split(",")

_CARD_HTML = (Path(__file__).parent / "ui" / "jbob.html").read_text(encoding="utf-8")
for uri in [UI_URI, *OLD_UI_URIS]:
    apps.add_html_resource(
        uri,
        _CARD_HTML,
        name="jbob" if uri == UI_URI else "jbob-old",
        title="JBOB",
        description="제주대 학식 메뉴·품절·공지 카드",
        csp=ResourceCsp(resource_domains=[x.strip() for x in PHOTO_DOMAINS if x.strip()]),
    )

# 확장(apps)은 서버를 만들 때 한 번에 등록되므로, 도구를 모두 정의한 뒤에 서버를 만든다
mcp = MCPServer("azik", title="제주대 학식", instructions=d.INSTRUCTIONS, extensions=[apps])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    mcp.run(
        transport="streamable-http",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8001")),
        stateless_http=True,
        json_response=True,
    )
