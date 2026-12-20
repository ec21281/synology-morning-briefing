from dataclasses import dataclass
import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

# WMO Weather interpretation codes (Open-Meteo)
WMO_CODE_KO: dict[int, tuple[str, str]] = {
    0: ("☀️", "맑음"),
    1: ("🌤️", "대체로 맑음"),
    2: ("⛅", "구름 조금"),
    3: ("☁️", "흐림"),
    45: ("🌫️", "안개"),
    48: ("🌫️", "짙은 안개"),
    51: ("🌦️", "가벼운 이슬비"),
    53: ("🌦️", "이슬비"),
    55: ("🌧️", "강한 이슬비"),
    56: ("🌧️", "어는 이슬비"),
    57: ("🌧️", "강한 어는 이슬비"),
    61: ("🌧️", "약한 비"),
    63: ("🌧️", "비"),
    65: ("🌧️", "강한 비"),
    66: ("🌧️", "어는 비"),
    67: ("🌧️", "강한 어는 비"),
    71: ("🌨️", "약한 눈"),
    73: ("❄️", "눈"),
    75: ("❄️", "폭설"),
    77: ("🌨️", "싸락눈"),
    80: ("🌦️", "약한 소나기"),
    81: ("🌧️", "소나기"),
    82: ("⛈️", "강한 소나기"),
    85: ("🌨️", "약한 눈 소나기"),
    86: ("❄️", "강한 눈 소나기"),
    95: ("⛈️", "뇌우"),
    96: ("⛈️", "우박 동반 뇌우"),
    99: ("⛈️", "강한 우박 동반 뇌우"),
}

PRECIP_WMO_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}


@dataclass
class DayForecast:
    date_str: str
    weather_code: int
    emoji: str
    condition_ko: str
    temp_min: float
    temp_max: float
    precip_prob_max: int
    precip_sum_mm: float


@dataclass
class WeatherReport:
    location_name: str
    current_temp: float
    apparent_temp: float
    current_emoji: str
    current_condition_ko: str
    today: DayForecast
    tomorrow: Optional[DayForecast]
    pm10: Optional[float]
    pm25: Optional[float]
    pm10_grade: str
    pm25_grade: str
    tips: list[str]


def _grade_pm10(val: Optional[float]) -> str:
    if val is None:
        return "정보 없음"
    if val <= 30:
        return "좋음 🟢"
    if val <= 80:
        return "보통 🟡"
    if val <= 150:
        return "나쁨 🟠"
    return "매우나쁨 🔴"


def _grade_pm25(val: Optional[float]) -> str:
    if val is None:
        return "정보 없음"
    if val <= 15:
        return "좋음 🟢"
    if val <= 35:
        return "보통 🟡"
    if val <= 75:
        return "나쁨 🟠"
    return "매우나쁨 🔴"


def _build_life_tips(
    today: DayForecast,
    apparent_temp: float,
    pm10: Optional[float],
    pm25: Optional[float],
) -> list[str]:
    tips: list[str] = []

    # Clothing tip based on apparent/daytime range
    avg_t = (today.temp_min + today.temp_max) / 2.0
    if today.temp_max <= 4 or apparent_temp <= 2:
        tips.append("🧥 매우 추워요 — 두꺼운 패딩, 목도리·장갑 챙기세요.")
    elif avg_t <= 9:
        tips.append("🧥 쌀쌀해요 — 코트나 경량 패딩, 니트를 추천합니다.")
    elif avg_t <= 15:
        tips.append("🧥 선선한 날씨 — 자켓·트렌치코트·가디건이 적당해요.")
    elif avg_t <= 21:
        tips.append("👕 활동하기 좋아요 — 긴팔 셔츠나 얇은 겉옷 추천.")
    elif avg_t <= 26:
        tips.append("👕 포근하거나 다소 더워요 — 반팔 + 얇은 셔츠 정도가 좋아요.")
    else:
        tips.append("🩳 무더운 날씨 — 시원한 반팔과 수분 보충을 챙기세요.")

    if (today.temp_max - today.temp_min) >= 10:
        tips.append(f"🌡️ 일교차가 커요({today.temp_min:.0f}°~{today.temp_max:.0f}°) — 겹쳐 입기 추천.")

    # Umbrella tip
    if today.precip_prob_max >= 40 or today.weather_code in PRECIP_WMO_CODES or today.precip_sum_mm >= 0.5:
        tips.append(f"☔ 강수확률 {today.precip_prob_max}% — 우산을 꼭 챙기세요!")

    # Mask tip
    if (pm10 is not None and pm10 > 80) or (pm25 is not None and pm25 > 35):
        tips.append("😷 미세먼지가 나쁨 수준입니다 — KF94 마스크를 권장해요.")

    return tips


def is_rain_or_snow_expected(day: DayForecast, threshold_pct: int = 50) -> bool:
    return (
        day.precip_prob_max >= threshold_pct
        or day.weather_code in PRECIP_WMO_CODES
        or day.precip_sum_mm >= 1.0
    )


async def geocode_city(query: str) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {"name": q, "count": 6, "language": "ko", "format": "json"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
    results = []
    for item in data.get("results") or []:
        name = item.get("name", "")
        admin1 = item.get("admin1", "")
        country = item.get("country", "")
        label_parts = [p for p in [name, admin1, country] if p]
        results.append(
            {
                "name": name,
                "label": ", ".join(label_parts),
                "latitude": float(item["latitude"]),
                "longitude": float(item["longitude"]),
                "country_code": item.get("country_code", ""),
            }
        )
    return results


async def fetch_weather(
    location_name: str,
    latitude: float,
    longitude: float,
    timezone_name: str = "Asia/Seoul",
) -> WeatherReport:
    weather_url = "https://api.open-meteo.com/v1/forecast"
    weather_params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,apparent_temperature,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum",
        "timezone": timezone_name,
        "forecast_days": 2,
    }
    air_url = "https://air-quality-api.open-meteo.com/v1/air-quality"
    air_params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "pm10,pm2_5",
        "timezone": timezone_name,
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        w_resp = await client.get(weather_url, params=weather_params)
        w_resp.raise_for_status()
        w_data = w_resp.json()

        pm10: Optional[float] = None
        pm25: Optional[float] = None
        try:
            a_resp = await client.get(air_url, params=air_params)
            a_resp.raise_for_status()
            a_cur = a_resp.json().get("current") or {}
            if a_cur.get("pm10") is not None:
                pm10 = float(a_cur["pm10"])
            if a_cur.get("pm2_5") is not None:
                pm25 = float(a_cur["pm2_5"])
        except Exception as exc:
            logger.warning("Air quality fetch warning: %s", exc)

    cur = w_data.get("current") or {}
    cur_temp = float(cur.get("temperature_2m", 0.0))
    app_temp = float(cur.get("apparent_temperature", cur_temp))
    cur_code = int(cur.get("weather_code", 0))
    cur_emoji, cur_cond = WMO_CODE_KO.get(cur_code, ("🌤️", "날씨 확인"))

    daily = w_data.get("daily") or {}
    dates = daily.get("time") or []
    codes = daily.get("weather_code") or []
    tmaxs = daily.get("temperature_2m_max") or []
    tmins = daily.get("temperature_2m_min") or []
    probs = daily.get("precipitation_probability_max") or []
    sums = daily.get("precipitation_sum") or []

    def _make_day(idx: int) -> DayForecast:
        c = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else 0
        em, ko = WMO_CODE_KO.get(c, ("🌤️", "맑음"))
        return DayForecast(
            date_str=str(dates[idx]) if idx < len(dates) else "",
            weather_code=c,
            emoji=em,
            condition_ko=ko,
            temp_min=float(tmins[idx]) if idx < len(tmins) and tmins[idx] is not None else cur_temp,
            temp_max=float(tmaxs[idx]) if idx < len(tmaxs) and tmaxs[idx] is not None else cur_temp,
            precip_prob_max=int(probs[idx]) if idx < len(probs) and probs[idx] is not None else 0,
            precip_sum_mm=float(sums[idx]) if idx < len(sums) and sums[idx] is not None else 0.0,
        )

    today = _make_day(0)
    tomorrow = _make_day(1) if len(dates) > 1 else None

    return WeatherReport(
        location_name=location_name,
        current_temp=cur_temp,
        apparent_temp=app_temp,
        current_emoji=cur_emoji,
        current_condition_ko=cur_cond,
        today=today,
        tomorrow=tomorrow,
        pm10=pm10,
        pm25=pm25,
        pm10_grade=_grade_pm10(pm10),
        pm25_grade=_grade_pm25(pm25),
        tips=_build_life_tips(today, app_temp, pm10, pm25),
    )
