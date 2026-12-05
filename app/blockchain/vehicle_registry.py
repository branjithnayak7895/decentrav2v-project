"""Python client for the VehicleRegistry smart contract.

Provides high-level functions for:
- Registering vehicles on-chain
- Checking vehicle registration status
- Reading vehicle identity information
"""

from __future__ import annotations

import logging
import os
from typing import Dict, Optional

from web3 import Web3
from web3.contract import Contract

from app.blockchain.connection import BlockchainConnection

logger = logging.getLogger(__name__)


class VehicleRegistryClient:
    """Python client for interacting with VehicleRegistry contract."""

    def __init__(self, connection: BlockchainConnection, contract_address: str, abi: list):
        """Initialize the vehicle registry client.

        Args:
            connection: Blockchain connection instance.
            contract_address: Deployed VehicleRegistry contract address.
            abi: Contract ABI.
        """
        self.connection = connection
        self.w3 = connection.w3
        self.contract: Contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=abi,
        )
        self._owner: Optional[str] = None

    def register_vehicle(
        self,
        vehicle_id: str,
        wallet_address: str,
        owner_private_key: Optional[str] = None,
    ) -> str:
        """Register a vehicle on the blockchain.

        Args:
            vehicle_id: Unique vehicle identifier (e.g., "CAR-001").
            wallet_address: The vehicle's Ethereum wallet address.
            owner_private_key: Private key of the contract owner.
                              If not provided, uses env DEPLOYER_PRIVATE_KEY.

        Returns:
            Transaction hash.

        Raises:
            RuntimeError: If transaction fails.
        """
        if not owner_private_key:
            owner_private_key = os.getenv("DEPLOYER_PRIVATE_KEY", "")

        if not owner_private_key:
            raise ValueError("Owner private key required for registration")

        # Encode vehicle_id as bytes32
        vehicle_id_bytes = vehicle_id.encode("utf-8").ljust(32, b"\x00")

        # Get owner account
        owner_account = self.w3.eth.account.from_key(owner_private_key)

        # Check if already registered
        is_registered = self.contract.functions.isRegisteredVehicle(vehicle_id_bytes).call()
        if is_registered:
            logger.info("Vehicle %s is already registered", vehicle_id)
            return "already_registered"

        # Build transaction
        tx = self.contract.functions.registerVehicle(
            vehicle_id_bytes,
            Web3.to_checksum_address(wallet_address),
        ).build_transaction({
            "from": owner_account.address,
            "gas": 200000,
            "gasPrice": self.w3.eth.gas_price,
            "nonce": self.w3.eth.get_transaction_count(owner_account.address),
            "chainId": self.w3.eth.chain_id,
        })

        # Sign and send
        signed_tx = self.w3.eth.account.sign_transaction(tx, owner_private_key)
        tx_hash = self.w3.eth.send_raw_transaction(signed_tx.raw_transaction)
        tx_receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)

        if tx_receipt.status != 1:
            raise RuntimeError(
                f"Registration failed for {vehicle_id}: {tx_hash.hex()}"
            )

        logger.info(
            "Registered %s at %s (tx: %s, gas: %d)",
            vehicle_id,
            wallet_address[:12] + "...",
            tx_hash.hex()[:16] + "...",
            tx_receipt.gasUsed,
        )

        return tx_hash.hex()

    def is_registered(self, vehicle_id: str) -> bool:
        """Check if a vehicle is registered."""
        vehicle_id_bytes = vehicle_id.encode("utf-8").ljust(32, b"\x00")
        return self.contract.functions.isRegisteredVehicle(vehicle_id_bytes).call()

    def is_address_registered(self, address: str) -> bool:
        """Check if a wallet address is registered."""
        return self.contract.functions.isRegisteredAddress(
            Web3.to_checksum_address(address)
        ).call()

    def get_vehicle_address(self, vehicle_id: str) -> str:
        """Get the wallet address for a vehicle."""
        vehicle_id_bytes = vehicle_id.encode("utf-8").ljust(32, b"\x00")
        return self.contract.functions.getVehicleAddress(vehicle_id_bytes).call()

    def get_vehicle_id(self, address: str) -> bytes:
        """Get the vehicle ID for a wallet address."""
        return self.contract.functions.getVehicleId(
            Web3.to_checksum_address(address)
        ).call()

    def get_registered_count(self) -> int:
        """Get the total number of registered vehicles."""
        return self.contract.functions.getRegisteredCount().call()

    def get_all_vehicles(self) -> Dict[str, str]:
        """Get all registered vehicles and their addresses."""
        count = self.get_registered_count()
        vehicles = {}
        ids_array = self.contract.functions.registeredVehicleIds

        # The contract stores vehicle IDs in an array
        for i in range(count):
            vid_bytes = ids_array(i).call()
            vid = vid_bytes.rstrip(b"\x00").decode("utf-8")
            addr = self.get_vehicle_address(vid_bytes)
            vehicles[vid] = addr

        return vehicles

    def register_vehicles_batch(
        self,
        vehicles: Dict[str, str],
        owner_private_key: Optional[str] = None,
    ) -> Dict[str, str]:
        """Register multiple vehicles in batch.

        Args:
            vehicles: Dict mapping vehicle_id → wallet_address.
            owner_private_key: Contract owner's private key.

        Returns:
            Dict mapping vehicle_id → tx_hash.
        """
        results = {}
        for vehicle_id, wallet_address in vehicles.items():
            try:
                tx_hash = self.register_vehicle(
                    vehicle_id, wallet_address, owner_private_key
                )
                results[vehicle_id] = tx_hash
                logger.info("Registered %s", vehicle_id)
            except Exception as e:
                logger.error("Failed to register %s: %s", vehicle_id, e)
                results[vehicle_id] = f"error: {e}"

        return results
