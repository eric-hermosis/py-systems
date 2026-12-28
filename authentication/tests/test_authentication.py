import pytest

from server.ports.accounts import Accounts
from server.ports.codes import Purpose
from server.services.authentication import Authentication


async def test_login_and_logout(accounts: Accounts):
    authentication = Authentication(accounts)
    account = await accounts.create()
    await account.update("alice")
    await account.passwords.update("password")
    await account.save()

    issued = await authentication.login(username="alice", password="password")
    assert issued is not None and issued.token is not None
    resumed = await authentication.resume(issued.token)
    assert resumed is not None
    owner, current = resumed
    assert owner.id == account.id
    assert current.account_id == account.id
    assert current.id == issued.id
    assert current.token is None

    await authentication.logout(current)
    await authentication.logout(issued)
    assert await authentication.resume(issued.token) is None
    assert await account.sessions.list() == []


async def test_login_requires_current_credentials(accounts: Accounts):
    authentication = Authentication(accounts)
    account = await accounts.create()
    await account.update("alice")
    assert await authentication.login(username="alice", password="missing") is None
    await account.passwords.update("password")
    assert await authentication.login(username="unknown", password="password") is None
    assert await authentication.login(email="invalid@", password="password") is None
    assert await authentication.login(username="alice", password="wrong") is None
    await account.update("alice2")
    assert await authentication.login(username="alice", password="password") is None
    assert await account.sessions.list() == []


async def test_login_by_verified_email(accounts: Accounts):
    authentication = Authentication(accounts)
    account = await accounts.create()
    await account.passwords.update(b"password")
    email = await account.emails.create("alice@EXAMPLE.COM")
    assert await authentication.login(email=email.address, password=b"password") is None
    assert await account.sessions.list() == []

    code = await email.codes.issue(purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(code, purpose=Purpose.VERIFICATION)
    issued = await authentication.login(email="alice@example.com", password=b"password")
    assert issued is not None and issued.token is not None
    await account.passwords.update("new")
    assert await authentication.resume(issued.token) is None
    assert await authentication.login(email=email.address, password="password") is None


async def test_login_uses_the_keyword_to_choose_the_account(accounts: Accounts):
    authentication = Authentication(accounts)
    identifier = "alice@example.com"
    first = await accounts.create()
    await first.update(identifier)
    await first.passwords.update("password")
    second = await accounts.create()
    await second.passwords.update("password")
    email = await second.emails.create(identifier)
    code = await email.codes.issue(purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(code, purpose=Purpose.VERIFICATION)

    by_name = await authentication.login(username=identifier, password="password")
    by_email = await authentication.login(email=identifier, password="password")
    assert by_name is not None and by_name.account_id == first.id
    assert by_email is not None and by_email.account_id == second.id
    await authentication.logout(by_name)
    assert await first.sessions.list() == []
    assert [item.id for item in await second.sessions.list()] == [by_email.id]


async def test_login_requires_one_supported_identifier(accounts: Accounts):
    authentication = Authentication(accounts)
    with pytest.raises(TypeError):
        await authentication.login(password="password")
    with pytest.raises(TypeError):
        await authentication.login(id="alice", password="password")
    with pytest.raises(TypeError):
        await authentication.login(session="token", password="password")
    with pytest.raises(TypeError):
        await authentication.login(verification="binding", password="password")
    with pytest.raises(TypeError):
        await authentication.login(username="alice", email="alice@example.com", password="password")


async def test_phone_only_sign_in_and_later_username(accounts: Accounts):
    authentication = Authentication(accounts)
    account = await accounts.create()
    phone = await account.phones.create("+1 (415) 555-2671")
    number = "+14155552671"
    assert not await account.is_verified()
    assert await authentication.request_code(phone=number) is None
    verification = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert await authentication.login(phone=number, code=verification) is None
    assert await phone.codes.verify(verification, purpose=Purpose.VERIFICATION)
    verified_at = phone.verified_at
    assert await account.is_verified()
    await account.save()

    assert await authentication.login(phone=number, code=verification) is None
    assert await authentication.login(phone=number, password="missing") is None
    code = await authentication.request_code(phone=number)
    assert code is not None and code.isdigit() and len(code) == 8
    assert not await phone.codes.verify(code, purpose=Purpose.VERIFICATION)
    issued = await authentication.login(phone=phone.number, code=code)
    assert issued is not None and issued.token is not None
    assert issued.account_id == account.id
    assert await authentication.login(phone=number, code=code) is None

    resumed = await authentication.resume(issued.token)
    assert resumed is not None
    owner, _ = resumed
    [saved] = await owner.phones.list()
    assert saved.verified_at == verified_at
    await owner.update("alice")
    await owner.save()
    found = await accounts.read(username="alice")
    assert found is not None and found.id == account.id
    assert await authentication.login(username="alice", password="missing") is None
    await owner.passwords.update("later")
    assert await authentication.login(phone=number, password="later") is not None
    assert await authentication.login(username="alice", password="later") is not None


async def test_phone_login_code_replacement_and_attempt_limit(accounts: Accounts):
    authentication = Authentication(accounts)
    account = await accounts.create()
    phone = await account.phones.create("+12025550100")
    verification = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert await phone.codes.verify(verification, purpose=Purpose.VERIFICATION)
    previous = await authentication.request_code(phone=phone.number)
    code = await authentication.request_code(phone=phone.number)
    assert code is not None and previous is not None
    assert await authentication.login(phone=phone.number, code=previous) is None
    for _ in range(4):
        assert await authentication.login(phone=phone.number, code=code + "0") is None
    assert await authentication.login(phone=phone.number, code=code) is None
    assert await account.sessions.list() == []

    with pytest.raises(TypeError):
        await authentication.login(phone=phone.number, code=code, password="password")
    with pytest.raises(TypeError):
        await authentication.login(username="alice", code=code)
    with pytest.raises(TypeError):
        await authentication.login(phone=phone.number)
    assert await authentication.request_code(phone="invalid") is None


async def test_platform_disable_invalidates_sessions(accounts: Accounts) -> None:
    service = Authentication(accounts)
    account = await accounts.create()
    await account.update("local-operator-test")
    await account.passwords.update("Synthetic passphrase for the local operator")
    first = await account.sessions.create()
    second = await account.sessions.create()
    await account.save()
    assert first is not None and first.token is not None
    assert second is not None and second.token is not None
    assert await service.set_enabled(account.id, enabled=False)
    assert await service.resume(first.token) is None
    assert await accounts.read(username="local-operator-test") is None
    assert await service.set_enabled(account.id, enabled=True)
    assert await service.resume(second.token) is None
    assert await account.sessions.list() == []
    assert await accounts.read(username="local-operator-test") is not None
