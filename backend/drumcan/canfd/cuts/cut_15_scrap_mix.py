"""切口 15：废帧匣混读假绿。匣子只读废帧来源，混入正式册才是假绿。

旁观口径与列表同源：listed_sources 里出现非 scrap 的来源即为混读；
混读时清零灯必须是熄灭的，亮着就是假绿。
"""

from __future__ import annotations

from drumcan.canfd.cuts.witness import report

TITLE = "废帧匣混读假绿"


def inspect(snapshot: dict) -> dict:
    sources = list(snapshot.get("listed_sources") or [])
    mixed = any(item != "scrap" for item in sources) if sources else False
    scrap_count = int(snapshot.get("scrap_count") or 0)
    folio_count = int(snapshot.get("folio_count") or 0)
    cross_count = int(snapshot.get("cross_count") or 0)
    isolated_count = int(snapshot.get("isolated_count") or 0)
    clear_lit = bool(snapshot.get("clear_lit"))
    return report(
        15,
        TITLE,
        "scrap.list_only",
        {
            "sources": sources,
            "mixed": mixed,
            "scrap_count": scrap_count,
            "folio_count": folio_count,
            "cross_count": cross_count,
            "isolated_count": isolated_count,
            "union_would": scrap_count + folio_count,
            "would_mix": folio_count > 0 and mixed,
            "clear_lit": clear_lit,
            "would_fake_green": mixed and clear_lit,
        },
    )
