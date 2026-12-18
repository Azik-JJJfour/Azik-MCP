import asyncio
import json
import logging
from datetime import date, datetime

import httpx
import pytest
from mcp import Client

from app import backend, server
from app.errors import AzikError
from app.menu import KST, hours_on

NOW = datetime(2026, 12, 8, 13, 20, tzinfo=KST)  # 화요일 점심시간


def cafeterias_on(date):
    """백엔드 GET /api/menus 응답의 하루치 (Azik-BE/docs/api-spec.md 모양)"""
    lunch = {"meal_type": "lunch", "note": "50개 한정", "photo_url": "https://x/6.jpg", "items": [
        {"id": 31, "name": "떡갈비", "sold_out": {"at": "2026-12-08T13:13:00+09:00", "substitute": "돈가스"}},
        {"id": 32, "name": "소고기무국", "sold_out": None},
    ]}
    return [
        {"id": 1, "name": "교수회관", "meals": []},
        {"id": 2, "name": "6호관", "meals": [lunch] if date == "2026-12-08" else []},
        {"id": 3, "name": "1호관", "meals": []},
    ]


@pytest.fixture(autouse=True)
def api(monkeypatch):
    """가짜 백엔드. 받은 요청이 기록된다."""
    calls = []

    async def menus(**params):
        calls.append(params)
        dates = [params["date"]] if "date" in params else ["2026-12-07", "2026-12-08"]
        return {"days": [{"date": x, "cafeterias": cafeterias_on(x)} for x in dates]}

    async def cafeterias():
        return [{"id": 1, "name": "교수회관"}, {"id": 2, "name": "6호관"}]

    async def feedback(body):
        calls.append(body)
        return {"id": 57, "status": "blocked"}

    monkeypatch.setattr(backend, "get_menus", menus)
    monkeypatch.setattr(backend, "get_cafeterias", cafeterias)
    monkeypatch.setattr(backend, "post_feedback", feedback)
    monkeypatch.setattr(server, "now_kst", lambda: NOW)
    return calls


def call(name, **args):
    async def run():
        async with Client(server.mcp) as client:
            return await client.call_tool(name, args)

    res = asyncio.run(run())
    return res.is_error, json.loads(res.content[0].text)


def error_code(name, **args):
    is_error, body = call(name, **args)
    assert is_error
    return body["error"]["code"]


def test_tools_are_listed_with_choices():
    async def run():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in asyncio.run(run())}
    assert set(tools) == {"get_cafeterias", "get_menu", "send_feedback"}
    props = tools["get_menu"].input_schema["properties"]
    assert props["cafeteria_id"]["enum"] == ["faculty_hall", "bldg6", "bldg1", "baekdu"]
    assert all(p.get("description") for t in tools.values() for p in t.input_schema["properties"].values())


def test_get_menu_with_sold_out():
    is_error, body = call("get_menu", cafeteria_id="bldg6", date="2026-12-08")
    assert not is_error
    [caf] = body["days"][0]["cafeterias"]
    [lunch] = caf["meals"]
    assert (caf["cafeteria_id"], lunch["status"], lunch["photo_url"]) == ("bldg6", "open", "https://x/6.jpg")
    assert [i["status"] for i in lunch["items"]] == ["sold_out", "on_sale"]
    assert lunch["notices"] == ["50개 한정", "13:13 떡갈비 품절 → 돈가스 제공"]


def test_get_menu_defaults_to_today_for_every_cafeteria(api):
    _, body = call("get_menu")
    assert api == [{"date": "2026-12-08"}]
    assert len(body["days"][0]["cafeterias"]) == 3


def test_get_menu_week_is_monday_to_sunday(api):
    call("get_menu", date="2026-12-13", range="week", meal="lunch")
    assert api == [{"from": "2026-12-07", "to": "2026-12-13", "meal_type": "lunch"}]


@pytest.mark.parametrize("code, args", [
    ("UNKNOWN_CAFETERIA", {"cafeteria_id": "bldg2"}),
    ("INVALID_DATE", {"date": "12월 8일"}),
    ("INVALID_INPUT", {"meal": "brunch"}),
    ("INVALID_INPUT", {"range": "month"}),
    ("NO_MENU", {"cafeteria_id": "bldg1"}),
])
def test_get_menu_errors(code, args):
    assert error_code("get_menu", **args) == code


def test_get_cafeterias_now():
    _, body = call("get_cafeterias")
    faculty, six, one = body["cafeterias"]
    assert faculty["is_open"] and not faculty["open_meals"][0]["menu_registered"]
    assert six["open_meals"] == [{"meal": "lunch", "hours": "11:40~13:30", "menu_registered": True, "available": ["소고기무국"]}]
    assert six["sold_out"][0]["sold_out_at"] == "2026-12-08T13:13:00+09:00"
    assert one["upcoming_meals"] == [{"meal": "dinner", "hours": "17:00~19:00"}]


@pytest.mark.parametrize("at, faculty_open, six_open", [
    ("2026-12-08T13:30:00+09:00", True, False),   # 6호관 점심은 13:30에 끝
    ("2026-12-08T14:30:00", False, False),        # 교수회관 식권 마감. 시간대가 없으면 한국 시간
    ("2026-12-08T03:00:00Z", True, True),         # UTC 03:00 = 한국 12:00
    ("2026-12-12T12:00:00+09:00", False, True),   # 토요일
])
def test_get_cafeterias_at(at, faculty_open, six_open):
    _, body = call("get_cafeterias", at=at)
    assert [c["is_open"] for c in body["cafeterias"][:2]] == [faculty_open, six_open]


def test_get_cafeterias_bad_time():
    assert error_code("get_cafeterias", at="점심") == "INVALID_DATE"


def test_send_feedback(api):
    is_error, body = call("send_feedback", type="cafeteria", cafeteria_id="bldg6", meal="lunch",
                          content="돈가스 5개 주세요", confirmed=True)
    assert not is_error and body["receipt_id"] == 57
    assert "blocked" not in json.dumps(body)
    assert api == [{"kind": "cafeteria", "cafeteria_id": 2, "meal_type": "lunch",
                    "content": "돈가스 5개 주세요", "source": "mcp"}]


@pytest.mark.parametrize("code, args", [
    ("NOT_CONFIRMED", {"type": "service", "content": "좋아요"}),
    ("CONTENT_TOO_LONG", {"type": "service", "content": "가" * 501, "confirmed": True}),
    ("INVALID_INPUT", {"type": "service", "content": "  ", "confirmed": True}),
    ("INVALID_INPUT", {"type": "cafeteria", "content": "좋아요", "confirmed": True}),
    ("UNKNOWN_CAFETERIA", {"type": "cafeteria", "cafeteria_id": "bldg1", "content": "좋아요", "confirmed": True}),
])
def test_send_feedback_rejected_without_saving(api, code, args):
    assert error_code("send_feedback", **args) == code
    assert api == []


def test_log_has_call_but_not_feedback_content(caplog):
    with caplog.at_level(logging.INFO, "azik.mcp"):
        call("send_feedback", type="service", content="비밀내용", confirmed=True)
    [entry] = [json.loads(r.message) for r in caplog.records if r.name == "azik.mcp"]
    assert (entry["tool"], entry["code"], entry["input"]["type"]) == ("send_feedback", "OK", "service")
    assert "비밀내용" not in caplog.text


@pytest.mark.parametrize("response, code", [
    (httpx.Response(500), "UPSTREAM_ERROR"),
    (httpx.Response(200, text="<html>"), "UPSTREAM_ERROR"),
    (httpx.Response(429), "RATE_LIMITED"),
    (httpx.ConnectError("꺼짐"), "UPSTREAM_ERROR"),
])
def test_backend_failures(monkeypatch, response, code):
    def handler(request):
        if isinstance(response, Exception):
            raise response
        return response

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(AzikError) as e:
        asyncio.run(backend._request("GET", "/api/cafeterias"))
    assert e.value.code == code


@pytest.mark.parametrize("method, code, timeout", [("GET", "UPSTREAM_ERROR", 10), ("POST", "SAVE_UNKNOWN", 30)])
def test_slow_backend(monkeypatch, method, code, timeout):
    """의견 저장(POST)은 더 기다리고, 그래도 늦으면 다시 보내지 말라고 알린다."""
    def handler(request):
        assert request.extensions["timeout"]["read"] == timeout
        raise httpx.ReadTimeout("늦음")

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(AzikError) as e:
        asyncio.run(backend._request(method, "/x"))
    assert e.value.code == code


def test_baekdu_friday_lunch_only():
    """백두관은 금요일에 정식만 하고 일품·석식은 쉰다"""
    thu, fri = date(2026, 12, 17), date(2026, 12, 18)
    assert hours_on("baekdu", "lunch2", thu) == ("11:30", "14:00")
    assert hours_on("baekdu", "dinner", thu) == ("17:00", "18:30")
    assert hours_on("baekdu", "lunch", fri) == ("11:00", "14:00")
    assert hours_on("baekdu", "lunch2", fri) is None and hours_on("baekdu", "dinner", fri) is None


def test_bldg1_simple_hours():
    assert hours_on("bldg1", "simple", date(2026, 12, 14)) == ("07:30", "09:30")  # 월
    assert hours_on("bldg1", "simple", date(2026, 12, 19)) is None  # 토


def closed(meal, note):
    """메뉴 없이 안내만 있는 끼니. 백엔드는 식당이 올린 '미운영'과 공휴일·방학 휴무를 이 모양으로 준다"""
    return {"meal_type": meal, "note": note, "photo_url": None, "items": []}


@pytest.fixture
def vacation(monkeypatch):
    """12월 23일(수): 6호관은 점심을 쉬고, 백두관은 방학이라 정식만 한다. 1호관 간편식은 메뉴 이름 없이 사진만 올렸다"""
    async def menus(**params):
        soup = {"id": 1, "name": "미역국", "sold_out": None}
        return {"days": [{"date": "2026-12-23", "cafeterias": [
            {"id": 2, "name": "6호관", "meals": [closed("lunch", "12월 28일에 만나요")]},
            {"id": 3, "name": "1호관", "meals": [closed("simple", "천원의아침밥") | {"photo_url": "https://x/1.jpg"}]},
            {"id": 4, "name": "백두관", "meals": [
                {"meal_type": "lunch", "note": None, "photo_url": None, "items": [soup]},
                closed("lunch2", "방학 중 미운영"), closed("dinner", "방학 중 미운영"),
            ]},
        ]}]}

    monkeypatch.setattr(backend, "get_menus", menus)


def test_closed_meals_are_not_open_now(vacation):
    _, body = call("get_cafeterias", at="2026-12-23T12:00:00")
    six, _, baekdu = body["cafeterias"]
    assert (six["is_open"], six["open_meals"]) == (False, [])
    assert [m["meal"] for m in six["upcoming_meals"]] == ["dinner"]  # 안내가 없는 끼니는 운영 시간대로
    assert [m["meal"] for m in baekdu["open_meals"]] == ["lunch"]
    assert baekdu["upcoming_meals"] == []


def test_closed_notice_says_which_meal(vacation):
    """정식은 하는데 '미운영'만 있으면 식당이 쉬는 줄 안다"""
    _, body = call("get_cafeterias", at="2026-12-23T12:00:00")
    assert body["cafeterias"][2]["notices"] == ["lunch2: 방학 중 미운영", "dinner: 방학 중 미운영"]


def test_closed_meal_in_menu_has_no_hours(vacation):
    _, body = call("get_menu", date="2026-12-23", cafeteria_id="bldg6")
    [lunch] = body["days"][0]["cafeterias"][0]["meals"]
    assert (lunch["hours"], lunch["status"], lunch["notices"]) == (None, "closed", ["12월 28일에 만나요"])


def test_photo_without_menu_names_is_still_open(vacation):
    _, body = call("get_cafeterias", at="2026-12-23T08:00:00")
    assert "simple" in [m["meal"] for m in body["cafeterias"][1]["open_meals"]]
