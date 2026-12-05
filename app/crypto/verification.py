"""Signature and hash verification for emergency messages.

Verifies that:
1. The data hash matches the payload (integrity).
2. The signature was created by the claimed vehicle's private key (authenticity).
3. The signer matches the claimed vehicle address (identity).
"""

from __future__ import annotations

import logging

from app.crypto.hashing import sha256_hash
from app.crypto.signing import recover_signer

logger = logging.getLogger(__name__)


def verify_hash(payload_bytes: bytes, expected_hash: str) -> bool:
    """Verify that a payload matches its expected SHA-256 hash.

    Args:
        payload_bytes: The raw ABI-encoded payload.
        expected_hash: The expected hex-encoded hash (with or without 0x).

    Returns:
        True if hashes match, False otherwise.
    """
    if not expected_hash.startswith("0x"):
        expected_hash = "0x" + expected_hash

    computed_hash = sha256_hash(payload_bytes)
    match = computed_hash.lower() == expected_hash.lower()

    if not match:
        logger.warning(
            "Hash mismatch! computed=%s expected=%s",
            computed_hash[:22] + "...",
            expected_hash[:22] + "...",
        )
    return match


def verify_signature(data_hash: str, signature: str, expected_address: str) -> bool:
    """Verify that a signature was created by the expected address.

    Recovers the signer address from the signature and compares it
    to the expected vehicle wallet address.

    Args:
        data_hash: The original SHA-256 hash that was signed.
        signature: The ECDSA signature.
        expected_address: The expected signer's Ethereum address.

    Returns:
        True if the signer matches, False otherwise.
    """
    if not expected_address.startswith("0x"):
        expected_address = "0x" + expected_address

    try:
        recovered_address = recover_signer(data_hash, signature)
        match = recovered_address.lower() == expected_address.lower()

        if not match:
            logger.warning(
                "Signature verification failed! recovered=%s expected=%s",
                recovered_address[:22] + "...",
                expected_address[:22] + "...",
            )
        return match
    except Exception as e:
        logger.error("Signature verification error: %s", e)
        return False


def verify_emergency_message(
    payload_bytes: bytes,
    data_hash: str,
    signature: str,
    vehicle_address: str,
) -> tuple[bool, str]:
    """Perform complete emergency message verification.

    This is the main verification function used by receiving vehicles.
    It checks both hash integrity and signature authenticity.

    Args:
        payload_bytes: The raw ABI-encoded emergency payload.
        data_hash: The claimed SHA-256 hash.
        signature: The ECDSA signature.
        vehicle_address: The claimed sender's Ethereum address.

    Returns:
        Tuple of (is_valid, reason) where reason explains the result.
    """
    # Step 1: Verify hash integrity
    if not verify_hash(payload_bytes, data_hash):
        return False, "HASH_MISMATCH - Data has been tampered with"

    # Step 2: Verify signature authenticity
    if not verify_signature(data_hash, signature, vehicle_address):
        return False, "SIGNATURE_INVALID - Signature does not match claimed vehicle"

    return True, "VERIFIED"
