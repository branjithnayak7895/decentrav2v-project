"""Blockchain connection management for DecentraV2V.

Handles connecting to Ganache and maintaining the Web3 instance.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from dotenv import load_dotenv
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

logger = logging.getLogger(__name__)


class BlockchainConnection:
    """Manages the connection to Ganache blockchain."""

    def __init__(self, rpc_url: Optional[str] = None, chain_id: Optional[int] = None):
        """Initialize blockchain connection.

        Args:
            rpc_url: Ganache RPC URL. Falls back to env var GANACHE_RPC_URL.
            chain_id: Expected chain ID. Falls back to env var CHAIN_ID.
        """
        load_dotenv(override=True)
        self.rpc_url = rpc_url or os.getenv("GANACHE_RPC_URL", "http://127.0.0.1:8545")
        self.chain_id = chain_id or int(os.getenv("CHAIN_ID", "1337"))
        self._w3: Optional[Web3] = None

    def connect(self) -> Web3:
        """Connect to Ganache and return Web3 instance.

        Returns:
            Web3 instance connected to Ganache.

        Raises:
            ConnectionError: If cannot connect to Ganache.
        """
        self._w3 = Web3(Web3.HTTPProvider(self.rpc_url))
        self._w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)

        if not self._w3.is_connected():
            raise ConnectionError(
                f"Cannot connect to Ganache at {self.rpc_url}. "
                "Please ensure Ganache is running."
            )

        # Verify chain ID
        actual_chain_id = self._w3.eth.chain_id
        if actual_chain_id != self.chain_id:
            logger.warning(
                "Chain ID mismatch: expected %d, got %d",
                self.chain_id,
                actual_chain_id,
            )

        accounts = self._w3.eth.accounts
        logger.info(
            "Connected to Ganache: url=%s, chain_id=%d, accounts=%d",
            self.rpc_url,
            actual_chain_id,
            len(accounts),
        )

        return self._w3

    @property
    def w3(self) -> Web3:
        """Get the Web3 instance. Connects automatically if not connected."""
        if self._w3 is None or not self._w3.is_connected():
            self.connect()
        return self._w3

    def is_connected(self) -> bool:
        """Check if currently connected to Ganache."""
        return self._w3 is not None and self._w3.is_connected()

    def get_accounts(self) -> list[str]:
        """Get all Ganache accounts."""
        return self.w3.eth.accounts

    def get_balance(self, address: str) -> int:
        """Get ETH balance for an address (in wei)."""
        return self.w3.eth.get_balance(Web3.to_checksum_address(address))

    def get_transaction_count(self, address: str) -> int:
        """Get nonce for an address."""
        return self.w3.eth.get_transaction_count(Web3.to_checksum_address(address))
