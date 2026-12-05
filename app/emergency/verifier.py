"""Emergency message verification for receiving vehicles.

Implements the multi-step verification process:
1. Check event ID
2. Check duplicate status
3. Check TTL
4. Check timestamp freshness
5. Check sender address
6. Check sender is registered
7. Verify digital signature
8. Recalculate payload hash
9. Compare hashes
10. Query blockchain
11. Compare blockchain hash
12. ACCEPT or REJECT
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Dict, Optional, Set

from app.blockchain.vehicle_registry import VehicleRegistryClient
from app.crypto.hashing import sha256_hash
from app.crypto.verification import verify_emergency_message, verify_hash, verify_signature
from app.models.emergency import EmergencyMessage

logger = logging.getLogger(__name__)


@dataclass
class VerificationConfig:
    """Configuration for emergency verification."""
    freshness_window: int = 300  # seconds
    default_ttl: int = 3
    check_blockchain: bool = True


@dataclass
class VerificationResult:
    """Result of an emergency verification attempt."""
    verified: bool
    reason: str
    event_id: str
    vehicle_id: str
    verification_steps: list = field(default_factory=list)


class EmergencyVerifier:
    """Verifies incoming emergency messages.

    Each receiving vehicle uses this to independently verify
    the authenticity and integrity of emergency messages.
    """

    def __init__(
        self,
        vehicle_id: str,
        vehicle_registry: Optional[VehicleRegistryClient] = None,
        config: Optional[VerificationConfig] = None,
    ):
        """Initialize the emergency verifier.

        Args:
            vehicle_id: The ID of the vehicle performing verification.
            vehicle_registry: Optional VehicleRegistry client for on-chain checks.
            config: Verification configuration.
        """
        self.vehicle_id = vehicle_id
        self.vehicle_registry = vehicle_registry
        self.config = config or VerificationConfig()
        self.processed_events: Set[str] = set()

    def verify(
        self,
        message: EmergencyMessage,
        blockchain_record: Optional[dict] = None,
    ) -> VerificationResult:
        """Perform complete emergency message verification.

        Args:
            message: The emergency message to verify.
            blockchain_record: Optional blockchain record for on-chain verification.

        Returns:
            VerificationResult with pass/fail and details.
        """
        steps = []

        # Step 1: Check event ID
        if not message.event_id or message.event_id == "0x" + "0" * 64:
            return self._fail("INVALID_EVENT_ID", steps)

        steps.append("✓ Event ID present")

        # Step 2: Check duplicate status
        if message.event_id in self.processed_events:
            return self._fail("DUPLICATE_EVENT - Already processed", steps)
        steps.append("✓ Not a duplicate")

        # Step 3: Check TTL
        if message.hop_count >= message.ttl:
            return self._fail("TTL_EXPIRED - Message has reached maximum hops", steps)
        steps.append(f"✓ TTL valid (hop {message.hop_count}/{message.ttl})")

        # Step 4: Check timestamp freshness
        age = time.time() - message.timestamp
        if age > self.config.freshness_window:
            return self._fail(
                f"EVENT_EXPIRED - Message is {age:.0f}s old (max: {self.config.freshness_window}s)",
                steps,
            )
        if age < -60:  # Allow 60s clock drift
            return self._fail("FUTURE_TIMESTAMP - Message timestamp is in the future", steps)
        steps.append(f"✓ Timestamp fresh ({age:.1f}s old)")

        # Step 5: Check sender address
        if not message.vehicle_address or message.vehicle_address == "0x" + "0" * 40:
            return self._fail("INVALID_SENDER - No valid sender address", steps)
        steps.append("✓ Sender address present")

        # Step 6: Check sender is registered (if VehicleRegistry available)
        if self.vehicle_registry:
            is_registered = self.vehicle_registry.is_address_registered(
                message.vehicle_address
            )
            if not is_registered:
                return self._fail(
                    "UNAUTHORIZED_VEHICLE - Sender wallet not registered",
                    steps,
                )
            steps.append("✓ Sender is registered on blockchain")

        # Step 7 & 8: Verify signature and hash
        is_valid, reason = verify_emergency_message(
            payload_bytes=message.payload,
            data_hash=message.data_hash,
            signature=message.signature,
            vehicle_address=message.vehicle_address,
        )
        if not is_valid:
            return self._fail(reason, steps)
        steps.append("✓ Digital signature verified")
        steps.append("✓ Data hash integrity verified")

        # Step 9: Query blockchain (if available)
        if self.config.check_blockchain and blockchain_record:
            on_chain_hash = blockchain_record.get("data_hash", "")
            if on_chain_hash.lower() != message.data_hash.lower():
                return self._fail(
                    "BLOCKCHAIN_HASH_MISMATCH - On-chain hash differs from message hash",
                    steps,
                )
            steps.append("✓ Blockchain hash matches")

            # Check if event is active
            if not blockchain_record.get("active", True):
                return self._fail("EVENT_RESOLVED - Emergency has been resolved", steps)
            steps.append("✓ Emergency is active on blockchain")

        # All checks passed
        self.processed_events.add(message.event_id)
        steps.append("✓ All verification steps passed")

        logger.info(
            "Emergency VERIFIED by %s: event=%s from %s",
            self.vehicle_id,
            message.event_id[:18] + "...",
            message.vehicle_id,
        )

        return VerificationResult(
            verified=True,
            reason="VERIFIED",
            event_id=message.event_id,
            vehicle_id=message.vehicle_id,
            verification_steps=steps,
        )

    def _fail(self, reason: str, steps: list) -> VerificationResult:
        """Create a failed verification result."""
        logger.warning(
            "Emergency REJECTED by %s: reason=%s",
            self.vehicle_id,
            reason,
        )
        return VerificationResult(
            verified=False,
            reason=reason,
            event_id="",
            vehicle_id="",
            verification_steps=steps,
        )

    def reset(self) -> None:
        """Reset processed events (for testing)."""
        self.processed_events.clear()
