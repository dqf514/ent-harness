from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.modules.datatable.models import DataRecord, DataTable
from app.modules.datatable.schemas import RecordCreate, RecordUpdate, TableCreate, TableUpdate


def _require(actor: Actor, perm: str, level: str = "read") -> None:
    if not actor.can(perm, level):
        raise Forbidden(perm)


def _table_out(t: DataTable, record_count: int = 0) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "fields": t.fields or [],
        "owner_id": t.owner_id,
        "record_count": record_count,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


def _record_out(r: DataRecord) -> dict:
    return {
        "id": r.id,
        "table_id": r.table_id,
        "data": r.data or {},
        "created_by": r.created_by,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _validate_schema(fields: list[dict]) -> None:
    keys: set[str] = set()
    supported = {"text", "textarea", "number", "date", "datetime", "boolean", "select"}
    for field in fields:
        key = str(field.get("key") or "").strip()
        if not key or not key.replace("_", "a").isalnum() or key[0].isdigit():
            raise AppError("invalid_field_key", "字段标识必须是非空字母/数字/下划线组合，且不能以数字开头", 422)
        if key in keys:
            raise AppError("duplicate_field_key", f"字段标识重复：{key}", 422)
        keys.add(key)
        if field.get("type", "text") not in supported:
            raise AppError("invalid_field_type", f"不支持的字段类型：{field.get('type')}", 422)
        if field.get("type") == "select" and not field.get("options"):
            raise AppError("missing_options", f"下拉字段 {key} 必须提供 options", 422)


def _validate_data(table: DataTable, data: dict) -> None:
    fields = table.fields or []
    allowed = {str(f.get("key")) for f in fields if f.get("key")}
    if not allowed:
        return
    unknown = set(data.keys()) - allowed
    if unknown:
        raise AppError("unknown_fields", f"记录包含未定义的字段：{', '.join(sorted(unknown))}", 422)
    for field in fields:
        key = str(field.get("key") or "")
        value = data.get(key)
        if field.get("required") and (value is None or value == ""):
            raise AppError("required_field", f"字段「{field.get('label') or key}」为必填项", 422)
        if value is None or value == "":
            continue
        kind = field.get("type", "text")
        if kind == "number" and not isinstance(value, (int, float)):
            raise AppError("invalid_field_value", f"字段「{key}」必须是数字", 422)
        if kind == "boolean" and not isinstance(value, bool):
            raise AppError("invalid_field_value", f"字段「{key}」必须是布尔值", 422)
        if kind == "select" and value not in (field.get("options") or []):
            raise AppError("invalid_field_value", f"字段「{key}」不在允许的选项中", 422)


async def list_tables(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "data.records")
    tables = (await db.execute(select(DataTable).order_by(DataTable.created_at.desc()))).scalars().all()
    counts: dict[str, int] = {}
    for t in tables:
        counts[t.id] = len((await db.execute(select(DataRecord.id).where(DataRecord.table_id == t.id))).all())
    return {"items": [_table_out(t, counts.get(t.id, 0)) for t in tables]}


async def create_table(db: AsyncSession, actor: Actor, payload: TableCreate) -> dict:
    _require(actor, "data.schema", "edit")
    _validate_schema(payload.fields)
    table = DataTable(
        name=payload.name.strip(), description=payload.description, fields=payload.fields, owner_id=actor.user_id
    )
    db.add(table)
    await db.commit()
    await db.refresh(table)
    return _table_out(table)


async def update_table(db: AsyncSession, actor: Actor, table_id: str, payload: TableUpdate) -> dict:
    _require(actor, "data.schema", "edit")
    table = await db.get(DataTable, table_id)
    if table is None:
        raise AppError("not_found", "数据表不存在", 404)
    _validate_schema(payload.fields)
    new_keys = {str(f.get("key")) for f in payload.fields if f.get("key")}
    old_keys = {str(f.get("key")) for f in (table.fields or []) if f.get("key")}
    removed = old_keys - new_keys
    if removed:
        rows = (await db.execute(select(DataRecord).where(DataRecord.table_id == table_id))).scalars().all()
        for record in rows:
            if removed.intersection((record.data or {}).keys()):
                raise AppError(
                    "field_in_use",
                    f"字段 {', '.join(sorted(removed))} 已被历史记录使用，不能删除；请保留字段或先处理记录",
                    409,
                )
    table.name = payload.name.strip()
    table.description = payload.description
    table.fields = payload.fields
    await db.commit()
    await db.refresh(table)
    count = len((await db.execute(select(DataRecord.id).where(DataRecord.table_id == table_id))).all())
    return _table_out(table, count)


async def delete_table(db: AsyncSession, actor: Actor, table_id: str) -> dict:
    _require(actor, "data.schema", "edit")
    table = await db.get(DataTable, table_id)
    if table is None:
        raise AppError("not_found", "数据表不存在", 404)
    await db.execute(DataRecord.__table__.delete().where(DataRecord.table_id == table_id))
    await db.delete(table)
    await db.commit()
    return {"deleted": True}


async def get_table(db: AsyncSession, actor: Actor, table_id: str) -> dict:
    _require(actor, "data.records")
    table = await db.get(DataTable, table_id)
    if table is None:
        raise AppError("not_found", "数据表不存在", 404)
    records = (
        await db.execute(select(DataRecord).where(DataRecord.table_id == table_id).order_by(DataRecord.created_at.desc()).limit(500))
    ).scalars().all()
    return {"table": _table_out(table, len(records)), "records": [_record_out(r) for r in records]}


async def add_record(db: AsyncSession, actor: Actor, table_id: str, payload: RecordCreate) -> dict:
    _require(actor, "data.records", "edit")
    table = await db.get(DataTable, table_id)
    if table is None:
        raise AppError("not_found", "数据表不存在", 404)
    _validate_data(table, payload.data)
    record = DataRecord(table_id=table_id, data=payload.data, created_by=actor.user_id)
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return _record_out(record)


async def update_record(
    db: AsyncSession, actor: Actor, table_id: str, record_id: str, payload: RecordUpdate
) -> dict:
    _require(actor, "data.records", "edit")
    table = await db.get(DataTable, table_id)
    if table is None:
        raise AppError("not_found", "数据表不存在", 404)
    record = await db.get(DataRecord, record_id)
    if record is None or record.table_id != table_id:
        raise AppError("not_found", "记录不存在", 404)
    _validate_data(table, payload.data)
    record.data = {**(record.data or {}), **payload.data}
    await db.commit()
    await db.refresh(record)
    return _record_out(record)


async def delete_record(db: AsyncSession, actor: Actor, table_id: str, record_id: str) -> dict:
    _require(actor, "data.records", "edit")
    record = await db.get(DataRecord, record_id)
    if record is None or record.table_id != table_id:
        raise AppError("not_found", "记录不存在", 404)
    await db.delete(record)
    await db.commit()
    return {"deleted": True}


async def list_records(db: AsyncSession, actor: Actor, table_name: str) -> dict:
    _require(actor, "data.records")
    table = (
        await db.execute(select(DataTable).where(DataTable.name.ilike(f"%{table_name}%")).limit(1))
    ).scalar_one_or_none()
    if table is None:
        return {"items": [], "message": "未找到数据表"}
    rows = (
        await db.execute(select(DataRecord).where(DataRecord.table_id == table.id).order_by(DataRecord.created_at.desc()).limit(50))
    ).scalars().all()
    return {"table": table.name, "items": [_record_out(r) for r in rows]}
