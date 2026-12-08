"""API action path for device management-network changes."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from unifi_api.services.actions import MutationPreview, dispatch_action
from unifi_api.services.dispatch_overrides import DISPATCH_ARG_TRANSLATORS, DISPATCH_OVERRIDES
from unifi_api.services.manifest import ManifestRegistry, ToolEntry
from unifi_core.write_verification import verify_write

MAC = "aa:bb:cc:00:00:01"
TOOL = "unifi_set_device_management_network"


def test_management_network_binds_to_the_write_not_the_preview_read():
    assert DISPATCH_OVERRIDES[TOOL] == ("device_manager", "set_device_management_network")


def test_management_network_translator_validates_renames_and_trims_network_id():
    translator = DISPATCH_ARG_TRANSLATORS[TOOL]

    assert translator({"mac_address": MAC, "network_id": " management "}) == (
        (),
        {"device_mac": MAC, "network_id": "management"},
    )
    assert translator.manager_parameters == {"device_mac", "network_id"}
    with pytest.raises(ValueError):
        translator({"mac_address": "hall-ap", "network_id": "management"})
    with pytest.raises(ValueError):
        translator({"mac_address": MAC, "network_id": " "})


@pytest.mark.asyncio
async def test_management_network_action_previews_without_io_and_confirms_through_core():
    entry = ToolEntry(
        name=TOOL,
        product="network",
        category="devices",
        manager="device_manager",
        method="set_device_management_network",
        permission_action="update",
        read_only_hint=False,
    )
    write_result = verify_write(
        operation="update",
        requested={"mgmt_network_id": "management"},
        before={"mgmt_network_id": "default"},
        after={"mgmt_network_id": "management"},
    )
    manager = MagicMock()
    manager.set_device_management_network = AsyncMock(return_value=write_result)
    factory = MagicMock()
    factory.get_domain_manager = AsyncMock(return_value=manager)
    common = dict(
        registry=ManifestRegistry({entry.name: entry}),
        factory=factory,
        session=MagicMock(),
        tool_name=entry.name,
        controller_id="cid",
        controller_products=["network"],
        site="default",
        args={"mac_address": MAC, "network_id": "management"},
    )

    preview = await dispatch_action(**common, confirm=False)
    assert isinstance(preview, MutationPreview)
    factory.get_domain_manager.assert_not_awaited()

    assert await dispatch_action(**common, confirm=True) is write_result
    manager.set_device_management_network.assert_awaited_once_with(device_mac=MAC, network_id="management")

    for confirm in (False, True):
        with pytest.raises(ValueError):
            await dispatch_action(**{**common, "args": {"mac_address": MAC, "network_id": " "}}, confirm=confirm)
    assert manager.set_device_management_network.await_count == 1
