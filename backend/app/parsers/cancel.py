"""학교 발주서 메모 칸의 '취소' 표시를 발주에 반영한다.

- '취소' / '전량취소'만 적힌 품목        → 품목 전체를 발주에서 뺀다
- '11.26 취소', '23일 취소' 처럼 날짜가 있으면 → 그날 수량만 뺀다
- 그 밖의 취소 메모('조식취소', '하나는 취소' 등) → 그대로 두고 경고로 알려 담당자가 확인한다
빠진 내용은 모두 파일 경고로 남긴다.
"""
from __future__ import annotations

import re

from .order_parser import ParsedFile

_WHOLE = re.compile(r"^(전량\s*)?취소$")
_DATED = re.compile(r"^(?:(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?|(\d{1,2})\s*일)\s*취소$")


def apply_cancellations(pf: ParsedFile) -> list[str]:
    warnings: list[str] = []
    kept = []
    for ln in pf.lines:
        memos = [str(e).strip() for e in ln.extra if "취소" in str(e)]
        if not memos:
            kept.append(ln)
            continue
        label = f"{ln.row}행 '{ln.name}'"
        memo = memos[0]
        compact = memo.replace(" ", "")
        if _WHOLE.match(compact) or compact.startswith("전량취소"):
            extra = "" if _WHOLE.match(compact) else f" (메모: {memo})"
            warnings.append(f"취소 제외: {label} 전체{extra}")
            continue
        m = _DATED.match(memo)
        if m:
            mon, day = (int(m.group(1)), int(m.group(2))) if m.group(1) else (None, int(m.group(3)))
            hit = [d for d in ln.qty_by_date if d.day == day and (mon is None or d.month == mon)]
            if hit:
                for d in hit:
                    ln.qty_by_date.pop(d)
                ln.total_qty = round(sum(ln.qty_by_date.values()), 3)
                warnings.append(f"취소 제외: {label} {', '.join(f'{d.month}.{d.day}' for d in hit)} 수량")
                if ln.qty_by_date:
                    kept.append(ln)
                continue
        warnings.append(f"취소 메모 확인 필요: {label} — '{memo}' (자동으로 빼지 않았습니다)")
        kept.append(ln)
    pf.lines = kept
    return warnings
