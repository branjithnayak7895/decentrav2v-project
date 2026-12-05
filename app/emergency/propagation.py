"""Emergency propagation engine for DecentraV2V.

Handles the propagation of verified emergency messages through the
event bus with TTL-limited forwarding and duplicate prevention.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set

from app.communication.event_bus import EventBus, EventMessage
from app.emergency.verifier import EmergencyVerifier, VerificationResult
from app.models.emergency import EmergencyMessage

logger = logging.getLogger(__name__)


@dataclass
class PropagationRecord:
    """Record of an emergency propagation event."""
    event_id: str
    source_vehicle: str
    received_by: Set[str] = field(default_factory=set)
    verified_by: Set[str] = field(default_factory=set)
    rejected_by: Set[str] = field(default_factory=set)
    propagation_path: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


class PropagationEngine:
    """Manages emergency message propagation.

    Responsibilities:
    1. Receive emergency messages from the EventBus
    2. Verify messages using EmergencyVerifier
    3. Forward verified messages to other vehicles
    4. Track propagation paths
    5. Enforce TTL limits
    6. Prevent duplicate processing
    """

    def __init__(
        self,
        vehicle_id: str,
        event_bus: EventBus,
        verifier: EmergencyVerifier,
        wallet_address: str = "",
    ):
        """Initialize the propagation engine.

        Args:
            vehicle_id: The ID of this vehicle.
            event_bus: The shared EventBus.
            verifier: The vehicle's emergency verifier.
            wallet_address: This vehicle's wallet address.
        """
        self.vehicle_id = vehicle_id
        self.event_bus = event_bus
        self.verifier = verifier
        self.wallet_address = wallet_address

        self.propagation_records: Dict[str, PropagationRecord] = {}
        self._on_verified_callbacks: List[Callable[[EmergencyMessage, VerificationResult], None]] = []
        self._on_rejected_callbacks: List[Callable[[EmergencyMessage, str], None]] = []

        # Subscribe to emergency topic
        self.event_bus.subscribe(EventBus.TOPIC_EMERGENCY, self._handle_emergency)

        logger.info("PropagationEngine initialized for %s", vehicle_id)

    def on_verified(self, callback: Callable[[EmergencyMessage, VerificationResult], None]) -> None:
        """Register callback for verified emergencies."""
        self._on_verified_callbacks.append(callback)

    def on_rejected(self, callback: Callable[[EmergencyMessage, str], None]) -> None:
        """Register callback for rejected messages."""
        self._on_rejected_callbacks.append(callback)

    def _handle_emergency(self, event: EventMessage) -> None:
        """Handle an incoming emergency message from the EventBus."""
        message: EmergencyMessage = event.data

        # Don't process our own messages
        if message.vehicle_id == self.vehicle_id:
            return

        logger.info(
            "Emergency received by %s from %s: event=%s",
            self.vehicle_id,
            message.vehicle_id,
            message.event_id[:18] + "...",
        )

        # Get blockchain record if available
        blockchain_record = None
        if hasattr(self, '_blockchain_record_provider') and self._blockchain_record_provider:
            blockchain_record = self._blockchain_record_provider(message.event_id)

        # Verify the message
        result = self.verifier.verify(message, blockchain_record)

        # Update propagation record
        if message.event_id not in self.propagation_records:
            self.propagation_records[message.event_id] = PropagationRecord(
                event_id=message.event_id,
                source_vehicle=message.vehicle_id,
            )
        record = self.propagation_records[message.event_id]
        record.received_by.add(self.vehicle_id)

        if result.verified:
            record.verified_by.add(self.vehicle_id)
            record.propagation_path.append(self.vehicle_id)

            # Notify callbacks
            for callback in self._on_verified_callbacks:
                try:
                    callback(message, result)
                except Exception as e:
                    logger.error("Verified callback error: %s", e)

            # Propagate if TTL allows
            self._propagate(message)
        else:
            record.rejected_by.add(self.vehicle_id)
            logger.warning(
                "Emergency REJECTED by %s: %s",
                self.vehicle_id,
                result.reason,
            )

            # Notify rejection callbacks
            for callback in self._on_rejected_callbacks:
                try:
                    callback(message, result.reason)
                except Exception as e:
                    logger.error("Rejected callback error: %s", e)

    def _propagate(self, message: EmergencyMessage) -> None:
        """Propagate a verified emergency message to other vehicles."""
        # Check TTL
        if message.hop_count >= message.ttl - 1:
            logger.debug(
                "Not propagating %s: TTL limit reached (%d/%d)",
                message.event_id[:18] + "...",
                message.hop_count,
                message.ttl,
            )
            return

        # Create propagated message with incremented hop count
        propagated = EmergencyMessage(
            event_id=message.event_id,
            payload=message.payload,
            data_hash=message.data_hash,
            signature=message.signature,
            vehicle_address=message.vehicle_address,
            vehicle_id=message.vehicle_id,
            timestamp=message.timestamp,
            ttl=message.ttl,
            hop_count=message.hop_count + 1,
        )

        # Publish to event bus
        self.event_bus.publish(
            topic=EventBus.TOPIC_EMERGENCY,
            data=propagated,
            sender_id=self.vehicle_id,
        )

        logger.info(
            "Emergency PROPAGATED by %s: event=%s (hop %d/%d)",
            self.vehicle_id,
            message.event_id[:18] + "...",
            propagated.hop_count,
            propagated.ttl,
        )

    def set_blockchain_record_provider(
        self, provider: Callable[[str], Optional[dict]]
    ) -> None:
        """Set a function to retrieve blockchain records for verification."""
        self._blockchain_record_provider = provider

    def get_propagation_stats(self) -> dict:
        """Get statistics about emergency propagation."""
        total_verified = sum(
            len(r.verified_by) for r in self.propagation_records.values()
        )
        total_rejected = sum(
            len(r.rejected_by) for r in self.propagation_records.values()
        )
        return {
            "total_emergencies": len(self.propagation_records),
            "total_verified_by": total_verified,
            "total_rejected_by": total_rejected,
            "processed_events": len(self.verifier.processed_events),
        }
