from __future__ import annotations

from dataclasses import dataclass, field

LEVELS: tuple[str, ...] = ("none", "read", "edit", "owner")
LEVEL_RANK: dict[str, int] = {name: rank for rank, name in enumerate(LEVELS)}


def max_level(a: str, b: str) -> str:
    return a if LEVEL_RANK.get(a, 0) >= LEVEL_RANK.get(b, 0) else b


@dataclass(frozen=True)
class Actor:
    """一次请求的调用者上下文，显式传入业务服务。

    `permissions` 是角色绑定 + 数据范围解析后的有效权限（key -> level）。
    `is_system_admin` 为真时跳过一切模块级检查（仍受对象 ACL 之外的业务规则约束）。
    """

    user_id: str
    username: str
    display_name: str
    is_system_admin: bool = False
    company_ids: frozenset[str] = field(default_factory=frozenset)
    department_ids: frozenset[str] = field(default_factory=frozenset)
    role_codes: frozenset[str] = field(default_factory=frozenset)
    permissions: dict[str, str] = field(default_factory=dict)
    must_change_password: bool = False
    session_version: int = 0

    def level(self, permission: str) -> str:
        if self.is_system_admin:
            return "owner"
        return self.permissions.get(permission, "none")

    def can(self, permission: str, need: str = "read") -> bool:
        return LEVEL_RANK.get(self.level(permission), 0) >= LEVEL_RANK[need]

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "display_name": self.display_name,
            "is_system_admin": self.is_system_admin,
            "company_ids": sorted(self.company_ids),
            "department_ids": sorted(self.department_ids),
            "role_codes": sorted(self.role_codes),
            "permissions": self.permissions,
            "must_change_password": self.must_change_password,
        }
