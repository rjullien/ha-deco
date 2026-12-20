"""Tests for initial coordinator background refreshes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

from custom_components.tplink_deco import async_setup_entry
from custom_components.tplink_deco import config_flow
from custom_components.tplink_deco import wifi_optimization
from custom_components.tplink_deco.const import CONF_ENABLE_NETWORK_DIAGNOSTICS_POLLING
from custom_components.tplink_deco.const import CONF_EXPERIMENTAL_WIFI_OPTIMIZATION
from custom_components.tplink_deco.const import COORDINATOR_CLIENTS_KEY
from custom_components.tplink_deco.const import COORDINATOR_DECOS_KEY
from custom_components.tplink_deco.const import COORDINATOR_MOBILE_KEY
from custom_components.tplink_deco.const import COORDINATOR_MODE_KEY
from custom_components.tplink_deco.const import COORDINATOR_RESERVATIONS_KEY
from custom_components.tplink_deco.const import COORDINATOR_WIRELESS_KEY
from custom_components.tplink_deco.const import DOMAIN
from custom_components.tplink_deco.const import LED_STATUS_KEY
from custom_components.tplink_deco.const import WIFI_OPTIMIZATION_KEY


@pytest.mark.asyncio
async def test_default_wifi_optimization_setup_skips_tmp_connection():
    """Default setup does not initialize optional Wi-Fi controls or transport."""
    deco_coordinator = MagicMock()
    clients_coordinator = MagicMock()
    wireless_coordinator = MagicMock()
    mobile_coordinator = MagicMock()
    reservations_coordinator = MagicMock()
    clients_coordinator.async_refresh = AsyncMock()
    wireless_coordinator.async_refresh = AsyncMock()
    mobile_coordinator.async_refresh = AsyncMock()
    reservations_coordinator.async_refresh = AsyncMock()
    clients_coordinator.async_request_refresh = AsyncMock()
    wireless_coordinator.async_request_refresh = AsyncMock()
    mobile_coordinator.async_request_refresh = AsyncMock()
    reservations_coordinator.async_request_refresh = AsyncMock()
    coordinator_data = {
        COORDINATOR_DECOS_KEY: deco_coordinator,
        COORDINATOR_CLIENTS_KEY: clients_coordinator,
        COORDINATOR_WIRELESS_KEY: wireless_coordinator,
        COORDINATOR_MOBILE_KEY: mobile_coordinator,
        COORDINATOR_MODE_KEY: SimpleNamespace(async_refresh=AsyncMock()),
        COORDINATOR_RESERVATIONS_KEY: reservations_coordinator,
    }

    scheduled_names = []

    def capture_background_task(_hass, target, name):
        scheduled_names.append(name)
        target.close()

    config_entry = MagicMock()
    config_entry.entry_id = "entry"
    config_entry.data = {CONF_ENABLE_NETWORK_DIAGNOSTICS_POLLING: True}
    config_entry.async_create_background_task.side_effect = capture_background_task
    services = SimpleNamespace(
        has_service=MagicMock(return_value=False),
        async_register=MagicMock(),
    )
    hass = SimpleNamespace(
        data={},
        config_entries=SimpleNamespace(async_forward_entry_setups=AsyncMock()),
        services=services,
    )

    with (
        patch(
            "custom_components.tplink_deco.async_create_config_data",
            new=AsyncMock(return_value=coordinator_data),
        ),
        patch(
            "custom_components.tplink_deco.async_setup_syslog_forwarder",
            new=AsyncMock(return_value=None),
        ),
        patch("custom_components.tplink_deco.DecoWifiOptimization") as optimization,
        patch("custom_components.tplink_deco.DecoLedCoordinator") as led,
        patch.object(config_flow, "read_ssh_fingerprint") as read_fingerprint,
        patch.object(
            wifi_optimization.socket, "create_connection"
        ) as create_connection,
        patch.object(
            config_flow, "async_process_requirements", new=AsyncMock()
        ) as config_requirements,
        patch.object(
            wifi_optimization, "async_process_requirements", new=AsyncMock()
        ) as tmp_requirements,
        patch.object(
            wifi_optimization.DecoWifiOptimization, "_new_client"
        ) as create_tmp_client,
    ):
        assert await async_setup_entry(hass, config_entry) is True

    assert config_entry.data.get(CONF_EXPERIMENTAL_WIFI_OPTIMIZATION, False) is False
    assert WIFI_OPTIMIZATION_KEY not in hass.data[DOMAIN][config_entry.entry_id]
    assert LED_STATUS_KEY not in hass.data[DOMAIN][config_entry.entry_id]
    led.assert_not_called()
    optimization.assert_not_called()
    read_fingerprint.assert_not_called()
    create_connection.assert_not_called()
    config_requirements.assert_not_awaited()
    tmp_requirements.assert_not_awaited()
    create_tmp_client.assert_not_called()
    deco_coordinator.api.async_get_blocked_clients.assert_not_called()

    clients_coordinator.async_refresh.assert_called_once_with()
    wireless_coordinator.async_refresh.assert_called_once_with()
    mobile_coordinator.async_refresh.assert_called_once_with()
    reservations_coordinator.async_refresh.assert_called_once_with()
    clients_coordinator.async_request_refresh.assert_not_called()
    wireless_coordinator.async_request_refresh.assert_not_called()
    mobile_coordinator.async_request_refresh.assert_not_called()
    reservations_coordinator.async_request_refresh.assert_not_called()
    assert scheduled_names == [
        "tplink_deco initial client refresh",
        "tplink_deco initial wireless refresh",
        "tplink_deco initial mobile data refresh",
        "tplink_deco initial address reservation refresh",
        "tplink_deco initial operating mode refresh",
    ]
