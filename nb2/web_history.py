"""Read only the member-visible projection, without fetching delivery or update data."""
from datetime import date

TYPES = {"earthquake", "earthquake_warning", "weather_alarm", "tsunami", "typhoon"}
FIELDS = ("type", "description", "source", "time", "is_training", "is_cancelled")


async def summaries(connection, *, category="", keyword="", source="", start: date | None = None,
                    end: date | None = None, flag="", page=1, limit=20):
    if category and category not in TYPES:
        raise ValueError("未知灾害类型")
    if start and end and start > end:
        raise ValueError("开始日期须早于或等于结束日期")
    if flag not in {"", "training", "cancelled"}:
        raise ValueError("未知标记")
    clauses, params = [], []
    if category:
        clauses.append("type = ?")
        params.append(category)
    for column, value in (("description", keyword), ("source", source)):
        if value.strip():
            clauses.append(f"instr(lower({column}), lower(?)) > 0")
            params.append(value.strip())
    for operator, bound in ((">=", start), ("<=", end)):
        if bound:
            clauses.append(f"substr(time, 1, 10) {operator} ?")
            params.append(bound.isoformat())
    if flag:
        clauses.append(("is_training" if flag == "training" else "is_cancelled") + " = 1")
    where = " AND ".join(["n = 1", *clauses])
    sql = f"""
        WITH latest AS (
            SELECT CASE WHEN type='weather' THEN 'weather_alarm' ELSE type END AS type,
                   description, source, time, is_training, is_cancelled, id,
                   ROW_NUMBER() OVER (
                       PARTITION BY COALESCE(NULLIF(unique_id, ''), NULLIF(real_event_id, ''), CAST(id AS TEXT))
                       ORDER BY time DESC, updated_at DESC, id DESC
                   ) AS n
            FROM events
        )
        SELECT type, description, source, time, is_training, is_cancelled
        FROM latest WHERE {where}
        ORDER BY time DESC, id DESC LIMIT ? OFFSET ?
    """
    async with connection.execute(sql, (*params, limit + 1, (page - 1) * limit)) as cursor:
        rows = await cursor.fetchall()
    items = [dict(zip(FIELDS, row)) for row in rows[:limit]]
    for row in items:
        for name in ("is_training", "is_cancelled"):
            row[name] = row[name] in (True, 1, "1")
    return {"items": items, "page": page, "has_more": len(rows) > limit}
