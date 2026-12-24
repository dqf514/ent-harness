from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.finance.models import Account, AccountSet, Voucher, VoucherLine
from app.modules.finance.schemas import AccountCreate, AccountSetCreate, VoucherCreate

DEFAULT_ACCOUNTS = [
    ("1001", "库存现金", "asset", "debit"),
    ("1002", "银行存款", "asset", "debit"),
    ("1122", "应收账款", "asset", "debit"),
    ("1405", "库存商品", "asset", "debit"),
    ("1601", "固定资产", "asset", "debit"),
    ("2202", "应付账款", "liability", "credit"),
    ("2211", "应付职工薪酬", "liability", "credit"),
    ("2221", "应交税费", "liability", "credit"),
    ("4001", "实收资本", "equity", "credit"),
    ("6001", "主营业务收入", "income", "credit"),
    ("6401", "主营业务成本", "expense", "debit"),
    ("6601", "销售费用", "expense", "debit"),
    ("6602", "管理费用", "expense", "debit"),
    ("6603", "财务费用", "expense", "debit"),
]


def _require(actor: Actor, perm: str, level: str = "read") -> None:
    if not actor.can(perm, level):
        raise Forbidden(perm)


async def seed_defaults(db: AsyncSession) -> None:
    exists = (await db.execute(select(func.count(Account.id)))).scalar_one()
    if exists:
        return
    for code, name, category, direction in DEFAULT_ACCOUNTS:
        db.add(Account(code=code, name=name, category=category, direction=direction))
    await db.flush()


def _account_set_out(account_set: AccountSet, current_id: str | None = None) -> dict:
    return {
        "id": account_set.id,
        "name": account_set.name,
        "code": account_set.code,
        "currency": account_set.currency,
        "fiscal_year_start_month": account_set.fiscal_year_start_month,
        "voucher_prefix": account_set.voucher_prefix,
        "is_active": account_set.is_active,
        "is_current": account_set.id == current_id,
    }


async def current_account_set(db: AsyncSession) -> AccountSet | None:
    from app.core.settings_store import get_value

    current = await get_value(db, "finance", {})
    current_id = current.get("current_account_set_id")
    if current_id:
        account_set = await db.get(AccountSet, current_id)
        if account_set is not None:
            return account_set
    return (await db.execute(select(AccountSet).where(AccountSet.is_active.is_(True)).order_by(AccountSet.created_at))).scalars().first()


async def list_account_sets(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "finance.settings")
    from app.core.settings_store import get_value

    current = await get_value(db, "finance", {})
    current_id = current.get("current_account_set_id")
    rows = (await db.execute(select(AccountSet).order_by(AccountSet.created_at))).scalars().all()
    return {"items": [_account_set_out(item, current_id) for item in rows]}


async def create_account_set(db: AsyncSession, actor: Actor, payload: AccountSetCreate, activate: bool = True) -> dict:
    _require(actor, "finance.settings", "edit")
    exists = (await db.execute(select(AccountSet).where(AccountSet.code == payload.code))).scalar_one_or_none()
    if exists is not None:
        raise AppError("account_set_exists", "账套编码已存在", 409)
    account_set = AccountSet(
        name=payload.name.strip(),
        code=payload.code.strip().upper(),
        currency=payload.currency.upper(),
        fiscal_year_start_month=payload.fiscal_year_start_month,
        voucher_prefix=payload.voucher_prefix.strip() or "记",
    )
    db.add(account_set)
    await db.flush()
    await seed_defaults(db)
    if activate:
        from app.core.settings_store import update_dict

        await update_dict(db, "finance", {"current_account_set_id": account_set.id, "currency": account_set.currency})
    await db.commit()
    await db.refresh(account_set)
    return _account_set_out(account_set, account_set.id if activate else None)


async def activate_account_set(db: AsyncSession, actor: Actor, account_set_id: str) -> dict:
    _require(actor, "finance.settings", "edit")
    account_set = await db.get(AccountSet, account_set_id)
    if account_set is None:
        raise AppError("not_found", "账套不存在", 404)
    from app.core.settings_store import update_dict

    await update_dict(db, "finance", {"current_account_set_id": account_set.id, "currency": account_set.currency})
    await db.commit()
    return _account_set_out(account_set, account_set.id)


def _account_out(a: Account) -> dict:
    return {
        "id": a.id,
        "code": a.code,
        "name": a.name,
        "category": a.category,
        "direction": a.direction,
        "is_active": a.is_active,
    }


def _voucher_out(v: Voucher, lines: list[VoucherLine], accounts: dict[str, Account]) -> dict:
    total_debit = sum((Decimal(l.debit) for l in lines), Decimal("0"))
    total_credit = sum((Decimal(l.credit) for l in lines), Decimal("0"))
    return {
        "id": v.id,
        "account_set_id": v.account_set_id,
        "voucher_no": v.voucher_no,
        "voucher_date": v.voucher_date,
        "summary": v.summary,
        "status": v.status,
        "created_by": v.created_by,
        "created_at": v.created_at.isoformat() if v.created_at else None,
        "posted_at": v.posted_at.isoformat() if v.posted_at else None,
        "total_debit": float(total_debit),
        "total_credit": float(total_credit),
        "lines": [
            {
                "id": l.id,
                "line_no": l.line_no,
                "account_id": l.account_id,
                "account_code": accounts[l.account_id].code if l.account_id in accounts else "",
                "account_name": accounts[l.account_id].name if l.account_id in accounts else "",
                "summary": l.summary,
                "debit": float(l.debit or 0),
                "credit": float(l.credit or 0),
            }
            for l in lines
        ],
    }


async def list_accounts(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "finance.vouchers")
    rows = (await db.execute(select(Account).order_by(Account.code))).scalars().all()
    return {"items": [_account_out(a) for a in rows]}


async def create_account(db: AsyncSession, actor: Actor, payload: AccountCreate) -> dict:
    _require(actor, "finance.settings", "edit")
    if payload.category not in ("asset", "liability", "equity", "income", "expense"):
        raise AppError("validation_error", "无效的科目类别", 422)
    if payload.direction not in ("debit", "credit"):
        raise AppError("validation_error", "无效的余额方向", 422)
    exists = (await db.execute(select(Account).where(Account.code == payload.code))).scalar_one_or_none()
    if exists is not None:
        raise AppError("account_exists", "科目编码已存在", 409)
    account = Account(
        code=payload.code.strip(), name=payload.name.strip(), category=payload.category, direction=payload.direction
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return _account_out(account)


async def _load_voucher(
    db: AsyncSession, voucher_id: str
) -> tuple[Voucher, list[VoucherLine], dict[str, Account]]:
    voucher = await db.get(Voucher, voucher_id)
    if voucher is None:
        raise AppError("not_found", "凭证不存在", 404)
    lines = (
        await db.execute(select(VoucherLine).where(VoucherLine.voucher_id == voucher.id).order_by(VoucherLine.line_no))
    ).scalars().all()
    account_ids = {l.account_id for l in lines}
    accounts: dict[str, Account] = {}
    if account_ids:
        rows = (await db.execute(select(Account).where(Account.id.in_(account_ids)))).scalars().all()
        accounts = {a.id: a for a in rows}
    return voucher, list(lines), accounts


async def list_vouchers(
    db: AsyncSession, actor: Actor, *, status: str = "", start: str = "", end: str = ""
) -> dict:
    _require(actor, "finance.vouchers")
    stmt = select(Voucher)
    if status:
        stmt = stmt.where(Voucher.status == status)
    if start:
        stmt = stmt.where(Voucher.voucher_date >= start)
    if end:
        stmt = stmt.where(Voucher.voucher_date <= end)
    rows = (await db.execute(stmt.order_by(Voucher.voucher_date.desc(), Voucher.created_at.desc()).limit(200))).scalars().all()
    ids = [v.id for v in rows]
    lines_by_voucher: dict[str, list[VoucherLine]] = {}
    account_ids: set[str] = set()
    if ids:
        lines = (
            await db.execute(select(VoucherLine).where(VoucherLine.voucher_id.in_(ids)).order_by(VoucherLine.line_no))
        ).scalars().all()
        for line in lines:
            lines_by_voucher.setdefault(line.voucher_id, []).append(line)
            account_ids.add(line.account_id)
    accounts: dict[str, Account] = {}
    if account_ids:
        acc_rows = (await db.execute(select(Account).where(Account.id.in_(account_ids)))).scalars().all()
        accounts = {a.id: a for a in acc_rows}
    return {"items": [_voucher_out(v, lines_by_voucher.get(v.id, []), accounts) for v in rows]}


async def get_voucher(db: AsyncSession, actor: Actor, voucher_id: str) -> dict:
    _require(actor, "finance.vouchers")
    voucher, lines, accounts = await _load_voucher(db, voucher_id)
    return _voucher_out(voucher, lines, accounts)


async def create_voucher(db: AsyncSession, actor: Actor, payload: VoucherCreate) -> dict:
    _require(actor, "finance.vouchers", "edit")
    if len(payload.voucher_date) != 10 or payload.voucher_date[4] != "-":
        raise AppError("validation_error", "日期格式必须为 YYYY-MM-DD", 422)
    accounts = (await db.execute(select(Account))).scalars().all()
    by_id = {a.id: a for a in accounts}
    by_code = {a.code: a for a in accounts}
    resolved: list[tuple[Account, object]] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for line in payload.lines:
        account = by_id.get(line.account_id or "") or by_code.get(line.account_code or "")
        if account is None:
            raise AppError("account_not_found", "科目不存在", 404, {"account": line.account_id or line.account_code})
        debit = Decimal(str(line.debit or 0)).quantize(Decimal("0.01"))
        credit = Decimal(str(line.credit or 0)).quantize(Decimal("0.01"))
        if debit < 0 or credit < 0:
            raise AppError("validation_error", "借贷金额不能为负", 422)
        if debit > 0 and credit > 0:
            raise AppError("validation_error", "单行不能同时有借方和贷方金额", 422)
        if debit == 0 and credit == 0:
            raise AppError("validation_error", "单行金额不能为 0", 422)
        total_debit += debit
        total_credit += credit
        resolved.append((account, line, debit, credit))
    if total_debit != total_credit:
        raise AppError("unbalanced_voucher", f"借贷不平衡：借方 {total_debit} ≠ 贷方 {total_credit}", 422)

    account_set = await current_account_set(db)
    prefix = account_set.voucher_prefix if account_set else "记"
    if account_set:
        count = int(
            (
                await db.execute(select(func.count(Voucher.id)).where(Voucher.account_set_id == account_set.id))
            ).scalar_one()
            or 0
        ) + 1
    else:
        count = int((await db.execute(select(func.count(Voucher.id)))).scalar_one() or 0) + 1
    voucher = Voucher(
        account_set_id=account_set.id if account_set else None,
        voucher_no=f"{prefix}-{utcnow():%Y%m}-{count:04d}",
        voucher_date=payload.voucher_date,
        summary=payload.summary,
        status="draft",
        created_by=actor.user_id,
    )
    db.add(voucher)
    await db.flush()
    for idx, (account, line, debit, credit) in enumerate(resolved, start=1):
        db.add(
            VoucherLine(
                voucher_id=voucher.id,
                line_no=idx,
                account_id=account.id,
                summary=line.summary,
                debit=debit,
                credit=credit,
            )
        )
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def post_voucher(db: AsyncSession, actor: Actor, voucher_id: str) -> dict:
    _require(actor, "finance.vouchers", "edit")
    voucher, lines, _ = await _load_voucher(db, voucher_id)
    if voucher.status != "draft":
        raise AppError("voucher_not_draft", "只有草稿状态的凭证可以过账", 400)
    total_debit = sum((Decimal(l.debit) for l in lines), Decimal("0"))
    total_credit = sum((Decimal(l.credit) for l in lines), Decimal("0"))
    if total_debit != total_credit:
        raise AppError("unbalanced_voucher", "借贷不平衡，不能过账", 422)
    voucher.status = "posted"
    voucher.posted_at = utcnow()
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def delete_voucher(db: AsyncSession, actor: Actor, voucher_id: str) -> dict:
    _require(actor, "finance.vouchers", "edit")
    voucher, lines, _ = await _load_voucher(db, voucher_id)
    if voucher.status != "draft":
        raise AppError("voucher_posted", "已过账凭证不能删除", 400)
    for line in lines:
        await db.delete(line)
    await db.delete(voucher)
    await db.commit()
    return {"deleted": True}


async def trial_balance(
    db: AsyncSession, actor: Actor, *, start: str = "", end: str = ""
) -> dict:
    _require(actor, "finance.reports")
    stmt = (
        select(
            Account.code,
            Account.name,
            Account.direction,
            func.coalesce(func.sum(VoucherLine.debit), 0),
            func.coalesce(func.sum(VoucherLine.credit), 0),
        )
        .join(VoucherLine, VoucherLine.account_id == Account.id)
        .join(Voucher, Voucher.id == VoucherLine.voucher_id)
        .where(Voucher.status == "posted")
        .group_by(Account.code, Account.name, Account.direction)
        .order_by(Account.code)
    )
    if start:
        stmt = stmt.where(Voucher.voucher_date >= start)
    if end:
        stmt = stmt.where(Voucher.voucher_date <= end)
    rows = (await db.execute(stmt)).all()
    items = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for code, name, direction, debit, credit in rows:
        debit = Decimal(str(debit or 0))
        credit = Decimal(str(credit or 0))
        total_debit += debit
        total_credit += credit
        balance = debit - credit if direction == "debit" else credit - debit
        items.append(
            {
                "code": code,
                "name": name,
                "direction": direction,
                "debit": float(debit),
                "credit": float(credit),
                "balance": float(balance),
            }
        )
    return {
        "items": items,
        "total_debit": float(total_debit),
        "total_credit": float(total_credit),
    }


async def finance_stats(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "finance.vouchers")
    total = (await db.execute(select(func.count(Voucher.id)))).scalar_one()
    drafts = (
        await db.execute(select(func.count(Voucher.id)).where(Voucher.status == "draft"))
    ).scalar_one()
    posted = (
        await db.execute(select(func.count(Voucher.id)).where(Voucher.status == "posted"))
    ).scalar_one()
    amount = (
        await db.execute(
            select(func.coalesce(func.sum(VoucherLine.debit), 0))
            .join(Voucher, Voucher.id == VoucherLine.voucher_id)
            .where(Voucher.status == "posted")
        )
    ).scalar_one()
    return {
        "vouchers": int(total or 0),
        "drafts": int(drafts or 0),
        "posted": int(posted or 0),
        "posted_amount": float(amount or 0),
    }
