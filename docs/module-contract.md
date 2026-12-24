# 模块契约

新增一个业务域 = 在 `apps/backend/app/modules/<domain>/` 下新建一个目录，并在 `app/modules.py` 的清单里登记一行。路由、权限目录、Agent 工具、前端应用清单都由注册表自动装配。

## 后端目录

```
app/modules/<domain>/
├─ __init__.py      # MODULE = ModuleSpec(...)   —— 唯一的登记点
├─ models.py        # SQLAlchemy 模型；表名带域前缀，如 crm_customers
├─ schemas.py       # pydantic DTO
├─ service.py       # 业务逻辑；公开函数显式接收 Actor
├─ router.py        # APIRouter；路径前缀由 core 统一加 /api/v1/<domain>
├─ permissions.py   # 权限目录贡献（PermissionDef 列表）
├─ tools.py         # Agent 工具贡献（ToolSpec 列表，可延迟到阶段 2）
└─ tests/           # 模块测试
```

## ModuleSpec 字段

| 字段 | 说明 |
|---|---|
| `name` | 域标识，用于路由前缀与权限命名空间 |
| `title` / `description` | 管理端、前端应用清单展示用 |
| `icon` | 前端图标名（lucide） |
| `order` | 应用在侧轨中的排序 |
| `router` | `APIRouter`，挂载到 `/api/v1` |
| `permissions` | `PermissionDef(key="crm.customer", title="客户")` 等目录项 |
| `tools` | `ToolSpec(...)` 列表；未安装 agent 时仅登记不执行 |
| `menus` | 前端导航/应用定义（可选） |

## 约定

1. **业务逻辑显式接收 `Actor`**：

   ```python
   async def list_customers(db: AsyncSession, actor: Actor) -> list[Customer]:
       if not actor.can("crm.customer", "read"):
           raise AppError("forbidden", "无权查看客户", 403)
       ...
   ```

2. **权限 key 统一为 `<domain>.<resource>`**，级别为 `none < read < edit < owner`。
   数据范围（global / company / department / self）由角色绑定的 `scope` 决定，对象级授权走 `iam_resource_acl`。

3. **不跨模块直接读别人的表**：调用对方 `service` 公开函数，或通过 `core/events.py` 订阅领域事件。

4. **Agent 工具**：`ToolSpec` 声明 `name / description / permission / approval ("auto" | "approve") / risk / parameters / handler`。
   `approval="approve"` 的工具只创建审批单，不直接执行。

5. **错误响应**统一为 `{"code": "...", "message": "...", "detail": ...}`；业务错误抛 `AppError`。

## 前端模块声明（阶段 1 起）

各业务模块在 `apps/renderer/src/modules/<domain>/` 下提供：

- `routes.ts`：路由与页面
- `app.ts`：应用定义（图标、名称、顺序、权限 key）
- `i18n/`：词典贡献
- 可选：命令面板命令、消息卡类型、Agent 侧栏上下文挂载

## 完成定义（DoD）

- 业务逻辑有测试；权限正反例有测试
- 新增权限 key 出现在 `/api/v1/platform/meta`
- 前端页面五态齐全：加载 / 空 / 错误 / 无权限 / 超长内容；亮暗两主题一致
- 无需改动 `core/` 即可独立删装模块
