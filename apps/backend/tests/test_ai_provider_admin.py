"""供应商编辑、模型清单发现与模型用途编辑测试。"""
import importlib

ai_router = importlib.import_module("app.modules.ai.router")


async def _login(client):
    result = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def test_provider_discovery_edit_and_model_purpose(client, monkeypatch):
    token = await _login(client)
    headers = _h(token)
    calls = []

    class FakeResponse:
        status_code = 200
        text = ""

        def json(self):
            return {"data": [
                {"id": "chat-model", "owned_by": "test"},
                {"id": "embedding-model", "context_length": 8192},
            ]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            calls.append((url, headers or {}))
            return FakeResponse()

    monkeypatch.setattr(ai_router.httpx, "AsyncClient", FakeClient)
    created = await client.post("/api/v1/ai/providers", json={"name": "测试供应商", "base_url": "http://models.example.com/v1", "api_key": "secret-test-key"}, headers=headers)
    assert created.status_code == 200
    provider_id = created.json()["id"]
    discovered = await client.post("/api/v1/ai/providers/discover", json={"provider_id": provider_id}, headers=headers)
    assert discovered.status_code == 200, discovered.text
    assert [item["id"] for item in discovered.json()["items"]] == ["chat-model", "embedding-model"]
    assert discovered.json()["items"][1]["context_window"] == 8192
    assert calls[-1][0] == "http://models.example.com/v1/models"
    assert calls[-1][1]["Authorization"] == "Bearer secret-test-key"
    assert "secret-test-key" not in discovered.text

    updated = await client.put(f"/api/v1/ai/providers/{provider_id}", json={"name": "更新供应商", "base_url": "http://new.example.com/v1", "clear_api_key": True, "enabled": False}, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["name"] == "更新供应商"
    assert updated.json()["base_url"] == "http://new.example.com/v1"
    assert updated.json()["has_key"] is False
    assert updated.json()["enabled"] is False

    model = await client.post("/api/v1/ai/models", json={"provider_id": provider_id, "model_id": "chat-model", "display_name": "聊天模型", "capability": "chat", "is_default": True}, headers=headers)
    assert model.status_code == 200
    model_id = model.json()["id"]
    edited = await client.patch(f"/api/v1/ai/models/{model_id}", json={"model_id": "custom-agent-model", "display_name": "自定义 Agent", "capability": "agent", "is_default": True, "enabled": True}, headers=headers)
    assert edited.status_code == 200, edited.text
    assert edited.json()["model_id"] == "custom-agent-model"
    assert edited.json()["display_name"] == "自定义 Agent"
    assert edited.json()["capability"] == "agent"
    invalid = await client.patch(f"/api/v1/ai/models/{model_id}", json={"capability": "invalid"}, headers=headers)
    assert invalid.status_code == 422
