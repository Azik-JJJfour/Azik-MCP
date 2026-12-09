"""제주대 학생식당 MCP 서버. 실행: uv run python -m app.server"""
import functools
import json
import logging
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, TextContent, ToolAnnotations

from app import descriptions as d
from app.errors import AzikError

KST = ZoneInfo("Asia/Seoul")
log = logging.getLogger("azik.mcp")
mcp = MCPServer("azik", title="제주대 학식", instructions=d.INSTRUCTIONS)


def now_kst() -> datetime:
    return datetime.now(KST)


# ---- 공통: 응답 포장, 에러, 사용 로그 ----

def _result(body: dict, is_error: bool = False) -> CallToolResult:
    text = json.dumps(body, ensure_ascii=False)
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=is_error)


def tool(description: str, annotations: ToolAnnotations):
    """도구로 등록한다. AzikError는 정해진 에러 형식으로 돌려주고, 호출마다 로그를 한 줄 남긴다."""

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

        return mcp.tool(description=description, annotations=annotations, structured_output=False)(wrapper)

    return decorator


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    mcp.run(
        transport="streamable-http",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8001")),
        stateless_http=True,
        json_response=True,
    )
