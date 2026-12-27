# 原 MeetingRoom 完整会议集成

WorkSpace 的“会议”入口通过独立链接打开 `D:\AI\MeetingRoom` 原项目的完整前端与后端，不再使用简化版房间，也不再把会议 iframe 嵌入工作台。原项目的参会人布局、媒体设置、屏幕共享、聊天、投票、签到、录制、AI 纪要、系统设置及历史逻辑均保持独立。后续专门会议系统沿用同一入口和 SSO 适配边界。

## 身份链路

1. 当前 WorkSpace 用户访问 `/meeting/sso/ticket`，后端签发两分钟有效的一次性票据，数据库只保存 SHA-256 哈希。
2. 独立会议窗口打开原前端 `/sso/enter?ticket=...`，原前端立即从地址栏移除票据。
3. 原 MeetingRoom 后端调用 WorkSpace `/api/v1/auth/sso/verify`，使用仅存在于本地环境文件的服务密钥验票并消费票据。
4. WorkSpace 返回当前用户名、姓名、邮箱和部门，原应用按自己的用户体系建立会话并进入完整会议控制台。

`BIZSYS_BASE_URL` 只填写主机根地址，例如 `http://127.0.0.1:8000`，不能包含 `/api/v1`，原后端会自行拼接验证路径。邮箱域名白名单仍由原 MeetingRoom 执行；本地开发额外允许 `example.com`，生产应替换为企业真实域名。

## 启动

先启动 Redis、LiveKit、Egress、MinIO，再分别启动主后端和原会议应用：

```powershell
docker compose -f D:\AI\ent-harness\deploy\docker-compose.yml up -d redis livekit egress minio
powershell -File D:\AI\ent-harness\scripts\start-workspace.ps1
powershell -File D:\AI\ent-harness\scripts\start-meeting-room.ps1
```

`deploy/meeting-sso.env` 保存本地 SSO 与 Fernet 密钥，已加入 `.gitignore`，不得提交、转发或用于生产。`start-meeting-room.ps1` 按行读取配置，支持通过参数指定其他主机和端口。生产部署应改为独立高熵密钥、HTTPS/WSS、正式域名与持久进程管理。

## 验证

- SSO 单票据与重放拦截测试通过。
- 原 MeetingRoom 控制台通过 WorkSpace 身份直接进入，不显示登录页。
- 原快速会议可实际创建并进入完整房间，保留原控制栏与媒体逻辑。
- Redis 与 LiveKit 正常运行，双端视频轨验证已在平台基础会议链路中通过。

录制落盘、转写和 AI 纪要仍由 MeetingRoom 原项目实现，需按真实媒体文件单独验收，不能仅凭菜单存在就认定完成。
