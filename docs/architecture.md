# 架构

## 一句话

**一个产品、一个后端、一个数据库、一个前端、一套账号与权限体系；dsh 作为 Agent 内核。** 模块化单体 + 客户端优先（Electron），为后续移动端 / 小程序预留共享核心层。

## 技术基线

| 层 | 选型 |
|---|---|
| 后端 | FastAPI · Python 3.13 · SQLAlchemy 2.0 (async) · PostgreSQL 16 + pgvector · Alembic |
| 前端 | Vue 3 · TypeScript · Vite · Pinia · vue-router（桌面 / Web 共用） |
| 桌面 | Electron（Windows 优先）；会议中界面为独立渲染窗口 |
| 设计系统 | Ent Design：tokens + 自建组件，不直接使用组件库默认皮肤 |
| Agent | dsh（pin 版本，零改动）+ 平台内统一 MCP / 工具注册表 |
| 移动（后期） | uni-app（Vue 3 语法）覆盖小程序 / H5 / App，复用 `@ent/core` 与 tokens |

## 结构

```
                ┌──────────── 桌面客户端 Electron ────────────┐
                │  渲染层 Vue 3（与 Web 共用）                  │
                │  shell：应用轨 / 顶栏 / 消息中枢 / Agent 侧栏  │
                └──────────────────┬──────────────────────────┘
                                   │ /api/v1  (REST + SSE + WS)
                ┌──────────────────▼──────────────────────────┐
                │  FastAPI 模块化单体                           │
                │  core（db / actor / registry / events / ai）  │
                │  modules：iam · workflow · finance ·         │
                │           inventory · datatable · crm ·      │
                │           kb · ai · agent · meeting · platform│
                └───────┬──────────────────────┬──────────────┘
                        │                      │
                 PostgreSQL 16            dsh 运行时（ACP 子进程）
                 (按域前缀的表)             └─ MCP ← 统一工具注册表
```

## 地基约定（不可违背）

1. **只维护一套后端**：不再出现两套用户表、两套权限判断、两套 UI 组件库。
2. **模块化单体**：每个业务域是 `app/modules/<name>/`，遵守 [模块契约](module-contract.md)。
3. **不跨模块读表**：跨域只调对方 `service` 公开函数或订阅领域事件。
4. **显式 `Actor`**：业务逻辑显式接收当前用户上下文，不使用全局态。
5. **权限只有一个来源**：`iam` 的模块级 level 矩阵 + 数据范围 + 对象 ACL；路由依赖、服务内检查、Agent 工具执行前检查都走 `Actor.can()`。
6. **AI 只有一个出口**：所有模型调用（模块、dsh）都经 `ai` 网关：鉴权 → 模型权限 → 配额 → 路由 → 计量。
7. **dsh 零改动**：只 pin 版本；自研能力是 out-of-tree 插件；升级上游 = 改版本 + 跑契约测试。
8. **模块自带 Agent 能力**：功能模块通过 `tools` 声明工具，自动出现在权限矩阵与 Agent 工具列表中。

## 阶段

- **P0 地基**：后端 core / registry / iam / ai 网关 / agent 工具注册表；设计 tokens；渲染层外壳；Electron 壳；compose。✅
- **P1 业务模块**：CRM（客户/跟进/商机/任务）、知识库（切片/检索）、AI 工作台与 AI 管理。✅
- **P2 Agent**：dsh ACP 桥接、统一 MCP、工具权限与审批、个人记忆、SSE 对话。✅
- **P3 会议**：会议控制面、LiveKit 令牌、录制与 AI 纪要任务、会议页面；compose 含 LiveKit/Egress/MinIO/Redis。✅
- **P4 流程 · 财务 · 物料 · 数据表**：流程引擎（条件/或签/会签/依次）、凭证与试算平衡、物料/往来/合同、零代码数据表。✅
- **P5 AI 治理管理台**：配额矩阵 / 用量看板 / 告警 / 个人 Token（基础版已含概览/配额/用量，告警与个人 Token 待补）。
- **P6 跨域联动**：客户 360、决议待办、会议纪要归档知识库。
