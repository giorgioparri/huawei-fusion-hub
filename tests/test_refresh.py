"""Tests for the coalesced refresh of the hub.

Every refresh writes all the hub entities, while the sources update theirs in
bursts. Refreshing at each source update multiplied the two: at startup with a
source down it exceeded the number of events Home Assistant lets a single one
trigger, and the log filled with "Unexpected error updating listener".
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from huawei_fusion_hub.coordinator import HubCoordinator


def _coordinator(loop):
    """A coordinator with only what the refresh needs, counting its runs."""
    coordinator = object.__new__(HubCoordinator)
    coordinator.hass = SimpleNamespace(loop=loop)
    coordinator._refresh_handle = None
    coordinator._startup_check_cancel = None
    coordinator._unsub = None
    coordinator._unsub_registry = None
    coordinator._rediscover_cancel = None
    coordinator.refreshes = 0

    def _refresh_data():
        coordinator.refreshes += 1

    coordinator._refresh_data = _refresh_data
    return coordinator


def test_a_burst_of_updates_refreshes_once():
    async def scenario():
        coordinator = _coordinator(asyncio.get_running_loop())
        for _ in range(100):
            coordinator._handle_state_change(None)
        await asyncio.sleep(0)
        return coordinator.refreshes

    assert asyncio.run(scenario()) == 1


def test_a_later_update_refreshes_again():
    async def scenario():
        coordinator = _coordinator(asyncio.get_running_loop())
        for _ in range(3):
            coordinator._handle_state_change(None)
            await asyncio.sleep(0)
        return coordinator.refreshes

    assert asyncio.run(scenario()) == 3


def test_stopping_cancels_the_pending_refresh():
    async def scenario():
        coordinator = _coordinator(asyncio.get_running_loop())
        coordinator._handle_state_change(None)
        await coordinator.async_stop()
        await asyncio.sleep(0)
        return coordinator.refreshes

    assert asyncio.run(scenario()) == 0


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
