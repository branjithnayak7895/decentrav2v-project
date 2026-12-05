#!/usr/bin/env python3
"""Sync .env file with current Ganache accounts.

Run this after restarting Ganache:
    python scripts/sync_wallets.py

This script:
1. Connects to Ganache and lists all accounts
2. Checks if .env keys match the current Ganache accounts
3. If GANACHE_MNEMONIC is set, auto-regenerates keys from the mnemonic
4. Otherwise, prints instructions to manually update .env
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv
from eth_account import Account
from web3 import Web3

Account.enable_unaudited_hdwallet_features()

PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

# Vehicle → account index mapping
VEHICLE_ACCOUNT_MAP = {
    "CAR-001": 0,
    "CAR-002": 1,
    "CAR-003": 2,
    "CAR-004": 3,
    "CAR-005": 4,
}

HD_PATH = "m/44'/60'/0'/0/{index}"


def check_wallets(w3: Web3, accounts: list[str]) -> list[str]:
    """Check which vehicle wallets are outdated. Returns list of stale vehicle IDs."""
    ganache_set = {a.lower() for a in accounts}
    load_dotenv(override=True)

    stale = []
    for vid, account_index in VEHICLE_ACCOUNT_MAP.items():
        if account_index >= len(accounts):
            continue

        expected_address = accounts[account_index]
        env_var = f"VEHICLE_{vid.replace('-', '')}_PRIVATE_KEY"
        current_key = os.getenv(env_var, "")

        if current_key:
            try:
                if not current_key.startswith("0x"):
                    current_key = "0x" + current_key
                acct = Account.from_key(current_key)
                if acct.address.lower() != expected_address.lower():
                    stale.append(vid)
            except Exception:
                stale.append(vid)
        else:
            stale.append(vid)

    return stale


def auto_fix_from_mnemonic(
    mnemonic: str, w3: Web3, accounts: list[str]
) -> bool:
    """Regenerate .env keys from the mnemonic and verify they match Ganache."""
    ganache_set = {a.lower() for a in accounts}

    print(f"\n  Regenerating keys from GANACHE_MNEMONIC...")

    keys = {}
    for vid, account_index in VEHICLE_ACCOUNT_MAP.items():
        if account_index >= len(accounts):
            continue

        acct = Account.from_mnemonic(
            mnemonic, account_path=HD_PATH.format(index=account_index)
        )
        env_var = f"VEHICLE_{vid.replace('-', '')}_PRIVATE_KEY"
        keys[env_var] = "0x" + acct.key.hex()

        if acct.address.lower() in ganache_set:
            print(f"  ✓ {vid} → {acct.address[:20]}... matches Ganache account #{account_index}")
        else:
            print(f"  ✗ {vid} → {acct.address[:20]}... does NOT match")

    # Check if all matched
    all_match = all(
        Account.from_key(key).address.lower() in ganache_set
        for key in keys.values()
    )

    if all_match:
        # Update .env
        env_content = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
        for env_var, private_key in keys.items():
            line = f"{env_var}={private_key}"
            if re.search(rf"^{env_var}=.*$", env_content, re.MULTILINE):
                env_content = re.sub(
                    rf"^{env_var}=.*$", line, env_content, flags=re.MULTILINE
                )
            else:
                env_content += f"{line}\n"
        ENV_FILE.write_text(env_content, encoding="utf-8")
        print(f"\n  ✓ .env updated with matching keys!")
        return True
    else:
        print(f"\n  ✗ Keys don't match Ganache accounts.")
        print(f"  Make sure you started Ganache with the same seed:")
        print(f'    ganache --port 8545 --chain.chainId 1337 --wallet.seed "{mnemonic}"')
        return False


def main() -> None:
    """Main function."""
    print("=" * 60)
    print("  DecentraV2V — Wallet Sync")
    print("=" * 60)

    # Check if Ganache is running
    try:
        w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
        if not w3.is_connected():
            print("\n  ERROR: Ganache is not running!")
            print("  Start Ganache first:")
            print('    ganache --port 8545 --chain.chainId 1337 --wallet.seed "<mnemonic>"')
            return
    except Exception:
        print("\n  ERROR: Cannot connect to Ganache!")
        print("  Make sure Ganache is running on port 8545")
        return

    accounts = w3.eth.accounts
    print(f"\n  Connected to Ganache: {len(accounts)} accounts")

    # Load current .env
    load_dotenv(override=True)
    mnemonic = os.getenv("GANACHE_MNEMONIC", "")

    # Check which wallets are stale
    stale = check_wallets(w3, accounts)

    if not stale:
        print("\n  ✓ All wallets are up to date!")
        return

    print(f"\n  {len(stale)} wallet(s) need updating: {', '.join(stale)}")

    # Try auto-fix from mnemonic
    if mnemonic:
        success = auto_fix_from_mnemonic(mnemonic, w3, accounts)
        if success:
            return

    # Manual fix instructions
    print("\n  To fix manually:")
    print("  Option A — Use the setup script:")
    print('    python scripts/setup_wallets.py "<your-mnemonic>"')
    print()
    print("  Option B — Copy keys from Ganache terminal output:")
    print("  1. Check your Ganache terminal for private keys:")
    print("     Account #0: 0xAbC... (100 ETH)")
    print("     Private Key #0: 0x123...")
    print()
    print("  2. Update .env with the keys for each vehicle:")
    for vid in stale:
        account_index = VEHICLE_ACCOUNT_MAP[vid]
        env_var = f"VEHICLE_{vid.replace('-', '')}_PRIVATE_KEY"
        print(f"     {env_var}=<key from Ganache for account #{account_index}>")
    print()
    print("  3. Delete deployment/contract_addresses.json")
    print("  4. Re-run your vehicle scripts")


if __name__ == "__main__":
    main()
