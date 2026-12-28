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


## 客户端字号与界面缩放（0.7.2 修正）

- 设置 → 外观与头像的“字号大小”（12–20px，基准 14px）现通过真实界面缩放生效：桌面客户端由主进程 `webContents.setZoomFactor(fontSize/14)` 原生缩放（包括固定 px 字号的组件、按钮和表格，重启后保持）；网页端通过 CSS `zoom` 等效实现，桌面端不再叠加 CSS `zoom` 造成双重放大。
- 拖动滑块或点击“标准 / 大 / 特大”预设立即实时预览；点“保存设置”持久化并关闭弹窗（显示 Status 反馈），点“取消”或未保存关闭则还原预览外观。浏览器网页版偏好写入 `localStorage` 并在下次打开时读取。
