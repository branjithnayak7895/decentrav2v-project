"""ECDSA digital signature creation using eth-account.

Signs emergency event hashes with the vehicle's private key.
The signature is an Ethereum-compatible ECDSA signature.
"""

from __future__ import annotations

from eth_account import Account
from eth_account.messages import encode_defunct


def sign_data(data_hash: str, private_key: str) -> str:
    """Sign a SHA-256 hash using the vehicle's private key.

    Uses Ethereum's personal_sign (EIP-191) which prefixes the message
    with "\\x19Ethereum Signed Message:\\n32" before signing.

    Args:
        data_hash: Hex-encoded SHA-256 hash (with 0x prefix).
        private_key: Hex-encoded private key (with 0x prefix).

    Returns:
        Hex-encoded ECDSA signature (with 0x prefix, 130 hex chars + 0x).
    """
    # Ensure hash is properly formatted
    if not data_hash.startswith("0x"):
        data_hash = "0x" + data_hash

    # Encode as Ethereum signed message (EIP-191)
    message = encode_defunct(bytes.fromhex(data_hash[2:]))
    signed = Account.sign_message(message, private_key)
    return signed.signature.hex()


def recover_signer(data_hash: str, signature: str) -> str:
    """Recover the signer's address from a signature and message hash.

    Uses ecrecover to determine which wallet signed the given hash.

    Args:
        data_hash: The original SHA-256 hash that was signed.
        signature: The ECDSA signature.

    Returns:
        Ethereum address of the signer (checksummed).
    """
    if not data_hash.startswith("0x"):
        data_hash = "0x" + data_hash
    if not signature.startswith("0x"):
        signature = "0x" + signature

    message = encode_defunct(bytes.fromhex(data_hash[2:]))
    recovered = Account.recover_message(message, signature=bytes.fromhex(signature[2:]))
    return recovered
