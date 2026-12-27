from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.finance.models import (
    Account,
    AccountSet,
    AccountingPeriod,
    CashAccount,
    CashTransaction,
    Voucher,
    VoucherLine,
    VoucherSequence,
)
from app.modules.finance.schemas import (
    AccountCreate,
    AccountSetCreate,
    AccountSetUpdate,
    AccountUpdate,
    CashAccountCreate,
    CashAccountUpdate,
    CashTransactionCreate,
    PeriodAction,
    VoucherCreate,
    VoucherLineCreate,
    VoucherReview,
)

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


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("validation_error", "日期格式必须为有效的 YYYY-MM-DD", 422) from exc


async def seed_defaults(db: AsyncSession) -> None:
    exists = (await db.execute(select(func.count(Account.id)))).scalar_one()
    if not exists:
        for code, name, category, direction in DEFAULT_ACCOUNTS:
            db.add(Account(code=code, name=name, category=category, direction=direction))
        await db.flush()
    for code, name in (("1001", "库存现金"), ("1002", "银行存款")):
        account = (await db.execute(select(Account).where(Account.code == code))).scalar_one_or_none()
        if account is not None:
            cash = (await db.execute(select(CashAccount).where(CashAccount.account_id == account.id))).scalar_one_or_none()
            if cash is None:
                db.add(CashAccount(name=name, account_id=account.id, opening_balance=0))
    current_id = await _current_set_id(db)
    if current_id:
        await _claim_legacy_vouchers(db, current_id)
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


async def _current_set_id(db: AsyncSession) -> str | None:
    account_set = await current_account_set(db)
    return account_set.id if account_set else None


def _scope_vouchers(stmt, account_set_id: str | None):
    if account_set_id:
        return stmt.where(Voucher.account_set_id == account_set_id)
    return stmt.where(Voucher.account_set_id.is_(None))


async def _claim_legacy_vouchers(db: AsyncSession, account_set_id: str) -> None:
    await db.execute(Voucher.__table__.update().where(Voucher.account_set_id.is_(None)).values(account_set_id=account_set_id))


async def list_account_sets(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "finance.settings")
    from app.core.settings_store import get_value

    current = await get_value(db, "finance", {})
    rows = (await db.execute(select(AccountSet).order_by(AccountSet.created_at))).scalars().all()
    return {"items": [_account_set_out(item, current.get("current_account_set_id")) for item in rows]}


async def create_account_set(db: AsyncSession, actor: Actor, payload: AccountSetCreate, activate: bool = True) -> dict:
    _require(actor, "finance.settings", "edit")
    code = payload.code.strip().upper()
    exists = (await db.execute(select(AccountSet).where(AccountSet.code == code))).scalar_one_or_none()
    if exists is not None:
        raise AppError("account_set_exists", "账套编码已存在", 409)
    account_set = AccountSet(
        name=payload.name.strip(), code=code, currency=payload.currency.upper(),
        fiscal_year_start_month=payload.fiscal_year_start_month,
        voucher_prefix=payload.voucher_prefix.strip() or "记",
    )
    db.add(account_set)
    await db.flush()
    await seed_defaults(db)
    if activate:
        from app.core.settings_store import update_dict

        await _claim_legacy_vouchers(db, account_set.id)
        await update_dict(db, "finance", {"current_account_set_id": account_set.id, "currency": account_set.currency})
    await db.commit()
    await db.refresh(account_set)
    return _account_set_out(account_set, account_set.id if activate else None)


async def update_account_set(db: AsyncSession, actor: Actor, account_set_id: str, payload: AccountSetUpdate) -> dict:
    _require(actor, "finance.settings", "edit")
    account_set = await db.get(AccountSet, account_set_id)
    if account_set is None:
        raise AppError("not_found", "账套不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    current_id = await _current_set_id(db)
    if data.get("is_active") is False and account_set_id == current_id:
        raise AppError("current_account_set", "当前账套不能停用，请先切换到其他账套", 409)
    has_vouchers = (await db.execute(select(Voucher.id).where(Voucher.account_set_id == account_set_id).limit(1))).first() is not None
    if has_vouchers and ({"currency", "fiscal_year_start_month"} & set(data)):
        raise AppError("account_set_has_vouchers", "已有凭证的账套不能修改币种或会计年度起始月", 409)
    before = {"name": account_set.name, "currency": account_set.currency, "is_active": account_set.is_active}
    for field, value in data.items():
        setattr(account_set, field, value.upper() if field == "currency" and isinstance(value, str) else value.strip() if field in ("name", "voucher_prefix") and isinstance(value, str) else value)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.account_set.update", "finance_account_set", account_set.id, account_set.code, before=before, after={"name": account_set.name, "currency": account_set.currency, "is_active": account_set.is_active, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(account_set)
    return _account_set_out(account_set, current_id)


async def activate_account_set(db: AsyncSession, actor: Actor, account_set_id: str) -> dict:
    _require(actor, "finance.settings", "edit")
    account_set = await db.get(AccountSet, account_set_id)
    if account_set is None:
        raise AppError("not_found", "账套不存在", 404)
    if not account_set.is_active:
        raise AppError("account_set_inactive", "已停用账套不能切换为当前账套，请先启用", 409)
    from app.core.settings_store import update_dict

    await _claim_legacy_vouchers(db, account_set.id)
    await update_dict(db, "finance", {"current_account_set_id": account_set.id, "currency": account_set.currency})
    await db.commit()
    return _account_set_out(account_set, account_set.id)


def _account_out(a: Account) -> dict:
    return {"id": a.id, "code": a.code, "name": a.name, "category": a.category, "direction": a.direction, "is_active": a.is_active}


def _voucher_out(v: Voucher, lines: list[VoucherLine], accounts: dict[str, Account]) -> dict:
    total_debit = sum((Decimal(l.debit) for l in lines), Decimal("0"))
    total_credit = sum((Decimal(l.credit) for l in lines), Decimal("0"))
    return {
        "id": v.id, "account_set_id": v.account_set_id, "voucher_no": v.voucher_no,
        "voucher_date": v.voucher_date, "summary": v.summary, "status": v.status,
        "source_type": v.source_type, "source_id": v.source_id,
        "created_by": v.created_by, "created_at": v.created_at.isoformat() if v.created_at else None,
        "reviewed_by": v.reviewed_by, "reviewed_at": v.reviewed_at.isoformat() if v.reviewed_at else None,
        "review_comment": v.review_comment, "posted_by": v.posted_by,
        "posted_at": v.posted_at.isoformat() if v.posted_at else None,
        "total_debit": float(total_debit), "total_credit": float(total_credit),
        "lines": [{
            "id": l.id, "line_no": l.line_no, "account_id": l.account_id,
            "account_code": accounts[l.account_id].code if l.account_id in accounts else "",
            "account_name": accounts[l.account_id].name if l.account_id in accounts else "",
            "summary": l.summary, "debit": float(l.debit or 0), "credit": float(l.credit or 0),
        } for l in lines],
    }


async def list_accounts(db: AsyncSession, actor: Actor, include_inactive: bool = False) -> dict:
    _require(actor, "finance.vouchers")
    stmt = select(Account).order_by(Account.code)
    if not include_inactive:
        stmt = stmt.where(Account.is_active.is_(True))
    rows = (await db.execute(stmt)).scalars().all()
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
    account = Account(code=payload.code.strip(), name=payload.name.strip(), category=payload.category, direction=payload.direction)
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return _account_out(account)


async def update_account(db: AsyncSession, actor: Actor, account_id: str, payload: AccountUpdate) -> dict:
    _require(actor, "finance.settings", "edit")
    account = await db.get(Account, account_id)
    if account is None:
        raise AppError("not_found", "会计科目不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    if data.get("category") not in (None, "asset", "liability", "equity", "income", "expense"):
        raise AppError("validation_error", "无效的科目类别", 422)
    if data.get("direction") not in (None, "debit", "credit"):
        raise AppError("validation_error", "无效的余额方向", 422)
    used = (await db.execute(select(VoucherLine.id).where(VoucherLine.account_id == account_id).limit(1))).first() is not None
    if used and ({"code", "category", "direction"} & set(data)):
        raise AppError("account_has_vouchers", "已被凭证使用的科目只能修改名称或停用，不能改编码、类别和余额方向", 409)
    if "code" in data:
        duplicate = (await db.execute(select(Account).where(Account.code == data["code"], Account.id != account_id))).scalar_one_or_none()
        if duplicate:
            raise AppError("account_exists", "科目编码已存在", 409)
    before = {"code": account.code, "name": account.name, "is_active": account.is_active}
    for field, value in data.items():
        setattr(account, field, value.strip() if field in ("code", "name") and isinstance(value, str) else value)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.account.update", "finance_account", account.id, account.code, before=before, after={"code": account.code, "name": account.name, "is_active": account.is_active, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(account)
    return _account_out(account)


async def _load_voucher(db: AsyncSession, voucher_id: str) -> tuple[Voucher, list[VoucherLine], dict[str, Account]]:
    voucher = await db.get(Voucher, voucher_id)
    if voucher is None:
        raise AppError("not_found", "凭证不存在", 404)
    current_id = await _current_set_id(db)
    if voucher.account_set_id != current_id:
        raise AppError("not_found", "凭证不存在或不属于当前账套", 404)
    lines = (await db.execute(select(VoucherLine).where(VoucherLine.voucher_id == voucher.id).order_by(VoucherLine.line_no))).scalars().all()
    account_ids = {line.account_id for line in lines}
    accounts: dict[str, Account] = {}
    if account_ids:
        rows = (await db.execute(select(Account).where(Account.id.in_(account_ids)))).scalars().all()
        accounts = {a.id: a for a in rows}
    return voucher, list(lines), accounts


async def list_vouchers(db: AsyncSession, actor: Actor, *, status: str = "", start: str = "", end: str = "") -> dict:
    _require(actor, "finance.vouchers")
    stmt = _scope_vouchers(select(Voucher), await _current_set_id(db))
    if status:
        stmt = stmt.where(Voucher.status == status)
    if start:
        stmt = stmt.where(Voucher.voucher_date >= _date(start).isoformat())
    if end:
        stmt = stmt.where(Voucher.voucher_date <= _date(end).isoformat())
    rows = (await db.execute(stmt.order_by(Voucher.voucher_date.desc(), Voucher.created_at.desc()).limit(200))).scalars().all()
    ids = [v.id for v in rows]
    lines_by_voucher: dict[str, list[VoucherLine]] = {}
    account_ids: set[str] = set()
    if ids:
        lines = (await db.execute(select(VoucherLine).where(VoucherLine.voucher_id.in_(ids)).order_by(VoucherLine.line_no))).scalars().all()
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


def _resolve_lines(accounts: list[Account], lines: list[VoucherLineCreate]) -> list[tuple[Account, VoucherLineCreate, Decimal, Decimal]]:
    by_id = {a.id: a for a in accounts if a.is_active}
    by_code = {a.code: a for a in accounts if a.is_active}
    resolved = []
    for line in lines:
        account = by_id.get(line.account_id or "") or by_code.get(line.account_code or "")
        if account is None:
            raise AppError("account_not_found", "科目不存在或已停用", 404, {"account": line.account_id or line.account_code})
        debit, credit = _money(line.debit), _money(line.credit)
        if debit < 0 or credit < 0:
            raise AppError("validation_error", "借贷金额不能为负", 422)
        if debit > 0 and credit > 0:
            raise AppError("validation_error", "单行不能同时有借方和贷方金额", 422)
        if debit == 0 and credit == 0:
            raise AppError("validation_error", "单行金额不能为 0", 422)
        resolved.append((account, line, debit, credit))
    if sum((item[2] for item in resolved), Decimal("0")) != sum((item[3] for item in resolved), Decimal("0")):
        raise AppError("unbalanced_voucher", "借贷不平衡，请检查分录金额", 422)
    return resolved


async def _ensure_period_open(db: AsyncSession, voucher_date: str) -> None:
    parsed = _date(voucher_date)
    period = (await db.execute(select(AccountingPeriod).where(
        AccountingPeriod.account_set_id == await _current_set_id(db),
        AccountingPeriod.year == parsed.year,
        AccountingPeriod.month == parsed.month,
    ))).scalar_one_or_none()
    if period is not None and period.status == "closed":
        raise AppError("period_closed", f"{parsed.year} 年 {parsed.month} 月已结账，不能新增或变更凭证", 409)


async def _next_voucher_no(db: AsyncSession, account_set: AccountSet | None, voucher_date: str) -> str:
    period_key = _date(voucher_date).strftime("%Y%m")
    account_set_id = account_set.id if account_set else None
    prefix = account_set.voucher_prefix if account_set else "记"
    existing_numbers = []
    for (voucher_no,) in (await db.execute(select(Voucher.voucher_no).where(Voucher.voucher_no.like(f"{prefix}-{period_key}-%")))).all():
        try:
            existing_numbers.append(int(voucher_no.rsplit("-", 1)[1]))
        except (ValueError, IndexError):
            continue
    next_available = max(existing_numbers, default=0) + 1
    sequence = (await db.execute(select(VoucherSequence).where(
        VoucherSequence.account_set_id == account_set_id,
        VoucherSequence.period_key == period_key,
    ).with_for_update())).scalar_one_or_none()
    if sequence is None:
        sequence = VoucherSequence(account_set_id=account_set_id, period_key=period_key, next_number=next_available + 1)
        db.add(sequence)
        number = next_available
    else:
        number = max(sequence.next_number, next_available)
        sequence.next_number = number + 1
    return f"{prefix}-{period_key}-{number:04d}"


async def _create_voucher(
    db: AsyncSession,
    actor: Actor,
    payload: VoucherCreate,
    *,
    status: str = "draft",
    source_type: str = "manual",
    source_id: str | None = None,
) -> Voucher:
    _date(payload.voucher_date)
    await _ensure_period_open(db, payload.voucher_date)
    accounts = (await db.execute(select(Account))).scalars().all()
    resolved = _resolve_lines(accounts, payload.lines)
    account_set = await current_account_set(db)
    voucher = Voucher(
        account_set_id=account_set.id if account_set else None,
        voucher_no=await _next_voucher_no(db, account_set, payload.voucher_date),
        voucher_date=payload.voucher_date,
        summary=payload.summary.strip(),
        status="pending_review" if payload.submit else status,
        source_type=source_type,
        source_id=source_id,
        created_by=actor.user_id,
    )
    db.add(voucher)
    await db.flush()
    for idx, (account, line, debit, credit) in enumerate(resolved, start=1):
        db.add(VoucherLine(voucher_id=voucher.id, line_no=idx, account_id=account.id, summary=line.summary, debit=debit, credit=credit))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.voucher.create", "finance_voucher", voucher.id, voucher.voucher_no, after={"status": voucher.status, "source_type": source_type, "source_id": source_id, "date": voucher.voucher_date})
    return voucher


async def create_voucher(db: AsyncSession, actor: Actor, payload: VoucherCreate) -> dict:
    _require(actor, "finance.vouchers", "edit")
    voucher = await _create_voucher(db, actor, payload, status="pending_review" if payload.submit else "draft")
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def create_business_voucher(db: AsyncSession, actor: Actor, payload: VoucherCreate, source_type: str, source_id: str) -> Voucher:
    """供合同、发票、收款等已通过各自权限校验的业务模块同事务调用。"""
    return await _create_voucher(db, actor, payload, status="pending_review", source_type=source_type, source_id=source_id)


async def update_voucher(db: AsyncSession, actor: Actor, voucher_id: str, payload: VoucherCreate) -> dict:
    _require(actor, "finance.vouchers", "edit")
    voucher, lines, _ = await _load_voucher(db, voucher_id)
    if voucher.source_type != "manual":
        raise AppError("source_voucher", "业务生成凭证请从来源单据调整", 400)
    if voucher.status not in ("draft", "rejected"):
        raise AppError("voucher_not_editable", "只有草稿或已驳回凭证可以修改", 400)
    if voucher.created_by != actor.user_id and not actor.can("finance.vouchers", "owner"):
        raise AppError("forbidden", "只能修改本人创建的凭证", 403)
    await _ensure_period_open(db, payload.voucher_date)
    resolved = _resolve_lines((await db.execute(select(Account))).scalars().all(), payload.lines)
    before = {"date": voucher.voucher_date, "summary": voucher.summary, "status": voucher.status}
    for line in lines:
        await db.delete(line)
    voucher.voucher_date = payload.voucher_date
    voucher.summary = payload.summary.strip()
    voucher.status = "pending_review" if payload.submit else "draft"
    voucher.reviewed_by = voucher.reviewed_at = None
    voucher.review_comment = ""
    for idx, (account, line, debit, credit) in enumerate(resolved, start=1):
        db.add(VoucherLine(voucher_id=voucher.id, line_no=idx, account_id=account.id, summary=line.summary, debit=debit, credit=credit))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.voucher.update", "finance_voucher", voucher.id, voucher.voucher_no, before=before, after={"date": voucher.voucher_date, "summary": voucher.summary, "status": voucher.status})
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def submit_voucher(db: AsyncSession, actor: Actor, voucher_id: str) -> dict:
    _require(actor, "finance.vouchers", "edit")
    voucher, _lines, _ = await _load_voucher(db, voucher_id)
    if voucher.status not in ("draft", "rejected"):
        raise AppError("voucher_not_submittable", "当前状态不能提交审核", 400)
    if voucher.created_by != actor.user_id and not actor.can("finance.vouchers", "owner"):
        raise AppError("forbidden", "只能提交本人创建的凭证", 403)
    await _ensure_period_open(db, voucher.voucher_date)
    before = voucher.status
    voucher.status = "pending_review"
    voucher.review_comment = ""
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.voucher.submit", "finance_voucher", voucher.id, voucher.voucher_no, before={"status": before}, after={"status": voucher.status})
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def review_voucher(db: AsyncSession, actor: Actor, voucher_id: str, payload: VoucherReview) -> dict:
    _require(actor, "finance.review", "edit")
    voucher, _lines, _ = await _load_voucher(db, voucher_id)
    if voucher.status != "pending_review":
        raise AppError("voucher_not_pending", "只有待审核凭证可以审核", 400)
    if voucher.created_by == actor.user_id:
        raise AppError("separation_of_duties", "制单与审核必须分离，不能审核本人凭证", 409)
    if not payload.approve and not payload.comment.strip():
        raise AppError("review_comment_required", "驳回凭证必须填写原因", 422)
    await _ensure_period_open(db, voucher.voucher_date)
    voucher.status = "reviewed" if payload.approve else "rejected"
    voucher.reviewed_by = actor.user_id
    voucher.reviewed_at = utcnow()
    voucher.review_comment = payload.comment.strip()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.voucher.review", "finance_voucher", voucher.id, voucher.voucher_no, after={"status": voucher.status, "comment": voucher.review_comment})
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def post_voucher(db: AsyncSession, actor: Actor, voucher_id: str) -> dict:
    _require(actor, "finance.post", "edit")
    voucher, lines, _ = await _load_voucher(db, voucher_id)
    if voucher.status != "reviewed":
        raise AppError("voucher_not_reviewed", "只有已审核凭证可以过账", 400)
    if voucher.created_by == actor.user_id:
        raise AppError("separation_of_duties", "制单与过账必须分离，不能过账本人凭证", 409)
    if sum((Decimal(line.debit) for line in lines), Decimal("0")) != sum((Decimal(line.credit) for line in lines), Decimal("0")):
        raise AppError("unbalanced_voucher", "借贷不平衡，不能过账", 422)
    await _ensure_period_open(db, voucher.voucher_date)
    voucher.status = "posted"
    voucher.posted_by = actor.user_id
    voucher.posted_at = utcnow()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.voucher.post", "finance_voucher", voucher.id, voucher.voucher_no, after={"status": "posted", "posted_by": actor.user_id})
    await db.commit()
    return await get_voucher(db, actor, voucher.id)


async def delete_voucher(db: AsyncSession, actor: Actor, voucher_id: str) -> dict:
    _require(actor, "finance.vouchers", "edit")
    voucher, lines, _ = await _load_voucher(db, voucher_id)
    if voucher.source_type != "manual":
        raise AppError("source_voucher", "业务生成凭证不能从凭证列表删除", 400)
    if voucher.status not in ("draft", "rejected"):
        raise AppError("voucher_not_deletable", "只有草稿或已驳回凭证可以删除", 400)
    if voucher.created_by != actor.user_id and not actor.can("finance.vouchers", "owner"):
        raise AppError("forbidden", "只能删除本人创建的凭证", 403)
    for line in lines:
        await db.delete(line)
    await db.delete(voucher)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.voucher.delete", "finance_voucher", voucher.id, voucher.voucher_no, before={"status": voucher.status, "date": voucher.voucher_date})
    await db.commit()
    return {"deleted": True}


async def trial_balance(db: AsyncSession, actor: Actor, *, start: str = "", end: str = "") -> dict:
    _require(actor, "finance.reports")
    stmt = (
        select(Account.code, Account.name, Account.direction, func.coalesce(func.sum(VoucherLine.debit), 0), func.coalesce(func.sum(VoucherLine.credit), 0))
        .join(VoucherLine, VoucherLine.account_id == Account.id)
        .join(Voucher, Voucher.id == VoucherLine.voucher_id)
        .where(Voucher.status == "posted")
        .group_by(Account.code, Account.name, Account.direction)
        .order_by(Account.code)
    )
    stmt = _scope_vouchers(stmt, await _current_set_id(db))
    if start:
        stmt = stmt.where(Voucher.voucher_date >= _date(start).isoformat())
    if end:
        stmt = stmt.where(Voucher.voucher_date <= _date(end).isoformat())
    rows = (await db.execute(stmt)).all()
    items = []
    total_debit = total_credit = Decimal("0")
    for code, name, direction, debit, credit in rows:
        debit, credit = Decimal(str(debit or 0)), Decimal(str(credit or 0))
        total_debit += debit
        total_credit += credit
        balance = debit - credit if direction == "debit" else credit - debit
        items.append({"code": code, "name": name, "direction": direction, "debit": float(debit), "credit": float(credit), "balance": float(balance)})
    return {"items": items, "total_debit": float(total_debit), "total_credit": float(total_credit)}


async def finance_stats(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "finance.vouchers")
    current_id = await _current_set_id(db)
    total = (await db.execute(_scope_vouchers(select(func.count(Voucher.id)), current_id))).scalar_one()
    drafts = (await db.execute(_scope_vouchers(select(func.count(Voucher.id)), current_id).where(Voucher.status.in_(["draft", "rejected"])))).scalar_one()
    pending = (await db.execute(_scope_vouchers(select(func.count(Voucher.id)), current_id).where(Voucher.status == "pending_review"))).scalar_one()
    posted = (await db.execute(_scope_vouchers(select(func.count(Voucher.id)), current_id).where(Voucher.status == "posted"))).scalar_one()
    amount = (await db.execute(_scope_vouchers(select(func.coalesce(func.sum(VoucherLine.debit), 0)).join(Voucher, Voucher.id == VoucherLine.voucher_id), current_id).where(Voucher.status == "posted"))).scalar_one()
    return {"vouchers": int(total or 0), "drafts": int(drafts or 0), "pending_review": int(pending or 0), "posted": int(posted or 0), "posted_amount": float(amount or 0)}


async def list_periods(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "finance.reports")
    rows = (await db.execute(select(AccountingPeriod).where(AccountingPeriod.account_set_id == await _current_set_id(db)).order_by(AccountingPeriod.year.desc(), AccountingPeriod.month.desc()))).scalars().all()
    return {"items": [{"id": row.id, "year": row.year, "month": row.month, "status": row.status, "closed_by": row.closed_by, "closed_at": row.closed_at.isoformat() if row.closed_at else None, "reopen_reason": row.reopen_reason} for row in rows]}


async def close_period(db: AsyncSession, actor: Actor, payload: PeriodAction) -> dict:
    _require(actor, "finance.period", "edit")
    current_id = await _current_set_id(db)
    period = (await db.execute(select(AccountingPeriod).where(AccountingPeriod.account_set_id == current_id, AccountingPeriod.year == payload.year, AccountingPeriod.month == payload.month).with_for_update())).scalar_one_or_none()
    if period is not None and period.status == "closed":
        raise AppError("period_closed", "该期间已经结账", 409)
    prefix = f"{payload.year}-{payload.month:02d}-"
    pending = (await db.execute(_scope_vouchers(select(func.count(Voucher.id)), current_id).where(
        Voucher.voucher_date.like(f"{prefix}%"),
        Voucher.status != "posted",
        or_(Voucher.status != "rejected", Voucher.source_type == "manual"),
    ))).scalar_one()
    if pending:
        raise AppError("period_has_unposted", f"本期仍有 {pending} 张未过账或已驳回凭证，不能结账", 409)
    if period is None:
        period = AccountingPeriod(account_set_id=current_id, year=payload.year, month=payload.month)
        db.add(period)
    period.status = "closed"
    period.closed_by = actor.user_id
    period.closed_at = utcnow()
    period.reopen_reason = ""
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.period.close", "finance_period", period.id, f"{payload.year}-{payload.month:02d}", after={"status": "closed"})
    await db.commit()
    return {"year": payload.year, "month": payload.month, "status": "closed"}


async def reopen_period(db: AsyncSession, actor: Actor, payload: PeriodAction) -> dict:
    _require(actor, "finance.period", "owner")
    if len(payload.reason.strip()) < 5:
        raise AppError("reason_required", "重新打开期间必须填写至少 5 个字符的原因", 422)
    current_id = await _current_set_id(db)
    period = (await db.execute(select(AccountingPeriod).where(AccountingPeriod.account_set_id == current_id, AccountingPeriod.year == payload.year, AccountingPeriod.month == payload.month).with_for_update())).scalar_one_or_none()
    if period is None or period.status != "closed":
        raise AppError("period_not_closed", "该期间未结账", 400)
    period.status = "open"
    period.reopen_reason = payload.reason.strip()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.period.reopen", "finance_period", period.id, f"{payload.year}-{payload.month:02d}", before={"status": "closed"}, after={"status": "open", "reason": period.reopen_reason})
    await db.commit()
    return {"year": payload.year, "month": payload.month, "status": "open"}


def _cash_transaction_out(row: CashTransaction) -> dict:
    return {
        "id": row.id, "cash_account_id": row.cash_account_id, "voucher_id": row.voucher_id,
        "source_type": row.source_type, "source_id": row.source_id, "direction": row.direction,
        "amount": float(row.amount), "business_date": row.business_date, "summary": row.summary,
        "counterparty": row.counterparty, "reference_no": row.reference_no, "status": row.status,
        "created_by": row.created_by, "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def list_cash_accounts(db: AsyncSession, actor: Actor, include_inactive: bool = False) -> dict:
    _require(actor, "finance.cash")
    stmt = select(CashAccount).order_by(CashAccount.name)
    if not include_inactive:
        stmt = stmt.where(CashAccount.is_active.is_(True))
    rows = (await db.execute(stmt)).scalars().all()
    current_id = await _current_set_id(db)
    items = []
    for row in rows:
        transactions = (await db.execute(select(CashTransaction).where(CashTransaction.cash_account_id == row.id, CashTransaction.status == "confirmed"))).scalars().all()
        movement = sum((_money(t.amount) if t.direction == "in" else -_money(t.amount) for t in transactions), Decimal("0"))
        gl = (await db.execute(
            _scope_vouchers(select(func.coalesce(func.sum(VoucherLine.debit), 0), func.coalesce(func.sum(VoucherLine.credit), 0)).join(Voucher, Voucher.id == VoucherLine.voucher_id), current_id)
            .where(VoucherLine.account_id == row.account_id, Voucher.status == "posted")
        )).one()
        gl_movement = Decimal(str(gl[0] or 0)) - Decimal(str(gl[1] or 0))
        opening = _money(row.opening_balance)
        book_balance = opening + movement
        gl_balance = opening + gl_movement
        items.append({
            "id": row.id, "name": row.name, "account_id": row.account_id, "currency": row.currency,
            "opening_balance": float(opening), "book_balance": float(book_balance),
            "gl_balance": float(gl_balance), "difference": float(book_balance - gl_balance),
            "is_active": row.is_active,
        })
    return {"items": items}


async def create_cash_account(db: AsyncSession, actor: Actor, payload: CashAccountCreate) -> dict:
    _require(actor, "finance.cash", "owner")
    account = await db.get(Account, payload.account_id)
    if account is None or not account.is_active:
        raise AppError("account_not_found", "现金或银行科目不存在", 404)
    if (await db.execute(select(CashAccount).where(CashAccount.account_id == account.id))).scalar_one_or_none():
        raise AppError("cash_account_exists", "该科目已绑定资金账户", 409)
    row = CashAccount(name=payload.name.strip(), account_id=account.id, currency=payload.currency.upper(), opening_balance=_money(payload.opening_balance))
    db.add(row)
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.cash_account.create", "finance_cash_account", row.id, row.name, after={"opening_balance": float(row.opening_balance), "account_id": account.id})
    await db.commit()
    return {"id": row.id, "name": row.name, "account_id": row.account_id}


async def update_cash_account(db: AsyncSession, actor: Actor, cash_account_id: str, payload: CashAccountUpdate) -> dict:
    _require(actor, "finance.cash", "owner")
    row = await db.get(CashAccount, cash_account_id)
    if row is None:
        raise AppError("not_found", "资金账户不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    from app.modules.sales.models import SalesReceipt

    used = (await db.execute(select(CashTransaction.id).where(CashTransaction.cash_account_id == cash_account_id).limit(1))).first() is not None
    used = used or (await db.execute(select(SalesReceipt.id).where(SalesReceipt.cash_account_id == cash_account_id).limit(1))).first() is not None
    if used and ({"account_id", "currency", "opening_balance"} & set(data)):
        raise AppError("cash_account_has_transactions", "已有资金流水或收款的账户只能修改名称或停用，不能改关联科目、币种和期初余额", 409)
    if "account_id" in data:
        account = await db.get(Account, data["account_id"])
        if account is None or not account.is_active:
            raise AppError("account_not_found", "现金或银行科目不存在", 404)
        duplicate = (await db.execute(select(CashAccount).where(CashAccount.account_id == account.id, CashAccount.id != cash_account_id))).scalar_one_or_none()
        if duplicate:
            raise AppError("cash_account_exists", "该科目已绑定资金账户", 409)
    before = {"name": row.name, "is_active": row.is_active}
    for field, value in data.items():
        setattr(row, field, _money(value) if field == "opening_balance" else value.upper() if field == "currency" and isinstance(value, str) else value.strip() if field == "name" and isinstance(value, str) else value)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.cash_account.update", "finance_cash_account", row.id, row.name, before=before, after={"name": row.name, "is_active": row.is_active, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(row)
    return {"id": row.id, "name": row.name, "account_id": row.account_id, "currency": row.currency, "opening_balance": float(row.opening_balance), "is_active": row.is_active}


async def _record_cash(
    db: AsyncSession,
    actor: Actor,
    payload: CashTransactionCreate,
    *,
    source_type: str = "manual",
    source_id: str | None = None,
) -> CashTransaction:
    cash_account = await db.get(CashAccount, payload.cash_account_id)
    if cash_account is None or not cash_account.is_active:
        raise AppError("cash_account_not_found", "资金账户不存在或已停用", 404)
    offset = await db.get(Account, payload.offset_account_id)
    if offset is None or not offset.is_active or offset.id == cash_account.account_id:
        raise AppError("account_not_found", "对方科目不存在或不能与资金科目相同", 404)
    if payload.direction not in ("in", "out"):
        raise AppError("validation_error", "资金方向必须为 in 或 out", 422)
    amount = _money(payload.amount)
    if amount <= 0:
        raise AppError("validation_error", "收付款金额必须大于 0", 422)
    source_id = source_id or uuid4().hex
    if payload.direction == "in":
        lines = [
            VoucherLineCreate(account_id=cash_account.account_id, summary=payload.summary, debit=float(amount)),
            VoucherLineCreate(account_id=offset.id, summary=payload.summary, credit=float(amount)),
        ]
    else:
        lines = [
            VoucherLineCreate(account_id=offset.id, summary=payload.summary, debit=float(amount)),
            VoucherLineCreate(account_id=cash_account.account_id, summary=payload.summary, credit=float(amount)),
        ]
    voucher = await _create_voucher(
        db, actor,
        VoucherCreate(voucher_date=payload.business_date, summary=payload.summary, lines=lines, submit=True),
        status="pending_review", source_type=source_type, source_id=source_id,
    )
    row = CashTransaction(
        cash_account_id=cash_account.id, voucher_id=voucher.id, source_type=source_type, source_id=source_id,
        direction=payload.direction, amount=amount, business_date=payload.business_date,
        summary=payload.summary.strip(), counterparty=payload.counterparty.strip(), reference_no=payload.reference_no.strip(),
        created_by=actor.user_id,
    )
    db.add(row)
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "finance.cash.confirm", "finance_cash_transaction", row.id, row.summary, after={"direction": row.direction, "amount": float(amount), "voucher_id": voucher.id, "source_type": source_type})
    return row


async def create_cash_transaction(db: AsyncSession, actor: Actor, payload: CashTransactionCreate) -> dict:
    _require(actor, "finance.cash", "edit")
    row = await _record_cash(db, actor, payload)
    await db.commit()
    return _cash_transaction_out(row)


async def record_business_cash(db: AsyncSession, actor: Actor, payload: CashTransactionCreate, source_type: str, source_id: str) -> CashTransaction:
    return await _record_cash(db, actor, payload, source_type=source_type, source_id=source_id)


async def list_cash_transactions(db: AsyncSession, actor: Actor, *, cash_account_id: str = "", start: str = "", end: str = "") -> dict:
    _require(actor, "finance.cash")
    stmt = select(CashTransaction)
    if cash_account_id:
        stmt = stmt.where(CashTransaction.cash_account_id == cash_account_id)
    if start:
        stmt = stmt.where(CashTransaction.business_date >= _date(start).isoformat())
    if end:
        stmt = stmt.where(CashTransaction.business_date <= _date(end).isoformat())
    rows = (await db.execute(stmt.order_by(CashTransaction.business_date.desc(), CashTransaction.created_at.desc()).limit(500))).scalars().all()
    return {"items": [_cash_transaction_out(row) for row in rows]}
