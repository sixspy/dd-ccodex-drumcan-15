"""废帧匣，以及匣册混读的隔离待拆与清零。

列表、基线、清零灯都从同一份来源判定读数；清零只动纯废帧，混入的正式页
不删不标。隔离待拆是乙口径的旁路，与清匣互不覆盖。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from drumcan.routers.deps import open_operator
from drumcan.services import scrap_svc

router = APIRouter(prefix="/api/scrap", tags=["scrap"])


@router.get("")
def listing(channel: str | None = None, keyword: str | None = None, limit: int = 500, ctx=Depends(open_operator)):
    return scrap_svc.list_scrap(ctx["conn"], channel or None, keyword or None, limit)


@router.get("/state")
def state(ctx=Depends(open_operator)):
    """两册基线加固后的清零三面：匣子、灯、正式册计数。"""
    return scrap_svc.snapshot(ctx["conn"])


@router.get("/mixed")
def mixed(limit: int = 500, ctx=Depends(open_operator)):
    """串页记录单列。这里列出的都不是废帧，只是被混进来的正式页。"""
    return scrap_svc.mixed_list(ctx["conn"], limit)


@router.get("/isolated")
def isolated(limit: int = 500, ctx=Depends(open_operator)):
    """隔离待拆列表。"""
    return scrap_svc.isolated_list(ctx["conn"], limit)


@router.post("/clear")
def clear(ctx=Depends(open_operator)):
    """一键清匣。混入未拆时整笔拒绝，正式侧零增删。"""
    return scrap_svc.clear_scrap(ctx["conn"], ctx["operator"]["display_name"])


@router.post("/isolate")
def isolate(ctx=Depends(open_operator)):
    """串页记录整体转入隔离待拆，清零灯保持熄灭。"""
    return scrap_svc.isolate_mixed(ctx["conn"], ctx["operator"]["display_name"])


@router.post("/resolve")
def resolve(ctx=Depends(open_operator)):
    """拆清隔离：原册页在就删投影，不在就退回正式册。"""
    return scrap_svc.resolve_isolated(ctx["conn"], ctx["operator"]["display_name"])


@router.post("/probe")
def probe(ctx=Depends(open_operator)):
    """台架样本 DC-SCRAP-15：把一页正式册页投影进匣子，复现混读。

    只增一条串页记录，不改正式册；没有正式页时给出 409，不造空串页。
    """
    conn = ctx["conn"]
    folio = conn.execute(
        "SELECT id, channel, arbitration_id, extended, dlc, payload_hex, sequence "
        "FROM log_folio ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if folio is None:
        raise HTTPException(status_code=409, detail="正式册里还没有可投影的册页")
    probe_id = scrap_svc.write_mix_probe(
        conn,
        ctx["operator"]["display_name"],
        int(folio["id"]),
        folio["channel"],
        int(folio["arbitration_id"]),
        bool(folio["extended"]),
        int(folio["dlc"]),
        folio["payload_hex"],
        int(folio["sequence"]),
    )
    view = scrap_svc.snapshot(conn)
    view["probe_id"] = probe_id
    view["folio_id"] = int(folio["id"])
    return view


@router.get("/{scrap_id}")
def detail(scrap_id: int, ctx=Depends(open_operator)):
    item = scrap_svc.get_scrap(ctx["conn"], scrap_id)
    if item is None:
        raise HTTPException(status_code=404, detail="废帧不存在")
    if item["kind"] != "scrap":
        raise HTTPException(status_code=404, detail="这条不是废帧，请到串页或隔离列表查看")
    return {"ok": True, "row": item}
