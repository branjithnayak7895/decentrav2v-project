#!/usr/bin/env python3
"""Generate vehicle wallet keys from a Ganache seed or mnemonic and write to .env.

Usage:
    # From a Ganache v7 seed (what you pass to --wallet.seed):
    python scripts/setup_wallets.py "my-seed-phrase"

    # From a raw BIP-39 mnemonic:
    python scripts/setup_wallets.py --mnemonic "abandon abandon ... about"

Then start Ganache with the SAME seed:
    ganache --port 8545 --chain.chainId 1337 --wallet.seed "my-seed-phrase"

The script:
1. Derives private keys for CAR-001 through CAR-005 using BIP-44 HD path
2. Verifies they match current Ganache accounts (if running)
3. Writes the keys + seed to .env
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from eth_account import Account
from mnemonic import Mnemonic

# Enable HD wallet features (required for from_mnemonic)
Account.enable_unaudited_hdwallet_features()

PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

# Vehicle → account index mapping (matches WalletLoader.DEFAULT_VEHICLE_ACCOUNT_MAP)
VEHICLE_ACCOUNT_MAP = {
    "CAR-001": 0,
    "CAR-002": 1,
    "CAR-003": 2,
    "CAR-004": 3,
    "CAR-005": 4,
}

HD_PATH = "m/44'/60'/0'/0/{index}"


def seed_to_mnemonic(seed: str) -> str:
    """Reproduce Ganache v7's seed-to-mnemonic derivation.

    Ganache v7 does: SHA256(seed) -> entropy -> 24-word BIP-39 mnemonic.
    """
    entropy = hashlib.sha256(seed.encode()).digest()
    mnemo = Mnemonic("english")
    return mnemo.to_mnemonic(entropy)


def derive_keys(mnemonic: str) -> dict[str, dict]:
    """Derive private keys from a mnemonic using BIP-44 HD path.

    Returns dict of vehicle_id → {address, private_key, account_index}.
    """
    results = {}
    for vehicle_id, account_index in VEHICLE_ACCOUNT_MAP.items():
        acct = Account.from_mnemonic(
            mnemonic,
            account_path=HD_PATH.format(index=account_index),
        )
        results[vehicle_id] = {
            "address": acct.address,
            "private_key": "0x" + acct.key.hex(),
            "account_index": account_index,
        }
    return results


def verify_against_ganache(keys: dict[str, dict]) -> bool:
    """Check if derived keys match current Ganache accounts."""
    try:
        from web3 import Web3

        w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
        if not w3.is_connected():
            print("  Ganache not running — skipping verification")
            print("  (keys will be verified when you start Ganache + vehicle scripts)")
            return True

        accounts = w3.eth.accounts
        ganache_set = {a.lower() for a in accounts}
        all_match = True

        for vehicle_id, info in keys.items():
            if info["address"].lower() in ganache_set:
                print(f"  {vehicle_id} -> {info['address'][:20]}... matches Ganache")
            else:
                print(f"  {vehicle_id} -> {info['address'][:20]}... does NOT match Ganache")
                all_match = False

        if not all_match:
            print()
            print("  Mismatch! Make sure you started Ganache with the same seed.")

        return all_match

    except Exception as e:
        print(f"  Could not verify against Ganache: {e}")
        return True


def write_env(seed: str, keys: dict[str, dict]) -> None:
    """Write vehicle keys and seed to .env file."""
    env_content = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""

    # Update or add GANACHE_SEED
    seed_line = f"GANACHE_SEED={seed}"
    if re.search(r"^GANACHE_SEED=.*$", env_content, re.MULTILINE):
        env_content = re.sub(
            r"^GANACHE_SEED=.*$",
            seed_line,
            env_content,
            flags=re.MULTILINE,
        )
    else:
        env_content += f"\n{seed_line}\n"

    # Update or add each vehicle key
    for vehicle_id, info in keys.items():
        env_var = f"VEHICLE_{vehicle_id.replace('-', '')}_PRIVATE_KEY"
        key_line = f"{env_var}={info['private_key']}"
        if re.search(rf"^{env_var}=.*$", env_content, re.MULTILINE):
            env_content = re.sub(
                rf"^{env_var}=.*$",
                key_line,
                env_content,
                flags=re.MULTILINE,
            )
        else:
            env_content += f"{key_line}\n"

    ENV_FILE.write_text(env_content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate vehicle wallet keys from a Ganache seed or mnemonic"
    )
    parser.add_argument(
        "seed_or_mnemonic",
        type=str,
        help="Ganache seed (used with --wallet.seed) or raw BIP-39 mnemonic",
    )
    parser.add_argument(
        "--mnemonic",
        action="store_true",
        help="Treat the argument as a raw BIP-39 mnemonic (not a Ganache seed)",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  DecentraV2V — Wallet Setup")
    print("=" * 60)

    if args.mnemonic:
        mnemonic = args.seed_or_mnemonic
        print(f"\n  Using raw BIP-39 mnemonic")
    else:
        print(f"\n  Seed: {args.seed_or_mnemonic}")
        mnemonic = seed_to_mnemonic(args.seed_or_mnemonic)
        print(f"  Derived mnemonic: {mnemonic}")

    # Derive keys
    print(f"\n  Deriving keys from mnemonic...")
    keys = derive_keys(mnemonic)

    for vehicle_id, info in keys.items():
        print(f"    {vehicle_id}: {info['address'][:20]}... (account #{info['account_index']})")

    # Verify against Ganache
    print(f"\n  Verifying against Ganache...")
    verify_against_ganache(keys)

    # Write to .env
    print(f"\n  Writing to .env...")
    write_env(args.seed_or_mnemonic, keys)
    print(f"  Updated {ENV_FILE}")

    # Summary
    print()
    print("  Next steps:")
    print("  1. Start Ganache with the same seed:")
    print(f'     ganache --port 8545 --chain.chainId 1337 --wallet.seed "{args.seed_or_mnemonic}"')
    print("  2. Run your vehicle scripts:")
    print("     python scripts/run_vehicle.py CAR-001 --accident-after 5")
    print()


if __name__ == "__main__":
    main()
