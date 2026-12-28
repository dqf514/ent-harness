"""聊天个人会话隔离、置顶、摘要、搜索与上下文定位测试。"""


async def _login(client, username="admin", password="admin123"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"], response.json()["actor"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _group(client, token, name, user_ids):
    response = await client.post("/api/v1/chat/conversations/group", json={"name": name, "member_ids": user_ids}, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def test_personal_pin_isolation_and_new_message_order(client):
    admin, _actor = await _login(client)
    demo, demo_actor = await _login(client, "demo", "demo1234")
    group_a = await _group(client, admin, "置顶会话A", [demo_actor["user_id"]])
    group_b = await _group(client, admin, "普通会话B", [demo_actor["user_id"]])
    await client.post(f"/api/v1/chat/conversations/{group_b}/messages", json={"content": "B 最新普通消息"}, headers=_h(admin))
    pinned = await client.put(f"/api/v1/chat/conversations/{group_a}/pin", json={"pinned": True}, headers=_h(admin))
    assert pinned.status_code == 200 and pinned.json()["is_pinned"]

    admin_list = (await client.get("/api/v1/chat/conversations", headers=_h(admin))).json()["items"]
    assert admin_list[0]["id"] == group_a and admin_list[0]["is_pinned"]
    demo_list = (await client.get("/api/v1/chat/conversations", headers=_h(demo))).json()["items"]
    demo_a = next(item for item in demo_list if item["id"] == group_a)
    assert not demo_a["is_pinned"]

    await client.post(f"/api/v1/chat/conversations/{group_b}/messages", json={"content": "B 再发一条新消息"}, headers=_h(admin))
    admin_list = (await client.get("/api/v1/chat/conversations", headers=_h(admin))).json()["items"]
    assert admin_list[0]["id"] == group_a
    group_item = next(item for item in admin_list if item["id"] == group_b)
    assert group_item["last_message_sender"] and "B 再发一条新消息" in group_item["last_message_preview"]

    await client.put(f"/api/v1/chat/conversations/{group_a}/pin", json={"pinned": False}, headers=_h(admin))
    assert not next(item for item in (await client.get("/api/v1/chat/conversations", headers=_h(admin))).json()["items"] if item["id"] == group_a)["is_pinned"]


async def test_recall_and_edit_keep_summary_consistent(client):
    token, demo_actor = None, None
    admin, _ = await _login(client)
    demo_token, demo_actor = await _login(client, "demo", "demo1234")
    direct = (await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo_actor["user_id"]}, headers=_h(admin))).json()["id"]
    first = (await client.post(f"/api/v1/chat/conversations/{direct}/messages", json={"content": "第一条内容"}, headers=_h(admin))).json()
    second = (await client.post(f"/api/v1/chat/conversations/{direct}/messages", json={"content": "第二条内容"}, headers=_h(admin))).json()
    await client.patch(f"/api/v1/chat/messages/{second['id']}", json={"content": "第二条已编辑"}, headers=_h(admin))
    conv = await client.get(f"/api/v1/chat/conversations/{direct}", headers=_h(admin))
    assert conv.json()["last_message_preview"] == "第二条已编辑"
    await client.delete(f"/api/v1/chat/messages/{second['id']}", headers=_h(admin))
    conv = await client.get(f"/api/v1/chat/conversations/{direct}", headers=_h(admin))
    assert conv.json()["last_message_preview"] == "第一条内容"
    await client.delete(f"/api/v1/chat/messages/{first['id']}", headers=_h(admin))
    conv = await client.get(f"/api/v1/chat/conversations/{direct}", headers=_h(admin))
    assert conv.json()["last_message_preview"] == ""
    assert token is None


async def test_search_scope_attachments_hidden_and_personal_names(client):
    admin, _ = await _login(client)
    demo, demo_actor = await _login(client, "demo", "demo1234")
    direct = (await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo_actor["user_id"]}, headers=_h(admin))).json()["id"]
    other = await _group(client, admin, "老板小群", [])
    await client.post(f"/api/v1/chat/conversations/{direct}/messages", json={"content": "合同回款待确认"}, headers=_h(admin))
    await client.post(f"/api/v1/chat/conversations/{other}/messages", json={"content": "老板专属暗号"}, headers=_h(admin))
    file_msg = (await client.post(f"/api/v1/chat/conversations/{direct}/messages", json={"content_type": "file", "attachments": [{"name": "特殊报价单.pdf", "url": "/x", "size": 12}]}, headers=_h(admin))).json()

    found = await client.get("/api/v1/chat/search", params={"q": "特殊报价单.pdf"}, headers=_h(admin))
    assert found.status_code == 200 and found.json()["items"][0]["id"] == file_msg["id"]
    direct_name = await client.get("/api/v1/chat/search", params={"q": "合同回款待确认"}, headers=_h(admin))
    assert direct_name.json()["items"][0]["conversation_name"] == "示例成员"
    scoped = await client.get("/api/v1/chat/search", params={"q": "老板专属暗号", "conv_id": direct}, headers=_h(admin))
    assert scoped.json()["items"] == []
    demo_search = await client.get("/api/v1/chat/search", params={"q": "老板专属暗号"}, headers=_h(demo))
    assert demo_search.json()["items"] == []
    scoped_other = await client.get("/api/v1/chat/search", params={"q": "合同", "conv_id": other}, headers=_h(demo))
    assert scoped_other.status_code == 403

    hidden = (await client.get("/api/v1/chat/conversations", headers=_h(admin))).json()["items"]
    assert hidden
    await client.delete(f"/api/v1/chat/conversations/{direct}", headers=_h(admin))
    hidden_search = await client.get("/api/v1/chat/search", params={"q": "合同回款待确认"}, headers=_h(admin))
    assert hidden_search.json()["items"] == []
    other_still_sees = await client.get("/api/v1/chat/search", params={"q": "合同回款待确认"}, headers=_h(demo))
    assert other_still_sees.json()["items"]

    recalled = await client.delete(f"/api/v1/chat/messages/{file_msg['id']}", headers=_h(admin))
    assert recalled.status_code == 200
    file_search = await client.get("/api/v1/chat/search", params={"q": "特殊报价单.pdf"}, headers=_h(admin))
    assert file_search.json()["items"] == []


async def test_message_context_around_and_permission(client):
    admin, _ = await _login(client)
    demo, demo_actor = await _login(client, "demo", "demo1234")
    direct = (await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo_actor["user_id"]}, headers=_h(admin))).json()["id"]
    messages = []
    for index in range(65):
        response = await client.post(f"/api/v1/chat/conversations/{direct}/messages", json={"content": f"消息 {index:02d}"}, headers=_h(admin))
        messages.append(response.json())
    target = messages[30]
    context = await client.get(f"/api/v1/chat/conversations/{direct}/messages/around/{target['id']}", headers=_h(admin))
    assert context.status_code == 200
    items = context.json()["items"]
    assert len(items) == 51 and items[25]["id"] == target["id"]
    assert context.json()["has_more_before"] and context.json()["has_more_after"]

    charlie = (await client.post("/api/v1/iam/users", json={"username": "chatoutsider", "display_name": "外部成员", "password": "password123"}, headers=_h(admin))).json()["id"]
    outsider, _ = await _login(client, "chatoutsider", "password123")
    forbidden = await client.get(f"/api/v1/chat/conversations/{direct}/messages/around/{target['id']}", headers=_h(outsider))
    assert forbidden.status_code == 403
    assert charlie
