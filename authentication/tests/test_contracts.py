from inspect import iscoroutinefunction, signature

import pytest

from server.adapters import accounts, codes, emails, passwords, phones, registrations, sessions
from server.ports.accounts import Accounts
from server.ports.codes import Codes
from server.ports.emails import Emails
from server.ports.passwords import Passwords
from server.ports.phones import Phones
from server.ports.registrations import Registrations
from server.ports.sessions import Sessions


@pytest.mark.parametrize(
    "port, adapter",
    [
        (Accounts, accounts.Accounts),
        (Codes, codes.Codes),
        (Emails, emails.Emails),
        (Passwords, passwords.Passwords),
        (Phones, phones.Phones),
        (Registrations, registrations.Registrations),
        (Sessions, sessions.Sessions),
    ],
)
def test_adapter_signatures_match_ports(port, adapter):
    for name in port.__abstractmethods__:
        method = getattr(adapter, name)
        assert iscoroutinefunction(method)
        assert signature(method) == signature(getattr(port, name)), name
