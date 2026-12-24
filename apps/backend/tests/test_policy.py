from app.core.actor import Actor


def _actor(**kwargs) -> Actor:
    return Actor(user_id="u1", username="u1", display_name="U1", **kwargs)


def test_admin_bypasses_every_permission():
    actor = _actor(is_system_admin=True)
    assert actor.level("finance.vouchers") == "owner"
    assert actor.can("anything.at.all", "owner")


def test_default_deny():
    actor = _actor(permissions={})
    assert actor.level("crm.customer") == "none"
    assert not actor.can("crm.customer", "read")


def test_level_hierarchy():
    actor = _actor(permissions={"finance.vouchers": "edit"})
    assert actor.can("finance.vouchers", "read")
    assert actor.can("finance.vouchers", "edit")
    assert not actor.can("finance.vouchers", "owner")
