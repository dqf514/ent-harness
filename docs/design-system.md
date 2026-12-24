# 设计系统（Ent Design）

## 原则

1. **先 tokens 后组件**：颜色、字号、间距、圆角、动效全部来自 `packages/design-system/src/tokens.css`，页面里禁止硬编码数值。
2. **密度优先**：企业系统以信息效率为先。正文字号 13–14px，表格 12–13px，4px 间距栅格。
3. **克制**：一个品牌主色、一个强调色；阴影只用于浮层；不使用大面积渐变与装饰动画。
4. **一致性**：亮 / 暗双主题、舒适 / 紧凑双密度由根节点 `data-theme` / `data-density` 控制。
5. **全状态**：每个页面必须设计加载 / 空 / 错误 / 无权限 / 超长内容五种状态。

## Token 分组

| 分组 | 变量示例 |
|---|---|
| 背景 | `--bg-canvas` `--bg-surface` `--bg-subtle` `--bg-muted` |
| 文字 | `--text-primary` `--text-secondary` `--text-tertiary` `--text-inverse` |
| 边框 | `--border` `--border-strong` |
| 品牌 | `--accent` `--accent-hover` `--accent-soft` `--accent-contrast` |
| 语义 | `--success` `--warning` `--danger` `--info`（及 `-soft` 背景） |
| 圆角 | `--radius-xs/sm/md/lg/xl` |
| 阴影 | `--shadow-sm/md/lg` |
| 字体 | `--font-sans` `--font-mono` `--text-xs/sm/base/md/lg/xl` |
| 动效 | `--ease-standard` `--dur-fast/base` |
| 布局 | `--rail-w` `--topbar-h` `--agent-w` |

## 外壳结构

```
┌──┬──────────────────────────────────────────────┬─────────────┐
│应│ 顶栏：⌘K 全局搜索 · 消息/待办 · 主题 · 头像      │             │
│用├──────────────────────────────────────────────┤  Agent 侧栏  │
│轨│                                              │  常驻可收起   │
│  │           主内容区（路由视图）                  │              │
└──┴──────────────────────────────────────────────┴─────────────┘
```

- 应用轨固定 56px，深墨色，始终与内容区形成对比。
- 顶栏 48px，承载全局搜索入口、消息中枢与个人菜单。
- Agent 侧栏 360px，可收起；当前页面上下文以 chip 形式展示。

## 前端实现约定

- 组件样式只引用 token 变量；如需新增 token，先在 `tokens.css` 定义并同步亮暗两套。
- 图标统一使用 `lucide-vue-next`，默认 18px / stroke 1.75。
- 浮动层（命令面板、弹层）必须支持 `Esc` 关闭与焦点回收。
- 动效时长 120–180ms，超出 250ms 的动效需评审。
