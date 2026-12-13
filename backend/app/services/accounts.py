"""Account state helpers shared by the services that project a JWT into a user row.

Authentication is stateless: the token is the authority for *who* the caller is
and *which role* they hold. ``users`` is a local projection used for ownership,
reviewer attribution and notification preferences. An operator can disable a
row (``status != "active"``); that must stop the account from acting even while
an already-issued token is still cryptographically valid. These helpers apply
that rule wherever a service would otherwise create or reuse the user row.
"""

from __future__ import annotations

from app.db.models import User


class AccountInactive(Exception):
    """The account exists but an operator disabled it."""

    def __init__(self, message: str = "This account is inactive.") -> None:
        self.message = message
        super().__init__(message)


def ensure_active(user: User | None) -> None:
    """Raise when a persisted account is not active; a missing row is fine.

    A missing row means this is the account's first authenticated action and the
    caller is about to create it as active (see the call sites).
    """
    if user is not None and user.status != "active":
        raise AccountInactive()
