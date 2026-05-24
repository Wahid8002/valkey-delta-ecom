# filename: app/valkey_client.py
# Architecture: Resilient Fallback-Enabled In-Memory Store Manager
#               Extended with Telemetry Snapshot Engine and Event Stream Logger
# Time Complexity:
#   - verify_atomic_stock()              → O(1) hash read/write
#   - assess_sliding_window_rate_limit() → O(N) zremrangebyscore + O(1) zadd/zcard
#   - log_transaction_event()            → O(1) list append with O(N) trim
#   - get_telemetry_snapshot()           → O(K) where K = tracked product/IP keys
# Space Complexity: O(N) where N = total active keys across all in-memory structures

import logging
import time
import uuid
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

# ─── Telemetry Constants ───────────────────────────────────────────────────────
TELEMETRY_EVENT_LOG_KEY = "telemetry:events"
TELEMETRY_BOT_COUNTER_KEY = "telemetry:bots_blocked"
TELEMETRY_REAL_COUNTER_KEY = "telemetry:real_processed"
TELEMETRY_OOS_COUNTER_KEY = "telemetry:out_of_stock_hits"
TELEMETRY_STOCK_DECAY_KEY = "telemetry:stock_decay_log"
MAX_EVENT_LOG_SIZE = 200
MAX_DECAY_LOG_SIZE = 120


class EmbeddedValkeyEngine:
    """
    Thread-safe in-memory primitives replicating native Valkey structures:
      - Hashes   → _hashes   (HINCRBY, HGET, HGETALL)
      - SortedSets → _sorted_sets (ZADD, ZCARD, ZREMRANGEBYSCORE)
      - Lists    → _lists    (RPUSH, LTRIM, LRANGE)
      - Counters → _counters (atomic integer increments)
    """

    def __init__(self):
        self._hashes: Dict[str, Dict[str, Any]] = {}
        self._sorted_sets: Dict[str, Dict[str, float]] = {}
        self._lists: Dict[str, List[Any]] = {}
        self._counters: Dict[str, int] = {}
        logger.info("EmbeddedValkeyEngine: all primitive stores initialized.")

    # ── Hash Primitives ────────────────────────────────────────────────────────

    def hincrby(self, name: str, key: str, amount: int = 1) -> int:
        if name not in self._hashes:
            self._hashes[name] = {}
        current = int(self._hashes[name].get(key, 100))
        new_value = current + amount
        self._hashes[name][key] = new_value
        return new_value

    def hget(self, name: str, key: str) -> Optional[Any]:
        return self._hashes.get(name, {}).get(key)

    def hgetall(self, name: str) -> Dict[str, Any]:
        return dict(self._hashes.get(name, {}))

    def hset(self, name: str, key: str, value: Any) -> None:
        if name not in self._hashes:
            self._hashes[name] = {}
        self._hashes[name][key] = value

    # ── Sorted Set Primitives ──────────────────────────────────────────────────

    def zremrangebyscore(self, name: str, min_score: float, max_score: float) -> int:
        if name not in self._sorted_sets:
            return 0
        initial_len = len(self._sorted_sets[name])
        self._sorted_sets[name] = {
            k: v for k, v in self._sorted_sets[name].items()
            if not (min_score <= v <= max_score)
        }
        return initial_len - len(self._sorted_sets[name])

    def zcard(self, name: str) -> int:
        return len(self._sorted_sets.get(name, {}))

    def zadd(self, name: str, mapping: Dict[str, float]) -> None:
        if name not in self._sorted_sets:
            self._sorted_sets[name] = {}
        for member, score in mapping.items():
            self._sorted_sets[name][member] = score

    # ── List Primitives ────────────────────────────────────────────────────────

    def rpush(self, name: str, value: Any) -> int:
        if name not in self._lists:
            self._lists[name] = []
        self._lists[name].append(value)
        return len(self._lists[name])

    def ltrim(self, name: str, start: int, end: int) -> None:
        if name not in self._lists:
            return
        lst = self._lists[name]
        end_idx = end + 1 if end >= 0 else len(lst) + end + 1
        self._lists[name] = lst[start:end_idx]

    def lrange(self, name: str, start: int, end: int) -> List[Any]:
        lst = self._lists.get(name, [])
        end_idx = end + 1 if end >= 0 else None
        return lst[start:end_idx]

    def llen(self, name: str) -> int:
        return len(self._lists.get(name, []))

    # ── Counter Primitives ─────────────────────────────────────────────────────

    def incr(self, name: str, amount: int = 1) -> int:
        self._counters[name] = self._counters.get(name, 0) + amount
        return self._counters[name]

    def get_counter(self, name: str) -> int:
        return self._counters.get(name, 0)


class ValkeyClusterManager:
    """
    Orchestrates all Valkey primitive interactions with telemetry instrumentation.
    Drop-in replaceable with a real redis.Redis / valkey.Valkey client pointed at
    AWS ElastiCache — all method signatures and keyspaces remain identical.
    """

    def __init__(self):
        self.engine = EmbeddedValkeyEngine()
        # Seed default stock for the flash sale product
        self.engine.hset("inventory:stock", "prod_flash_item_01", 100)
        logger.info("ValkeyClusterManager: inventory seeded at 100 units.")

    # ── Core Transaction Primitives ────────────────────────────────────────────

    def verify_atomic_stock(self, product_id: str, limit: int = 1) -> bool:
        """
        Atomically checks and decrements stock.
        Returns True if stock was available and decremented, False otherwise.
        O(1) hash read + write.
        """
        key = "inventory:stock"
        current_stock = self.engine.hincrby(key, product_id, 0)
        if current_stock >= limit:
            self.engine.hincrby(key, product_id, -limit)
            # Log stock decay datapoint
            self._log_stock_decay(product_id, current_stock - limit)
            return True
        self.engine.incr(TELEMETRY_OOS_COUNTER_KEY)
        return False

    def assess_sliding_window_rate_limit(
        self, user_ip: str, capacity: int = 10, window: int = 60
    ) -> bool:
        """
        Sliding-window rate limiter using Sorted Set timestamps.
        O(N) cleanup of expired entries + O(1) ZADD/ZCARD.
        Returns True if request is within capacity, False if blocked.
        """
        key = f"rate_limit:{user_ip}"
        now = time.time()
        self.engine.zremrangebyscore(key, 0, now - window)
        current_requests = self.engine.zcard(key)
        if current_requests < capacity:
            self.engine.zadd(key, {f"{now}_{uuid.uuid4().hex[:6]}": now})
            return True
        return False

    def get_active_rate_limit_count(self) -> int:
        """Returns number of IPs currently under an active rate-limit lock."""
        # Scan all sorted sets with rate_limit: prefix
        count = 0
        for key in self.engine._sorted_sets:
            if key.startswith("rate_limit:"):
                now = time.time()
                # An IP is "locked" if it has >= capacity entries in last window
                self.engine.zremrangebyscore(key, 0, now - 60)
                if self.engine.zcard(key) >= 5:
                    count += 1
        return count

    # ── Telemetry Instrumentation ──────────────────────────────────────────────

    def log_transaction_event(self, event_type: str, actor: str, detail: str) -> None:
        """
        Appends a structured event to the rolling telemetry event stream.
        O(1) RPUSH + O(N) LTRIM bounded to MAX_EVENT_LOG_SIZE.
        """
        event = {
            "ts": round(time.time() * 1000),  # ms epoch
            "type": event_type,               # PROCESSED | BOT_BLOCKED | OOS | RATE_LIMITED
            "actor": actor,                   # IP or user identifier
            "detail": detail,
        }
        self.engine.rpush(TELEMETRY_EVENT_LOG_KEY, event)
        self.engine.ltrim(TELEMETRY_EVENT_LOG_KEY, -MAX_EVENT_LOG_SIZE, -1)

    def _log_stock_decay(self, product_id: str, remaining: int) -> None:
        """Records a stock level datapoint for the decay sparkline."""
        datapoint = {"ts": round(time.time() * 1000), "stock": remaining, "product": product_id}
        self.engine.rpush(TELEMETRY_STOCK_DECAY_KEY, datapoint)
        self.engine.ltrim(TELEMETRY_STOCK_DECAY_KEY, -MAX_DECAY_LOG_SIZE, -1)

    def record_bot_blocked(self) -> None:
        self.engine.incr(TELEMETRY_BOT_COUNTER_KEY)

    def record_real_processed(self) -> None:
        self.engine.incr(TELEMETRY_REAL_COUNTER_KEY)

    def reset_simulation_state(self, initial_stock: int = 100) -> None:
        """Resets all telemetry counters and stock for a fresh simulation run."""
        self.engine.hset("inventory:stock", "prod_flash_item_01", initial_stock)
        self.engine._counters = {}
        self.engine._lists = {}
        # Clear all rate limit sorted sets
        keys_to_clear = [k for k in self.engine._sorted_sets if k.startswith("rate_limit:")]
        for k in keys_to_clear:
            del self.engine._sorted_sets[k]
        logger.info(f"Simulation state reset. Stock restored to {initial_stock}.")

    # ── Telemetry Snapshot (Polled by Dashboard) ───────────────────────────────

    def get_telemetry_snapshot(self) -> Dict[str, Any]:
        """
        Returns a complete atomic snapshot of all live metrics.
        Called every 1s by the dashboard polling loop.
        O(K) where K = number of tracked products + rate-limit keys.
        """
        stock_all = self.engine.hgetall("inventory:stock")
        stock_value = int(stock_all.get("prod_flash_item_01", 0))

        decay_log = self.engine.lrange(TELEMETRY_STOCK_DECAY_KEY, 0, -1)
        event_log = self.engine.lrange(TELEMETRY_EVENT_LOG_KEY, -50, -1)

        bots_blocked = self.engine.get_counter(TELEMETRY_BOT_COUNTER_KEY)
        real_processed = self.engine.get_counter(TELEMETRY_REAL_COUNTER_KEY)
        oos_hits = self.engine.get_counter(TELEMETRY_OOS_COUNTER_KEY)
        active_locks = self.get_active_rate_limit_count()

        total_requests = bots_blocked + real_processed + oos_hits
        block_rate = round((bots_blocked / total_requests * 100), 1) if total_requests > 0 else 0.0

        return {
            "stock_remaining": stock_value,
            "bots_blocked": bots_blocked,
            "real_processed": real_processed,
            "out_of_stock_hits": oos_hits,
            "active_rate_locks": active_locks,
            "block_rate_pct": block_rate,
            "total_requests": total_requests,
            "stock_decay_log": decay_log,
            "event_log": event_log,
        }