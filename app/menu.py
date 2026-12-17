"""식당·끼니 코드와, 백엔드 메뉴 응답을 Claude에게 줄 모양으로 바꾸는 함수."""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# 백엔드의 숫자 id는 DB를 새로 만들면 바뀔 수 있어서 이름으로 연결한다
CAFETERIAS = {"faculty_hall": "교수회관", "bldg6": "6호관", "bldg1": "1호관", "baekdu": "백두관"}
CODES = {name: code for code, name in CAFETERIAS.items()}
# lunch2는 점심이 정식(lunch)·일품(lunch2) 둘인 백두관만 쓴다
MEALS = ["simple", "breakfast", "lunch", "lunch2", "dinner"]

# 운영 시간: (요일들, 시작, 끝). 1=월 … 7=일. 출처: Azik-BE/docs/db-schema.md "실제 운영 시간"
# 백엔드는 종료 시각(close_time)만 주고 끼니별 시간은 주지 않아서 여기에 둔다
DAILY = range(1, 8)
HOURS = {
    # 15:00까지 운영하지만 식권 마감이 14:30이라, 그 뒤에 가면 먹을 수 없다
    ("faculty_hall", "lunch"): [(range(1, 6), "10:30", "14:30")],
    ("bldg6", "simple"): [(range(1, 7), "07:30", "09:30")],
    ("bldg6", "breakfast"): [(range(1, 7), "07:30", "09:30")],
    ("bldg6", "lunch"): [(range(1, 6), "11:40", "13:30"), ((6, 7), "11:40", "13:00")],
    ("bldg6", "dinner"): [(DAILY, "17:00", "19:00")],
    ("bldg1", "simple"): [((7, 1, 2, 3, 4, 5), "07:30", "09:30")],
    ("bldg1", "breakfast"): [((7, 1, 2, 3, 4, 5), "07:30", "09:30")],
    ("bldg1", "lunch"): [(DAILY, "11:00", "14:00")],
    ("bldg1", "dinner"): [(DAILY, "17:00", "19:00")],
    # 백두관 정식은 14:30까지 하지만 식권이 14:00에 마감한다. 일품은 한정 수량이라 다 팔리면 더 일찍 끝난다
    ("baekdu", "lunch"): [(range(1, 6), "11:00", "14:00")],
    ("baekdu", "lunch2"): [(range(1, 5), "11:30", "14:00")],
    ("baekdu", "dinner"): [(range(1, 5), "17:00", "18:30")],
}


def hours_on(code: str, meal: str, day: date) -> tuple[str, str] | None:
    for weekdays, start, end in HOURS.get((code, meal), []):
        if day.isoweekday() in weekdays:
            return start, end
    return None


def status_at(hours: tuple[str, str] | None, day: date, now: datetime) -> str:
    """upcoming(운영 전) · open(운영 중) · closed(운영 종료 또는 그날 운영 안 함)"""
    if hours is None:
        return "closed"
    start, end = (datetime.combine(day, time.fromisoformat(h), KST) for h in hours)
    if now < start:
        return "upcoming"
    return "open" if now < end else "closed"


def to_meal(meal: dict, code: str, day: date, now: datetime) -> dict:
    # 메뉴도 사진도 없이 안내만 있으면 쉬는 끼니다 (식당이 올린 "미운영", 백엔드가 넣는 "공휴일 휴무"·"방학 중 미운영")
    # ponytail: 안내 문구를 해석하지 않는다. 메뉴 없이 "12시부터 운영"만 올려도 쉬는 것으로 보인다
    off = meal.get("note") and not meal["items"] and not meal["photo_url"]
    hours = None if off else hours_on(code, meal["meal_type"], day)
    # 식당이 적은 안내("50개 한정", "미운영")를 품절 공지 앞에 둔다
    items, notices = [], [meal["note"]] if meal.get("note") else []
    for i in meal["items"]:
        item = {"name": i["name"], "status": "on_sale"}
        if so := i["sold_out"]:
            at = datetime.fromisoformat(so["at"]).astimezone(KST)
            item |= {"status": "sold_out", "sold_out_at": at.isoformat(timespec="seconds"), "substitute": so["substitute"]}
            notice = f"{at:%H:%M} {i['name']} 품절"
            notices.append(f"{notice} → {so['substitute']} 제공" if so["substitute"] else notice)
        items.append(item)
    return {
        "meal": meal["meal_type"],
        "hours": "~".join(hours) if hours else None,
        "status": status_at(hours, day, now),
        "photo_url": meal["photo_url"],
        "items": items,
        "notices": notices,
    }


def to_day(day_json: dict, now: datetime, only: str | None = None) -> dict:
    day = date.fromisoformat(day_json["date"])
    return {
        "date": day_json["date"],
        "cafeterias": [
            {"cafeteria_id": code, "name": c["name"], "meals": [to_meal(m, code, day, now) for m in c["meals"]]}
            for c in day_json["cafeterias"]
            if (code := CODES.get(c["name"])) and only in (None, code)
        ],
    }


def to_current(cafeteria: dict, now: datetime) -> dict:
    """to_day의 식당 하나를 '지금 상황' 요약으로 바꾼다. 운영 여부는 운영 시간으로 판단한다. 메뉴가 아직 없어도 쉰다는 안내가 없으면 여는 것이다."""
    code = cafeteria["cafeteria_id"]
    off = {m["meal"] for m in cafeteria["meals"] if m["hours"] is None}
    hours = {m: None if m in off else hours_on(code, m, now.date()) for m in MEALS}
    registered = {m["meal"]: m for m in cafeteria["meals"]}
    current = []
    for meal, h in hours.items():
        if status_at(h, now.date(), now) == "open":
            found = registered.get(meal)
            current.append({
                "meal": meal,
                "hours": "~".join(h),
                "menu_registered": found is not None,
                "available": [i["name"] for i in found["items"] if i["status"] == "on_sale"] if found else [],
            })
    return {
        "cafeteria_id": code,
        "name": cafeteria["name"],
        "is_open": bool(current),
        "open_meals": current,
        "upcoming_meals": [
            {"meal": m, "hours": "~".join(h)} for m, h in hours.items() if status_at(h, now.date(), now) == "upcoming"
        ],
        "sold_out": [
            {"meal": m["meal"], **{k: i[k] for k in ("name", "sold_out_at", "substitute")}}
            for m in cafeteria["meals"] for i in m["items"] if i["status"] == "sold_out"
        ],
        # 쉬는 끼니의 안내에는 끼니를 붙인다. "미운영"만 있으면 식당 전체가 쉬는 줄 안다
        "notices": [f"{m['meal']}: {n}" if m["meal"] in off else n for m in cafeteria["meals"] for n in m["notices"]],
    }
