"""Emergency event data model for DecentraV2V."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Optional


class EmergencySeverity(enum.Enum):
    """Severity levels for emergency events."""
    WARNING = 1
    MAJOR = 2
    CRITICAL = 3


@dataclass
class EmergencyEvent:
    """Emergency event data structure.

    This represents a critical event (e.g., accident) that must be
    cryptographically signed and recorded on the blockchain.

    Attributes:
        event_id: Unique SHA-256 derived identifier (hex string).
        vehicle_id: The originating vehicle's ID.
        vehicle_address: The originating vehicle's wallet address.
        location: (latitude, longitude) tuple.
        speed: Vehicle speed at the time of the event (km/h).
        severity: Emergency severity level.
        timestamp: Unix timestamp of the event.
        nonce: Random nonce to ensure event_id uniqueness.
    """
    event_id: str
    vehicle_id: str
    vehicle_address: str
    location: tuple
    speed: float
    severity: EmergencySeverity
    timestamp: float
    nonce: int

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "event_id": self.event_id,
            "vehicle_id": self.vehicle_id,
            "vehicle_address": self.vehicle_address,
            "location": list(self.location),
            "speed": self.speed,
            "severity": self.severity.value,
            "timestamp": self.timestamp,
            "nonce": self.nonce,
        }


@dataclass
class EmergencyMessage:
    """Signed emergency message for broadcasting.

    This is the complete package that gets sent through the EventBus,
    containing the event data, its hash, and the digital signature.

    Attributes:
        event_id: Unique SHA-256 derived identifier.
        payload: The canonical encoded payload bytes.
        data_hash: SHA-256 hash of the canonical payload.
        signature: ECDSA signature (65 bytes, hex-encoded).
        vehicle_address: Sender's wallet address.
        vehicle_id: Sender's vehicle ID.
        timestamp: Unix timestamp.
        ttl: Time-to-live for propagation (hop limit).
        hop_count: Number of hops this message has taken.
    """
    event_id: str
    payload: bytes
    data_hash: str
    signature: str
    vehicle_address: str
    vehicle_id: str
    timestamp: float
    ttl: int = 3
    hop_count: int = 0

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "event_id": self.event_id,
            "vehicle_address": self.vehicle_address,
            "vehicle_id": self.vehicle_id,
            "data_hash": self.data_hash,
            "signature": self.signature,
            "timestamp": self.timestamp,
            "ttl": self.ttl,
            "hop_count": self.hop_count,
        }
