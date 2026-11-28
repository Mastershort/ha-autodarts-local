"""Binärsensoren für Autodarts."""
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

async def async_setup_entry(hass, entry, async_add_entities):
    """Binärsensoren initialisieren."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    async_add_entities([AutodartsUpdateSensor(coordinator)])

class AutodartsUpdateSensor(CoordinatorEntity, BinarySensorEntity):
    """Zeigt an, ob für den Board Manager ein Update bereitsteht."""

    _attr_device_class = BinarySensorDeviceClass.UPDATE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_update_available"
        self._attr_has_entity_name = True
        self._attr_translation_key = "update_available"

        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.entry.entry_id)},
            "name": "Autodarts Board",
            "manufacturer": "Autodarts",
            "model": "Local API",
        }

    @property
    def available(self):
        # Ältere Board-Manager-Versionen liefern kein updateAvailable -> nicht verfügbar
        if self.coordinator.data.get("update_available") is None:
            return False
        return super().available

    @property
    def is_on(self):
        return self.coordinator.data.get("update_available")

    @property
    def extra_state_attributes(self):
        attributes = {"installed_version": self.coordinator.data.get("version")}
        if update_version := self.coordinator.data.get("update_version"):
            attributes["latest_version"] = update_version
        return attributes
