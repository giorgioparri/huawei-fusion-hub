"""Tests for the alert about a source that is missing since startup.

The hub alerts when a source goes from available to unavailable. A source that
never comes up after a restart makes no such transition, so it stayed offline
with no alert at all, however long it lasted.
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from huawei_fusion_hub import coordinator as coordinator_module
from huawei_fusion_hub.coordinator import HubCoordinator

LOCAL = "huawei_solar"
CLOUD = "fusionsolarplus"


class Hub:
    """A started coordinator with fake sources, a fake clock and recorded alerts."""

    def __init__(self, up=(), alerted_before=()):
        self.states = {}
        self.alerts = []
        self.timers = []
        self.alerted_before = list(alerted_before)
        for source in up:
            self.set_source(source, True)

        coordinator = object.__new__(HubCoordinator)
        coordinator.hass = SimpleNamespace(
            states=self.states,
            bus=SimpleNamespace(async_listen=lambda *_: lambda: None),
        )
        coordinator.source_entities = {
            LOCAL: {f"sensor.{LOCAL}"},
            CLOUD: {f"sensor.{CLOUD}"},
        }
        coordinator.source_available = {}
        coordinator._seen_available = set()
        coordinator._startup_check_cancel = None
        coordinator._refresh_handle = None
        coordinator._unsub = None
        coordinator._unsub_registry = None
        coordinator._rediscover_cancel = None
        coordinator._store = SimpleNamespace(async_load=self._load)
        coordinator.discover = lambda: None
        coordinator._subscribe_states = lambda: None
        coordinator._refresh_data = coordinator._update_source_availability
        coordinator._maybe_notify_derived = self._nothing
        coordinator._maybe_notify_initial_summary = self._nothing
        coordinator._persist_alerted_offline = lambda: None
        coordinator._fire_alert = lambda source, offline: self.alerts.append(
            (source, "offline" if offline else "online")
        )
        self.coordinator = coordinator

    async def _load(self):
        return {"alerted_offline": self.alerted_before}

    async def _nothing(self):
        return None

    def set_source(self, source, up):
        self.states[f"sensor.{source}"] = SimpleNamespace(
            state="1" if up else "unavailable"
        )

    def update(self, source, up):
        """A source changes state and the hub refreshes."""
        self.set_source(source, up)
        self.coordinator._refresh_data()

    def _call_later(self, _hass, delay, action):
        timer = SimpleNamespace(delay=delay, action=action, cancelled=False)
        self.timers.append(timer)

        def cancel():
            timer.cancelled = True

        return cancel

    def start(self):
        with patch.object(coordinator_module, "async_call_later", self._call_later):
            asyncio.run(self.coordinator.async_start())

    def stop(self):
        asyncio.run(self.coordinator.async_stop())

    def wait_ten_minutes(self):
        for timer in self.timers:
            if not timer.cancelled and timer.delay <= 600:
                timer.action(None)
        self.timers = []


def test_a_source_missing_since_startup_is_alerted():
    hub = Hub(up=[CLOUD])
    hub.start()
    assert hub.alerts == []
    hub.wait_ten_minutes()
    assert hub.alerts == [(LOCAL, "offline")]


def test_its_return_is_alerted_too():
    hub = Hub(up=[CLOUD])
    hub.start()
    hub.wait_ten_minutes()
    hub.update(LOCAL, True)
    assert hub.alerts == [(LOCAL, "offline"), (LOCAL, "online")]


def test_a_slow_source_stays_silent():
    hub = Hub(up=[CLOUD])
    hub.start()
    hub.update(LOCAL, True)
    hub.wait_ten_minutes()
    assert hub.alerts == []


def test_a_source_lost_after_startup_is_alerted_once():
    hub = Hub(up=[LOCAL, CLOUD])
    hub.start()
    hub.update(LOCAL, False)
    hub.wait_ten_minutes()
    assert hub.alerts == [(LOCAL, "offline")]


def test_a_source_down_since_before_the_restart_is_alerted_again():
    # Home Assistant drops its persistent notifications when it restarts
    hub = Hub(up=[CLOUD], alerted_before=[LOCAL])
    hub.start()
    hub.wait_ten_minutes()
    assert hub.alerts == [(LOCAL, "offline")]


def test_stopping_cancels_the_check():
    hub = Hub(up=[CLOUD])
    hub.start()
    assert len(hub.timers) == 1
    hub.stop()
    hub.wait_ten_minutes()
    assert hub.alerts == []


if __name__ == "__main__":
    import traceback

    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception:
            failed += 1
            print(f"FAIL {t.__name__}")
            traceback.print_exc()
    sys.exit(1 if failed else 0)
