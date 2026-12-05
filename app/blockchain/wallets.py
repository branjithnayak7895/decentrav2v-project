"""Wallet management for DecentraV2V.

Loads and validates vehicle wallets from Ganache accounts.
Each vehicle is mapped to a Ganache development account.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Dict, List, Optional

from dotenv import load_dotenv
from eth_account import Account

# Enable HD wallet features for mnemonic-based key derivation
Account.enable_unaudited_hdwallet_features()

logger = logging.getLogger(__name__)


@dataclass
class VehicleWallet:
    """A vehicle's blockchain wallet identity."""
    vehicle_id: str
    wallet_address: str
    private_key: str  # Kept in memory only, never serialized

    def __repr__(self) -> str:
        """Do NOT expose private key in repr."""
        return f"VehicleWallet({self.vehicle_id}, address={self.wallet_address[:12]}...)"


class WalletLoader:
    """Loads and validates vehicle wallets from Ganache accounts.

    Each vehicle (CAR-001 through CAR-005) is mapped to a Ganache
    development account. Private keys are loaded from environment variables.
    """

    # Default vehicle-to-account mapping for Ganache
    DEFAULT_VEHICLE_ACCOUNT_MAP = {
        "CAR-001": 0,
        "CAR-002": 1,
        "CAR-003": 2,
        "CAR-004": 3,
        "CAR-005": 4,
    }

    def __init__(self, w3=None):
        """Initialize wallet loader.

        Args:
            w3: Optional Web3 instance for Ganache account discovery.
        """
        load_dotenv(override=True)
        self._w3 = w3
        self._wallets: Dict[str, VehicleWallet] = {}

    def load_wallets(
        self,
        ganache_accounts: Optional[List[str]] = None,
        private_keys: Optional[Dict[str, str]] = None,
    ) -> Dict[str, VehicleWallet]:
        """Load vehicle wallets.

        First tries to load from private keys in environment variables.
        Falls back to Ganache accounts if no private keys provided.
        If .env keys don't match, keeps wallets and warns.

        Args:
            ganache_accounts: List of Ganache account addresses.
            private_keys: Dict mapping vehicle_id → private_key.

        Returns:
            Dictionary of vehicle_id → VehicleWallet.
        """
        if private_keys:
            self._load_from_private_keys(private_keys)
        elif ganache_accounts:
            self._load_from_ganache_accounts(ganache_accounts)
        else:
            raise ValueError(
                "Must provide either ganache_accounts or private_keys"
            )

        # If no wallets loaded yet, try auto-discovery from Ganache
        if not self._wallets and ganache_accounts:
            logger.info(
                ".env keys don't match current Ganache accounts, "
                "auto-discovering keys..."
            )
            self._load_from_ganache_auto(ganache_accounts)

        if not self._wallets:
            logger.error(
                "No wallets loaded! Check your .env file has "
                "VEHICLE_CAR001_PRIVATE_KEY through VEHICLE_CAR005_PRIVATE_KEY set. "
                "Keys must match the current Ganache instance. "
                "Or set GANACHE_MNEMONIC in .env and restart Ganache with --wallet.seed."
            )

        logger.info("Loaded %d vehicle wallets", len(self._wallets))
        for vid, wallet in self._wallets.items():
            logger.info("  %s -> %s", vid, wallet.wallet_address[:12] + "...")

        return self._wallets

    def _load_from_private_keys(self, private_keys: Dict[str, str]) -> None:
        """Load wallets from private keys."""
        for vehicle_id, key in private_keys.items():
            if not key:
                logger.warning("No private key provided for %s, skipping", vehicle_id)
                continue

            # Normalize key format
            if not key.startswith("0x"):
                key = "0x" + key

            account = Account.from_key(key)
            self._wallets[vehicle_id] = VehicleWallet(
                vehicle_id=vehicle_id,
                wallet_address=account.address,
                private_key=key,
            )

    def _load_from_ganache_accounts(
        self, ganache_accounts: List[str]
    ) -> None:
        """Load wallets from Ganache accounts using .env private keys.

        Private keys MUST be provided via environment variables.
        For Ganache development, set VEHICLE_CAR001_PRIVATE_KEY through
        VEHICLE_CAR005_PRIVATE_KEY in your .env file.

        Derives the address from each private key and checks whether it
        matches one of the current Ganache accounts. If a key derives to
        an address that isn't in the Ganache account list, that vehicle
        is skipped (the .env keys are stale — run ``ganache`` and copy
        the new keys into .env).
        """
        ganache_set = {a.lower() for a in ganache_accounts}

        for vehicle_id, account_index in self.DEFAULT_VEHICLE_ACCOUNT_MAP.items():
            # Load private key from environment variable
            env_var = f"VEHICLE_{vehicle_id.replace('-', '')}_PRIVATE_KEY"
            private_key = os.getenv(env_var, "")

            if not private_key:
                logger.error(
                    "Missing %s in .env file. "
                    "Set this to the Ganache private key for account #%d.",
                    env_var,
                    account_index,
                )
                continue

            # Normalize key format
            if not private_key.startswith("0x"):
                private_key = "0x" + private_key

            # Derive address from the private key
            try:
                account = Account.from_key(private_key)
                derived_address = account.address
            except Exception as exc:
                logger.error(
                    "Cannot derive address from %s key for %s: %s",
                    env_var,
                    vehicle_id,
                    exc,
                )
                continue

            # Check that the derived address is a current Ganache account
            if derived_address.lower() in ganache_set:
                self._wallets[vehicle_id] = VehicleWallet(
                    vehicle_id=vehicle_id,
                    wallet_address=derived_address,
                    private_key=private_key,
                )
            else:
                logger.warning(
                    "Private key for %s derives to %s which is NOT "
                    "a current Ganache account. Update .env with the "
                    "current Ganache keys.",
                    vehicle_id,
                    derived_address,
                )

    def _load_from_ganache_auto(self, ganache_accounts: List[str]) -> None:
        """Auto-discover private keys from Ganache.

        First tries Ganache v6's ganache_accountKeys RPC method.
        Then falls back to mnemonic-based derivation if GANACHE_MNEMONIC
        is set in the environment.
        """
        if not self._w3:
            logger.error("No Web3 instance available for auto-discovery")
            return

        # Try ganache_accountKeys (Ganache v6 only)
        try:
            resp = self._w3.provider.make_request("ganache_accountKeys", [])
            if "error" in resp:
                logger.debug(
                    "ganache_accountKeys not available (Ganache v7?): %s",
                    resp["error"].get("message", "unknown error"),
                )
            else:
                result = resp.get("result", {})
                addresses = [a.lower() for a in result.get("addresses", [])]
                private_keys = result.get("privateKeys", [])

                if private_keys and len(private_keys) >= len(ganache_accounts):
                    key_map = {
                        addr.lower(): key
                        for addr, key in zip(addresses, private_keys)
                    }
                    for vehicle_id, account_index in self.DEFAULT_VEHICLE_ACCOUNT_MAP.items():
                        if account_index >= len(ganache_accounts):
                            continue
                        wallet_address = ganache_accounts[account_index]
                        private_key = key_map.get(wallet_address.lower(), "")
                        if private_key:
                            self._wallets[vehicle_id] = VehicleWallet(
                                vehicle_id=vehicle_id,
                                wallet_address=wallet_address,
                                private_key=private_key,
                            )
                            logger.info(
                                "Auto-discovered key for %s (account #%d)",
                                vehicle_id,
                                account_index,
                            )
                    if self._wallets:
                        return
                else:
                    logger.warning(
                        "ganache_accountKeys returned insufficient keys "
                        "(%d keys for %d accounts)",
                        len(private_keys),
                        len(ganache_accounts),
                    )
        except Exception as e:
            logger.debug("ganache_accountKeys failed: %s", e)

        # Fallback 1: GANACHE_SEED (Ganache v7 --wallet.seed)
        seed = os.getenv("GANACHE_SEED", "")
        if seed:
            logger.info("Using GANACHE_SEED for wallet derivation (Ganache v7)")
            mnemonic = self._derive_mnemonic_from_seed(seed)
            if mnemonic:
                self._load_from_mnemonic(mnemonic, ganache_accounts)

        # Fallback 2: GANACHE_MNEMONIC (raw BIP-39 mnemonic)
        if not self._wallets:
            mnemonic = os.getenv("GANACHE_MNEMONIC", "")
            if mnemonic:
                logger.info("Using GANACHE_MNEMONIC for wallet derivation")
                self._load_from_mnemonic(mnemonic, ganache_accounts)

    @staticmethod
    def _derive_mnemonic_from_seed(seed: str) -> Optional[str]:
        """Reproduce Ganache v7's seed-to-mnemonic derivation.

        Ganache v7 does: SHA256(seed) -> entropy -> 24-word BIP-39 mnemonic.
        This reproduces that exact algorithm.
        """
        try:
            import hashlib
            from mnemonic import Mnemonic

            entropy = hashlib.sha256(seed.encode()).digest()
            mnemo = Mnemonic("english")
            return mnemo.to_mnemonic(entropy)
        except ImportError:
            logger.error(
                "'mnemonic' package required for GANACHE_SEED support. "
                "Install with: pip install mnemonic"
            )
            return None
        except Exception as e:
            logger.error("Failed to derive mnemonic from seed: %s", e)
            return None

    def _load_from_mnemonic(
        self, mnemonic: str, ganache_accounts: List[str]
    ) -> None:
        """Derive wallets from a BIP-39 mnemonic (Ganache HD path).

        Uses the same derivation path as Ganache:
            m/44'/60'/0'/0/{index}
        """
        ganache_set = {a.lower() for a in ganache_accounts}

        for vehicle_id, account_index in self.DEFAULT_VEHICLE_ACCOUNT_MAP.items():
            if account_index >= len(ganache_accounts):
                continue

            try:
                acct = Account.from_mnemonic(
                    mnemonic,
                    account_path=f"m/44'/60'/0'/0/{account_index}",
                )
                if acct.address.lower() in ganache_set:
                    self._wallets[vehicle_id] = VehicleWallet(
                        vehicle_id=vehicle_id,
                        wallet_address=acct.address,
                        private_key="0x" + acct.key.hex(),
                    )
                    logger.info(
                        "Derived wallet for %s from mnemonic (account #%d)",
                        vehicle_id,
                        account_index,
                    )
                else:
                    logger.warning(
                        "Mnemonic-derived address %s for %s does not match "
                        "any Ganache account",
                        acct.address[:12],
                        vehicle_id,
                    )
            except Exception as e:
                logger.warning(
                    "Mnemonic derivation failed for %s: %s",
                    vehicle_id,
                    e,
                )

    def _validate_wallet(self, wallet: VehicleWallet) -> bool:
        """Validate that a wallet's address matches its private key.

        Args:
            wallet: The wallet to validate.

        Returns:
            True if valid, False otherwise.

        Raises:
            ValueError: If address derivation fails.
        """
        try:
            account = Account.from_key(wallet.private_key)
            if account.address.lower() != wallet.wallet_address.lower():
                logger.error(
                    "Wallet validation failed for %s: "
                    "derived address %s != expected %s",
                    wallet.vehicle_id,
                    account.address,
                    wallet.wallet_address,
                )
                return False
            return True
        except Exception as e:
            logger.error(
                "Wallet validation error for %s: %s",
                wallet.vehicle_id,
                e,
            )
            return False

    def get_wallet(self, vehicle_id: str) -> Optional[VehicleWallet]:
        """Get a specific vehicle's wallet."""
        return self._wallets.get(vehicle_id)

    def get_all_wallets(self) -> Dict[str, VehicleWallet]:
        """Get all loaded wallets."""
        return self._wallets.copy()
