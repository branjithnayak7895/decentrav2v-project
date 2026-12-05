"""Python client for the EmergencyRegistry smart contract.

Provides high-level functions for:
- Creating emergency events on-chain
- Reading emergency records
- Verifying emergencies
- Resolving emergencies
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from web3 import Web3
from web3.contract import Contract

from app.blockchain.connection import BlockchainConnection

logger = logging.getLogger(__name__)


class EmergencyRegistryClient:
    """Python client for interacting with EmergencyRegistry contract."""

    def __init__(self, connection: BlockchainConnection, contract_address: str, abi: list):
        """Initialize the emergency registry client.

        Args:
            connection: Blockchain connection instance.
            contract_address: Deployed EmergencyRegistry contract address.
            abi: Contract ABI.
        """
        self.connection = connection
        self.w3 = connection.w3
        self.contract: Contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=abi,
        )

    def create_emergency(
        self,
        event_id: str,
        data_hash: str,
        severity: int,
        sender_private_key: str,
        sender_address: str,
    ) -> str:
        """Create an emergency event on the blockchain.

        Args:
            event_id: Unique SHA-256 derived event ID (hex string).
            data_hash: SHA-256 hash of the canonical payload (hex string).
            severity: Emergency severity (1=WARNING, 2=MAJOR, 3=CRITICAL).
            sender_private_key: Private key of the sending vehicle.
            sender_address: Wallet address of the sending vehicle.

        Returns:
            Transaction hash.

        Raises:
            RuntimeError: If transaction fails.
        """
        # Convert hex strings to bytes32
        event_id_bytes = bytes.fromhex(event_id[2:] if event_id.startswith("0x") else event_id)
        data_hash_bytes = bytes.fromhex(data_hash[2:] if data_hash.startswith("0x") else data_hash)

        # Ensure correct length
        if len(event_id_bytes) != 32:
            event_id_bytes = event_id_bytes.ljust(32, b"\x00")[:32]
        if len(data_hash_bytes) != 32:
            data_hash_bytes = data_hash_bytes.ljust(32, b"\x00")[:32]

        # Get sender account
        sender_account = self.w3.eth.account.from_key(sender_private_key)

        # Build transaction
        tx = self.contract.functions.createEmergency(
            event_id_bytes,
            data_hash_bytes,
            severity,
        ).build_transaction({
            "from": sender_account.address,
            "gas": 300000,
            "gasPrice": self.w3.eth.gas_price,
            "nonce": self.w3.eth.get_transaction_count(sender_account.address),
            "chainId": self.w3.eth.chain_id,
        })

        # Try signing with private key, fall back to Ganache managed account
        try:
            signed_tx = self.w3.eth.account.sign_transaction(tx, sender_private_key)
            tx_hash = self.w3.eth.send_raw_transaction(signed_tx.raw_transaction)
        except Exception:
            # If key doesn't match, use Ganache managed account
            tx_hash = self.w3.eth.send_transaction(tx)
        tx_receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)

        if tx_receipt.status != 1:
            raise RuntimeError(
                f"Emergency creation failed for {event_id}: {tx_hash.hex()}"
            )

        logger.info(
            "Emergency created on-chain: event=%s tx=%s gas=%d",
            event_id[:18] + "...",
            tx_hash.hex()[:16] + "...",
            tx_receipt.gasUsed,
        )

        return tx_hash.hex()

    def get_emergency(self, event_id: str) -> dict:
        """Get an emergency record from the blockchain.

        Args:
            event_id: The event identifier (hex string).

        Returns:
            Dictionary with emergency details.
        """
        event_id_bytes = bytes.fromhex(event_id[2:] if event_id.startswith("0x") else event_id)
        if len(event_id_bytes) != 32:
            event_id_bytes = event_id_bytes.ljust(32, b"\x00")[:32]

        result = self.contract.functions.getEmergency(event_id_bytes).call()

        return {
            "event_id": event_id,
            "vehicle": result[0],
            "data_hash": "0x" + result[1].hex(),
            "timestamp": result[2],
            "severity": result[3],
            "active": result[4],
        }

    def verify_emergency(self, event_id: str, verifier_private_key: str) -> str:
        """Verify an emergency on the blockchain.

        Args:
            event_id: The event identifier.
            verifier_private_key: Private key of the verifier.

        Returns:
            Transaction hash.
        """
        event_id_bytes = bytes.fromhex(event_id[2:] if event_id.startswith("0x") else event_id)
        if len(event_id_bytes) != 32:
            event_id_bytes = event_id_bytes.ljust(32, b"\x00")[:32]

        verifier_account = self.w3.eth.account.from_key(verifier_private_key)

        tx = self.contract.functions.verifyEmergency(
            event_id_bytes,
        ).build_transaction({
            "from": verifier_account.address,
            "gas": 150000,
            "gasPrice": self.w3.eth.gas_price,
            "nonce": self.w3.eth.get_transaction_count(verifier_account.address),
            "chainId": self.w3.eth.chain_id,
        })

        signed_tx = self.w3.eth.account.sign_transaction(tx, verifier_private_key)
        tx_hash = self.w3.eth.send_raw_transaction(signed_tx.raw_transaction)
        tx_receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)

        if tx_receipt.status != 1:
            raise RuntimeError(f"Verification failed: {tx_hash.hex()}")

        logger.info("Emergency verified on-chain: %s", event_id[:18] + "...")
        return tx_hash.hex()

    def resolve_emergency(self, event_id: str, owner_private_key: str) -> str:
        """Resolve an emergency on the blockchain.

        Args:
            event_id: The event identifier.
            owner_private_key: Contract owner's private key.

        Returns:
            Transaction hash.
        """
        event_id_bytes = bytes.fromhex(event_id[2:] if event_id.startswith("0x") else event_id)
        if len(event_id_bytes) != 32:
            event_id_bytes = event_id_bytes.ljust(32, b"\x00")[:32]

        owner_account = self.w3.eth.account.from_key(owner_private_key)

        tx = self.contract.functions.resolveEmergency(
            event_id_bytes,
        ).build_transaction({
            "from": owner_account.address,
            "gas": 150000,
            "gasPrice": self.w3.eth.gas_price,
            "nonce": self.w3.eth.get_transaction_count(owner_account.address),
            "chainId": self.w3.eth.chain_id,
        })

        signed_tx = self.w3.eth.account.sign_transaction(tx, owner_private_key)
        tx_hash = self.w3.eth.send_raw_transaction(signed_tx.raw_transaction)
        tx_receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)

        if tx_receipt.status != 1:
            raise RuntimeError(f"Resolution failed: {tx_hash.hex()}")

        logger.info("Emergency resolved on-chain: %s", event_id[:18] + "...")
        return tx_hash.hex()

    def is_verified(self, event_id: str) -> bool:
        """Check if an emergency is verified on-chain."""
        event_id_bytes = bytes.fromhex(event_id[2:] if event_id.startswith("0x") else event_id)
        if len(event_id_bytes) != 32:
            event_id_bytes = event_id_bytes.ljust(32, b"\x00")[:32]
        return self.contract.functions.isVerified(event_id_bytes).call()

    def is_resolved(self, event_id: str) -> bool:
        """Check if an emergency is resolved on-chain."""
        event_id_bytes = bytes.fromhex(event_id[2:] if event_id.startswith("0x") else event_id)
        if len(event_id_bytes) != 32:
            event_id_bytes = event_id_bytes.ljust(32, b"\x00")[:32]
        return self.contract.functions.isResolved(event_id_bytes).call()

    def get_total_emergencies(self) -> int:
        """Get the total number of emergencies on-chain."""
        return self.contract.functions.getTotalEmergencies().call()
