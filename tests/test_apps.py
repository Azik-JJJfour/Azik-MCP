"""MCP Apps: 도구가 JBOB 카드(ui://)에 묶여 있고, 카드가 읽을 데이터를 같이 주는지"""
import asyncio
import json

from mcp import Client
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID

from app import server

from tests.test_tools import api  # noqa: F401  가짜 백엔드 (autouse)


def run(fn):
    async def go():
        async with Client(server.mcp) as client:
            return await fn(client)

    return asyncio.run(go())


def test_every_tool_points_to_the_card():
    tools = run(lambda c: c.list_tools()).tools
    assert {t.name for t in tools} == {"get_cafeterias", "get_menu", "send_feedback"}
    assert all(t.meta["ui"]["resourceUri"] == server.UI_URI for t in tools)


def test_card_is_served_as_mcp_app_html():
    res = run(lambda c: c.read_resource(server.UI_URI))
    page = res.contents[0]
    assert page.mime_type == APP_MIME_TYPE
    assert page.text.lstrip().lower().startswith("<!doctype html")
    # 배식 사진(S3)을 불러올 수 있게 허용
    # 배식 사진은 CloudFront로 나가고, CDN이 없으면 S3 주소로 나간다
    assert {"https://d13t6tilwmbjew.cloudfront.net", "https://*.cloudfront.net", "https://*.amazonaws.com"} <= set(page.meta["ui"]["csp"]["resourceDomains"])
    # 교수회관 고정 메뉴 사진은 웹 화면에서 불러온다
    assert "https://jbob-rose.vercel.app" in page.meta["ui"]["csp"]["resourceDomains"]


def test_old_card_uri_still_served():
    """다시 연결하지 않은 호스트는 저장해 둔 예전 주소로 카드를 찾는다. 같은 카드와 CSP를 내준다."""
    new = run(lambda c: c.read_resource(server.UI_URI)).contents[0]
    for uri in server.OLD_UI_URIS:
        old = run(lambda c: c.read_resource(uri)).contents[0]
        assert old.mime_type == APP_MIME_TYPE and old.text == new.text
        assert old.meta["ui"]["csp"] == new.meta["ui"]["csp"]


def test_server_advertises_apps_extension():
    async def caps(client):
        return client.server_capabilities

    assert EXTENSION_ID in run(caps).extensions


def test_card_gets_same_data_as_text():
    res = run(lambda c: c.call_tool("get_menu", {"cafeteria_id": "bldg6"}))
    assert res.structured_content == json.loads(res.content[0].text)
    assert res.structured_content["days"][0]["cafeterias"][0]["cafeteria_id"] == "bldg6"


def test_errors_also_reach_the_card():
    res = run(lambda c: c.call_tool("get_menu", {"cafeteria_id": "bldg2"}))
    assert res.is_error
    assert res.structured_content["error"]["code"] == "UNKNOWN_CAFETERIA"
