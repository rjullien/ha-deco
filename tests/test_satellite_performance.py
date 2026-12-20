"""Tests for optional, separately authenticated satellite performance."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import Mock

from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest

from custom_components.tplink_deco import satellite_performance as performance
from custom_components.tplink_deco.tls import DecoTlsPinError

PIN = "ab" * 32


def mesh():
    master = SimpleNamespace(ip_address="192.168.1.1", master=True, online=True)
    sat = SimpleNamespace(ip_address="192.168.1.2", master=False, online=True)
    other = SimpleNamespace(ip_address="192.168.1.3", master=False, online=True)
    return SimpleNamespace(
        master_deco=master, decos={"main": master, "sat": sat, "other": other}
    )


def test_satellite_addresses_never_target_the_main_deco_or_a_shared_address():
    data = mesh()
    main = "https://192.168.1.1"
    assert performance.satellite_host(data, "sat", main) == "https://192.168.1.2"
    assert performance.satellite_host(data, "main", main) is None
    assert performance.satellite_host(data, "sat", "https://192.168.1.2") is None
    data.decos["other"].ip_address = data.decos["sat"].ip_address
    assert performance.satellite_host(data, "sat", main) is None
    data.decos["sat"].ip_address = "203.0.113.1"
    assert performance.satellite_host(data, "sat", main) is None


def test_performance_preserves_zero_and_ignores_invalid_metrics():
    assert performance.performance_percentages(
        {"result": {"cpu_usage": 0, "mem_usage": 0.471}}
    ) == {"cpu_usage": 0, "mem_usage": 47.1}
    assert (
        performance.performance_percentages(
            {"result": {"cpu_usage": True, "mem_usage": 1.1}}
        )
        == {}
    )


@pytest.mark.asyncio
async def test_satellites_use_distinct_pins_and_sessions_and_fail_independently(
    monkeypatch,
):
    failed = SimpleNamespace(
        async_get_performance=AsyncMock(side_effect=DecoTlsPinError("tls_pin_mismatch"))
    )
    healthy = SimpleNamespace(
        async_get_performance=AsyncMock(
            return_value={"result": {"cpu_usage": 0.1, "mem_usage": 0.4}}
        )
    )
    api_factory = Mock(side_effect=[failed, healthy])
    monkeypatch.setattr(performance, "TplinkDecoApi", api_factory)
    monkeypatch.setattr(performance, "async_get_clientsession", Mock())
    decos = SimpleNamespace(data=mesh(), paused=False)
    entry = Mock(
        data={
            "host": "https://192.168.1.1",
            "username": "admin",
            "password": "test",
            "satellite_performance": {"sat": PIN, "other": "cd" * 32, "main": PIN},
        },
    )
    coordinators = performance.create_satellite_coordinators(Mock(), entry, decos)
    assert set(coordinators) == {"sat", "other"}
    with pytest.raises(UpdateFailed, match="certificate"):
        await coordinators["sat"]._async_update_data()
    with pytest.raises(UpdateFailed, match="certificate"):
        await coordinators["sat"]._async_update_data()
    failed.async_get_performance.assert_awaited_once()
    assert await coordinators["other"]._async_update_data() == {
        "cpu_usage": 10,
        "mem_usage": 40,
    }
    assert [call.args[1] for call in api_factory.call_args_list] == [
        "https://192.168.1.2",
        "https://192.168.1.3",
    ]
    assert [call.kwargs["tls_fingerprint"] for call in api_factory.call_args_list] == [
        PIN,
        "cd" * 32,
    ]
    decos.paused = True
    await coordinators["other"]._async_update_data()
    healthy.async_get_performance.assert_awaited_once()
    decos.paused = False
    decos.data.decos["other"].ip_address = "192.168.1.4"
    replacement = Mock(
        async_get_performance=AsyncMock(return_value={"result": {"cpu_usage": 0.2}})
    )
    api_factory.side_effect = [replacement]
    await coordinators["other"]._async_update_data()
    assert api_factory.call_args.args[1] == "https://192.168.1.4"
    assert api_factory.call_args.kwargs["tls_fingerprint"] == "cd" * 32
    healthy.async_get_performance.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["current", "changed", "suspended", "offline"])
async def test_satellite_shutdown_releases_only_a_current_session(monkeypatch, state):
    api = Mock(
        async_get_performance=AsyncMock(return_value={"result": {"cpu_usage": 0.2}}),
        async_logout=AsyncMock(),
    )
    monkeypatch.setattr(performance, "TplinkDecoApi", Mock(return_value=api))
    monkeypatch.setattr(performance, "async_get_clientsession", Mock())
    decos = SimpleNamespace(data=mesh(), paused=False)
    entry = Mock(
        data={"host": "https://192.168.1.1", "username": "admin", "password": "test"}
    )
    coordinator = performance.SatellitePerformanceCoordinator(
        Mock(), entry, decos, "sat", PIN
    )
    await coordinator._async_update_data()
    if state == "changed":
        decos.data.decos["sat"].ip_address = "192.168.1.4"
    elif state == "offline":
        decos.data.decos["sat"].online = False
    elif state == "suspended":
        api.async_get_performance.side_effect = DecoTlsPinError("tls_pin_mismatch")
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
    await coordinator.async_shutdown()
    await coordinator.async_shutdown()
    if state == "current":
        api.async_logout.assert_awaited_once()
    else:
        api.async_logout.assert_not_awaited()
    assert coordinator._api is None
