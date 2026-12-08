"""unifi_set_device_management_network: validation, previews, and verified outcomes."""

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from unifi_core.exceptions import UniFiValidationError
from unifi_core.write_verification import failed_write, verify_write

MAC = "aa:bb:cc:00:00:01"
PREVIEW = {
    "mac": MAC,
    "name": "Hall AP",
    "model": "U7PRO",
    "current": {"mgmt_network_id": "default", "name": "Default"},
    "requested": {"mgmt_network_id": "management", "name": "Management"},
    "unchanged": False,
}


def manager_mock():
    manager = MagicMock()
    manager._connection.site = "default"
    manager.preview_device_management_network = AsyncMock(return_value=dict(PREVIEW))
    manager.set_device_management_network = AsyncMock()
    return manager


@pytest.mark.asyncio
async def test_invalid_input_never_reads_or_writes():
    manager = manager_mock()
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        result = await set_device_management_network(mac_address="hall-ap", network_id="management")

    assert result["success"] is False
    assert "valid MAC" in result["error"]
    manager.preview_device_management_network.assert_not_awaited()
    manager.set_device_management_network.assert_not_awaited()


@pytest.mark.asyncio
async def test_preview_shows_exact_change_and_warnings_without_writing():
    manager = manager_mock()
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        result = await set_device_management_network(mac_address=MAC, network_id="management")

    assert result["success"] is True
    assert result["requires_confirmation"] is True
    assert result["preview"]["current"] == PREVIEW["current"]
    assert result["preview"]["proposed"] == PREVIEW["requested"]
    assert result["resource_name"] == "Hall AP"
    assert any("uplink" in warning and "DHCP" in warning for warning in result["warnings"])
    manager.set_device_management_network.assert_not_awaited()


@pytest.mark.asyncio
async def test_noop_preview_does_not_warn_of_a_move():
    manager = manager_mock()
    manager.preview_device_management_network.return_value = {
        **PREVIEW,
        "current": dict(PREVIEW["requested"]),
        "unchanged": True,
    }
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        result = await set_device_management_network(mac_address=MAC, network_id="management")

    assert "already as requested" in result["message"]
    assert "warnings" not in result
    manager.set_device_management_network.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirmed_write_returns_verified_details():
    manager = manager_mock()
    manager.set_device_management_network = AsyncMock(
        return_value=verify_write(
            operation="update",
            requested={"mgmt_network_id": "management"},
            before={"mgmt_network_id": "default"},
            after={"mgmt_network_id": "management"},
        )
    )
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        result = await set_device_management_network(mac_address=MAC, network_id="management", confirm=True)

    assert result["success"] is True
    assert result["mutation_applied"] is True
    assert result["persisted_fields"] == ["mgmt_network_id"]
    assert result["details"] == {"mgmt_network_id": "management"}
    assert result["site"] == "default"
    manager.set_device_management_network.assert_awaited_once_with(MAC, "management")
    manager.preview_device_management_network.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_readback_preserves_unknown_outcome():
    manager = manager_mock()
    manager.set_device_management_network = AsyncMock(
        return_value=failed_write("Readback failed", operation="update", mutation_applied=None)
    )
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        result = await set_device_management_network(mac_address=MAC, network_id="management", confirm=True)

    assert result["success"] is False
    assert result["mutation_applied"] is None
    assert result["error"] == "Readback failed"


@pytest.mark.asyncio
async def test_preview_validation_error_is_actionable():
    manager = manager_mock()
    manager.preview_device_management_network = AsyncMock(
        side_effect=UniFiValidationError("Only devices using DHCP are supported")
    )
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        result = await set_device_management_network(mac_address=MAC, network_id="management")

    assert result == {"success": False, "error": "Only devices using DHCP are supported"}


@pytest.mark.asyncio
async def test_unexpected_failure_does_not_expose_controller_text(caplog):
    manager = manager_mock()
    manager.preview_device_management_network = AsyncMock(side_effect=RuntimeError("sensitive-controller-detail"))
    with patch("unifi_network_mcp.tools.devices.device_manager", manager):
        from unifi_network_mcp.tools.devices import set_device_management_network

        with caplog.at_level(logging.ERROR):
            result = await set_device_management_network(mac_address=MAC, network_id="management")

    assert result["success"] is False
    assert "inspect the device before retrying" in result["error"]
    assert "sensitive-controller-detail" not in caplog.text
