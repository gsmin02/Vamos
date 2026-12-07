"""여행방에 표시할 지역과 장소 검색용 WGS84 사각 범위(D36)."""

from vamos.adapters.place_search import Rect, SearchRegion
from vamos.repositories.models import Trip

REGIONS: dict[str, SearchRegion] = {
    "SEOUL": SearchRegion("서울", Rect(126.76, 37.42, 127.19, 37.71)),
    "BUSAN": SearchRegion("부산", Rect(128.79, 34.98, 129.31, 35.39)),
    "DAEGU": SearchRegion("대구", Rect(128.35, 35.60, 128.90, 36.32)),
    "INCHEON": SearchRegion("인천", Rect(124.60, 37.20, 126.80, 37.99)),
    "GWANGJU": SearchRegion("광주", Rect(126.64, 35.05, 127.03, 35.26)),
    "DAEJEON": SearchRegion("대전", Rect(127.24, 36.18, 127.56, 36.51)),
    "ULSAN": SearchRegion("울산", Rect(128.97, 35.32, 129.47, 35.73)),
    "SEJONG": SearchRegion("세종", Rect(127.12, 36.40, 127.42, 36.74)),
    "GYEONGGI": SearchRegion("경기", Rect(126.51, 36.89, 127.85, 38.29)),
    "GANGWON": SearchRegion("강원", Rect(127.09, 37.02, 129.37, 38.62)),
    "CHUNGBUK": SearchRegion("충북", Rect(127.27, 36.01, 128.66, 37.26)),
    "CHUNGNAM": SearchRegion("충남", Rect(126.11, 35.97, 127.64, 37.07)),
    "JEONBUK": SearchRegion("전북", Rect(126.42, 35.29, 127.92, 36.16)),
    "JEONNAM": SearchRegion("전남", Rect(125.38, 34.11, 127.81, 35.49)),
    "GYEONGBUK": SearchRegion("경북", Rect(127.79, 35.56, 131.88, 37.55)),
    "GYEONGNAM": SearchRegion("경남", Rect(127.57, 34.70, 129.22, 35.91)),
    "JEJU": SearchRegion("제주", Rect(126.16, 33.11, 126.95, 33.57)),
    "GANGNEUNG": SearchRegion("강릉", Rect(128.58, 37.49, 129.07, 37.92)),
    "GYEONGJU": SearchRegion("경주", Rect(128.97, 35.63, 129.51, 36.07)),
    "SOKCHO": SearchRegion("속초", Rect(128.42, 38.11, 128.61, 38.22)),
    "YEOSU": SearchRegion("여수", Rect(127.22, 33.99, 127.83, 34.90)),
    "JEONJU": SearchRegion("전주", Rect(126.99, 35.72, 127.25, 35.90)),
    "TONGYEONG": SearchRegion("통영", Rect(128.12, 34.61, 128.57, 34.98)),
}


def search_region(trip: Trip) -> SearchRegion:
    """목록의 지역은 사각 범위로, 직접 입력한 지역은 이름으로 검색한다(D36, D38)."""
    region = REGIONS.get(trip.region_code or "")
    return region if region is not None else SearchRegion(trip.region_name)
