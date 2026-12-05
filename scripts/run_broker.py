#!/usr/bin/env python3
"""WebSocket message broker for multi-terminal DecentraV2V vehicles.

Run this in a dedicated terminal:
    python scripts/run_broker.py

Vehicles connect as clients and communicate through this broker.
The broker routes messages between vehicles by topic.
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import sys
from typing import Dict, Set

try:
    import websockets
    from websockets.server import serve, WebSocketServerProtocol
except ImportError:
    print("ERROR: websockets not installed. Run: pip install websockets")
    sys.exit(1)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] broker: %(message)s",
)
logger = logging.getLogger("broker")

# ─── Broker State ──────────────────────────────────────────────────────────

# topic → set of connected websocket clients
subscriptions: Dict[str, Set[WebSocketServerProtocol]] = {}
# websocket client → set of subscribed topics
client_topics: Dict[WebSocketServerProtocol, Set[str]] = {}
# all connected clients
all_clients: Set[WebSocketServerProtocol] = set()

# Message counter for unique IDs
message_counter = 0


async def handle_client(websocket: WebSocketServerProtocol) -> None:
    """Handle a connected vehicle client."""
    client_id = f"client-{id(websocket)}"
    logger.info("Vehicle connected: %s", client_id)
    all_clients.add(websocket)
    client_topics[websocket] = set()

    try:
        async for raw in websocket:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("Invalid JSON from %s", client_id)
                continue

            msg_type = msg.get("type")

            if msg_type == "subscribe":
                topic = msg.get("topic", "")
                if topic not in subscriptions:
                    subscriptions[topic] = set()
                subscriptions[topic].add(websocket)
                client_topics[websocket].add(topic)
                logger.info(
                    "  %s subscribed to '%s' (total: %d)",
                    client_id,
                    topic,
                    len(subscriptions[topic]),
                )

            elif msg_type == "unsubscribe":
                topic = msg.get("topic", "")
                if topic in subscriptions:
                    subscriptions[topic].discard(websocket)
                client_topics[websocket].discard(topic)
                logger.info("  %s unsubscribed from '%s'", client_id, topic)

            elif msg_type == "publish":
                global message_counter
                message_counter += 1
                topic = msg.get("topic", "")
                sender_id = msg.get("sender_id", "unknown")

                # Build outgoing message
                outgoing = {
                    "type": "message",
                    "topic": topic,
                    "data": msg.get("data"),
                    "sender_id": sender_id,
                    "message_id": f"msg-{message_counter}",
                }

                # Deliver to all subscribers of this topic (except sender)
                subscribers = subscriptions.get(topic, set())
                delivered = 0
                for subscriber in subscribers:
                    if subscriber is not websocket:
                        try:
                            await subscriber.send(json.dumps(outgoing))
                            delivered += 1
                        except Exception:
                            pass

                logger.info(
                    "  [%s] '%s' from %s -> %d recipients",
                    outgoing["message_id"],
                    topic,
                    sender_id,
                    delivered,
                )

            elif msg_type == "list_topics":
                topics_info = {
                    topic: len(clients)
                    for topic, clients in subscriptions.items()
                }
                await websocket.send(
                    json.dumps({"type": "topics_list", "topics": topics_info})
                )

            else:
                logger.warning("Unknown message type from %s: %s", client_id, msg_type)

    except websockets.ConnectionClosed:
        pass
    finally:
        # Clean up
        all_clients.discard(websocket)
        for topic in client_topics.pop(websocket, set()):
            if topic in subscriptions:
                subscriptions[topic].discard(websocket)
        logger.info("Vehicle disconnected: %s", client_id)


async def status_printer() -> None:
    """Periodically print broker status."""
    while True:
        await asyncio.sleep(10)
        if all_clients:
            topics_str = ", ".join(
                f"{t}({len(c)})" for t, c in subscriptions.items() if c
            )
            logger.info(
                "Status: %d clients connected | Topics: %s | Messages: %d",
                len(all_clients),
                topics_str or "none",
                message_counter,
            )


async def main() -> None:
    """Start the WebSocket broker server."""
    host = "127.0.0.1"
    port = 8765

    print("=" * 60)
    print("  DecentraV2V WebSocket Broker")
    print("=" * 60)
    print(f"  Listening on: ws://{host}:{port}")
    print(f"  Vehicles should connect to: ws://{host}:{port}")
    print()
    print("  Press Ctrl+C to stop")
    print("=" * 60)
    print()

    # Start status printer
    asyncio.create_task(status_printer())

    async with serve(handle_client, host, port):
        await asyncio.Future()  # Run forever


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBroker stopped.")
