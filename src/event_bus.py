import json
import os
import queue
import threading
from typing import List
import redis


_LOCAL_QUEUES_LOCK = threading.Lock()
_LOCAL_QUEUES: List[queue.Queue] = []


class EventBus:
    """
    AEGIS Alert Event Bus.
    Publishes real-time alerts to Redis Pub/Sub when available, and automatically
    falls back to an in-process thread-safe queue when Redis is offline so WebSocket
    live alerts work seamlessly in standalone deployments.
    """

    def __init__(
        self,
        host=None,
        port=None,
        channel="aegis_alerts"
    ):
        self.host = host or os.environ.get("REDIS_HOST", "localhost")
        self.port = int(port or os.environ.get("REDIS_PORT", 6379))
        self.channel = channel

        self.client = redis.Redis(
            host=self.host,
            port=self.port,
            decode_responses=True,
            socket_connect_timeout=1.5
        )
        self._redis_available = None

    def is_redis_connected(self) -> bool:
        try:
            self.client.ping()
            self._redis_available = True
            return True
        except Exception:
            self._redis_available = False
            return False

    def publish_alert(self, alert):
        message = json.dumps(alert)
        published_redis = False

        try:
            self.client.publish(self.channel, message)
            published_redis = True
            self._redis_available = True
        except Exception:
            self._redis_available = False

        # Always notify in-memory local listeners if Redis isn't connected
        if not published_redis:
            with _LOCAL_QUEUES_LOCK:
                for q in _LOCAL_QUEUES:
                    try:
                        q.put_nowait(alert)
                    except queue.Full:
                        pass

        if alert.get("alert_id"):
            print(f"[EVENT BUS] Alert published: {alert['alert_id']} ({'Redis' if published_redis else 'Local'})")
        else:
            print(
                f"[EVENT BUS] Incident published: {alert['activity']} | "
                f"{alert['threat_level']} | Track: {alert['track_id']} ({'Redis' if published_redis else 'Local'})"
            )

    def subscribe(self):
        pubsub = self.client.pubsub()
        pubsub.subscribe(self.channel)
        print(f"[REDIS] Listening on channel: {self.channel}")
        return pubsub

    @staticmethod
    def subscribe_local() -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=500)
        with _LOCAL_QUEUES_LOCK:
            _LOCAL_QUEUES.append(q)
        return q

    @staticmethod
    def unsubscribe_local(q: queue.Queue):
        with _LOCAL_QUEUES_LOCK:
            if q in _LOCAL_QUEUES:
                _LOCAL_QUEUES.remove(q)
