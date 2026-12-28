from inspect import iscoroutinefunction, signature

import pytest

from server.adapters import accounts, challenges, codes, emails, limits, passwords, phones, sessions
from server.ports.accounts import Accounts
from server.ports.challenges import Challenges
from server.ports.codes import Codes
from server.ports.emails import Emails
from server.ports.limits import Limits
from server.ports.passwords import Passwords
from server.ports.phones import Phones
from server.ports.sessions import Sessions


@pytest.mark.parametrize(
    "port, adapter",
    [
        (Accounts, accounts.Accounts),
        (Challenges, challenges.Challenges),
        (Codes, codes.Codes),
        (Emails, emails.Emails),
        (Limits, limits.Limits),
        (Passwords, passwords.Passwords),
        (Phones, phones.Phones),
        (Sessions, sessions.Sessions),
    ],
)
def test_adapter_signatures_match_ports(port, adapter):
    for name in port.__abstractmethods__:
        method = getattr(adapter, name)
        assert iscoroutinefunction(method)
        assert signature(method) == signature(getattr(port, name)), name
