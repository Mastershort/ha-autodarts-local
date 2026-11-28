"""DataUpdateCoordinator für Autodarts."""
from datetime import timedelta
import logging
import async_timeout
import aiohttp
import asyncio  # Wichtig für Timeouts
import time

from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.core import HomeAssistant
from .const import DOMAIN, CONF_API_IP, CONF_API_PORT

_LOGGER = logging.getLogger(__name__)

# Intervalle
INTERVAL_ONLINE = timedelta(seconds=1)
INTERVAL_OFFLINE = timedelta(seconds=30)
# Version ändert sich selten, daher /api/system nur alle 30 Minuten abfragen
INTERVAL_SYSTEM = timedelta(minutes=30)

class AutodartsCoordinator(DataUpdateCoordinator):
    """Klasse zum Verwalten der Autodarts Daten."""

    def __init__(self, hass: HomeAssistant, entry):
        """Initialisierung."""
        self.entry = entry
        self.api_ip = entry.data[CONF_API_IP]
        self.api_port = entry.data[CONF_API_PORT]
        self.url = f"http://{self.api_ip}:{self.api_port}/api/state"
        self.system_url = f"http://{self.api_ip}:{self.api_port}/api/system"
        self.is_connected = False
        # Zuletzt bekannte Systemdaten (bleiben auch offline erhalten)
        self.system_data = {"version": None, "update_available": None, "update_version": None}
        self._system_fetched_at = None

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=INTERVAL_ONLINE,
        )

    async def _async_update_data(self):
        """Daten von der API holen."""
        async with aiohttp.ClientSession() as session:
            try:
                # Kurzer Timeout (2 Sek), damit HA nicht hängt
                async with async_timeout.timeout(2):
                    async with session.get(self.url) as response:
                        if response.status != 200:
                            raise UpdateFailed(f"API Fehler: {response.status}")

                        data = await response.json()

                if not self.is_connected:
                    _LOGGER.info("Autodarts Board verbunden.")
                    self.is_connected = True
                    self.update_interval = INTERVAL_ONLINE

                state_data = self._process_data(data)

            except (aiohttp.ClientError, asyncio.TimeoutError):
                # Verbindung weg oder Timeout
                if self.is_connected:
                    _LOGGER.info("Verbindung verloren. Gehe in Standby.")
                    self.is_connected = False
                    self.update_interval = INTERVAL_OFFLINE
                    # Nach dem Wiederverbinden sofort neu abfragen (evtl. Update eingespielt)
                    self._system_fetched_at = None

                return {**self._get_offline_data(), **self.system_data}

            except UpdateFailed:
                raise

            except Exception as err:
                raise UpdateFailed(f"Kritischer Fehler: {err}")

            # Außerhalb des State-Timeouts: /api/system darf die Wurf-Sensoren nie stören
            await self._async_update_system(session)

        return {**state_data, **self.system_data}

    async def _async_update_system(self, session):
        """Holt Version und Update-Status, höchstens einmal pro INTERVAL_SYSTEM."""
        now = time.monotonic()
        if (
            self._system_fetched_at is not None
            and now - self._system_fetched_at < INTERVAL_SYSTEM.total_seconds()
        ):
            return

        self._system_fetched_at = now
        try:
            async with async_timeout.timeout(2):
                async with session.get(self.system_url) as response:
                    if response.status != 200:
                        _LOGGER.debug("/api/system antwortet mit %s", response.status)
                        return
                    self.system_data = self._process_system(await response.json())
        except Exception as err:
            # Alte Board-Manager-Versionen: Werte bleiben einfach nicht verfügbar
            _LOGGER.debug("/api/system nicht lesbar: %s", err)

    def _process_system(self, data):
        """Liest Version und Update-Status (ab 2.1 unter "status", vorher direkt)."""
        if not isinstance(data, dict):
            data = {}
        source = data.get("status") if isinstance(data.get("status"), dict) else data
        version = source.get("version")
        update_available = source.get("updateAvailable")
        update_version = None

        # Ab 2.1 ein String: "" = kein Update, sonst vermutlich die neue Version
        if isinstance(update_available, str):
            update_version = update_available.strip() or None
            update_available = update_version is not None
        elif not isinstance(update_available, bool):
            update_available = None

        return {
            "version": version if isinstance(version, str) and version else None,
            "update_available": update_available,
            "update_version": update_version,
        }

    def _process_data(self, data):
        """Verarbeitet die echten Daten (Online)."""
        throws = [self._parse_throw(t) for t in data.get("throws") or []]

        current_turn_score = sum(
            t["number"] * t["multiplier"]
            for t in throws
        )

        return {
            "connection_status": "Online",  # Neuer Wert für den Sensor
            "status": data.get("status", "Unknown"),
            "event": data.get("event", "None"),
            # Ab Board Manager 2.1 gibt es kein "numThrows" mehr
            "num_throws": data.get("numThrows", len(throws)),
            "turn_score": current_turn_score,
            "throw1": self._format_throw(throws, 0),
            "throw2": self._format_throw(throws, 1),
            "throw3": self._format_throw(throws, 2),
        }

    def _get_offline_data(self):
        """Daten, wenn Board offline ist."""
        return {
            "connection_status": "Offline", # Neuer Wert
            "status": "Offline",            # Status zeigt auch Offline
            "event": "-",
            "num_throws": 0,
            "turn_score": 0,                # Punkte auf 0
            "throw1": "-",                  # Würfe auf Strich
            "throw2": "-",
            "throw3": "-",
        }

    def _parse_throw(self, throw):
        """Vereinheitlicht einen Wurf (alt: verschachteltes "segment", ab 2.1: flach)."""
        if not isinstance(throw, dict):
            throw = {}
        segment = throw.get("segment")
        if isinstance(segment, dict):
            name = segment.get("name")
            number = segment.get("number")
            multiplier = segment.get("multiplier")
        else:
            name = throw.get("segmentName")
            number = throw.get("segmentNumber")
            multiplier = throw.get("multiplier")

        return {
            "name": name or "-",
            "number": number or 0,
            "multiplier": multiplier or 0,
        }

    def _format_throw(self, throws, index):
        if index < len(throws):
            return throws[index]["name"]
        return "-"