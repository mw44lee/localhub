"""월 안의 주차 계산. 일~토를 한 주로 묶고, 1일이 들어 있는 주가 1주차.

예) 2026-10: 1주차 10.01(목)~10.03, 2주차 10.04~10.10 …
    2026-11: 1주차 11.01(일)~11.07, 2주차 11.08~11.14 …
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass
class Week:
    no: int
    start: date
    end: date

    def contains(self, d: date) -> bool:
        return self.start <= d <= self.end

    @property
    def label(self) -> str:
        return f"{self.no}주차 ({self.start:%m.%d}~{self.end:%m.%d})"


def weeks_of_month(ym: str) -> list[Week]:
    y, m = map(int, ym.split("-"))
    first = date(y, m, 1)
    last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    weeks = []
    start = first
    no = 1
    while start <= last:
        # 토요일(weekday 5)까지
        end = min(start + timedelta(days=(5 - start.weekday()) % 7), last)
        weeks.append(Week(no, start, end))
        start = end + timedelta(days=1)
        no += 1
    return weeks


def week_of(ym: str, d: date) -> int:
    for w in weeks_of_month(ym):
        if w.contains(d):
            return w.no
    return 0
