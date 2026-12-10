"""백엔드 REST API 호출. 명세: Azik-BE/docs/api-spec.md"""
import os

import httpx

from app.errors import AzikError

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
TIMEOUT = 10
# 의견은 백엔드가 제미나이 욕설 필터(최대 20초)를 거친 뒤 저장하므로 그보다 오래 기다린다
POST_TIMEOUT = 30


async def _request(method: str, path: str, **kwargs):
    try:
        async with httpx.AsyncClient(base_url=BACKEND_URL, timeout=POST_TIMEOUT if method == "POST" else TIMEOUT) as client:
            res = await client.request(method, path, **kwargs)
        if res.status_code == 429:
            raise AzikError("RATE_LIMITED", "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.")
        res.raise_for_status()
        return res.json()
    except httpx.ReadTimeout as e:
        if method != "POST":
            raise AzikError("UPSTREAM_ERROR", "식당 정보 서버에서 응답을 받지 못했어요. 잠시 후 다시 시도해 주세요.") from e
        # 요청은 이미 건너갔으므로 저장됐을 수 있다. 다시 보내라고 하면 같은 의견이 두 번 쌓인다
        raise AzikError("SAVE_UNKNOWN", "응답이 늦어 접수됐는지 확인하지 못했어요. 이미 접수됐을 수 있으니 다시 보내지 마세요.") from e
    except (httpx.HTTPError, ValueError) as e:  # ValueError = JSON이 아닌 응답
        raise AzikError("UPSTREAM_ERROR", "식당 정보 서버에서 응답을 받지 못했어요. 잠시 후 다시 시도해 주세요.") from e


async def get_cafeterias():
    return await _request("GET", "/api/cafeterias")


async def get_menus(**params):
    """params: date 또는 from·to, meal_type"""
    return await _request("GET", "/api/menus", params=params)


async def post_feedback(body: dict):
    return await _request("POST", "/api/feedbacks", json=body)
