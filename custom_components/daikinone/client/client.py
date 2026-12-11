"""DaikinOne orchestration: holds transport + thermostat cache, exposes the public API."""

import copy
import logging
from typing import Any

from custom_components.daikinone.client.mapping import map_minisplit, map_thermostat
from custom_components.daikinone.client.models import (
    DaikinMiniSplit,
    DaikinMiniSplitMode,
    DaikinThermostat,
    DaikinThermostatFanMode,
    DaikinThermostatFanSpeed,
    DaikinThermostatMode,
    DaikinUserCredentials,
)
from custom_components.daikinone.client.transport import DaikinTransport
from custom_components.daikinone.client.wire import (
    DAIKIN_API_URL_DEVICE_DATA,
    DaikinDeviceDataResponse,
)
from custom_components.daikinone.utils import Temperature

log = logging.getLogger(__name__)


class DaikinOne:
    """Manages connection to Daikin API and fetching device data."""

    __thermostats: dict[str, DaikinThermostat] = dict()
    __minisplits: dict[str, DaikinMiniSplit] = dict()

    def __init__(self, creds: DaikinUserCredentials) -> None:
        self._transport = DaikinTransport(creds)

    async def login(self) -> bool:
        return await self._transport.login()

    async def get_all_raw_device_data(self) -> list[dict[str, Any]]:
        """Get raw device data"""
        return await self._transport.request(DAIKIN_API_URL_DEVICE_DATA)

    async def get_raw_device_data(self, device_id: str) -> dict[str, Any]:
        """Get raw device data"""
        return await self._transport.request(f"{DAIKIN_API_URL_DEVICE_DATA}/{device_id}")

    async def update(self) -> None:
        raw = await self._transport.request(DAIKIN_API_URL_DEVICE_DATA)
        responses = [DaikinDeviceDataResponse(**d) for d in raw]

        for r in responses:
            if not r.online and len(r.data) == 0:
                log.warning(f"Skipping offline device with no data: {r.name} ({r.id})")
                continue
            if r.model == "DENEB" or "iduOnOff" in r.data:
                try:
                    self.__minisplits[r.id] = map_minisplit(r)
                except Exception as ex:
                    log.warning(f"Failed to map mini-split {r.name} ({r.id}): {ex}", exc_info=True)
                continue
            if "mode" in r.data:
                try:
                    self.__thermostats[r.id] = map_thermostat(r)
                except Exception as ex:
                    log.warning(f"Failed to map thermostat {r.name} ({r.id}): {ex}", exc_info=True)
                continue
            log.warning(
                f"Skipping unsupported device without Daikin One mode schema: {r.name} ({r.id}, model: {r.model})"
            )

        log.info(f"Cached {len(self.__thermostats)} thermostats and {len(self.__minisplits)} mini-splits")

    def get_minisplit(self, minisplit_id: str) -> DaikinMiniSplit:
        return copy.deepcopy(self.__minisplits[minisplit_id])

    def get_minisplits(self) -> dict[str, DaikinMiniSplit]:
        return copy.deepcopy(self.__minisplits)

    async def set_minisplit_power(self, minisplit_id: str, on: bool) -> None:
        """Set mini-split power state."""
        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{minisplit_id}",
            method="PUT",
            body={"iduOnOff": on},
        )

    async def set_minisplit_mode(self, minisplit_id: str, mode: int) -> None:
        """Set mini-split operating mode and ensure power is on."""
        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{minisplit_id}",
            method="PUT",
            body={"iduOnOff": True, "iduOperatingMode": mode},
        )

    async def set_minisplit_temperature(
        self, minisplit_id: str, temp_c: float, mode: int | None = None
    ) -> None:
        """Set mini-split target temperature (DENEB uses 0.5°C step resolution)."""
        step_c = round(temp_c * 2.0) / 2.0
        body: dict[str, Any] = {}
        if mode == DaikinMiniSplitMode.COOL.value:
            body["iduCoolSetpoint"] = step_c
        elif mode == DaikinMiniSplitMode.HEAT.value:
            body["iduHeatSetpoint"] = step_c
        elif mode == DaikinMiniSplitMode.AUTO.value:
            body["iduAutoSetpoint"] = step_c
        else:
            body["iduCoolSetpoint"] = step_c
            body["iduHeatSetpoint"] = step_c
        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{minisplit_id}",
            method="PUT",
            body=body,
        )

    def get_thermostat(self, thermostat_id: str) -> DaikinThermostat:
        return copy.deepcopy(self.__thermostats[thermostat_id])

    def get_thermostats(self) -> dict[str, DaikinThermostat]:
        return copy.deepcopy(self.__thermostats)

    async def set_thermostat_mode(self, thermostat_id: str, mode: DaikinThermostatMode) -> None:
        """Set thermostat mode"""
        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{thermostat_id}",
            method="PUT",
            body={"mode": mode.value},
        )

    async def set_thermostat_home_set_points(
        self,
        thermostat_id: str,
        heat: Temperature | None = None,
        cool: Temperature | None = None,
        override_schedule: bool = False,
    ) -> None:
        """Set thermostat home set points"""
        if not heat and not cool:
            raise ValueError("At least one of heat or cool set points must be set")

        payload: dict[str, Any] = {}
        if heat:
            payload["hspHome"] = heat.celsius
        if cool:
            payload["cspHome"] = cool.celsius
        if override_schedule:
            payload["schedOverride"] = 1

        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{thermostat_id}",
            method="PUT",
            body=payload,
        )

    async def set_thermostat_fan_mode(self, thermostat_id: str, fan_mode: DaikinThermostatFanMode) -> None:
        """Set thermostat fan mode"""
        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{thermostat_id}",
            method="PUT",
            body={"fanCirculate": fan_mode.value},
        )

    async def set_thermostat_fan_speed(self, thermostat_id: str, fan_speed: DaikinThermostatFanSpeed) -> None:
        """Set thermostat fan speed"""
        await self._transport.request(
            url=f"{DAIKIN_API_URL_DEVICE_DATA}/{thermostat_id}",
            method="PUT",
            body={"fanCirculateSpeed": fan_speed.value},
        )

