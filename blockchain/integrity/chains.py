"""Approved EVM chain identities for this integrity package."""

from __future__ import annotations

ARBITRUM_ONE_CHAIN_ID = 42161
ARBITRUM_SEPOLIA_CHAIN_ID = 421614
LOCAL_ANVIL_CHAIN_ID = 31337

APPROVED_CHAIN_IDS = frozenset({ARBITRUM_ONE_CHAIN_ID, ARBITRUM_SEPOLIA_CHAIN_ID})
LOCAL_CHAIN_IDS = frozenset({LOCAL_ANVIL_CHAIN_ID})
ACCEPTED_CHAIN_IDS = APPROVED_CHAIN_IDS | LOCAL_CHAIN_IDS

_CHAIN_LABELS = {
    ARBITRUM_ONE_CHAIN_ID: "Arbitrum One",
    ARBITRUM_SEPOLIA_CHAIN_ID: "Arbitrum Sepolia",
    LOCAL_ANVIL_CHAIN_ID: "Local Anvil",
}

_DEFAULT_CONFIRMATIONS = {
    ARBITRUM_ONE_CHAIN_ID: 12,
    ARBITRUM_SEPOLIA_CHAIN_ID: 3,
    LOCAL_ANVIL_CHAIN_ID: 3,
}


def is_approved_chain_id(chain_id: object, *, allow_local: bool = False) -> bool:
    if isinstance(chain_id, bool) or not isinstance(chain_id, int):
        return False
    if allow_local:
        return chain_id in ACCEPTED_CHAIN_IDS
    return chain_id in APPROVED_CHAIN_IDS


def chain_label(chain_id: object) -> str:
    if isinstance(chain_id, bool) or not isinstance(chain_id, int):
        return "unapproved chain"
    return _CHAIN_LABELS.get(chain_id, "unapproved chain")


def default_confirmations_for_chain(chain_id: object) -> int | None:
    if isinstance(chain_id, bool) or not isinstance(chain_id, int):
        return None
    return _DEFAULT_CONFIRMATIONS.get(chain_id)
