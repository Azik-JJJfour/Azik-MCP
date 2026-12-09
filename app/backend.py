"""백엔드 REST API 호출. 명세: Azik-BE/docs/api-spec.md"""
import os

import httpx

from app.errors import AzikError

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
TIMEOUT = 10


async def _request(method: str, path: str, **kwargs):
    try:
        async with httpx.AsyncClient(base_url=BACKEND_URL, timeout=TIMEOUT) as client:
            res = await client.request(method, path, **kwargs)
        if res.status_code == 429:
            raise AzikError("RATE_LIMITED", "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.")
        res.raise_for_status()
        return res.json()
    except (httpx.HTTPError, ValueError) as e:  # ValueError = JSON이 아닌 응답
        raise AzikError("UPSTREAM_ERROR", "식당 정보 서버에서 응답을 받지 못했어요. 잠시 후 다시 시도해 주세요.") from e


async def get_cafeterias():
    return await _request("GET", "/api/cafeterias")


async def get_menus(**params):
    """params: date 또는 from·to, meal_type"""
    return await _request("GET", "/api/menus", params=params)


async def post_feedback(body: dict):
    return await _request("POST", "/api/feedbacks", json=body)
