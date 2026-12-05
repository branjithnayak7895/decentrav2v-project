"""Network-based EventBus using WebSocket for multi-process vehicle communication.

Unlike the in-memory EventBus, this connects to a central WebSocket broker
so vehicles running in separate terminals/processes can communicate.

Usage:
    bus = NetworkEventBus(broker_url="ws://127.0.0.1:8765")
    await bus.connect()
    bus.subscribe("emergency", my_callback)
    await bus.publish("emergency", data=..., sender_id="CAR-001")
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    import websockets
    from websockets.client import connect
except ImportError:
    websockets = None  # Will fail at runtime if not installed


# Type alias for subscriber callbacks
SubscriberCallback = Callable[[Any], None]


class NetworkEventBus:
    """WebSocket-based EventBus for cross-process vehicle communication.

    Connects to a WebSocket broker server that routes messages between
    vehicles running in separate terminals.
    """

    # Standard topics (same as in-memory EventBus)
    TOPIC_VEHICLE_STATE = "vehicle_state"
    TOPIC_EMERGENCY = "emergency"
    TOPIC_EMERGENCY_VERIFIED = "emergency_verified"

    def __init__(self, broker_url: str = "ws://127.0.0.1:8765"):
        """Initialize the network event bus.

        Args:
            broker_url: WebSocket URL of the message broker.
        """
        if websockets is None:
            raise ImportError(
                "websockets package not installed. Run: pip install websockets"
            )

        self.broker_url = broker_url
        self._ws = None
        self._subscribers: Dict[str, List[SubscriberCallback]] = defaultdict(list)
        self._connected = False
        self._running = False
        self._receive_task: Optional[asyncio.Task] = None
        self._lock = threading.Lock()

    async def connect(self) -> None:
        """Connect to the WebSocket broker."""
        try:
            self._ws = await websockets.connect(self.broker_url)
            self._connected = True
            self._running = True
            logger.info("Connected to broker at %s", self.broker_url)

            # Start receiving messages in background
            self._receive_task = asyncio.create_task(self._receive_loop())

        except Exception as e:
            logger.error("Failed to connect to broker: %s", e)
            raise

    async def disconnect(self) -> None:
        """Disconnect from the broker."""
        self._running = False
        if self._receive_task:
            self._receive_task.cancel()
        if self._ws:
            await self._ws.close()
        self._connected = False
        logger.info("Disconnected from broker")

    @property
    def is_connected(self) -> bool:
        return self._connected

    def subscribe(self, topic: str, callback: SubscriberCallback) -> None:
        """Subscribe to a topic.

        Args:
            topic: The topic to subscribe to.
            callback: Function to call when a message is received.
        """
        with self._lock:
            self._subscribers[topic].append(callback)

        # Send subscribe message to broker
        if self._ws and self._connected:
            asyncio.ensure_future(self._send_subscribe(topic))

    async def _send_subscribe(self, topic: str) -> None:
        """Send subscribe command to broker."""
        try:
            await self._ws.send(
                json.dumps({"type": "subscribe", "topic": topic})
            )
        except Exception as e:
            logger.error("Failed to subscribe to '%s': %s", topic, e)

    async def publish(
        self, topic: str, data: Any, sender_id: str
    ) -> None:
        """Publish a message to a topic.

        Args:
            topic: The topic to publish to.
            data: The message payload (must be JSON-serializable).
            sender_id: The ID of the sender vehicle.
        """
        if not self._ws or not self._connected:
            logger.error("Cannot publish: not connected to broker")
            return

        # Serialize data if it's a dataclass or complex object
        if hasattr(data, "to_dict"):
            serialized_data = data.to_dict()
        elif hasattr(data, "__dict__"):
            serialized_data = data.__dict__
        else:
            serialized_data = data

        msg = {
            "type": "publish",
            "topic": topic,
            "data": serialized_data,
            "sender_id": sender_id,
        }

        try:
            await self._ws.send(json.dumps(msg))
        except Exception as e:
            logger.error("Failed to publish to '%s': %s", topic, e)

    async def _receive_loop(self) -> None:
        """Continuously receive messages from the broker."""
        try:
            async for raw in self._ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                if msg.get("type") == "message":
                    topic = msg.get("topic", "")
                    sender_id = msg.get("sender_id", "unknown")

                    with self._lock:
                        callbacks = list(self._subscribers.get(topic, []))

                    # Create a simple message object for callbacks
                    callback_msg = _BusMessage(
                        topic=topic,
                        data=msg.get("data"),
                        sender_id=sender_id,
                        message_id=msg.get("message_id", ""),
                    )

                    for callback in callbacks:
                        try:
                            callback(callback_msg)
                        except Exception as e:
                            logger.error(
                                "Callback error on topic '%s': %s", topic, e
                            )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error("Receive loop error: %s", e)
        finally:
            self._connected = False


class _BusMessage:
    """Simple message object for received messages."""

    def __init__(self, topic: str, data: Any, sender_id: str, message_id: str):
        self.topic = topic
        self.data = data
        self.sender_id = sender_id
        self.message_id = message_id
        self.timestamp = time.time()
