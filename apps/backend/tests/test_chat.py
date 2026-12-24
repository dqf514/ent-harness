import httpx


async def _login(client, username="admin", password="admin123") -> tuple[str, dict]:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    data = res.json()
    return data["access_token"], data["actor"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_direct_chat_and_read(client):
    admin_token, admin = await _login(client)
    demo_token, demo = await _login(client, "demo", "demo1234")
    ha, hd = _h(admin_token), _h(demo_token)

    conv = await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo["user_id"]}, headers=ha)
    assert conv.status_code == 200
    cid = conv.json()["id"]
    assert conv.json()["type"] == "direct"
    assert conv.json()["name"] == "示例成员"

    # 重复发起返回同一会话
    again = await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo["user_id"]}, headers=ha)
    assert again.json()["id"] == cid

    sent = await client.post(f"/api/v1/chat/conversations/{cid}/messages", json={"content": "你好 demo"}, headers=ha)
    assert sent.status_code == 200
    msg = sent.json()
    assert msg["content"] == "你好 demo"
    assert msg["sender_name"] == "系统管理员"

    # demo 未读 = 1
    demo_convs = (await client.get("/api/v1/chat/conversations", headers=hd)).json()["items"]
    target = next(c for c in demo_convs if c["id"] == cid)
    assert target["unread"] == 1
    assert target["last_message_preview"] == "你好 demo"

    history = (await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=hd)).json()
    assert len(history["items"]) == 1
    assert history["items"][0]["content"] == "你好 demo"

    read = await client.post(f"/api/v1/chat/conversations/{cid}/read", headers=hd)
    assert read.status_code == 200
    demo_convs = (await client.get("/api/v1/chat/conversations", headers=hd)).json()["items"]
    target = next(c for c in demo_convs if c["id"] == cid)
    assert target["unread"] == 0


async def test_message_edit_recall_reply_and_search(client):
    admin_token, admin = await _login(client)
    demo_token, demo = await _login(client, "demo", "demo1234")
    ha, hd = _h(admin_token), _h(demo_token)
    cid = (await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo["user_id"]}, headers=ha)).json()["id"]

    original = (await client.post(f"/api/v1/chat/conversations/{cid}/messages", json={"content": "原始消息"}, headers=ha)).json()

    # demo 回复（引用）
    reply = await client.post(
        f"/api/v1/chat/conversations/{cid}/messages",
        json={"content": "收到", "reply_to_id": original["id"]},
        headers=hd,
    )
    assert reply.status_code == 200
    assert reply.json()["reply"]["content"] == "原始消息"
    assert reply.json()["reply"]["sender_name"] == "系统管理员"

    # 编辑自己的消息
    edited = await client.patch(f"/api/v1/chat/messages/{original['id']}", json={"content": "已编辑的消息"}, headers=ha)
    assert edited.status_code == 200
    assert edited.json()["content"] == "已编辑的消息"
    assert edited.json()["edited_at"] is not None
    # 不能编辑别人的消息
    forbidden = await client.patch(f"/api/v1/chat/messages/{original['id']}", json={"content": "x"}, headers=hd)
    assert forbidden.status_code == 403

    # 不能撤回别人的消息
    denied = await client.delete(f"/api/v1/chat/messages/{original['id']}", headers=hd)
    assert denied.status_code == 403
    recalled = await client.delete(f"/api/v1/chat/messages/{original['id']}", headers=ha)
    assert recalled.status_code == 200
    history = (await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=ha)).json()["items"]
    recalled_msg = next(m for m in history if m["id"] == original["id"])
    assert recalled_msg["deleted"] is True
    assert recalled_msg["content"] == ""

    # 搜索
    found = await client.get("/api/v1/chat/search?q=收到", headers=ha)
    assert found.status_code == 200
    assert any(item["id"] == reply.json()["id"] for item in found.json()["items"])


async def test_group_chat_members_and_ws_endpoint(client):
    admin_token, admin = await _login(client)
    demo_token, demo = await _login(client, "demo", "demo1234")
    ha, hd = _h(admin_token), _h(demo_token)
    # 建一个第三用户
    created = await client.post(
        "/api/v1/iam/users",
        json={"username": "charlie", "display_name": "查理", "password": "password123"},
        headers=ha,
    )
    assert created.status_code == 200
    charlie_id = created.json()["id"]
    charlie_token, _charlie = await _login(client, "charlie", "password123")
    hc = _h(charlie_token)

    group = await client.post(
        "/api/v1/chat/conversations/group",
        json={"name": "项目讨论组", "description": "测试群", "member_ids": [demo["user_id"]]},
        headers=ha,
    )
    assert group.status_code == 200
    gid = group.json()["id"]
    assert group.json()["type"] == "group"
    assert group.json()["member_count"] == 2

    # admin 加人
    added = await client.post(f"/api/v1/chat/conversations/{gid}/members", json={"user_ids": [charlie_id]}, headers=ha)
    assert added.status_code == 200
    assert added.json()["member_count"] == 3

    # charlie 发消息，其他人可见
    msg = await client.post(f"/api/v1/chat/conversations/{gid}/messages", json={"content": "大家好", "mentions": [demo["user_id"]]}, headers=hc)
    assert msg.status_code == 200
    assert msg.json()["mentions"] == [demo["user_id"]]

    # 非群主 demo 不能移除成员
    denied = await client.delete(f"/api/v1/chat/conversations/{gid}/members/{charlie_id}", headers=hd)
    assert denied.status_code == 403
    removed = await client.delete(f"/api/v1/chat/conversations/{gid}/members/{charlie_id}", headers=ha)
    assert removed.status_code == 200
    assert removed.json()["member_count"] == 2

    # 被移除的人不能再读消息
    no_access = await client.get(f"/api/v1/chat/conversations/{gid}/messages", headers=hc)
    assert no_access.status_code == 403

    # 群主改群名
    renamed = await client.patch(f"/api/v1/chat/conversations/{gid}", json={"name": "新项目组"}, headers=ha)
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "新项目组"


async def test_chat_upload_and_signed_file_access(client):
    token, _actor = await _login(client)
    files = {"file": ("photo.png", b"\x89PNG\r\n\x1a\nfake-image-bytes", "image/png")}
    res = await client.post("/api/v1/chat/upload", files=files, headers=_h(token))
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "image"
    assert data["url"].startswith("/api/v1/chat/files/")

    # 直链（query token）可访问
    served = await client.get(data["url"])
    assert served.status_code == 200
    assert served.content.startswith(b"\x89PNG")

    # 无令牌拒绝
    bare = await client.get(data["url"].split("?")[0])
    assert bare.status_code == 401


async def test_chat_users_directory(client):
    token, _actor = await _login(client)
    res = await client.get("/api/v1/chat/users?q=示例", headers=_h(token))
    assert res.status_code == 200
    names = [u["display_name"] for u in res.json()["items"]]
    assert "示例成员" in names
