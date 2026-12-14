"""Change points for traffic, outages, maintenance and the day-to-day test."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from datetime import timedelta
import json


@dataclass(frozen=True)
class Rules:
    ratio_vendors: list[str]
    min_down_slots: int
    down_avail_sec: int
    merge_touching: bool
    maintenance_grace_minutes: int
    sleep_min_slots: int
    baseline_min_active_fraction: float
    baseline_min_mean_users: float

    @classmethod
    def read(cls, path):
        settings = cls(**json.loads(path.read_text(encoding="utf-8")))
        if min(settings.min_down_slots, settings.sleep_min_slots) < 1:
            raise ValueError("Runs require at least one interval")
        return settings

    def volume(self, previous, current, cell, slot):
        """A gap preserves the last real reading. Never synthesize a zero."""
        if previous is None:
            return 0
        if current < previous:
            return current
        return current - previous

    def prb(self, raw, vendor):
        if raw == "":
            return None
        percent = Decimal(raw) * (100 if vendor in self.ratio_vendors else 1)
        if not 0 <= percent <= 100:
            raise ValueError(f"Check PRB units for {vendor}: {raw}")
        return percent

    def down(self, available):
        return available == self.down_avail_sec

    def overlaps(self, next_start, end):
        return next_start < end or (self.merge_touching and next_start == end)

    def covers(self, start, end, window):
        grace = timedelta(minutes=self.maintenance_grace_minutes)
        return window[0] - grace <= start and end <= window[1] + grace

    def normally_busy(self, count, active, users):
        return (count >= self.sleep_min_slots and
                active >= self.baseline_min_active_fraction * count and
                users >= self.baseline_min_mean_users * count)


def two_places(number):
    return str(Decimal(number).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def gb(n):
    return two_places(Decimal(n) / 1_000_000_000)
