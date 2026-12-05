"""SHA-256 hashing for emergency payloads.

Uses SHA-256 for payload integrity verification.
The payload is ABI-encoded before hashing to ensure deterministic output.
"""

from __future__ import annotations

import hashlib

import eth_abi
from web3 import Web3


def encode_emergency_payload(
    event_id: bytes,
    vehicle_address: str,
    latitude: float,
    longitude: float,
    speed: float,
    severity: int,
    timestamp: int,
) -> bytes:
    """Encode emergency payload using Ethereum ABI encoding.

    This produces a deterministic binary representation of the
    emergency data suitable for hashing and signing.

    Args:
        event_id: 32-byte event identifier.
        vehicle_address: Ethereum address of the originating vehicle.
        latitude: Vehicle latitude at event time.
        longitude: Vehicle longitude at event time.
        speed: Vehicle speed at event time (km/h).
        severity: Emergency severity (1=WARNING, 2=MAJOR, 3=CRITICAL).
        timestamp: Unix timestamp of the event.

    Returns:
        ABI-encoded bytes ready for SHA-256 hashing.
    """
    # ABI-encode: (bytes32, address, int256, int256, uint256, uint8, uint256)
    encoded = eth_abi.encode(
        ["bytes32", "address", "int256", "int256", "uint256", "uint8", "uint256"],
        [
            event_id,
            Web3.to_checksum_address(vehicle_address),
            int(latitude * 1e6),   # encode as scaled integer for determinism
            int(longitude * 1e6),
            int(speed * 100),      # encode with 2 decimal precision
            severity,
            timestamp,
        ],
    )
    return encoded


def sha256_hash(data: bytes) -> str:
    """Compute SHA-256 hash of arbitrary data.

    Args:
        data: Raw bytes to hash.

    Returns:
        Hex-encoded hash string with 0x prefix (e.g., '0x9c22ff5f...').
    """
    digest = hashlib.sha256(data).digest()
    return "0x" + digest.hex()


def generate_event_id(vehicle_address: str, timestamp: float, nonce: int) -> str:
    """Generate a collision-resistant unique event identifier.

    The event_id is derived from the vehicle address, timestamp, and a
    random nonce using SHA-256.

    Args:
        vehicle_address: Ethereum address of the originating vehicle.
        timestamp: Unix timestamp.
        nonce: Random nonce for uniqueness.

    Returns:
        Hex-encoded 32-byte event ID with 0x prefix.
    """
    raw = eth_abi.encode(
        ["address", "uint256", "uint256"],
        [
            Web3.to_checksum_address(vehicle_address),
            int(timestamp),
            nonce,
        ],
    )
    return "0x" + hashlib.sha256(raw).hexdigest()
