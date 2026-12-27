from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "WorkSpace"
    env: str = "dev"
    api_prefix: str = "/api/v1"
    database_url: str = "postgresql+asyncpg://ent:ent@localhost:5432/ent"
    secret_key: str = "change-me-in-production-please-use-a-long-random-string"
    access_token_ttl_minutes: int = 60 * 24
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174", "http://127.0.0.1:5174", "null"]
    auto_create_tables: bool = True
    upload_dir: str = "./data/uploads"
    client_download_dir: str = ""
    website_dist: str = ""
    renderer_dist: str = ""

    # --- dsh Agent 运行时（阶段 2）---
    dsh_agent_enabled: bool = False
    dsh_bin: str = ""  # Windows: dsh.cmd shim；Linux: dsh
    dsh_home: str = ""  # DSH_HOME 目录
    dsh_workspace_root: str = ""  # 所有会话共用的 cwd
    dsh_patches_path: str = ""  # 生成的 model patch 与 base patch 目录
    dsh_pg_url: str = ""  # PG 会话持久化插件的连接串
    dsh_mcp_url: str = "http://127.0.0.1:8000/api/v1/mcp"
    dsh_mcp_token_expire_minutes: int = 120
    # dsh 的模型出口统一指向平台 AI 网关（非空时覆盖供应商直连；空串则直连供应商）
    dsh_gateway_url: str = "http://127.0.0.1:8000/api/v1/ai/gateway/v1"
    dsh_web_fetch_enabled: bool = True
    dsh_web_search_enabled: bool = True
    deepseek_api_key: str = ""
    deepseek_search_base_url: str = ""

    # --- 本地模型（内网 OpenAI 兼容端点，无需 API Key）---
    local_model_base_url: str = "http://10.1.40.107:8082/v1"
    local_model_id: str = "qwen4-35b-a3b-ud-q6_k_xl"
    local_model_name: str = "本地 Qwen4-35B"

    # --- 会议（LiveKit 媒体面）---
    livekit_url: str = "http://127.0.0.1:7880"
    livekit_public_url: str = "ws://127.0.0.1:7880"
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    meeting_token_ttl_hours: int = 2
    meeting_sso_service_key: str = ""
    meeting_room_entry_url: str = "http://127.0.0.1:5176/sso/enter"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
