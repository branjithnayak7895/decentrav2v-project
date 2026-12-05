"""In-memory event bus for vehicle information exchange.

This simulates the V2X (Vehicle-to-Everything) communication layer
without implementing any actual network protocols (TCP/UDP/WebSocket/MQTT).

The decentralization comes from independent vehicle identities,
wallets, signatures, and blockchain records — NOT from this event bus.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class EventMessage:
    """A message on the event bus."""
    topic: str
    data: Any
    sender_id: str
    timestamp: float = field(default_factory=time.time)
    message_id: str = ""


# Type alias for subscriber callbacks
SubscriberCallback = Callable[[EventMessage], None]


class EventBus:
    """In-memory pub/sub event bus for vehicle communication.

    Topics:
    - "vehicle_state": Normal vehicle state updates (not on blockchain)
    - "emergency": Signed emergency messages for verification
    - "emergency_verified": Confirmed emergencies after verification
    """

    # Standard topics
    TOPIC_VEHICLE_STATE = "vehicle_state"
    TOPIC_EMERGENCY = "emergency"
    TOPIC_EMERGENCY_VERIFIED = "emergency_verified"

    def __init__(self):
        """Initialize the event bus."""
        self._subscribers: Dict[str, List[SubscriberCallback]] = defaultdict(list)
        self._message_log: List[EventMessage] = []
        self._message_counter: int = 0

        logger.info("EventBus initialized")

    def subscribe(self, topic: str, callback: SubscriberCallback) -> None:
        """Subscribe to a topic.

        Args:
            topic: The topic to subscribe to.
            callback: Function to call when a message is published.
        """
        self._subscribers[topic].append(callback)
        logger.debug("Subscriber added to topic '%s'", topic)

    def unsubscribe(self, topic: str, callback: SubscriberCallback) -> None:
        """Unsubscribe from a topic."""
        if topic in self._subscribers:
            self._subscribers[topic] = [
                cb for cb in self._subscribers[topic] if cb != callback
            ]

    def publish(self, topic: str, data: Any, sender_id: str) -> EventMessage:
        """Publish a message to a topic.

        All subscribers to this topic will receive the message.

        Args:
            topic: The topic to publish to.
            data: The message payload.
            sender_id: The ID of the sender.

        Returns:
            The published EventMessage.
        """
        self._message_counter += 1
        message = EventMessage(
            topic=topic,
            data=data,
            sender_id=sender_id,
            timestamp=time.time(),
            message_id=f"msg-{self._message_counter}",
        )

        self._message_log.append(message)

        # Deliver to all subscribers
        subscribers = self._subscribers.get(topic, [])
        for callback in subscribers:
            try:
                callback(message)
            except Exception as e:
                logger.error(
                    "Error delivering message to subscriber on topic '%s': %s",
                    topic,
                    e,
                )

        logger.debug(
            "Published message '%s' on topic '%s' from %s",
            message.message_id,
            topic,
            sender_id,
        )
        return message

    def get_message_count(self, topic: Optional[str] = None) -> int:
        """Get the count of messages, optionally filtered by topic."""
        if topic is None:
            return len(self._message_log)
        return sum(1 for m in self._message_log if m.topic == topic)

    def get_recent_messages(self, topic: str, limit: int = 10) -> List[EventMessage]:
        """Get the most recent messages on a topic."""
        topic_messages = [m for m in self._message_log if m.topic == topic]
        return topic_messages[-limit:]

    def clear_log(self) -> None:
        """Clear the message log."""
        self._message_log.clear()
        self._message_counter = 0
