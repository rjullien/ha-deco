"""Count outgoing calls from real coordinators with a simulated four-node mesh."""

import asyncio
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import Mock

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
import pytest

from custom_components import tplink_deco as integration
from custom_components.tplink_deco import config_flow
from custom_components.tplink_deco import const
from custom_components.tplink_deco import coordinator
from custom_components.tplink_deco import device_tracker
from custom_components.tplink_deco import diagnostics
from custom_components.tplink_deco import sensor
from custom_components.tplink_deco.switch import DecoPollingSwitch

POLL = "enable_network_diagnostics_polling"
NODES = [f"02:00:00:00:00:0{i}" for i in range(4)]
CLIENTS = [f"02:00:00:00:01:0{i}" for i in range(4)]
NORMAL = Counter(device_list=1, performance=1, client_list=4, wlan=1)
EXTRA = Counter(mode=1, addr_reservation=1)


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
async def test_mesh_load(api, mock_session, monkeypatch, enabled):
    now = 1000
    inflight = peak = 0
    failures = {}
    counts = Counter()
    client_targets = Counter()
    pending = []
    hass = MagicMock(data={})
    hass.services.has_service.return_value = False
    entry = MagicMock(entry_id="mesh", state=ConfigEntryState.LOADED)
    entry.data = {
        integration.CONF_SCAN_INTERVAL: 300,
        "consider_home": 600,
        "client_prefix": "",
        "client_postfix": "",
        "deco_prefix": "",
        "deco_postfix": "",
    }
    if enabled:
        entry.data[POLL] = True
    original = entry.data.copy()
    hass.config_entries.async_entries.return_value = [entry]
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    entry.async_create_background_task.side_effect = (
        lambda _, task, name: pending.append(task)
    )

    async def login():
        api._seq, api._stok, api._cookie = 1, "test", "sysauth=abc"

    async def post(url, *, params, data, **kwargs):
        nonlocal inflight, peak
        form = params["form"]
        assert url.startswith("http://192.168.1.1/")
        counts[form] += 1
        inflight += 1
        peak = max(peak, inflight)
        try:
            await asyncio.sleep(0)
        finally:
            inflight -= 1
        result = {}
        response = MagicMock(history=[])
        if form == "device_list":
            result["device_list"] = [
                {
                    "mac": mac,
                    "role": "slave" if i else "master",
                    "device_model": "XE75 Pro",
                    "nickname": f"node{i}",
                    "group_status": "connected",
                }
                for i, mac in enumerate(NODES)
            ]
        elif form == "client_list":
            node = data["params"]["device_mac"]
            client_targets[node] += 1
            if failures.get(node) == "timeout":
                raise TimeoutError
            if node in failures:
                response.raise_for_status.side_effect = aiohttp.ClientResponseError(
                    MagicMock(), (), status=502
                )
            else:
                result["client_list"] = [
                    {
                        "mac": CLIENTS[NODES.index(node)],
                        "name": "VGVzdA==",
                        "online": True,
                        "down_speed": now * 8,
                    }
                ]
        elif form == "mode":
            result = {"sysmode": "Router"}
        elif form == "addr_reservation":
            result = {"reservation_list": []}
        response.json = AsyncMock(return_value={"data": {"result": result}})
        return response

    async def refresh(self):
        self.data = await self._async_update_data()
        self.async_update_listeners()

    api.async_login = AsyncMock(side_effect=login)
    api.clear_auth = Mock(wraps=api.clear_auth)
    api._encode_payload = lambda data: data
    api._decrypt_data = lambda context, data: data
    mock_session.post.side_effect = post
    monkeypatch.setattr(integration, "create_api", lambda *_: api)
    monkeypatch.setattr(
        integration, "async_setup_syslog_forwarder", AsyncMock(return_value=None)
    )
    registered = []
    monkeypatch.setattr(
        integration.entity_registry,
        "async_entries_for_config_entry",
        lambda *_: registered,
    )
    registry = MagicMock()
    registry.async_get_entity_id.return_value = None
    monkeypatch.setattr(integration.entity_registry, "async_get", lambda _: registry)
    restore = MagicMock()
    monkeypatch.setattr(integration.restore_state, "async_get", lambda _: restore)
    monkeypatch.setattr(coordinator, "monotonic", lambda: now)
    for method in (
        "async_config_entry_first_refresh",
        "async_refresh",
        "async_request_refresh",
    ):
        monkeypatch.setattr(DataUpdateCoordinator, method, refresh)

    entities = []

    async def platforms(config_entry, platforms):
        for platform in (sensor, device_tracker):
            await platform.async_setup_entry(hass, config_entry, entities.extend)

    hass.config_entries.async_forward_entry_setups.side_effect = platforms
    await integration.async_setup(hass, {})

    async def setup():
        await integration.async_setup_entry(hass, entry)
        await asyncio.gather(*pending)
        pending.clear()
        return hass.data[const.DOMAIN][entry.entry_id]

    data = await setup()
    decos = data[const.COORDINATOR_DECOS_KEY]
    clients = data[const.COORDINATOR_CLIENTS_KEY]
    pollers = [c for c in data.values() if isinstance(c, DataUpdateCoordinator)]
    expected = NORMAL + EXTRA if enabled else NORMAL
    assert counts == expected
    assert all(c.update_interval.total_seconds() == 300 for c in pollers)
    assert set(clients.data) == set(CLIENTS)
    report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
    assert (report["address_reservations_coordinator"] is not None) == enabled
    assert ("address_reservations" in data) == enabled
    assert ("operating_mode" in data) == enabled
    assert not any(type(e).__name__ == "DecoLedModeSensor" for e in entities)
    ids = {e.unique_id for e in entities}
    assert set(NODES + CLIENTS) <= ids
    for entity in entities:
        if entity.unique_id in CLIENTS:
            assert ("reserved_ip" in entity.extra_state_attributes) == enabled
    counts.clear()
    for _ in range(12):
        now += 300
        await asyncio.gather(*(c.async_refresh() for c in pollers))
    assert counts == Counter({key: 12 * value for key, value in expected.items()})
    assert client_targets == Counter(dict.fromkeys(NODES, 13))

    counts.clear()
    handlers = {
        call.args[1]: call.args[2]
        for call in hass.services.async_register.call_args_list
    }
    for action in ("pause_polling", "resume_polling"):
        await handlers[action](SimpleNamespace(data={}, service=action))
        if action == "pause_polling":
            now += 300
            await asyncio.gather(*(c.async_refresh() for c in pollers))
            assert not counts
    assert counts == expected - Counter(client_list=4)
    counts.clear()
    switch = DecoPollingSwitch(decos)
    switch.async_write_ha_state = Mock()
    await switch.async_turn_off()
    await switch.async_turn_on()
    assert counts == Counter(performance=1)

    for error in ("timeout", "502"):
        counts.clear()
        now += 300
        failures[NODES[1]] = error
        old = clients.data[CLIENTS[1]].down_kilobytes_per_s
        await clients.async_refresh()
        assert counts == Counter(client_list=4)
        assert clients.data[CLIENTS[1]].online
        assert clients.data[CLIENTS[1]].down_kilobytes_per_s == old
        assert clients.data[CLIENTS[2]].down_kilobytes_per_s == now
        failures.clear()
        now += 300
        await clients.async_refresh()
        assert clients.data[CLIENTS[1]].down_kilobytes_per_s == now

    failures.update(dict.fromkeys([*NODES, "default"], "502"))
    counts.clear()
    await clients.async_refresh()
    assert counts == Counter(client_list=5)
    assert clients.remaining_backoff_seconds == 30
    await clients.async_refresh()
    assert counts == Counter(client_list=5)
    assert all(client.online for client in clients.data.values())
    failures.clear()
    now += 300
    await clients.async_refresh()
    assert counts == Counter(client_list=9)
    assert not clients._use_global_client_query
    assert not clients.remaining_backoff_seconds
    assert peak == 1
    api.async_login.assert_awaited_once()
    api.clear_auth.assert_not_called()
    assert entry.data == original
    assert await integration.async_unload_entry(hass, entry)
    assert counts["logout"] == 1
    api.clear_auth.assert_called_once()
    previous_ids = {
        mac: f"device_tracker.custom_{i}" for i, mac in enumerate(NODES + CLIENTS)
    }
    stored = {}
    for mac, entity_id in previous_ids.items():
        registered.append(
            SimpleNamespace(
                domain="device_tracker",
                disabled_by=None,
                entity_id=entity_id,
                unique_id=mac,
                original_name="Existing tracker",
            )
        )
        device_type = (
            const.DEVICE_TYPE_DECO if mac in NODES else const.DEVICE_TYPE_CLIENT
        )
        stored[entity_id] = SimpleNamespace(
            state=SimpleNamespace(
                state="home", attributes={const.ATTR_DEVICE_TYPE: device_type}
            )
        )
    restore.async_get_stored_state.side_effect = stored.__getitem__
    if enabled:
        entry.data[POLL] = False
    counts.clear()
    entities.clear()
    data = await setup()
    assert counts == NORMAL
    assert not {"operating_mode", "address_reservations"} & data.keys()
    if not enabled:
        assert ids == {e.unique_id for e in entities}
    trackers = [e for e in entities if isinstance(e, device_tracker.ScannerEntity)]
    assert Counter(e.unique_id for e in trackers) == Counter(NODES + CLIENTS)
    assert {
        call.args[0] for call in restore.async_get_stored_state.call_args_list
    } == set(previous_ids.values())
    registry.async_remove.assert_not_called()
    registry.async_update_entity.assert_not_called()
    assert api.async_login.await_count == 2
    assert await integration.async_unload_entry(hass, entry)


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_credential_probe_does_not_create_optional_pollers(monkeypatch, fail):
    api = MagicMock(
        async_list_devices=AsyncMock(return_value=[]),
        async_get_performance=AsyncMock(return_value={}),
        async_logout=AsyncMock(),
    )
    if fail:
        api.async_list_devices.side_effect = config_flow.TimeoutException()
    monkeypatch.setattr(integration, "create_api", lambda *_: api)
    for name in (
        "TplinkDecoModeUpdateCoordinator",
        "TplinkDecoReservationsUpdateCoordinator",
    ):
        monkeypatch.setattr(integration, name, Mock(side_effect=AssertionError))
    snapshots = []
    errors = await config_flow._async_test_credentials(
        MagicMock(), {POLL: True}, topology_snapshot=snapshots
    )
    assert errors == ({"base": "timeout_connect"} if fail else {})
    assert len(snapshots) == (0 if fail else 1)
    api.async_logout.assert_awaited_once()
