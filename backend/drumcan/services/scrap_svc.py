"""废帧匣。写入只收废帧；列表、清点、隔离、清零都从同一份来源计数读数。

匣册混读的来源在落库时就定死（source 列）。列表按来源分家：正式录包册只碰
log_folio，废帧匣默认只列 source='scrap' 的真废帧。混入的正式页作为串页记录
单列，不删、不标成已清废帧；清零只对纯废帧生效，匣里有一条非废帧灯就熄灭。

高频检索走分组计数 + 独立 LIMIT 查询，不把全表拉进 Python 再筛。
"""

from __future__ import annotations

import json

from drumcan.canfd.explain import hints_for
from drumcan.canfd.scrap_view import (
    SOURCE_FOLIO,
    SOURCE_ISOLATED,
    SOURCE_SCRAP,
    STATE_MIXED,
    STATE_SCRAP,
    classify,
    cut_notes,
    folio_count as count_folios,
    indicator as read_indicator,
    indicator_from,
    is_isolated,
    parse_reasons,
    public_row,
    source_counts,
)
from drumcan.services.clock_svc import peek_next
from drumcan.services.guard_svc import wall_now


def write_scrap(conn, report: dict, operator_name: str) -> int:
    ms = peek_next(conn)
    wall = wall_now()
    wire = report.get("wire") or {}
    reasons = report.get("reasons") or []
    summary = "；".join(item["text"] for item in reasons) or "未能归类的废帧"
    arb = report.get("arbitration") or {}
    dlc = report.get("dlc") or {}
    seq = report.get("sequence") or {}
    conn.execute("BEGIN")
    try:
        cur = conn.execute(
            """
            INSERT INTO scrap_bin (
                source, channel, arbitration_id, extended, dlc, payload_hex, sequence,
                reasons, summary, received_ms, wall_text, operator_name,
                nom_bits, dat_bits, nominal_bitrate, data_bitrate
            ) VALUES ('scrap', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report.get("channel") or "",
                int(arb.get("value") or 0),
                1 if arb.get("extended") else 0,
                int(dlc.get("code") or 0) if dlc.get("code") is not None else 0,
                report.get("payload_hex") or "",
                int(seq.get("value") or 0) if seq.get("value") is not None else 0,
                json.dumps(reasons, ensure_ascii=False),
                summary,
                ms,
                wall,
                operator_name,
                int(wire.get("nom_bits") or 0),
                int(wire.get("dat_bits") or 0),
                int(report.get("nominal_bitrate") or 0),
                int(report.get("data_bitrate") or 0),
            ),
        )
        scrap_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO occupancy (
                channel, nom_bits, dat_bits, nominal_bitrate, data_bitrate, at_ms, source
            ) VALUES (?, ?, ?, ?, ?, ?, 'scrap')
            """,
            (
                report.get("channel") or "",
                int(wire.get("nom_bits") or 0),
                int(wire.get("dat_bits") or 0),
                int(report.get("nominal_bitrate") or 0),
                int(report.get("data_bitrate") or 0),
                ms,
            ),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return scrap_id


def write_mix_probe(conn, operator_name: str, folio_id: int, channel: str, arb_id: int,
                    extended: bool, dlc: int, payload_hex: str, sequence: int) -> int:
    """台架样本 DC-SCRAP-15 的混入面：把一页正式册页投影进匣子。

    只登记来源与指向的册页号，不改正式册，也不标成已清废帧。
    """
    ms = peek_next(conn)
    wall = wall_now()
    marker = [{"code": f"folio:{int(folio_id)}", "text": "正式录包页混入废帧匣"}]
    conn.execute("BEGIN")
    try:
        cur = conn.execute(
            """
            INSERT INTO scrap_bin (
                source, channel, arbitration_id, extended, dlc, payload_hex, sequence,
                reasons, summary, received_ms, wall_text, operator_name,
                nom_bits, dat_bits, nominal_bitrate, data_bitrate
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0)
            """,
            (
                SOURCE_FOLIO,
                channel,
                int(arb_id),
                1 if extended else 0,
                int(dlc),
                payload_hex or "",
                int(sequence),
                json.dumps(marker, ensure_ascii=False),
                "正式录包页混入废帧匣",
                ms,
                wall,
                operator_name,
            ),
        )
        probe_id = int(cur.lastrowid)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return probe_id


def _public_sql(conn, where: str, args: list, keyword: str | None, limit: int) -> dict:
    clauses = [where]
    params = list(args)
    if keyword:
        clauses.append("(summary LIKE ? OR channel LIKE ?)")
        like = f"%{keyword.strip()}%"
        params.extend([like, like])
    sql = "SELECT * FROM scrap_bin WHERE " + " AND ".join(clauses) + " ORDER BY id DESC"
    if limit > 0:
        sql += " LIMIT ?"
        params.append(int(limit))
    rows = conn.execute(sql, params).fetchall()
    items = [public_row(row) for row in rows]
    total_sql = "SELECT COUNT(*) AS n FROM scrap_bin WHERE " + " AND ".join(clauses)
    total = int(conn.execute(total_sql, params[: len(params) - (1 if limit > 0 else 0)]).fetchone()["n"])
    return {"rows": items, "total": total}


def list_scrap(conn, channel: str | None = None, keyword: str | None = None, limit: int = 500) -> dict:
    """匣子列表。默认只列真废帧；串页与隔离另走开关，永远不混在同一列里。

    每次请求用一个读事务把计数、灯和列表圈在同一个快照里，
    避免读到「计数已变、列表还是旧」的半截口径。
    """
    if conn.in_transaction:
        conn.execute("COMMIT")
    conn.execute("BEGIN")
    try:
        clauses = ["source = 'scrap'"]
        args: list = []
        if channel:
            clauses.append("channel = ?")
            args.append(channel)
        where = " AND ".join(clauses)
        page = _public_sql(conn, where, args, keyword, max(1, min(int(limit or 500), 2000)))
        counts = source_counts(conn)
        folios = count_folios(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    lamp = indicator_from(counts, folios)
    mark = cut_notes(counts, folios, lamp)
    return {
        "ok": True,
        "rows": page["rows"],
        "row_total": page["total"],
        "source": SOURCE_SCRAP,
        "baseline": {
            "scrap_count": counts["scrap"],
            "cross_count": counts["cross"],
            "isolated_count": counts["isolated"],
            "folio_count": folios,
        },
        "indicator": lamp,
        "armed_cuts": mark["armed_cuts"],
        "cut_mutated": mark["cut_mutated"],
    }


def mixed_list(conn, limit: int = 500) -> dict:
    """串页记录单列。这里列出的都不是废帧，只是被混进来的正式页。"""
    if conn.in_transaction:
        conn.execute("COMMIT")
    conn.execute("BEGIN")
    try:
        page = _public_sql(conn, "source = 'folio'", [], None, max(1, min(int(limit or 500), 2000)))
        counts = source_counts(conn)
        folios = count_folios(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {
        "ok": True,
        "rows": page["rows"],
        "row_total": page["total"],
        "indicator": indicator_from(counts, folios),
        "baseline": {"scrap_count": counts["scrap"], "cross_count": counts["cross"],
                     "isolated_count": counts["isolated"], "folio_count": folios},
    }


def isolated_list(conn, limit: int = 500) -> dict:
    if conn.in_transaction:
        conn.execute("COMMIT")
    conn.execute("BEGIN")
    try:
        page = _public_sql(conn, "source = 'isolated'", [], None, max(1, min(int(limit or 500), 2000)))
        counts = source_counts(conn)
        folios = count_folios(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {
        "ok": True,
        "rows": page["rows"],
        "row_total": page["total"],
        "indicator": indicator_from(counts, folios),
    }


def get_scrap(conn, scrap_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM scrap_bin WHERE id = ?", (scrap_id,)).fetchone()
    if row is None:
        return None
    return public_row(row)


def snapshot(conn) -> dict:
    """清零三面同源：计数、灯、回显行都在同一个读快照里取。"""
    if conn.in_transaction:
        conn.execute("COMMIT")
    conn.execute("BEGIN")
    try:
        counts = source_counts(conn)
        folios = count_folios(conn)
        rows = conn.execute(
            "SELECT * FROM scrap_bin WHERE source = 'scrap' ORDER BY id DESC LIMIT 200"
        ).fetchall()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    lamp = indicator_from(counts, folios)
    mark = cut_notes(counts, folios, lamp)
    return {
        "ok": True,
        "indicator": lamp,
        "baseline": {
            "scrap_count": counts["scrap"],
            "cross_count": counts["cross"],
            "isolated_count": counts["isolated"],
            "folio_count": folios,
        },
        "rows": [public_row(row) for row in rows],
        "armed_cuts": mark["armed_cuts"],
        "cut_mutated": mark["cut_mutated"],
    }


def clear_scrap(conn, operator_name: str) -> dict:
    """一键清匣。只受理纯废帧。

    甲口径：既有废帧、又有混入时，整笔拒绝——既不清废帧，也绝不碰正式页；
    混入留给 /isolate 转隔离。检查和删除在同一个 BEGIN IMMEDIATE 里完成，
    并发清匣也不会一边看到纯废帧、一边删到混入页。
    """
    if conn.in_transaction:
        conn.execute("COMMIT")
    conn.execute("BEGIN IMMEDIATE")
    try:
        counts = source_counts(conn)
        folios = count_folios(conn)
        lamp = indicator_from(counts, folios)
        if counts["mixed"] > 0:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "mixed_refused",
                "message": f"匣中尚有 {counts['mixed']} 条非废帧，清零灯熄灭，先走隔离待拆",
                "indicator": lamp,
                "cleared": 0,
            }
        cur = conn.execute("DELETE FROM scrap_bin WHERE source = 'scrap'")
        cleared = int(cur.rowcount if cur.rowcount >= 0 else 0)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    after = read_indicator(conn)
    return {
        "ok": True,
        "code": "cleared",
        "message": f"清掉 {cleared} 条废帧，正式册未动",
        "cleared": cleared,
        "indicator": after,
    }


def isolate_mixed(conn, operator_name: str, reason: str = "") -> dict:
    """把匣里的串页记录整体转入隔离待拆。

    乙口径入口。串页只是改了归属，没被清掉，也没被标成干净废帧；
    清零灯仍由 indicator 统一定：隔离没拆清之前保持熄灭。
    """
    if conn.in_transaction:
        conn.execute("COMMIT")
    note = (reason or "").strip() or "串页记录转入隔离待拆"
    conn.execute("BEGIN IMMEDIATE")
    try:
        cross = conn.execute("SELECT id, reasons FROM scrap_bin WHERE source = 'folio'").fetchall()
        if not cross:
            conn.execute("COMMIT")
            return {"ok": False, "code": "nothing_mixed", "message": "匣中没有串页记录", "moved": 0,
                    "indicator": read_indicator(conn)}
        for row in cross:
            reasons = parse_reasons(row["reasons"])
            reasons.append({"code": "isolated", "text": note})
            conn.execute(
                "UPDATE scrap_bin SET source = ?, reasons = ?, summary = ? WHERE id = ?",
                (SOURCE_ISOLATED, json.dumps(reasons, ensure_ascii=False), note, int(row["id"])),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"ok": True, "code": "isolated", "message": note, "moved": len(cross), "indicator": read_indicator(conn)}


def _folio_target(row) -> int | None:
    for item in parse_reasons(row["reasons"]):
        code = str(item.get("code") or "") if isinstance(item, dict) else ""
        if code.startswith("folio:"):
            try:
                return int(code.split(":", 1)[1])
            except ValueError:
                return None
    return None

def resolve_isolated(conn, operator_name: str) -> dict:
    """拆清：把隔离记录逐条对回正式册。

    结局二选一：
    1. 原册页还在——串页只是投影，删掉投影即可，正式侧零变化；
    2. 原册页不在——退回正式册一页新册页（含册脊），匣里不再留这条记录。
    拆清前灯不亮；拆完且匣里没有别的串页后才重新点亮。
    """
    isolated = conn.execute("SELECT * FROM scrap_bin WHERE source = 'isolated' ORDER BY id").fetchall()
    if not isolated:
        return {"ok": False, "code": "nothing_isolated", "message": "没有待拆的隔离记录", "resolved": 0,
                "indicator": read_indicator(conn)}
    if conn.in_transaction:
        conn.execute("COMMIT")
    original = 0
    restored = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        for row in isolated:
            folio_id = _folio_target(row)
            exists = folio_id is not None and conn.execute(
                "SELECT 1 FROM log_folio WHERE id = ?", (folio_id,)
            ).fetchone() is not None
            if exists:
                original += 1
            else:
                _restore_folio(conn, row)
                restored += 1
            conn.execute("DELETE FROM scrap_bin WHERE id = ?", (int(row["id"]),))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    after = read_indicator(conn)
    verdict = "已拆清，清零灯可亮" if after["lit"] else "已拆清这批，匣里仍有串页，清零灯仍熄灭"
    return {
        "ok": True,
        "code": "resolved",
        "message": verdict,
        "resolved": len(isolated),
        "restored_original": original,
        "released": restored,
        "indicator": after,
    }


def _restore_folio(conn, row) -> None:
    """把一条找不到原册页的隔离记录退回正式册。册页与册脊同一事务内补齐。"""
    ms = peek_next(conn)
    wall = wall_now()
    key = f"restored|{row['channel']}|{row['arbitration_id']}|{row['sequence']}|{row['payload_hex']}"
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO log_folio (
            channel, arbitration_id, extended, ecu_name, dlc, payload_hex, payload_len,
            brs, esi, remote, sequence, crc_hex, stuff_count, nom_bits, dat_bits,
            nominal_bitrate, data_bitrate, clean, fault_tags, received_ms, wall_text,
            retry_count, idempotency_key, operator_name
        ) VALUES (?, ?, ?, '', ?, ?, ?, 0, 0, 0, ?, '', 0, ?, ?, ?, ?, 0, '[]', ?, ?, 0, ?, ?)
        """,
        (
            row["channel"],
            int(row["arbitration_id"]),
            int(row["extended"]),
            int(row["dlc"]),
            row["payload_hex"],
            (len(row["payload_hex"]) // 2) if row["payload_hex"] else 0,
            int(row["sequence"]),
            int(row["nom_bits"]),
            int(row["dat_bits"]),
            int(row["nominal_bitrate"]),
            int(row["data_bitrate"]),
            int(row["received_ms"]),
            wall,
            key,
            row["operator_name"],
        ),
    )
    if cur.rowcount <= 0:
        return
    folio_id = int(cur.lastrowid)
    conn.execute(
        "INSERT OR IGNORE INTO folio_stub (folio_id, crc_hex, nom_bits, dat_bits, written_ms) VALUES (?, '', ?, ?, ?)",
        (folio_id, int(row["nom_bits"]), int(row["dat_bits"]), ms),
    )
