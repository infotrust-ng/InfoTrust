"""Approved EVM chain identities for this integrity package."""

from __future__ import annotations

ARBITRUM_SEPOLIA_CHAIN_ID = 421614
LOCAL_ANVIL_CHAIN_ID = 31337

APPROVED_CHAIN_IDS = frozenset({ARBITRUM_SEPOLIA_CHAIN_ID})
LOCAL_CHAIN_IDS = frozenset({LOCAL_ANVIL_CHAIN_ID})
ACCEPTED_CHAIN_IDS = APPROVED_CHAIN_IDS | LOCAL_CHAIN_IDS


def is_approved_chain_id(chain_id: object, *, allow_local: bool = False) -> bool:
    if isinstance(chain_id, bool) or not isinstance(chain_id, int):
        return False
    if allow_local:
        return chain_id in ACCEPTED_CHAIN_IDS
    return chain_id in APPROVED_CHAIN_IDS


def chain_label(chain_id: object) -> str:
    if chain_id == ARBITRUM_SEPOLIA_CHAIN_ID:
        return "Arbitrum Sepolia"
    if chain_id == LOCAL_ANVIL_CHAIN_ID:
        return "Local Anvil"
    return "unapproved chain"
