"""Server-Sent Events helpers backed by Redis Pub/Sub.

Workers publish progress JSON to Redis channels:
  - document:{id}:progress  → document pipeline events
  - material:{id}:progress  → material generation events

SSE endpoints subscribe and yield events to the client.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator

import redis.asyncio as aioredis

from backend.dependencies import get_redis

logger = logging.getLogger(__name__)

# Channel name templates
DOCUMENT_PROGRESS_CHANNEL = "document:{document_id}:progress"
MATERIAL_PROGRESS_CHANNEL = "material:{material_id}:progress"


def _format_sse(data: str, event: str | None = None) -> str:
    """Format a single SSE frame."""
    lines: list[str] = []
    if event:
        lines.append(f"event: {event}")
    lines.append(f"data: {data}")
    lines.append("")
    lines.append("")
    return "\n".join(lines)


async def subscribe_progress(
    channel_template: str,
    resource_id: uuid.UUID,
    *,
    timeout: float = 600.0,
    heartbeat_interval: float = 15.0,
) -> AsyncGenerator[str, None]:
    """Subscribe to a Redis Pub/Sub channel and yield SSE frames.

    Terminates when a message with `"done": true` is received,
    or after `timeout` seconds of total connection time.

    Sends a heartbeat comment every `heartbeat_interval` seconds to
    keep the connection alive through proxies.
    """
    redis_conn: aioredis.Redis = await get_redis()
    channel_name = channel_template.format(document_id=resource_id, material_id=resource_id)

    pubsub = redis_conn.pubsub()
    await pubsub.subscribe(channel_name)

    try:
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            now = asyncio.get_event_loop().time()
            if now >= deadline:
                yield _format_sse(json.dumps({"done": True, "reason": "timeout"}))
                break

            try:
                message = await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True),
                    timeout=heartbeat_interval,
                )
            except TimeoutError:
                # Send heartbeat comment to keep connection alive
                yield ": heartbeat\n\n"
                continue

            if message is None:
                yield ": heartbeat\n\n"
                continue

            if message["type"] != "message":
                continue

            raw_data = message["data"]
            if isinstance(raw_data, bytes):
                raw_data = raw_data.decode("utf-8")

            # Try to parse to check for "done" flag
            try:
                payload = json.loads(raw_data)
            except json.JSONDecodeError:
                payload = {}

            event_type = payload.get("event")
            yield _format_sse(raw_data, event=event_type)

            if payload.get("done"):
                break

    except asyncio.CancelledError:
        pass
    finally:
        await pubsub.unsubscribe(channel_name)
        await pubsub.aclose()


# ---------------------------------------------------------------------------
# Publisher helpers (used by ARQ workers)
# ---------------------------------------------------------------------------


async def publish_document_progress(
    redis_conn: aioredis.Redis,
    document_id: uuid.UUID,
    step: str,
    progress: float,
    message: str,
    *,
    done: bool = False,
) -> None:
    """Publish a document pipeline progress event."""
    channel = DOCUMENT_PROGRESS_CHANNEL.format(document_id=document_id)
    payload = json.dumps(
        {
            "step": step,
            "progress": progress,
            "message": message,
            "done": done,
        }
    )
    await redis_conn.publish(channel, payload)


async def publish_material_progress(
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
    step: str,
    progress: float,
    message: str,
    *,
    current_module: int | None = None,
    total_modules: int | None = None,
    done: bool = False,
) -> None:
    """Publish a material generation progress event."""
    channel = MATERIAL_PROGRESS_CHANNEL.format(material_id=material_id)
    payload: dict = {
        "step": step,
        "progress": progress,
        "message": message,
        "done": done,
    }
    if current_module is not None:
        payload["current_module"] = current_module
    if total_modules is not None:
        payload["total_modules"] = total_modules
    await redis_conn.publish(channel, json.dumps(payload))
