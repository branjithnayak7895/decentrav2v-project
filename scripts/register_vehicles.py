#!/usr/bin/env python3
"""Register vehicles on the blockchain.

This script:
1. Connects to Ganache
2. Loads development accounts
3. Deploys VehicleRegistry (if needed)
4. Registers CAR-001 through CAR-005
5. Verifies registrations
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.blockchain.connection import BlockchainConnection
from app.blockchain.wallets import WalletLoader


def main():
    """Register vehicles on the blockchain."""
    logging.basicConfig(level=logging.INFO)

    print("=== DecentraV2V Vehicle Registration ===\n")

    # Connect to Ganache
    connection = BlockchainConnection()
    connection.connect()
    accounts = connection.get_accounts()

    print(f"Connected to Ganache: {len(accounts)} accounts available\n")

    # Load wallets
    loader = WalletLoader(connection.w3)
    wallets = loader.load_wallets(ganache_accounts=accounts)

    print("Vehicle Wallets:")
    for vid, wallet in wallets.items():
        print(f"  {vid} → {wallet.wallet_address}")

    # Deploy contracts
    from deployment.deploy import deploy_all
    addresses = deploy_all()

    print(f"\nContracts deployed:")
    print(f"  VehicleRegistry: {addresses['vehicle_registry']}")
    print(f"  EmergencyRegistry: {addresses['emergency_registry']}")

    # Register vehicles
    from app.blockchain.vehicle_registry import VehicleRegistryClient
    from deployment.deploy import compile_contracts

    contracts = compile_contracts()
    vr_client = VehicleRegistryClient(
        connection=connection,
        contract_address=addresses["vehicle_registry"],
        abi=contracts["VehicleRegistry"]["abi"],
    )

    load_dotenv()
    deployer_key = os.getenv("VEHICLE_CAR001_PRIVATE_KEY", "")
    if not deployer_key:
        print("ERROR: VEHICLE_CAR001_PRIVATE_KEY not set in .env")
        return
    vehicles_to_register = {vid: w.wallet_address for vid, w in wallets.items()}
    results = vr_client.register_vehicles_batch(vehicles_to_register, deployer_key)

    print("\nRegistration Results:")
    for vid, tx in results.items():
        print(f"  {vid}: {tx[:40]}...")

    # Verify
    print("\nVerification:")
    for vid in wallets:
        is_reg = vr_client.is_registered(vid)
        print(f"  {vid}: {'✓ Registered' if is_reg else '✗ NOT registered'}")

    print(f"\nTotal registered: {vr_client.get_registered_count()}")
    print("\n=== Registration Complete ===")


if __name__ == "__main__":
    main()
