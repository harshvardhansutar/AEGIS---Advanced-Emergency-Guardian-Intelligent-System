import json
import asyncio
import queue

from src.event_bus import EventBus
from api.websocket_manager import ConnectionManager


class RedisAlertListener:

    def __init__(self, connection_manager: ConnectionManager):
        self.connection_manager = connection_manager
        self.event_bus = EventBus()

    async def start(self):
        local_queue = self.event_bus.subscribe_local()
        pubsub = None

        if self.event_bus.is_redis_connected():
            try:
                pubsub = self.event_bus.subscribe()
                print("[ALERT LISTENER] Connected to Redis pub/sub.")
            except Exception as e:
                print(f"[ALERT LISTENER] Redis subscribe failed ({e}); using local fallback.")
                pubsub = None
        else:
            print("[ALERT LISTENER] Redis not detected; running in standalone local alert mode.")

        try:
            while True:
                # 1. Drain any local fallback alerts
                while True:
                    try:
                        local_alert = local_queue.get_nowait()
                        await self.connection_manager.broadcast(local_alert)
                    except queue.Empty:
                        break

                # 2. Poll Redis if connected
                if pubsub is not None:
                    try:
                        message = await asyncio.to_thread(
                            pubsub.get_message,
                            ignore_subscribe_messages=True,
                            timeout=0.5
                        )
                        if message and message.get("type") == "message":
                            alert = json.loads(message["data"])
                            await self.connection_manager.broadcast(alert)
                    except Exception:
                        pubsub = None
                        await asyncio.sleep(0.5)
                else:
                    await asyncio.sleep(0.2)
        finally:
            self.event_bus.unsubscribe_local(local_queue)
