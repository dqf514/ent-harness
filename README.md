# WorkSpace

统一的企业平台（AI 原生）：**工作流 / 财务 / 物料 / 数据表 / CRM / 知识库 / AI 工作台 / 视频会议**，以 **dsh（DeepSeek Harness）** 为 Agent 内核，桌面客户端优先（Electron）。

> 当前已落地：**P0 地基 + P1 业务模块（CRM / 知识库 / AI 工作台）+ P2 Agent（dsh ACP 桥接 / 统一 MCP / 审批 / 记忆）+ P3 会议（LiveKit 控制面）+ P4 流程 / 财务 / 物料 / 数据表**。
>
> 后端模块（`apps/backend/app/modules/`）：`iam` `platform` `workflow` `reports` `people` `finance` `crm` `sales` `kb` `inventory` `datatable` `meeting` `ai` `agent`；前端应用：工作台、消息、经营报告、流程、销售经营、财务、人事、物料、CRM、知识库、会议、AI 工作台、AI 管理、管理（角色权限矩阵 / 用户 / 组织 / 审计）。

## 当前状态与边界

当前版本是可运行、持续迭代的开发版，已完成企业初始化、统一权限、dsh Agent 工具链、即时聊天、组织、流程版本快照、员工入转调离、销售合同/执行/开票/收款闭环、凭证审核与期间控制、出纳对账、经营报告、审计证据链和 AI 研究知识沉淀，并配有岗位场景集成测试与浏览器回归。**不应理解为所有企业功能或所有外部合规集成已经开发完毕。**

仍需继续产品化的主要方向：税务与薪资等专门业务、银行/税局/电子签章集成、生产级备份恢复和运维监控、正式客户端代码签名，以及按真实企业制度进行配置和验收。移动端与小程序暂不纳入当前迭代。生产部署前必须更换默认密钥与开发凭据，配置 HTTPS、真实 SMTP 和数据库备份。岗位与内控边界详见[企业岗位、业务闭环与内控设计](docs/enterprise-controls.md)。

## 目录

```
apps/
  backend/     FastAPI 模块化单体（唯一后端）
  renderer/    Vue 3 + TS 渲染层（Electron 与 Web 共用）
  website/     面向首次使用客户的品牌官网、注册与客户端下载
  desktop/     Electron 桌面壳与 Windows 安装包配置
packages/
  design-system/  Ent Design：设计 tokens 与基础样式
dsh/           dsh 运行时与自研插件（阶段 2 接入）
deploy/        docker-compose 与部署配置
docs/          架构、模块契约、设计规范
```

## 快速开始

### 后端

```bash
cd apps/backend
uv venv
uv pip install -e .
uv pip install pytest pytest-asyncio
cp .env.example .env
uv run uvicorn app.main:app --reload --port 8000
```

默认连接 `postgresql+asyncpg://ent:ent@localhost:5432/ent`（`docker compose -f deploy/docker-compose.yml up -d postgres` 可起库）。
本地无 PG 时可临时用 SQLite：`DATABASE_URL=sqlite+aiosqlite:///./ent_dev.db`。

默认账号：`admin / admin123`（系统管理员）、`demo / demo1234`（普通成员，仅开发环境创建）。全新安装会进入企业初始化向导，并要求管理员首次修改密码；存量开发库保留原初始化状态。

### 企业初始化与账号安全

首次登录管理员后，按向导完成企业品牌与公开域名、SMTP、部门与成员、财务账套。初始化结果真实落库，后续可在「管理 → 系统设置」继续调整。

- 初始管理员和新建成员首次登录必须修改密码；也可点击右上角用户名主动修改。
- 登录页支持邮箱验证码找回密码。验证码只保存哈希，10 分钟有效、最多尝试 5 次且不可重复使用。
- 邀请、SMTP 测试和审批待办邮件统一使用企业品牌与公开访问地址；邮件故障不会回滚已提交的审批业务。
- 内置普通成员、销售、财务、人事、流程、库存、会议、数据表与 AI 管理等岗位角色，可在权限矩阵中直接分配或调整。

测试：

```bash
cd apps/backend
uv run pytest
```

### 渲染层

```bash
pnpm install
pnpm --filter @ent/renderer dev     # http://localhost:5173，/api 代理到 :8000
pnpm --filter @ent/renderer build
```

### 桌面端

```bash
pnpm --filter @ent/desktop dev      # 需要先启动 renderer dev server（5173）
```

也可直接指定 Electron 二进制启动（开发验证）：

```bash
ENT_RENDERER_URL=http://127.0.0.1:5173 \
  apps/desktop/node_modules/electron/dist/electron.exe apps/desktop
```

### 官网与客户端发布

```bash
pnpm --filter @ent/website dev     # 官网开发入口：http://localhost:5174
pnpm build:website                 # 构建官网
pnpm build:client                  # 构建渲染层、Windows 安装包与下载清单
```

生产构建后由后端统一提供：官网 `/`、内部工作台 `/workspace/`、API `/api/v1`。官网支持首次企业注册、邮箱登录、Windows 客户端下载，以及通过一次性 `entharness://` 深链把当前网页身份安全带入客户端。详见[官网与桌面端发布](docs/website-and-desktop.md)。

### dsh Agent（阶段 2 已联调通过）

需要 dsh 运行时（`@deepseek-ai/dsh`，`--profile acp`）与一个已注册的 chat 模型。启动后端时配置：

```bash
DSH_AGENT_ENABLED=true
DSH_BIN=/path/to/dsh          # Windows 指 dsh.cmd
DSH_HOME=/path/to/dsh/home    # 内含 profiles/acp（仓库 dsh/home 已提供）
DSH_PATCHES_PATH=/path/to/patches
DSH_WORKSPACE_ROOT=/path/to/workspace
DSH_MCP_URL=http://127.0.0.1:8000/api/v1/mcp
```

链路：用户会话 → dsh ACP（stdio）→ 模型（进程级 patch；默认经平台 AI 网关 `DSH_GATEWAY_URL`）→ MCP `/api/v1/mcp`（Bearer `aud=dsh-mcp` 短时效令牌）→ 工具注册表（权限校验 / 写操作审批）。
`dsh/home/profiles/acp` 是仓库内置的最小 ACP profile（默认 JSONL 会话持久化；可另装 `dsh/plugins` 的 PG 插件）。

默认模型：内网本地 OpenAI 兼容端点（`LOCAL_MODEL_BASE_URL`，默认 `http://10.1.40.107:8082/v1`，模型 `qwen4-35b-a3b-ud-q6_k_xl`，无需 API Key）。首次启动自动注册为默认 chat 模型；dsh 的模型调用默认经 `DSH_GATEWAY_URL`（平台 AI 网关）转发并计量，设空串可改为直连供应商。

## 文档

- [架构](docs/architecture.md)
- [模块契约](docs/module-contract.md)
- [设计系统](docs/design-system.md)
- [官网与桌面端发布](docs/website-and-desktop.md)
- [企业岗位、业务闭环与内控设计](docs/enterprise-controls.md)
- [dsh 企业研究、HTML 报告与文件打开](docs/ai-research.md)
- [企业文档、附件与 AI 内容治理](docs/content-governance.md)
