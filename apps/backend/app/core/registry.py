from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from fastapi import FastAPI

from app.core.config import settings
from app.core.tools import ToolSpec


@dataclass(frozen=True)
class PermissionDef:
    """权限目录项。level 的统一取值为 none / read / edit / owner。"""

    key: str
    title: str
    domain: str = ""
    description: str = ""

    def manifest(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "domain": self.domain or self.key.split(".", 1)[0],
            "description": self.description,
        }


@dataclass
class ModuleSpec:
    """一个业务域对平台的完整声明。"""

    name: str
    title: str
    description: str = ""
    icon: str = "square"
    order: int = 100
    router: Any | None = None
    permissions: Sequence[PermissionDef] = field(default_factory=tuple)
    tools: Sequence[ToolSpec] = field(default_factory=tuple)
    menus: Sequence[dict[str, Any]] = field(default_factory=tuple)

    def manifest(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "icon": self.icon,
            "order": self.order,
            "menus": list(self.menus),
        }


class ModuleRegistry:
    """收集模块声明，统一挂载路由、权限目录、Agent 工具。"""

    def __init__(self) -> None:
        self._modules: dict[str, ModuleSpec] = {}

    def register(self, spec: ModuleSpec) -> None:
        if spec.name in self._modules:
            raise ValueError(f"模块重复注册: {spec.name}")
        self._modules[spec.name] = spec

    @property
    def modules(self) -> list[ModuleSpec]:
        return sorted(self._modules.values(), key=lambda m: (m.order, m.name))

    def install(self, app: FastAPI) -> None:
        for module in self.modules:
            if module.router is not None:
                app.include_router(module.router, prefix=settings.api_prefix)

    def permission_catalog(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for module in self.modules:
            for perm in module.permissions:
                items.append(perm.manifest())
        return items

    def tool_catalog(self) -> list[ToolSpec]:
        return [tool for module in self.modules for tool in module.tools]

    def module_manifests(self) -> list[dict[str, Any]]:
        return [module.manifest() for module in self.modules]
