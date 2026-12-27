from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters import tables
from server.ports.accounts import Accounts
from server.ports.codes import Purpose


async def test_accounts(accounts: Accounts): 
    account = await accounts.create() 
    assert account.id is not None 
    found = await accounts.read(id=account.id)

    assert found is not None 
    assert found.id == account.id 

    missing = await accounts.read(id=UUID("00000000-0000-0000-0000-000000000000"))
    assert missing is None

    await accounts.delete(found) 
    deleted = await accounts.read(id=account.id) 
    assert deleted is None


async def test_passwords(accounts: Accounts):
    account = await accounts.create() 
    assert not await account.passwords.verify("first")

    assert await account.passwords.update("first") is None
    assert await account.passwords.verify("first")
    assert not await account.passwords.retain("first")

    await account.passwords.update("second")
    assert not await account.passwords.verify("first")
    assert await account.passwords.verify("second")


async def test_password_candidates(accounts: Accounts):
    account = await accounts.create()
    await account.update("alice")
    await account.passwords.update("password")

    candidate = await accounts.for_password(username="alice")
    assert candidate.id == account.id
    assert await candidate.passwords.verify("password")

    for identifier in ({"username": "missing"}, {"email": "invalid@"}):
        missing = await accounts.for_password(**identifier)
        assert not await missing.passwords.verify("password")
        assert await missing.sessions.create() is None


async def test_emails(accounts: Accounts):
    account = await accounts.create()
    assert await account.emails.list() == []
    assert await account.emails.read("alice@example.com") is None

    first = await account.emails.create("alice@EXAMPLE.COM")
    assert first.address == "alice@EXAMPLE.COM"
    assert first.created_at.tzinfo is not None
    assert first.verified_at is None
    assert not first.is_verified

    second = await account.emails.create("café@example.com")
    found = await accounts.read(id=account.id)
    assert found is not None
    email = await found.emails.read("alice@example.com")
    assert email is not None
    assert email.address == first.address
    assert email.created_at == first.created_at
    assert [item.address for item in await found.emails.list()] == [first.address, second.address]

    await found.emails.delete(email)
    assert await account.emails.read(first.address) is None
    assert await account.emails.read(second.address) is not None


async def test_emails_belong_to_one_account(accounts: Accounts):
    account = await accounts.create()
    other = await accounts.create()
    email = await account.emails.create("alice@example.com")
    assert await other.emails.read(email.address) is None
    assert await other.emails.list() == []

    await other.emails.create(email.address)
    await other.emails.delete(email)
    assert await account.emails.read(email.address) is not None
    assert await other.emails.read(email.address) is not None


async def test_stale_contacts_cannot_delete_replacements(accounts: Accounts):
    account = await accounts.create()
    email = await account.emails.create("alice@example.com")
    phone = await account.phones.create("+12025550100")
    await account.emails.delete(email)
    await account.phones.delete(phone)

    await account.emails.create(email.address)
    await account.phones.create(phone.number)
    await account.emails.delete(email)
    await account.phones.delete(phone)
    assert await account.emails.read(email.address) is not None
    assert await account.phones.read(phone.number) is not None


async def test_invalid_email_address(accounts: Accounts):
    account = await accounts.create()
    with pytest.raises(ValueError):
        await account.emails.create("invalid")
    with pytest.raises(ValueError):
        await account.emails.read("invalid")
    assert await account.emails.list() == []


async def test_codes_require_explicit_purpose(accounts: Accounts):
    account = await accounts.create()
    email = await account.emails.create("alice@example.com")
    with pytest.raises(TypeError):
        await email.codes.issue()
    with pytest.raises(TypeError):
        await email.codes.issue(purpose="login")

    code = await email.codes.issue(purpose=Purpose.VERIFICATION)
    with pytest.raises(TypeError):
        await email.codes.verify(code, Purpose.VERIFICATION)
    with pytest.raises(TypeError):
        await email.codes.verify(code, purpose="verification")
    assert await email.codes.verify(code, purpose=Purpose.VERIFICATION)


async def test_email_codes(accounts: Accounts):
    account = await accounts.create()
    email = await account.emails.create("alice@example.com")
    previous = await email.codes.issue(purpose=Purpose.VERIFICATION)
    code = await email.codes.issue(purpose=Purpose.VERIFICATION)

    pending = await account.emails.read(email.address)
    assert pending is not None
    assert not await pending.codes.verify("invalid", purpose=Purpose.VERIFICATION)
    assert not await pending.codes.verify(previous, purpose=Purpose.VERIFICATION)
    assert not pending.is_verified

    assert await pending.codes.verify(code, purpose=Purpose.VERIFICATION)
    assert pending.is_verified
    assert pending.verified_at is not None
    assert pending.verified_at.tzinfo is not None
    assert not await pending.codes.verify(code, purpose=Purpose.VERIFICATION)
    with pytest.raises(ValueError):
        await email.codes.issue(purpose=Purpose.VERIFICATION)

    [saved] = await account.emails.list()
    assert saved.verified_at == pending.verified_at
    assert not await saved.codes.verify(code, purpose=Purpose.VERIFICATION)


async def test_codes_belong_to_one_email(accounts: Accounts):
    account = await accounts.create()
    other = await accounts.create()
    first = await account.emails.create("alice@example.com")
    second = await account.emails.create("work@example.com")
    owner = await other.emails.create(first.address)
    first_code = await first.codes.issue(purpose=Purpose.VERIFICATION)
    owner_code = await owner.codes.issue(purpose=Purpose.VERIFICATION)

    assert not await second.codes.verify(first_code, purpose=Purpose.VERIFICATION)
    for _ in range(5):
        assert not await first.codes.verify(owner_code, purpose=Purpose.VERIFICATION)

    assert await owner.codes.verify(owner_code, purpose=Purpose.VERIFICATION)
    assert not await first.codes.verify(first_code, purpose=Purpose.VERIFICATION)
    assert not first.is_verified
    assert not second.is_verified

    second_code = await second.codes.issue(purpose=Purpose.VERIFICATION)
    assert await second.codes.verify(second_code, purpose=Purpose.VERIFICATION)


async def test_wrong_attempts_revoke_email_code(accounts: Accounts):
    account = await accounts.create()
    email = await account.emails.create("alice@example.com")
    code = await email.codes.issue(purpose=Purpose.VERIFICATION)
    for _ in range(5):
        assert not await email.codes.verify(code + "x", purpose=Purpose.VERIFICATION)

    assert not await email.codes.verify(code, purpose=Purpose.VERIFICATION)
    assert not email.is_verified
    replacement = await email.codes.issue(purpose=Purpose.VERIFICATION)
    for _ in range(4):
        assert not await email.codes.verify(replacement + "x", purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(replacement, purpose=Purpose.VERIFICATION)


async def test_sessions(accounts: Accounts):
    account = await accounts.create()
    assert await account.sessions.list() == []

    issued = await account.sessions.create()
    assert issued is not None and issued.token is not None
    assert issued.expires_at - issued.created_at == timedelta(hours=8)
    for invalid in (str(issued.id), "z" * 64, "0" * 64):
        assert await accounts.read(session=invalid) is None
        assert await account.sessions.resume(invalid) is None

    owner = await accounts.read(session=issued.token)
    assert owner is not None and owner.id == account.id
    [unchanged] = await owner.sessions.list()
    assert unchanged.last_used_at == issued.last_used_at

    current = await owner.sessions.resume(issued.token)
    assert current is not None and current.account_id == owner.id
    assert current.id == issued.id
    assert current.token is None
    assert current.last_used_at > issued.last_used_at
    assert current.expires_at == issued.expires_at
    [listed] = await owner.sessions.list()
    assert listed.token is None
    assert listed.last_used_at == current.last_used_at

    await owner.sessions.delete(current)
    await owner.sessions.delete(current)
    assert await accounts.read(session=issued.token) is None
    assert await owner.sessions.resume(issued.token) is None
    assert await account.sessions.list() == []


async def test_session_ownership_and_password_change(accounts: Accounts):
    account = await accounts.create()
    other = await accounts.create()
    await account.passwords.update(b"first")
    first = await account.sessions.create()
    second = await account.sessions.create()
    assert first is not None and first.token is not None
    assert second is not None and second.token is not None
    assert first.token != second.token
    assert await other.sessions.list() == []
    await other.sessions.delete(first)
    assert await other.sessions.resume(first.token) is None
    assert await account.sessions.resume(first.token) is not None
    assert [item.id for item in await account.sessions.list()] == [first.id, second.id]

    await account.sessions.delete(first)
    assert await account.sessions.resume(first.token) is None
    assert await account.sessions.resume(second.token) is not None
    await account.passwords.update("second")
    assert await account.sessions.resume(second.token) is None
    assert await accounts.read(session=second.token) is None
    assert await account.sessions.list() == []


async def test_current_account_identifiers(accounts: Accounts):
    account = await accounts.create()
    await account.update("alice")
    await account.passwords.update("password")
    email = await account.emails.create("alice@EXAMPLE.COM")
    assert await accounts.read(email=email.address) is None
    code = await email.codes.issue(purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(code, purpose=Purpose.VERIFICATION)

    by_name = await accounts.read(username="alice")
    by_email = await accounts.read(email="alice@example.com")
    assert by_name is not None and by_name.id == account.id
    assert by_email is not None and by_email.id == account.id
    await account.update("alice2")
    await account.emails.delete(email)
    assert await accounts.read(username="alice") is None
    assert await accounts.read(email=email.address) is None
    current = await accounts.read(username="alice2")
    assert current is not None and current.id == account.id


async def test_account_lookup_requires_one_identifier(accounts: Accounts):
    account = await accounts.create()
    assert await accounts.read(account.id) is not None
    with pytest.raises(TypeError):
        await accounts.read()
    with pytest.raises(TypeError):
        await accounts.read(id=account.id, username="alice")
    with pytest.raises(TypeError):
        await accounts.read(username=account.id)
    with pytest.raises(TypeError):
        await accounts.read(token="unknown")
    with pytest.raises(ValueError):
        await accounts.read(email="invalid")


async def test_session_expiration(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    idle = await account.sessions.create()
    expired = await account.sessions.create()
    assert idle is not None and idle.token is not None
    assert expired is not None and expired.token is not None

    # Age the sessions independently so each timeout is tested on its own.
    now = func.statement_timestamp()
    await session.execute(
        update(tables.sessions)
        .where(tables.sessions.columns.session_id == idle.id)
        .values(
            session_created_at=now - timedelta(hours=1),
            session_last_used_at=now - timedelta(minutes=31),
        )
    )
    await session.execute(
        update(tables.sessions)
        .where(tables.sessions.columns.session_id == expired.id)
        .values(
            session_created_at=now - timedelta(hours=8, minutes=1),
            session_last_used_at=now - timedelta(minutes=2),
            session_expires_at=now - timedelta(minutes=1),
        )
    )
    assert await accounts.read(session=idle.token) is None
    assert await accounts.read(session=expired.token) is None
    assert await account.sessions.resume(idle.token) is None
    assert await account.sessions.resume(expired.token) is None
    assert await account.sessions.list() == []


async def test_disabled_account_sessions(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    await account.update("alice")
    await account.passwords.update("password")
    issued = await account.sessions.create()
    assert issued is not None and issued.token is not None

    await session.execute(
        update(tables.accounts)
        .where(tables.accounts.columns.account_id == account.id)
        .values(account_disabled_at=func.statement_timestamp())
    )
    assert await accounts.read(username="alice") is None
    candidate = await accounts.for_password(username="alice")
    assert not await candidate.passwords.verify("password")
    assert await account.sessions.create() is None
    assert await accounts.read(session=issued.token) is None
    assert await account.sessions.resume(issued.token) is None
    assert await account.sessions.list() == []


async def test_phones_and_verified_status(accounts: Accounts):
    account = await accounts.create()
    other = await accounts.create()
    await account.update("alice")
    assert not await account.is_verified()
    assert await account.phones.list() == []
    with pytest.raises(ValueError):
        await account.phones.create("555")
    with pytest.raises(ValueError):
        await account.phones.read("+1abcd")
    number = "+14155552671"
    assert await account.phones.read(number) is None
    first = await account.phones.create("+1 (415) 555-2671")
    second = await other.phones.create(number)
    assert not first.is_verified and not second.is_verified
    assert first.created_at.tzinfo is not None
    assert await accounts.read(phone=number) is None
    [saved] = await account.phones.list()
    assert saved.number == first.number
    assert (await account.phones.read(number)).number == first.number
    await account.phones.delete(second)
    assert await other.phones.read(number) is not None

    first_code = await first.codes.issue(purpose=Purpose.VERIFICATION)
    second_code = await second.codes.issue(purpose=Purpose.VERIFICATION)
    assert not await first.codes.verify(second_code, purpose=Purpose.VERIFICATION)
    assert await second.codes.verify(second_code, purpose=Purpose.VERIFICATION)
    assert not await first.codes.verify(first_code, purpose=Purpose.VERIFICATION)
    assert not await account.is_verified()
    assert await other.is_verified()
    found = await accounts.read(phone=number)
    assert found is not None and found.id == other.id
    with pytest.raises(ValueError):
        await second.codes.issue(purpose=Purpose.VERIFICATION)

    email = await other.emails.create("alice@example.com")
    verification = await email.codes.issue(purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(verification, purpose=Purpose.VERIFICATION)
    await other.phones.delete(second)
    assert await accounts.read(phone=number) is None
    assert await other.is_verified()
    await other.emails.delete(email)
    assert not await other.is_verified()
    assert not await first.codes.verify(first_code, purpose=Purpose.VERIFICATION)
    verification = await first.codes.issue(purpose=Purpose.VERIFICATION)
    assert await first.codes.verify(verification, purpose=Purpose.VERIFICATION)


async def test_providers_and_username_reuse(accounts: Accounts):
    account = await accounts.create()
    other = await accounts.create()
    await account.update("first")
    email = await account.emails.create("alice@example.com")
    phone = await account.phones.create("+12025550100")
    email_code = await email.codes.issue(purpose=Purpose.VERIFICATION)
    phone_code = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert not await email.codes.verify(phone_code, purpose=Purpose.VERIFICATION)
    assert not await phone.codes.verify(email_code, purpose=Purpose.VERIFICATION)
    assert await phone.codes.verify(phone_code, purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(email_code, purpose=Purpose.VERIFICATION)
    await account.update("second")
    await other.update("first")
    assert (await accounts.read(username="first")).id == other.id
    assert (await accounts.read(username="second")).id == account.id
    assert (await accounts.read(phone=phone.number)).id == account.id
    assert (await accounts.read(email=email.address)).id == account.id


async def test_disabled_account_rejects_phone_codes(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    phone = await account.phones.create("+12025550100")
    verification = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert await phone.codes.verify(verification, purpose=Purpose.VERIFICATION)
    login = await phone.codes.issue(purpose=Purpose.LOGIN)
    pending = await account.phones.create("+12025550101")
    code = await pending.codes.issue(purpose=Purpose.VERIFICATION)
    await session.execute(
        update(tables.accounts)
        .where(tables.accounts.columns.account_id == account.id)
        .values(account_disabled_at=func.statement_timestamp())
    )
    assert await accounts.read(phone=phone.number) is None
    assert not await phone.codes.verify(login, purpose=Purpose.LOGIN)
    assert not await pending.codes.verify(code, purpose=Purpose.VERIFICATION)
    with pytest.raises(ValueError):
        await pending.codes.issue(purpose=Purpose.VERIFICATION)
    with pytest.raises(ValueError):
        await phone.codes.issue(purpose=Purpose.LOGIN)


async def test_phone_code_expiry_and_deletion(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    phone = await account.phones.create("+12025550100")
    code = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    now = func.statement_timestamp()
    await session.execute(
        update(tables.codes)
        .where(tables.codes.columns.identifier_pk.in_(
            select(tables.identifiers.columns.identifier_pk)
            .join(tables.accounts, tables.accounts.columns.account_pk == tables.identifiers.columns.account_pk)
            .where(tables.accounts.columns.account_id == account.id)
        ))
        .values(
            code_created_at=now - timedelta(minutes=11),
            code_expires_at=now - timedelta(minutes=1),
        )
    )
    assert not await phone.codes.verify(code, purpose=Purpose.VERIFICATION)
    replacement = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    await account.phones.delete(phone)
    assert not await phone.codes.verify(replacement, purpose=Purpose.VERIFICATION)
    assert await account.phones.read(phone.number) is None
    assert not await account.is_verified()


async def test_pending_verification_finds_the_exact_contact(accounts: Accounts):
    account = await accounts.create()
    await account.emails.create("other@example.com")
    email = await account.emails.create("alice@example.com")
    code = await email.codes.issue(purpose=Purpose.VERIFICATION, binding="first")
    await account.save()

    assert await accounts.read(verification="unknown") is None
    owner = await accounts.read(verification="first")
    assert owner is not None and owner.id == account.id
    assert not await owner.is_verified()
    other = await accounts.create()
    assert not await other.verify(code, binding="first")
    assert not await email.codes.verify(code, purpose=Purpose.VERIFICATION)
    assert not await owner.verify(code, binding="other")
    assert await owner.verify(code, binding="first")
    assert await owner.is_verified()
    saved = await owner.emails.read(email.address)
    assert saved is not None and saved.is_verified
    assert await accounts.read(verification="first") is None
    assert not await owner.verify(code, binding="first")


async def test_pending_verification_cannot_consume_a_replacement(accounts: Accounts):
    account = await accounts.create()
    phone = await account.phones.create("+12025550100")
    await phone.codes.issue(purpose=Purpose.VERIFICATION, binding="first")
    owner = await accounts.read(verification="first")
    assert owner is not None

    replacement = await phone.codes.issue(purpose=Purpose.VERIFICATION, binding="second")
    assert not await owner.verify(replacement, binding="first")
    assert not await phone.codes.verify(replacement, purpose=Purpose.VERIFICATION, binding="first")
    assert await accounts.read(verification="first") is None
    assert await accounts.read(verification="second") is not None
    await account.phones.delete(phone)
    assert await accounts.read(verification="second") is None
    assert not await owner.verify(replacement, binding="second")


async def test_only_verification_codes_accept_bindings(accounts: Accounts):
    account = await accounts.create()
    phone = await account.phones.create("+12025550100")
    with pytest.raises(ValueError):
        await phone.codes.issue(purpose=Purpose.VERIFICATION, binding="")
    code = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert await phone.codes.verify(code, purpose=Purpose.VERIFICATION)
    with pytest.raises(ValueError):
        await phone.codes.issue(purpose=Purpose.LOGIN, binding="first")


async def test_username_conflict_preserves_previous_owner(accounts: Accounts, session: AsyncSession):
    first = await accounts.create()
    other = await accounts.create()
    await first.update("alice")
    await other.update("bob")

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await other.update("alice")

    assert (await accounts.read(username="alice")).id == first.id
    assert (await accounts.read(username="bob")).id == other.id


async def test_username_rejects_stale_writes_and_codes(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    await account.update("alice")
    current = tables.login_identifiers_view
    query = (
        select(current.columns.account_pk, current.columns.identifier_pk)
        .where(current.columns.account_id == account.id)
        .where(current.columns.provider_name == "username")
    )
    row = (await session.execute(query)).one()
    with pytest.raises(DBAPIError, match="Stale username version"):
        async with session.begin_nested():
            await session.execute(
                select(tables.schema_functions.append_username_function(row.account_pk, 0, b"x" * 32))
            )

    command = select(
        tables.schema_functions.issue_code_function(
            row.account_pk, row.identifier_pk, "username", "verification", uuid4(), b"x" * 32, None
        )
    )
    assert await session.scalar(command) is False
    assert (await accounts.read(username="alice")).id == account.id
    assert not await account.is_verified()
