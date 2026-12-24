from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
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


def _assignees(node: dict) -> list[str]:
    config = node.get("config") or {}
    ids = config.get("assignee_ids") or []
    if isinstance(ids, str):
        ids = [ids]
    if not ids and config.get("assignee_id"):
        ids = [config["assignee_id"]]
    return [str(i) for i in ids if i]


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
    return {"items": [_definition_out(d) for d in rows]}


async def create_definition(db: AsyncSession, actor: Actor, payload: DefinitionCreate) -> dict:
    if not actor.can("workflow.design", "edit"):
        raise Forbidden("workflow.design")
    validate_graph(payload.graph)
    definition = WorkflowDefinition(
        name=payload.name.strip(),
        description=payload.description,
        category=payload.category,
        graph=payload.graph,
        form_schema=payload.form_schema,
        status=payload.status if payload.status in ("draft", "published") else "draft",
        owner_id=actor.user_id,
    )
    db.add(definition)
    await db.commit()
    await db.refresh(definition)
    return _definition_out(definition)


async def get_definition(db: AsyncSession, actor: Actor, definition_id: str) -> dict:
    definition = await db.get(WorkflowDefinition, definition_id)
    if definition is None:
        raise AppError("not_found", "流程定义不存在", 404)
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
    if "graph" in data and data["graph"] is not None:
        validate_graph(data["graph"])
    for field in ("name", "description", "category", "graph", "form_schema", "status"):
        if field in data and data[field] is not None:
            setattr(definition, field, data[field])
    definition.updated_at = utcnow()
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


async def _advance(
    db: AsyncSession,
    instance: WorkflowInstance,
    definition: WorkflowDefinition,
    actor_id: str,
    start_node_ids: list[str],
) -> None:
    graph = definition.graph or {}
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
            _add_timeline(db, instance, node_id, title, "cc", actor_id)
            queue.extend(_outgoing(graph, node_id))
            continue

        if ntype in ("approver", "handler"):
            assignees = _assignees(node)
            if not assignees:
                assignees = [instance.created_by]
            if node_id not in current:
                current.append(node_id)
            apv_rel = str(config.get("apv_rel") or "or")
            if apv_rel == "sequential" and len(assignees) > 1:
                db.add(
                    WorkflowTask(
                        instance_id=instance.id,
                        node_id=node_id,
                        node_name=title,
                        assignee_id=assignees[0],
                    )
                )
                variables = dict(instance.variables or {})
                seq = dict(variables.get("_seq") or {})
                seq[node_id] = assignees[1:]
                variables["_seq"] = seq
                instance.variables = variables
            else:
                for assignee in assignees:
                    db.add(
                        WorkflowTask(
                            instance_id=instance.id,
                            node_id=node_id,
                            node_name=title,
                            assignee_id=assignee,
                        )
                    )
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
    app_name = brand.get("app_name") or "Ent Harness"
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
    graph = definition.graph or {}
    nodes = graph.get("nodes") or []
    start_node = next((n for n in nodes if n.get("type") == "start"), nodes[0] if nodes else None)
    if start_node is None:
        raise AppError("invalid_graph", "流程定义缺少开始节点", 400)

    count = int((await db.execute(select(func.count(WorkflowInstance.id)))).scalar_one() or 0) + 1
    now = utcnow()
    instance = WorkflowInstance(
        display_no=f"WF-{now:%Y%m%d}-{count:04d}",
        definition_id=definition.id,
        title=payload.title.strip(),
        form_data=payload.form_data,
        variables={"form": payload.form_data},
        status="running",
        current_node_ids=[],
        created_by=actor.user_id,
    )
    db.add(instance)
    await db.flush()
    _add_timeline(db, instance, start_node["id"], _node_title(start_node), "start", actor.user_id, payload.title)
    await _advance(db, instance, definition, actor.user_id, _outgoing(graph, start_node["id"]))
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
    if status:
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
    definition = await db.get(WorkflowDefinition, instance.definition_id)
    if definition is None:
        raise AppError("not_found", "流程定义不存在", 404)
    graph = definition.graph or {}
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
        if remaining:
            next_assignee = remaining.pop(0)
            seq[task.node_id] = remaining
            variables["_seq"] = seq
            instance.variables = variables
            db.add(
                WorkflowTask(
                    instance_id=instance.id,
                    node_id=task.node_id,
                    node_name=task.node_name,
                    assignee_id=next_assignee,
                )
            )
            await db.commit()
            await _notify_new_tasks(db, instance, previous_pending_ids)
            return await get_instance(db, actor, instance.id)
        done = True
    else:
        done = True

    if done:
        instance.current_node_ids = [n for n in (instance.current_node_ids or []) if n != task.node_id]
        await _advance(db, instance, definition, actor.user_id, _outgoing(graph, task.node_id))

    await db.commit()
    await db.refresh(instance)
    await _notify_new_tasks(db, instance, previous_pending_ids)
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
