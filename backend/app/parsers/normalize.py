"""값 정리용 공통 함수: 수량 반올림, 날짜 헤더 해석, 품목 키 생성."""
from __future__ import annotations

import hashlib
import re
from datetime import date

_WS = re.compile(r"\s+")


def clean_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return _WS.sub(" ", str(v)).strip()


def to_qty(v) -> float:
    """수량 칸 값 → float. 빈칸/문자는 0. 실수 오차(0.2999…)는 소수 3자리 반올림."""
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return round(float(v), 3)
    s = str(v).strip().replace(",", "")
    try:
        return round(float(s), 3)
    except ValueError:
        return 0.0


def to_int_or_none(v):
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else None


_MMDD = re.compile(r"^(\d{1,2})\.(\d{1,2})")


def parse_mmdd(v) -> tuple[int, int] | None:
    """'11.02', 11.02, '11.199999999999999' 같은 헤더 → (11, 2) / (11, 20).

    실수로 저장된 날짜는 소수부를 2자리로 반올림한다 (11.1999… → 11.20).
    """
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        f = float(v)
        m = int(f)
        d = int(round((f - m) * 100))
        if 1 <= m <= 12 and 1 <= d <= 31:
            return m, d
        return None
    s = str(v).strip()
    mm = _MMDD.match(s)
    if not mm:
        return None
    m = int(mm.group(1))
    frac = s.split(".", 1)[1]
    if len(frac) > 2:  # '11.199999999999999'
        d = int(round(float("0." + frac) * 100))
    elif len(frac) == 1:  # '11.1' → 숫자 11.10 이 문자로 저장된 경우
        d = int(frac) * 10
    else:
        d = int(frac)
    if 1 <= m <= 12 and 1 <= d <= 31:
        return m, d
    return None


_PERIOD = re.compile(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})\s*~\s*(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})")


def parse_period(text: str) -> tuple[date, date] | None:
    m = _PERIOD.search(text or "")
    if not m:
        return None
    y1, m1, d1, y2, m2, d2 = map(int, m.groups())
    return date(y1, m1, d1), date(y2, m2, d2)


def norm_for_key(s: str) -> str:
    s = clean_text(s).lower()
    s = re.sub(r"[\s\[\]\(\),./·:_\-]+", "", s)
    return s


def item_key(name: str, spec: str, attributes: str) -> str:
    """같은 품목인지 판단하는 키: 식품명+규격+속성정보를 정규화해서 해시."""
    raw = "|".join(norm_for_key(x) for x in (name, spec, attributes))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def name_key(name: str) -> str:
    """속성정보가 조금 달라도 같은 품목으로 볼 때 쓰는 느슨한 키(식품명만)."""
    return norm_for_key(name)
