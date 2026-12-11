"""Humidifier platform support for Daikin One / Amana thermostats with auxiliary humidifiers."""

import logging
from typing import Any

from homeassistant.components.humidifier import (
    HumidifierAction,
    HumidifierDeviceClass,
    HumidifierEntity,
    HumidifierEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.daikinone import DOMAIN, DaikinOneData
from custom_components.daikinone.client.models import DaikinThermostat
from custom_components.daikinone.const import CONF_OPTION_ENTITY_UID_SCHEMA_VERSION_KEY
from custom_components.daikinone.entity import DaikinOneEntity

log = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Daikin One humidifier entities."""
    data: DaikinOneData = hass.data[DOMAIN]
    thermostats = data.daikin.get_thermostats().values()

    entities: list[HumidifierEntity] = []
    for thermostat in thermostats:
        # Only add humidifier entity if the thermostat reports a humidification setpoint or capability
        if thermostat.hum_sp is not None or thermostat.hum_enable is not None:
            log.info("Found humidification capability for thermostat %s (%s)", thermostat.name, thermostat.id)
            entities.append(
                DaikinOneHumidifier(
                    description=HumidifierEntityDescription(
                        key="humidifier",
                        name="Humidifier",
                        has_entity_name=True,
                        icon="mdi:air-humidifier",
                    ),
                    data=data,
                    thermostat=thermostat,
                )
            )

    if entities:
        async_add_entities(entities, True)


class DaikinOneHumidifier(DaikinOneEntity[DaikinThermostat], HumidifierEntity):
    """Representation of a Daikin One / Amana humidistat entity."""

    _attr_device_class = HumidifierDeviceClass.HUMIDIFIER
    _attr_min_humidity = 10
    _attr_max_humidity = 50

    def __init__(
        self,
        description: HumidifierEntityDescription,
        data: DaikinOneData,
        thermostat: DaikinThermostat,
    ) -> None:
        super().__init__(data, thermostat)
        self.entity_description = description

        match data.entry.data.get(CONF_OPTION_ENTITY_UID_SCHEMA_VERSION_KEY, 1):
            case 0 | 1:
                self._attr_unique_id = f"{self._device.id}-{self.entity_description.key}"
            case _:
                raise ValueError("unexpected entity uid schema version")

    @property
    def device_name(self) -> str:
        return f"{self._device.name} Thermostat"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return {
            "humidification_active": bool(self._device.hum_active),
        }

    async def async_set_humidity(self, humidity: int) -> None:
        """Set new target humidity."""
        target = int(humidity)

        def update(t: DaikinThermostat) -> None:
            t.hum_sp = target

        await self.update_state_optimistically(
            operation=lambda: self._data.daikin.set_thermostat_humidity_setpoint(self._device.id, target),
            optimistic_update=update,
            check=lambda t: t.hum_sp == target,
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the humidifier on."""
        def update(t: DaikinThermostat) -> None:
            t.hum_enable = True

        await self.update_state_optimistically(
            operation=lambda: self._data.daikin.set_thermostat_humidifier_power(self._device.id, True),
            optimistic_update=update,
            check=lambda t: t.hum_enable is True,
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the humidifier off."""
        def update(t: DaikinThermostat) -> None:
            t.hum_enable = False

        await self.update_state_optimistically(
            operation=lambda: self._data.daikin.set_thermostat_humidifier_power(self._device.id, False),
            optimistic_update=update,
            check=lambda t: t.hum_enable is False,
        )

    async def async_get_device(self) -> DaikinThermostat:
        return self._data.daikin.get_thermostat(self._device.id)

    def update_entity_attributes(self) -> None:
        """Update entity attributes from cached device state."""
        self._attr_is_on = self._device.hum_enable if self._device.hum_enable is not None else True
        self._attr_target_humidity = self._device.hum_sp
        self._attr_current_humidity = self._device.indoor_humidity

        if not self._attr_is_on:
            self._attr_action = HumidifierAction.OFF
        elif self._device.hum_active:
            self._attr_action = HumidifierAction.HUMIDIFYING
        else:
            self._attr_action = HumidifierAction.IDLE
