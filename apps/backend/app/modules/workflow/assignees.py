"""流程处理人来源：固定人员、角色、人员标签与发起人的有序展开。"""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.modules.iam.models import Role, User, UserRole, UserTag, UserTagMember

ASSIGNEE_TYPES = {"user", "role", "tag", "initiator"}


def _legacy_user_ids(config: dict) -> list[str]:
    ids = config.get("assignee_ids") or []
    if isinstance(ids, str):
        ids = [ids]
    if not isinstance(ids, list):
        ids = []
    if not ids and config.get("assignee_id"):
        ids = [config["assignee_id"]]
    return [str(item) for item in ids if item]


def assignee_rules(node: dict) -> list[dict]:
    """动态规则优先，旧字段补充；重复规则不重复查询。"""
    config = node.get("config") or {}
    result: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, source_id: str = "") -> None:
        key = (kind, source_id)
        if kind not in ASSIGNEE_TYPES or key in seen or (kind != "initiator" and not source_id):
            return
        seen.add(key)
        result.append({"type": kind, **({"id": source_id} if kind != "initiator" else {})})

    raw_rules = config.get("assignee_rules") or []
    if isinstance(raw_rules, list):
        for raw in raw_rules:
            if isinstance(raw, dict):
                add(str(raw.get("type") or ""), str(raw.get("id") or ""))
    for user_id in _legacy_user_ids(config):
        add("user", user_id)
    return result


def validate_rule_shapes(graph: dict) -> None:
    for node in graph.get("nodes") or []:
        if node.get("type") not in ("approver", "handler", "cc"):
            continue
        rules = (node.get("config") or {}).get("assignee_rules") or []
        if not isinstance(rules, list) or len(rules) > 30:
            raise AppError("invalid_graph", f"节点 {node.get('id')} 的处理人来源必须是至多 30 项的数组", 422)
        for rule in rules:
            if not isinstance(rule, dict) or rule.get("type") not in ASSIGNEE_TYPES:
                raise AppError("invalid_graph", f"节点 {node.get('id')} 包含无效的处理人来源", 422)
            if rule.get("type") != "initiator" and not str(rule.get("id") or "").strip():
                raise AppError("invalid_graph", f"节点 {node.get('id')} 的处理人来源缺少 ID", 422)


async def validate_references(db: AsyncSession, graph: dict) -> None:
    """保存模板时拒绝拼写错误或已停用来源；运行中的快照不受后续编辑影响。"""
    rules = [
        rule
        for node in graph.get("nodes") or []
        for rule in ((node.get("config") or {}).get("assignee_rules") or [])
        if isinstance(rule, dict) and rule.get("type") in ASSIGNEE_TYPES
    ]
    role_ids = {rule["id"] for rule in rules if rule["type"] == "role"}
    tag_ids = {rule["id"] for rule in rules if rule["type"] == "tag"}
    user_ids = {rule["id"] for rule in rules if rule["type"] == "user"}
    if role_ids:
        found = set((await db.execute(select(Role.id).where(Role.id.in_(role_ids), Role.is_active.is_(True)))).scalars().all())
        if found != role_ids:
            raise AppError("invalid_assignee", "流程包含不存在或已停用的角色，请重新选择", 422)
    if tag_ids:
        found = set((await db.execute(select(UserTag.id).where(UserTag.id.in_(tag_ids), UserTag.is_active.is_(True)))).scalars().all())
        if found != tag_ids:
            raise AppError("invalid_assignee", "流程包含不存在或已停用的人员标签，请重新选择", 422)
    if user_ids:
        found = set((await db.execute(select(User.id).where(User.id.in_(user_ids)))).scalars().all())
        if found != user_ids:
            raise AppError("invalid_assignee", "流程包含不存在的人员，请重新选择", 422)


def _references(graph: dict, kind: str, source_id: str) -> bool:
    return any(
        rule["type"] == kind and rule.get("id") == source_id
        for node in graph.get("nodes") or []
        for rule in assignee_rules(node)
    )


async def reference_count(db: AsyncSession, kind: str, source_id: str) -> int:
    from app.modules.workflow.models import WorkflowDefinition

    rows = (await db.execute(select(WorkflowDefinition.id, WorkflowDefinition.graph))).all()
    return sum(1 for _definition_id, graph in rows if _references(graph or {}, kind, source_id))


async def _role_users(db: AsyncSession, role_id: str) -> list[str]:
    return list((await db.execute(
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.role_id == role_id, Role.is_active.is_(True), User.is_active.is_(True))
        .order_by(User.display_name, User.id)
    )).scalars().all())


async def _tag_users(db: AsyncSession, tag_id: str) -> list[str]:
    return list((await db.execute(
        select(User.id)
        .join(UserTagMember, UserTagMember.user_id == User.id)
        .join(UserTag, UserTag.id == UserTagMember.tag_id)
        .where(UserTagMember.tag_id == tag_id, UserTag.is_active.is_(True), User.is_active.is_(True))
        .order_by(User.display_name, User.id)
    )).scalars().all())


async def resolve_assignees(db: AsyncSession, node: dict, initiator_id: str) -> list[str]:
    """节点进入时展开动态成员，去重且只保留启用账号。"""
    ordered: list[str] = []
    for rule in assignee_rules(node):
        if rule["type"] == "initiator":
            ordered.append(initiator_id)
        elif rule["type"] == "user":
            ordered.append(rule["id"])
        elif rule["type"] == "role":
            ordered.extend(await _role_users(db, rule["id"]))
        elif rule["type"] == "tag":
            ordered.extend(await _tag_users(db, rule["id"]))
    unique = list(dict.fromkeys(item for item in ordered if item))
    if not unique:
        return []
    active = set((await db.execute(
        select(User.id).where(User.id.in_(unique), User.is_active.is_(True))
    )).scalars().all())
    return [item for item in unique if item in active]


async def assignee_options(db: AsyncSession, actor: Actor) -> dict:
    if not actor.can("workflow.design", "read"):
        raise Forbidden("workflow.design")
    users = (await db.execute(
        select(User).where(User.is_active.is_(True)).order_by(User.display_name, User.id)
    )).scalars().all()
    roles = (await db.execute(select(Role).where(Role.is_active.is_(True)).order_by(Role.name, Role.id))).scalars().all()
    tags = (await db.execute(
        select(UserTag).where(UserTag.is_active.is_(True)).order_by(UserTag.name, UserTag.id)
    )).scalars().all()

    def counts(pairs: Iterable[tuple[str, str]]) -> dict[str, int]:
        members: dict[str, set[str]] = {}
        for source_id, user_id in pairs:
            members.setdefault(source_id, set()).add(user_id)
        return {source_id: len(items) for source_id, items in members.items()}

    role_rows = (await db.execute(
        select(UserRole.role_id, UserRole.user_id).join(User, User.id == UserRole.user_id).where(User.is_active.is_(True))
    )).all()
    tag_rows = (await db.execute(
        select(UserTagMember.tag_id, UserTagMember.user_id)
        .join(User, User.id == UserTagMember.user_id)
        .where(User.is_active.is_(True))
    )).all()
    role_counts, tag_counts = counts(role_rows), counts(tag_rows)
    return {
        "users": [{"id": row.id, "display_name": row.display_name or row.username} for row in users],
        "roles": [{"id": row.id, "name": row.name, "member_count": role_counts.get(row.id, 0)} for row in roles],
        "tags": [{"id": row.id, "name": row.name, "member_count": tag_counts.get(row.id, 0)} for row in tags],
    }
