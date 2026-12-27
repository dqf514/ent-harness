from __future__ import annotations

import ast
import copy
import logging
import math
import re
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.workflow.assignees import (
    assignee_options,
    resolve_assignees,
    validate_references,
    validate_rule_shapes,
)
from app.modules.workflow.models import (
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowTask,
    WorkflowTimeline,
)
from app.modules.workflow.schemas import DefinitionCreate, DefinitionUpdate, InstanceStart, TaskDecision

logger = logging.getLogger(__name__)

NODE_TYPE_LABELS = {
    "start": "开始",
    "approver": "审批",
    "handler": "办理",
    "cc": "抄送",
    "condition": "条件分支",
    "end": "结束",
}


# ---------------------------------------------------------------------------
# graph helpers
# ---------------------------------------------------------------------------

def _node_title(node: dict) -> str:
    config = node.get("config") or {}
    return str(config.get("title") or node.get("text") or node.get("name") or NODE_TYPE_LABELS.get(node.get("type", ""), node.get("id", "")))


def _node_map(graph: dict) -> dict[str, dict]:
    return {n["id"]: n for n in (graph.get("nodes") or []) if n.get("id")}


def _outgoing(graph: dict, node_id: str) -> list[str]:
    return [e["target"] for e in (graph.get("edges") or []) if e.get("source") == node_id and e.get("target")]


def validate_graph(graph: dict) -> None:
    """保存前校验流程图，避免无效节点/边被发布后无法运行。"""
    nodes = graph.get("nodes") or []
    if not nodes:
        raise AppError("invalid_graph", "流程至少需要一个开始节点和一个结束节点", 422)
    validate_rule_shapes(graph)
    ids = [str(n.get("id") or "") for n in nodes]
    if any(not i for i in ids):
        raise AppError("invalid_graph", "节点 ID 不能为空", 422)
    if len(ids) != len(set(ids)):
        raise AppError("invalid_graph", "节点 ID 不能重复", 422)
    node_map = {n["id"]: n for n in nodes}
    starts = [n for n in nodes if n.get("type") == "start"]
    ends = [n for n in nodes if n.get("type") == "end"]
    if len(starts) != 1:
        raise AppError("invalid_graph", "流程必须且只能有一个开始节点", 422)
    if not ends:
        raise AppError("invalid_graph", "流程至少需要一个结束节点", 422)
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in ids}
    for edge in graph.get("edges") or []:
        source, target = edge.get("source"), edge.get("target")
        if source not in node_map or target not in node_map:
            raise AppError("invalid_graph", f"连线指向不存在的节点：{source} → {target}", 422)
        if source == target:
            raise AppError("invalid_graph", f"节点 {source} 不能连接到自身", 422)
        adjacency[source].append(target)
    for node in nodes:
        ntype = node.get("type")
        config = node.get("config") or {}
        if ntype in ("approver", "handler") and config.get("apv_rel", "or") not in ("or", "and", "sequential"):
            raise AppError("invalid_graph", f"节点 {node['id']} 的审批方式无效", 422)
        if ntype == "condition":
            branches = config.get("branches") or []
            if not branches:
                raise AppError("invalid_graph", f"条件节点 {node['id']} 至少需要一个分支", 422)
            for branch in branches:
                target = branch.get("target")
                if target not in node_map:
                    raise AppError("invalid_graph", f"条件分支指向不存在的节点：{target}", 422)
                if not (branch.get("expr") or {}).get("field"):
                    raise AppError("invalid_graph", f"条件节点 {node['id']} 的分支缺少判断字段", 422)
                adjacency[node["id"]].append(target)
            default_target = config.get("default_target")
            if default_target and default_target not in node_map:
                raise AppError("invalid_graph", f"默认分支指向不存在的节点：{default_target}", 422)
            if default_target:
                adjacency[node["id"]].append(default_target)

    start_id = starts[0]["id"]
    reached: set[str] = set()
    visiting: set[str] = set()

    def walk(node_id: str) -> None:
        if node_id in reached:
            return
        if node_id in visiting:
            raise AppError("invalid_graph", "流程不能包含循环连线", 422)
        visiting.add(node_id)
        for target in adjacency[node_id]:
            walk(target)
        visiting.remove(node_id)
        reached.add(node_id)

    walk(start_id)
    if not any(e["id"] in reached for e in ends):
        raise AppError("invalid_graph", "从开始节点无法到达结束节点，请补全连线", 422)


FORM_TYPES = {
    "text", "textarea", "number", "money", "formula", "date", "datetime", "duration",
    "select", "multiselect", "boolean", "member", "department", "location", "attachment",
    "related_instance", "detail", "description", "phone", "bank_account",
}
DETAIL_TYPES = FORM_TYPES - {"detail", "description", "multiselect"}


def _validate_detail_definition(field: dict) -> None:
    columns = field.get("fields") or []
    if not isinstance(columns, list) or not columns:
        raise AppError("invalid_form_schema", f"明细 {field.get('key')} 至少需要一列", 422)
    keys: set[str] = set()
    for column in columns:
        key = str(column.get("key") or "").strip()
        if not key or key in keys:
            raise AppError("invalid_form_schema", f"明细 {field.get('key')} 的列 key 不能为空或重复", 422)
        if column.get("type", "text") not in DETAIL_TYPES:
            raise AppError("invalid_form_schema", f"明细列 {key} 的类型无效", 422)
        if column.get("type") == "formula":
            _validate_formula(str(column.get("expression") or ""))
        keys.add(key)
    numeric_keys = {
        str(column.get("key") or "") for column in columns
        if column.get("type") in ("number", "money", "duration", "boolean")
    }
    for column in columns:
        if column.get("type") != "formula":
            continue
        tree = ast.parse(str(column.get("expression") or ""), mode="eval")
        references = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        if not references.issubset(numeric_keys):
            raise AppError("invalid_form_schema", f"明细公式 {column.get('key')} 只能引用本明细的数字、金额、时长或开关列", 422)
    min_rows, max_rows = field.get("min_rows", 0), field.get("max_rows", 50)
    if not isinstance(min_rows, int) or not isinstance(max_rows, int) or not (0 <= min_rows <= max_rows <= 200):
        raise AppError("invalid_form_schema", f"明细 {field.get('key')} 的行数限制无效", 422)

def validate_form_definition(schema: list) -> None:
    keys: set[str] = set()
    for field in schema:
        key = str(field.get("key") or "").strip()
        if not key or key in keys:
            raise AppError("invalid_form_schema", "表单字段 key 不能为空或重复", 422)
        if field.get("type", "text") not in FORM_TYPES:
            raise AppError("invalid_form_schema", f"字段 {key} 的类型无效", 422)
        if field.get("width", 6) not in (3, 4, 6, 12):
            raise AppError("invalid_form_schema", f"字段 {key} 的宽度必须为 3、4、6 或 12", 422)
        if field.get("type") == "formula":
            _validate_formula(str(field.get("expression") or ""))
        if field.get("type") == "detail":
            _validate_detail_definition(field)
        keys.add(key)


def _validate_formula(expression: str) -> None:
    if not expression.strip():
        raise AppError("invalid_formula", "公式字段必须填写表达式", 422)
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise AppError("invalid_formula", "公式表达式无效", 422) from exc
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Name, ast.Load, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd)):
            raise AppError("invalid_formula", "公式仅支持字段、数字和 + - * / 运算", 422)
        if isinstance(node, ast.Name) and not re.fullmatch(r"[A-Za-z_]\w*", node.id):
            raise AppError("invalid_formula", f"公式字段名无效：{node.id}", 422)


def _eval_formula(expression: str, values: dict) -> float:
    _validate_formula(expression)
    tree = ast.parse(expression, mode="eval")
    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            return float(values.get(node.id) or 0)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Add): return left + right
            if isinstance(node.op, ast.Sub): return left - right
            if isinstance(node.op, ast.Mult): return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise AppError("formula_divide_by_zero", "公式除数不能为 0", 422)
                return left / right
        raise AppError("invalid_formula", "公式表达式无效", 422)
    result = evaluate(tree)
    if not math.isfinite(result):
        raise AppError("invalid_formula", "公式结果不是有效数字", 422)
    return result


async def resolve_field_options(db: AsyncSession, actor: Actor, field: dict) -> list[dict]:
    from app.modules.datatable.models import DataRecord, DataTable
    from app.modules.iam.models import Department, User

    source = field.get("data_source") or {}
    source_type = source.get("type") or ("static" if field.get("options") else "")
    if not source_type and field.get("type") in ("member", "department", "related_instance"):
        source_type = field["type"]
    if source_type == "static":
        return [{"value": str(option), "label": str(option)} for option in (source.get("options") or field.get("options") or [])]
    if source_type == "table":
        if not actor.can("data.records", "read"):
            raise Forbidden("data.records")
        table = await db.get(DataTable, source.get("table_id") or "")
        if table is None:
            raise AppError("not_found", "选项数据表不存在", 404)
        value_field = str(source.get("value_field") or "")
        label_field = str(source.get("label_field") or value_field)
        if not value_field:
            raise AppError("validation_error", "数据表选项需要指定值字段", 422)
        records = (await db.execute(select(DataRecord).where(DataRecord.table_id == table.id).order_by(DataRecord.created_at.desc()).limit(1000))).scalars().all()
        options = []
        seen = set()
        for record in records:
            value = (record.data or {}).get(value_field)
            label = (record.data or {}).get(label_field, value)
            if value is None or str(value) in seen:
                continue
            seen.add(str(value))
            options.append({"value": str(value), "label": str(label)})
        return options
    if source_type == "member":
        rows = (await db.execute(select(User).where(User.is_active.is_(True)).order_by(User.display_name))).scalars().all()
        return [{"value": row.id, "label": row.display_name or row.username} for row in rows]
    if source_type == "department":
        rows = (await db.execute(select(Department).where(Department.is_active.is_(True)).order_by(Department.name))).scalars().all()
        return [{"value": row.id, "label": row.name} for row in rows]
    if source_type == "related_instance":
        stmt = select(WorkflowInstance).order_by(WorkflowInstance.created_at.desc()).limit(200)
        if not (actor.is_system_admin or actor.can("workflow.monitor", "read")):
            stmt = stmt.where(WorkflowInstance.created_by == actor.user_id)
        rows = (await db.execute(stmt)).scalars().all()
        return [{"value": row.id, "label": f"{row.display_no} · {row.title}"} for row in rows]
    return []


async def data_options(db: AsyncSession, actor: Actor, schema: list) -> dict:
    if not actor.can("workflow.self", "read"):
        raise Forbidden("workflow.self")
    result = {}
    for field in schema:
        key = str(field.get("key") or "")
        if key and field.get("type") in ("select", "multiselect", "member", "department", "related_instance"):
            result[key] = await resolve_field_options(db, actor, field)
        if key and field.get("type") == "detail":
            for column in field.get("fields") or []:
                column_key = str(column.get("key") or "")
                if column_key and column.get("type") in ("select", "member", "department", "related_instance"):
                    result[f"{key}.{column_key}"] = await resolve_field_options(db, actor, column)
    return result


async def _validate_detail_data(db: AsyncSession, actor: Actor, field: dict, value: Any, label: str) -> list[dict]:
    if not isinstance(value, list):
        raise AppError("form_type", f"字段 {label} 必须为明细行数组", 422)
    min_rows, max_rows = field.get("min_rows", 0), field.get("max_rows", 50)
    if not min_rows <= len(value) <= max_rows:
        raise AppError("form_rows", f"字段 {label} 需要 {min_rows}–{max_rows} 行，当前为 {len(value)} 行", 422)
    rows: list[dict] = []
    for index, raw in enumerate(value, start=1):
        if not isinstance(raw, dict):
            raise AppError("form_type", f"字段 {label} 第 {index} 行格式无效", 422)
        cleaned_row: dict = {}
        for column in field.get("fields") or []:
            key = str(column.get("key") or "")
            column_label = f"{label} 第 {index} 行·{column.get('label') or key}"
            column_type = column.get("type", "text")
            cell = raw.get(key)
            if column_type == "formula":
                result = _eval_formula(str(column.get("expression") or ""), raw)
                precision = column.get("precision", 2)
                cleaned_row[key] = round(result, precision if isinstance(precision, int) and 0 <= precision <= 8 else 2)
                continue
            if column.get("required") and (cell is None or cell == "" or cell == []):
                raise AppError("form_required", f"{column_label}为必填项", 422, {"field": f"{field.get('key')}.{index - 1}.{key}"})
            cleaned_row[key] = cell
            if cell is None or cell == "":
                continue
            if column_type in ("number", "money", "duration"):
                try:
                    number = float(cell)
                except (TypeError, ValueError) as exc:
                    raise AppError("form_type", f"{column_label}必须是数字", 422) from exc
                if not math.isfinite(number):
                    raise AppError("form_type", f"{column_label}必须是有效数字", 422)
                cleaned_row[key] = number
            elif column_type == "boolean" and not isinstance(cell, bool):
                raise AppError("form_type", f"{column_label}必须是布尔值", 422)
            elif column_type in ("select", "member", "department", "related_instance"):
                if isinstance(cell, list):
                    raise AppError("form_type", f"{column_label}只能选择一个选项", 422)
                options = await resolve_field_options(db, actor, column)
                if str(cell) not in {item["value"] for item in options}:
                    raise AppError("form_option", f"{column_label}包含无效或已失效的选项", 422)
            elif column_type in ("date", "datetime"):
                try:
                    if column_type == "date":
                        date.fromisoformat(str(cell))
                    else:
                        datetime.fromisoformat(str(cell).replace("Z", "+00:00"))
                except ValueError as exc:
                    raise AppError("form_type", f"{column_label}的日期格式无效", 422) from exc
            elif column_type == "attachment":
                if not isinstance(cell, list) or any(not isinstance(item, (str, dict)) for item in cell):
                    raise AppError("form_type", f"{column_label}的附件格式无效", 422)
            elif column_type == "phone" and not re.fullmatch(r"\+?[0-9 -]{5,20}", str(cell)):
                raise AppError("form_type", f"{column_label}的手机号格式无效", 422)
            elif column_type == "bank_account" and not re.fullmatch(r"[0-9][0-9 -]{5,31}", str(cell)):
                raise AppError("form_type", f"{column_label}的银行账号格式无效", 422)
            elif isinstance(cell, str) and len(cell) > 5000:
                raise AppError("form_type", f"{column_label}内容过长", 422)
        rows.append(cleaned_row)
    return rows


async def validate_form_data(db: AsyncSession, actor: Actor, schema: list, data: dict) -> dict:
    allowed_keys = {str(field.get("key") or "") for field in schema}
    cleaned = dict(data) if not schema else {key: value for key, value in dict(data).items() if key in allowed_keys}
    for field in schema:
        key = str(field.get("key") or "")
        label = str(field.get("label") or key)
        value = cleaned.get(key)
        field_type = field.get("type", "text")
        if field_type == "description":
            cleaned.pop(key, None)
            continue
        if field_type == "formula":
            cleaned[key] = _eval_formula(str(field.get("expression") or ""), cleaned)
            continue
        if field.get("required") and (value is None or value == "" or value == []):
            raise AppError("form_required", f"请填写必填字段：{label}", 422, {"field": key})
        if value is None or value == "":
            continue
        if field_type in ("number", "money", "duration"):
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise AppError("form_type", f"字段 {label} 必须是数字", 422) from exc
            if not math.isfinite(number):
                raise AppError("form_type", f"字段 {label} 必须是有效数字", 422)
            cleaned[key] = number
        elif field_type == "boolean" and not isinstance(value, bool):
            raise AppError("form_type", f"字段 {label} 必须是布尔值", 422)
        elif field_type in ("select", "multiselect", "member", "department", "related_instance"):
            options = await resolve_field_options(db, actor, field)
            allowed = {item["value"] for item in options}
            values = value if isinstance(value, list) else [value]
            if field_type == "multiselect" and not isinstance(value, list):
                raise AppError("form_type", f"字段 {label} 必须为多选数组", 422)
            if field_type != "multiselect" and isinstance(value, list):
                raise AppError("form_type", f"字段 {label} 只能选择一个选项", 422)
            if any(str(item) not in allowed for item in values):
                raise AppError("form_option", f"字段 {label} 包含无效或已失效的选项", 422)
        elif field_type in ("date", "datetime"):
            try:
                if field_type == "date":
                    date.fromisoformat(str(value))
                else:
                    datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError as exc:
                raise AppError("form_type", f"字段 {label} 的日期格式无效", 422) from exc
        elif field_type == "detail":
            cleaned[key] = await _validate_detail_data(db, actor, field, value, label)
        elif field_type == "attachment":
            if not isinstance(value, list) or any(not isinstance(item, (str, dict)) for item in value):
                raise AppError("form_type", f"字段 {label} 的附件格式无效", 422)
        elif field_type == "phone" and not re.fullmatch(r"\+?[0-9 -]{5,20}", str(value)):
            raise AppError("form_type", f"字段 {label} 的手机号格式无效", 422)
        elif field_type == "bank_account" and not re.fullmatch(r"[0-9][0-9 -]{5,31}", str(value)):
            raise AppError("form_type", f"字段 {label} 的银行账号格式无效", 422)
        elif isinstance(value, str) and len(value) > 5000:
            raise AppError("form_type", f"字段 {label} 内容过长", 422)
    return cleaned


def _field_value(variables: dict, field: str) -> Any:
    if not field:
        return None
    if field.startswith("form."):
        cur: Any = variables.get("form", {})
        rest = field[5:]
    else:
        cur = variables
        rest = field
    for part in rest.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            cur = None
            break
    if cur is None and not field.startswith("form."):
        cur = variables.get("form", {})
        for part in rest.split("."):
            if isinstance(cur, dict):
                cur = cur.get(part)
            else:
                return None
    return cur


def _as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def eval_condition(expr: dict | None, variables: dict) -> bool:
    """条件表达式求值：{field, op, value}；op ∈ eq/ne/gt/gte/lt/lte/contains/in。"""
    if not expr or not isinstance(expr, dict):
        return False
    actual = _field_value(variables, str(expr.get("field") or ""))
    op = str(expr.get("op") or "eq")
    expected = expr.get("value")
    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op in ("gt", "gte", "lt", "lte"):
        a, b = _as_number(actual), _as_number(expected)
        if a is None or b is None:
            return False
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
    if op == "contains":
        if isinstance(actual, str) and isinstance(expected, str):
            return expected in actual
        if isinstance(actual, (list, tuple)):
            return expected in actual
        return False
    if op == "in":
        if isinstance(expected, (list, tuple, set)):
            return actual in expected
        return False
    return False


def resolve_next_node_ids(graph: dict, node: dict, variables: dict) -> list[str]:
    if node.get("type") == "condition":
        config = node.get("config") or {}
        branches = config.get("branches") or []
        ordered = sorted(branches, key=lambda b: b.get("priority", 0))
        for branch in ordered:
            if eval_condition(branch.get("expr"), variables):
                target = branch.get("target")
                if target:
                    return [target]
        default_target = config.get("default_target")
        if default_target:
            return [default_target]
        return _outgoing(graph, node["id"])
    return _outgoing(graph, node["id"])


# ---------------------------------------------------------------------------
# serialization
# ---------------------------------------------------------------------------

def _definition_out(d: WorkflowDefinition) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "description": d.description,
        "category": d.category,
        "graph": d.graph or {},
        "form_schema": d.form_schema or [],
        "settings": d.settings or {},
        "version": d.version,
        "status": d.status,
        "owner_id": d.owner_id,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


def _task_out(t: WorkflowTask) -> dict:
    return {
        "id": t.id,
        "instance_id": t.instance_id,
        "node_id": t.node_id,
        "node_name": t.node_name,
        "assignee_id": t.assignee_id,
        "status": t.status,
        "decision": t.decision,
        "comment": t.comment,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


def _instance_out(i: WorkflowInstance) -> dict:
    return {
        "id": i.id,
        "display_no": i.display_no,
        "definition_id": i.definition_id,
        "definition_version": i.definition_version,
        "form_schema_snapshot": i.form_schema_snapshot or [],
        "definition_settings": i.definition_settings or {},
        "title": i.title,
        "form_data": i.form_data or {},
        "status": i.status,
        "current_node_ids": i.current_node_ids or [],
        "created_by": i.created_by,
        "created_at": i.created_at.isoformat() if i.created_at else None,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
        "finished_at": i.finished_at.isoformat() if i.finished_at else None,
    }


# ---------------------------------------------------------------------------
# definitions
# ---------------------------------------------------------------------------

async def list_definitions(db: AsyncSession, actor: Actor) -> dict:
    if not (actor.can("workflow.self", "read") or actor.can("workflow.design", "read")):
        raise Forbidden("workflow.self")
    rows = (await db.execute(select(WorkflowDefinition).order_by(WorkflowDefinition.updated_at.desc()))).scalars().all()
    if not actor.can("workflow.design", "read"):
        rows = [row for row in rows if row.status == "published" and (
            not (row.settings or {}).get("visible_user_ids")
            or actor.user_id in (row.settings or {}).get("visible_user_ids", [])
            or row.owner_id == actor.user_id
        )]
    return {"items": [_definition_out(d) for d in rows]}


async def create_definition(db: AsyncSession, actor: Actor, payload: DefinitionCreate) -> dict:
    if not actor.can("workflow.design", "edit"):
        raise Forbidden("workflow.design")
    validate_graph(payload.graph)
    await validate_references(db, payload.graph)
    validate_form_definition(payload.form_schema)
    definition = WorkflowDefinition(
        name=payload.name.strip(),
        description=payload.description,
        category=payload.category,
        graph=payload.graph,
        form_schema=payload.form_schema,
        settings=payload.settings,
        status=payload.status if payload.status in ("draft", "published") else "draft",
        owner_id=actor.user_id,
    )
    db.add(definition)
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "workflow.definition.create", "workflow_definition", definition.id, definition.name, after={"version": definition.version, "status": definition.status})
    await db.commit()
    await db.refresh(definition)
    return _definition_out(definition)


async def get_definition(db: AsyncSession, actor: Actor, definition_id: str) -> dict:
    if not (actor.can("workflow.self", "read") or actor.can("workflow.design", "read")):
        raise Forbidden("workflow.self")
    definition = await db.get(WorkflowDefinition, definition_id)
    if definition is None:
        raise AppError("not_found", "流程定义不存在", 404)
    if definition.status != "published" and not actor.can("workflow.design", "read"):
        raise AppError("forbidden", "无权查看未发布的流程", 403)
    return _definition_out(definition)


async def update_definition(
    db: AsyncSession, actor: Actor, definition_id: str, payload: DefinitionUpdate
) -> dict:
    if not actor.can("workflow.design", "edit"):
        raise Forbidden("workflow.design")
    definition = await db.get(WorkflowDefinition, definition_id)
    if definition is None:
        raise AppError("not_found", "流程定义不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in ("draft", "published", "archived"):
        raise AppError("validation_error", "流程状态无效", 422)
    if definition.status == "archived" and data.get("status") != "published":
        raise AppError("definition_archived", "已归档流程只能恢复发布，不能直接编辑", 400)
    if "graph" in data and data["graph"] is not None:
        validate_graph(data["graph"])
        await validate_references(db, data["graph"])
    if "form_schema" in data and data["form_schema"] is not None:
        validate_form_definition(data["form_schema"])
    if data.get("status") == "published" and "graph" not in data:
        validate_graph(definition.graph or {})
        await validate_references(db, definition.graph or {})
    before = {"version": definition.version, "status": definition.status}
    content_changed = any(field in data for field in ("graph", "form_schema", "settings"))
    for field in ("name", "description", "category", "graph", "form_schema", "settings", "status"):
        if field in data and data[field] is not None:
            setattr(definition, field, data[field])
    if content_changed:
        definition.version += 1
    definition.updated_at = utcnow()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "workflow.definition.update", "workflow_definition", definition.id, definition.name, before=before, after={"version": definition.version, "status": definition.status})
    await db.commit()
    await db.refresh(definition)
    return _definition_out(definition)


# ---------------------------------------------------------------------------
# engine
# ---------------------------------------------------------------------------

def _add_timeline(
    db: AsyncSession, instance: WorkflowInstance, node_id: str, node_name: str, action: str, actor_id: str, comment: str = ""
) -> None:
    db.add(
        WorkflowTimeline(
            instance_id=instance.id,
            node_id=node_id,
            node_name=node_name,
            action=action,
            actor_id=actor_id,
            comment=comment,
        )
    )


async def _pending_count(db: AsyncSession, instance_id: str) -> int:
    return int(
        (
            await db.execute(
                select(func.count(WorkflowTask.id)).where(
                    WorkflowTask.instance_id == instance_id, WorkflowTask.status == "pending"
                )
            )
        ).scalar_one()
    )


async def _create_approval_task(db: AsyncSession, instance: WorkflowInstance, node_id: str, node_name: str, assignee_id: str) -> bool:
    """创建审批任务；返回是否仍需人工处理。"""
    settings = instance.definition_settings or {}
    status = "pending"
    decision = ""
    completed_at = None
    comment = ""
    if settings.get("repeat_approval", "all") == "first_only":
        previous = (await db.execute(select(WorkflowTask.id).where(
            WorkflowTask.instance_id == instance.id,
            WorkflowTask.assignee_id == assignee_id,
            WorkflowTask.decision == "approved",
        ))).first()
        if previous:
            status = "done"
            decision = "approved"
            completed_at = utcnow()
            comment = "同一审批人重复审批，按规则自动同意"
    db.add(
        WorkflowTask(
            instance_id=instance.id, node_id=node_id, node_name=node_name,
            assignee_id=assignee_id, status=status, decision=decision,
            comment=comment, completed_at=completed_at,
        )
    )
    if status == "done":
        _add_timeline(db, instance, node_id, node_name, "approved", assignee_id, comment)
    return status == "pending"


async def _advance(
    db: AsyncSession,
    instance: WorkflowInstance,
    graph: dict,
    actor_id: str,
    start_node_ids: list[str],
) -> None:
    nodes = _node_map(graph)
    queue = list(start_node_ids)
    current = list(instance.current_node_ids or [])
    guard = 0
    while queue and guard < 100:
        guard += 1
        node_id = queue.pop(0)
        node = nodes.get(node_id)
        if node is None:
            continue
        ntype = node.get("type")
        title = _node_title(node)
        config = node.get("config") or {}

        if ntype == "end":
            if await _pending_count(db, instance.id) == 0 and instance.status == "running":
                instance.status = "approved"
                instance.finished_at = utcnow()
            continue

        if ntype == "condition":
            _add_timeline(db, instance, node_id, title, "condition", actor_id)
            queue.extend(resolve_next_node_ids(graph, node, instance.variables or {}))
            continue

        if ntype == "cc":
            cc_assignees = await resolve_assignees(db, node, instance.created_by)
            for assignee_id in cc_assignees:
                db.add(WorkflowTask(
                    instance_id=instance.id, node_id=node_id, node_name=title,
                    assignee_id=assignee_id, status="done", decision="cc",
                    comment="抄送", completed_at=utcnow(),
                ))
            _add_timeline(db, instance, node_id, title, "cc", actor_id)
            queue.extend(_outgoing(graph, node_id))
            continue

        if ntype in ("approver", "handler"):
            settings = instance.definition_settings or {}
            assignees = await resolve_assignees(db, node, instance.created_by)
            if not assignees and settings.get("empty_assignee") == "auto_approve":
                _add_timeline(db, instance, node_id, title, "auto_approved", actor_id, "处理人为空，按规则自动同意")
                queue.extend(_outgoing(graph, node_id))
                continue
            if not assignees:
                fallback_id = str(settings.get("fallback_user_id") or instance.created_by)
                assignees = await resolve_assignees(
                    db, {"config": {"assignee_ids": [fallback_id]}}, instance.created_by,
                )
            if not assignees:
                raise AppError("assignee_unavailable", f"节点「{title}」没有有效的处理人，请检查角色、标签或空处理人规则", 422)
            if node_id not in current:
                current.append(node_id)
            apv_rel = str(config.get("apv_rel") or "or")
            if apv_rel == "sequential":
                remaining = list(assignees)
                pending = False
                while remaining:
                    next_assignee = remaining.pop(0)
                    pending = await _create_approval_task(db, instance, node_id, title, next_assignee)
                    if pending:
                        break
                variables = dict(instance.variables or {})
                seq = dict(variables.get("_seq") or {})
                seq[node_id] = remaining
                variables["_seq"] = seq
                instance.variables = variables
                completed = not pending
            else:
                pending_states = [
                    await _create_approval_task(db, instance, node_id, title, assignee)
                    for assignee in assignees
                ]
                # 或签中任一自动同意即满足节点；会签必须不存在待处理任务。
                completed = not all(pending_states) if apv_rel == "or" else not any(pending_states)
                if completed and apv_rel == "or":
                    pending_tasks = (await db.execute(select(WorkflowTask).where(
                        WorkflowTask.instance_id == instance.id,
                        WorkflowTask.node_id == node_id,
                        WorkflowTask.status == "pending",
                    ))).scalars().all()
                    for task in pending_tasks:
                        task.status = "skipped"
                        task.completed_at = utcnow()
            if completed:
                current = [current_id for current_id in current if current_id != node_id]
                queue.extend(_outgoing(graph, node_id))
            continue

        # 未知类型：直接跳过
        queue.extend(_outgoing(graph, node_id))

    instance.current_node_ids = current


async def _notify_new_tasks(
    db: AsyncSession,
    instance: WorkflowInstance,
    previous_pending_ids: set[str] | None = None,
) -> None:
    """新待办提交后发送品牌邮件；邮件故障不回滚已成功的业务流程。"""
    from app.core.settings_store import get_value
    from app.modules.iam.models import User
    from app.modules.platform.mailer import send_notification_email

    smtp = await get_value(db, "smtp", {})
    if not smtp.get("host") or not smtp.get("from_email"):
        return
    stmt = (
        select(WorkflowTask, User)
        .join(User, User.id == WorkflowTask.assignee_id)
        .where(
            WorkflowTask.instance_id == instance.id,
            WorkflowTask.status == "pending",
            User.is_active.is_(True),
            User.email.is_not(None),
        )
    )
    if previous_pending_ids:
        stmt = stmt.where(WorkflowTask.id.not_in(previous_pending_ids))
    rows = (await db.execute(stmt)).all()
    brand = await get_value(db, "brand", {})
    app_name = brand.get("app_name") or "WorkSpace"
    base_url = str(brand.get("public_base_url") or "").rstrip("/")
    link = f"{base_url}/#/inbox" if base_url else ""
    for task, user in rows:
        try:
            await send_notification_email(
                db,
                user.email or "",
                f"[{app_name}] 待审批：{instance.title}",
                f"{user.display_name or user.username}，您好：\n\n"
                f"您有一项新的审批待办。\n流程：{instance.title}\n单号：{instance.display_no}\n节点：{task.node_name}\n"
                + (f"\n请登录处理：{link}\n" if link else "\n请登录系统处理。\n"),
            )
        except Exception:
            logger.exception("Failed to send workflow task email for task %s", task.id)


async def start_instance(db: AsyncSession, actor: Actor, payload: InstanceStart) -> dict:
    if not actor.can("workflow.self", "edit"):
        raise Forbidden("workflow.self")
    definition = await db.get(WorkflowDefinition, payload.definition_id)
    if definition is None:
        raise AppError("not_found", "流程定义不存在", 404)
    if definition.status != "published":
        raise AppError("definition_not_published", "流程尚未发布，不能发起", 400)
    graph = copy.deepcopy(definition.graph or {})
    settings = definition.settings or {}
    submit_scope = settings.get("submit_user_ids") or []
    if submit_scope and actor.user_id not in submit_scope and not actor.is_system_admin:
        raise AppError("forbidden", "当前账号不在该流程的提交权限范围内", 403)
    subject_id = actor.user_id
    if payload.on_behalf_of and payload.on_behalf_of != actor.user_id:
        if not settings.get("allow_delegate"):
            raise AppError("delegate_disabled", "该流程不允许代他人提交申请", 403)
        from app.modules.iam.models import User

        subject = await db.get(User, payload.on_behalf_of)
        if subject is None or not subject.is_active:
            raise AppError("not_found", "被代提用户不存在或已停用", 404)
        subject_id = subject.id
    if payload.approver_overrides:
        if not settings.get("allow_edit_approver"):
            raise AppError("approver_locked", "该流程不允许提交时修改固定审批人", 403)
        for node in graph.get("nodes") or []:
            if node.get("id") in payload.approver_overrides:
                override_ids = payload.approver_overrides[node["id"]]
                config = node.setdefault("config", {})
                config["assignee_ids"] = override_ids
                config["assignee_rules"] = [{"type": "user", "id": user_id} for user_id in override_ids]
    form_data = await validate_form_data(db, actor, definition.form_schema or [], payload.form_data)
    nodes = graph.get("nodes") or []
    start_node = next((n for n in nodes if n.get("type") == "start"), nodes[0] if nodes else None)
    if start_node is None:
        raise AppError("invalid_graph", "流程定义缺少开始节点", 400)

    count = int((await db.execute(select(func.count(WorkflowInstance.id)))).scalar_one() or 0) + 1
    now = utcnow()
    instance = WorkflowInstance(
        display_no=f"WF-{now:%Y%m%d}-{count:04d}",
        definition_id=definition.id,
        definition_version=definition.version,
        definition_snapshot=copy.deepcopy(graph),
        form_schema_snapshot=copy.deepcopy(definition.form_schema or []),
        definition_settings=copy.deepcopy(definition.settings or {}),
        title=payload.title.strip(),
        form_data=form_data,
        variables={"form": form_data},
        status="running",
        current_node_ids=[],
        created_by=subject_id,
    )
    db.add(instance)
    await db.flush()
    _add_timeline(db, instance, start_node["id"], _node_title(start_node), "start", actor.user_id, payload.title + (f"（代 {subject_id} 提交）" if subject_id != actor.user_id else ""))
    await _advance(db, instance, graph, actor.user_id, _outgoing(graph, start_node["id"]))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "workflow.instance.start", "workflow_instance", instance.id, instance.title, after={"display_no": instance.display_no, "definition_version": instance.definition_version})
    await db.commit()
    await db.refresh(instance)
    await _notify_new_tasks(db, instance)
    return await get_instance(db, actor, instance.id)


async def list_instances(db: AsyncSession, actor: Actor, scope: str = "mine") -> dict:
    if not actor.can("workflow.self", "read"):
        raise Forbidden("workflow.self")
    stmt = select(WorkflowInstance)
    if scope == "all":
        if not (actor.can("workflow.monitor", "read") or actor.is_system_admin):
            raise Forbidden("workflow.monitor")
    else:
        stmt = stmt.where(WorkflowInstance.created_by == actor.user_id)
    rows = (
        await db.execute(stmt.order_by(WorkflowInstance.created_at.desc()).limit(100))
    ).scalars().all()
    return {"items": [_instance_out(i) for i in rows]}


async def list_tasks(db: AsyncSession, actor: Actor, status: str = "pending") -> dict:
    if not actor.can("workflow.self", "read"):
        raise Forbidden("workflow.self")
    stmt = select(WorkflowTask, WorkflowInstance).join(
        WorkflowInstance, WorkflowInstance.id == WorkflowTask.instance_id
    )
    if not (actor.is_system_admin or actor.can("workflow.monitor", "read")):
        stmt = stmt.where(WorkflowTask.assignee_id == actor.user_id)
    if status == "cc":
        stmt = stmt.where(WorkflowTask.decision == "cc")
    elif status:
        stmt = stmt.where(WorkflowTask.status == status)
    rows = (await db.execute(stmt.order_by(WorkflowTask.created_at.desc()).limit(200))).all()
    return {
        "items": [
            {**_task_out(t), "instance_title": i.title, "display_no": i.display_no}
            for t, i in rows
        ]
    }


async def get_instance(db: AsyncSession, actor: Actor, instance_id: str) -> dict:
    if not actor.can("workflow.self", "read"):
        raise Forbidden("workflow.self")
    instance = await db.get(WorkflowInstance, instance_id)
    if instance is None:
        raise AppError("not_found", "流程实例不存在", 404)
    is_related = instance.created_by == actor.user_id
    tasks = (
        await db.execute(select(WorkflowTask).where(WorkflowTask.instance_id == instance_id).order_by(WorkflowTask.created_at))
    ).scalars().all()
    if any(t.assignee_id == actor.user_id for t in tasks):
        is_related = True
    if (instance.definition_settings or {}).get("view_scope") == "all":
        is_related = True
    if not (is_related or actor.is_system_admin or actor.can("workflow.monitor", "read")):
        raise AppError("forbidden", "无权查看该流程", 403)
    timeline = (
        await db.execute(
            select(WorkflowTimeline).where(WorkflowTimeline.instance_id == instance_id).order_by(WorkflowTimeline.created_at)
        )
    ).scalars().all()
    definition = await db.get(WorkflowDefinition, instance.definition_id)
    return {
        "instance": _instance_out(instance),
        "definition_name": definition.name if definition else "",
        "tasks": [_task_out(t) for t in tasks],
        "timeline": [
            {
                "id": e.id,
                "node_id": e.node_id,
                "node_name": e.node_name,
                "action": e.action,
                "actor_id": e.actor_id,
                "comment": e.comment,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in timeline
        ],
    }


async def decide_task(
    db: AsyncSession, actor: Actor, task_id: str, payload: TaskDecision
) -> dict:
    task = await db.get(WorkflowTask, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在", 404)
    if task.assignee_id != actor.user_id:
        raise AppError("forbidden", "不是你的待办任务", 403)
    if task.status != "pending":
        raise AppError("task_not_pending", "任务已处理", 409)
    instance = await db.get(WorkflowInstance, task.instance_id)
    if instance is None or instance.status != "running":
        raise AppError("instance_not_running", "流程已结束", 400)
    settings = instance.definition_settings or {}
    if payload.approve and settings.get("require_comment_approve") and not payload.comment.strip():
        raise AppError("comment_required", "该流程要求审批通过时填写审批意见", 422)
    if not payload.approve and settings.get("require_comment_reject", True) and not payload.comment.strip():
        raise AppError("comment_required", "该流程要求驳回时填写审批意见", 422)
    definition = await db.get(WorkflowDefinition, instance.definition_id)
    if definition is None:
        raise AppError("not_found", "流程定义不存在", 404)
    graph = instance.definition_snapshot or definition.graph or {}
    node = _node_map(graph).get(task.node_id) or {}
    config = node.get("config") or {}
    previous_pending_ids = set(
        (await db.execute(
            select(WorkflowTask.id).where(
                WorkflowTask.instance_id == instance.id,
                WorkflowTask.status == "pending",
            )
        )).scalars().all()
    )

    task.status = "done"
    task.decision = "approved" if payload.approve else "rejected"
    task.comment = payload.comment
    task.completed_at = utcnow()
    _add_timeline(
        db,
        instance,
        task.node_id,
        task.node_name,
        task.decision,
        actor.user_id,
        payload.comment,
    )
    from app.modules.platform.audit import record_audit

    await record_audit(
        db, actor, f"workflow.task.{task.decision}", "workflow_task", task.id, instance.title,
        before={"status": "pending"}, after={"status": task.status, "comment": payload.comment},
        context={"instance_id": instance.id, "definition_version": instance.definition_version},
    )

    if not payload.approve:
        siblings = (
            await db.execute(
                select(WorkflowTask).where(
                    WorkflowTask.instance_id == instance.id, WorkflowTask.status == "pending"
                )
            )
        ).scalars().all()
        for sibling in siblings:
            sibling.status = "skipped"
        instance.status = "rejected"
        instance.finished_at = utcnow()
        instance.current_node_ids = []
        await db.commit()
        return await get_instance(db, actor, instance.id)

    apv_rel = str(config.get("apv_rel") or "or")
    node_tasks = (
        await db.execute(
            select(WorkflowTask).where(
                WorkflowTask.instance_id == instance.id, WorkflowTask.node_id == task.node_id
            )
        )
    ).scalars().all()

    waiting_tasks = [item for item in node_tasks if item.status == "waiting"]
    if waiting_tasks:
        next_task = waiting_tasks[0]
        next_task.status = "pending"
        next_task.completed_at = None
        next_task.decision = ""
        _add_timeline(db, instance, next_task.node_id, next_task.node_name, "add_sign", actor.user_id, "加签任务转交处理")
        await db.commit()
        await _notify_new_tasks(db, instance, previous_pending_ids)
        return await get_instance(db, actor, instance.id)

    if apv_rel == "or":
        for sibling in node_tasks:
            if sibling.id != task.id and sibling.status == "pending":
                sibling.status = "skipped"
        done = True
    elif apv_rel == "and":
        done = all(t.status != "pending" for t in node_tasks)
    elif apv_rel == "sequential":
        variables = dict(instance.variables or {})
        seq = dict(variables.get("_seq") or {})
        remaining = list(seq.get(task.node_id) or [])
        while remaining:
            next_assignee = remaining.pop(0)
            if await _create_approval_task(db, instance, task.node_id, task.node_name, next_assignee):
                seq[task.node_id] = remaining
                variables["_seq"] = seq
                instance.variables = variables
                await db.commit()
                await _notify_new_tasks(db, instance, previous_pending_ids)
                return await get_instance(db, actor, instance.id)
        seq[task.node_id] = []
        variables["_seq"] = seq
        instance.variables = variables
        done = True
    else:
        done = True

    if done:
        instance.current_node_ids = [n for n in (instance.current_node_ids or []) if n != task.node_id]
        await _advance(db, instance, graph, actor.user_id, _outgoing(graph, task.node_id))

    await db.commit()
    await db.refresh(instance)
    await _notify_new_tasks(db, instance, previous_pending_ids)
    return await get_instance(db, actor, instance.id)


async def add_sign(db: AsyncSession, actor: Actor, task_id: str, user_id: str, mode: str = "before") -> dict:
    if not actor.can("workflow.self", "edit"):
        raise Forbidden("workflow.self")
    task = await db.get(WorkflowTask, task_id)
    if task is None:
        raise AppError("not_found", "待办任务不存在", 404)
    if task.assignee_id != actor.user_id:
        raise AppError("forbidden", "只能为自己的待办加签", 403)
    if task.status != "pending":
        raise AppError("task_not_pending", "当前任务不能加签", 409)
    instance = await db.get(WorkflowInstance, task.instance_id)
    if instance is None or instance.status != "running":
        raise AppError("instance_not_running", "流程已结束，不能加签", 400)
    if not (instance.definition_settings or {}).get("allow_add_sign", True):
        raise AppError("add_sign_disabled", "该流程不允许加签", 403)
    if mode not in ("before", "after"):
        raise AppError("validation_error", "加签方式仅支持前加签或后加签", 422)
    if user_id == actor.user_id:
        raise AppError("add_sign_self", "不能添加自己为加签人", 422)
    from app.modules.iam.models import User

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError("not_found", "加签人不存在或已停用", 404)
    siblings = (await db.execute(select(WorkflowTask).where(
        WorkflowTask.instance_id == instance.id, WorkflowTask.node_id == task.node_id,
        WorkflowTask.status.in_(["pending", "waiting"]),
    ))).scalars().all()
    if any(item.assignee_id == user_id for item in siblings):
        raise AppError("add_sign_duplicate", "该用户已是当前节点处理人", 409)
    task.status = "waiting" if mode == "before" else "pending"
    task.completed_at = utcnow() if mode == "before" else None
    db.add(WorkflowTask(
        instance_id=instance.id, node_id=task.node_id, node_name=task.node_name,
        assignee_id=user_id, status="pending" if mode == "before" else "waiting",
        comment="前加签" if mode == "before" else "后加签",
        completed_at=None if mode == "before" else utcnow(),
    ))
    _add_timeline(db, instance, task.node_id, task.node_name, "add_sign", actor.user_id, f"{'前' if mode == 'before' else '后'}加签：{user.display_name or user.username}")
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "workflow.task.add_sign", "workflow_task", task.id, instance.title, after={"mode": mode, "add_sign_user_id": user_id})
    await db.commit()
    return await get_instance(db, actor, instance.id)


async def resubmit_instance(db: AsyncSession, actor: Actor, instance_id: str, title: str = "", form_data: dict | None = None) -> dict:
    if not actor.can("workflow.self", "edit"):
        raise Forbidden("workflow.self")
    original = await db.get(WorkflowInstance, instance_id)
    if original is None:
        raise AppError("not_found", "流程实例不存在", 404)
    if original.created_by != actor.user_id and not (actor.is_system_admin or actor.can("workflow.monitor", "edit")):
        raise AppError("forbidden", "只能重新提交本人申请", 403)
    if original.status not in ("rejected", "cancelled"):
        raise AppError("resubmit_not_allowed", "只有已驳回或已撤销的申请可以重新提交", 409)
    if not (original.definition_settings or {}).get("allow_resubmit", True):
        raise AppError("resubmit_disabled", "该流程不允许重新提交", 403)
    result = await start_instance(db, actor, InstanceStart(
        definition_id=original.definition_id,
        title=title.strip() or original.title,
        form_data=form_data if form_data is not None else original.form_data or {},
    ))
    new_id = result["instance"]["id"]
    renewed = await db.get(WorkflowInstance, new_id)
    if renewed is not None:
        _add_timeline(db, renewed, "", "重新提交", "resubmit", actor.user_id, f"重新提交自 {original.display_no}")
        from app.modules.platform.audit import record_audit

        await record_audit(db, actor, "workflow.instance.resubmit", "workflow_instance", renewed.id, renewed.title, after={"previous_instance_id": original.id, "previous_display_no": original.display_no})
        await db.commit()
    return await get_instance(db, actor, new_id)


async def list_assignee_options(db: AsyncSession, actor: Actor) -> dict:
    return await assignee_options(db, actor)


async def list_assignable_users(db: AsyncSession, actor: Actor) -> dict:
    if not actor.can("workflow.self", "read"):
        raise Forbidden("workflow.self")
    from app.modules.iam.models import User

    rows = (
        await db.execute(select(User).where(User.is_active.is_(True)).order_by(User.display_name, User.username).limit(200))
    ).scalars().all()
    return {"items": [{"id": row.id, "username": row.username, "display_name": row.display_name or row.username} for row in rows]}


async def cancel_instance(db: AsyncSession, actor: Actor, instance_id: str, reason: str = "") -> dict:
    if not actor.can("workflow.self", "edit"):
        raise Forbidden("workflow.self")
    instance = await db.get(WorkflowInstance, instance_id)
    if instance is None:
        raise AppError("not_found", "流程实例不存在", 404)
    if instance.created_by != actor.user_id and not (actor.is_system_admin or actor.can("workflow.monitor", "edit")):
        raise AppError("forbidden", "只能撤销自己发起的申请", 403)
    if instance.status != "running":
        raise AppError("instance_not_running", "只有进行中的申请可以撤销", 400)
    if not (instance.definition_settings or {}).get("allow_cancel", True):
        raise AppError("cancel_disabled", "该流程不允许撤销申请", 403)
    tasks = (
        await db.execute(select(WorkflowTask).where(WorkflowTask.instance_id == instance.id, WorkflowTask.status == "pending"))
    ).scalars().all()
    for task in tasks:
        task.status = "skipped"
        task.completed_at = utcnow()
    instance.status = "cancelled"
    instance.current_node_ids = []
    instance.finished_at = utcnow()
    _add_timeline(db, instance, "", "申请人撤销", "cancelled", actor.user_id, reason)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "workflow.instance.cancel", "workflow_instance", instance.id, instance.title, before={"status": "running"}, after={"status": "cancelled", "reason": reason})
    await db.commit()
    return await get_instance(db, actor, instance.id)


async def workflow_stats(db: AsyncSession, actor: Actor) -> dict:
    if not actor.can("workflow.self", "read"):
        raise Forbidden("workflow.self")
    mine = (
        await db.execute(
            select(func.count(WorkflowInstance.id)).where(WorkflowInstance.created_by == actor.user_id)
        )
    ).scalar_one()
    todo = (
        await db.execute(
            select(func.count(WorkflowTask.id)).where(
                WorkflowTask.assignee_id == actor.user_id, WorkflowTask.status == "pending"
            )
        )
    ).scalar_one()
    definitions = (await db.execute(select(func.count(WorkflowDefinition.id)))).scalar_one()
    return {
        "my_instances": int(mine or 0),
        "my_todo": int(todo or 0),
        "definitions": int(definitions or 0),
    }
