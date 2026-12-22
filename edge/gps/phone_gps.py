from __future__ import annotations

import time

import httpx

from edge.gps.base import GPSData, GPSProvider, is_valid_coordinates
from edge.utils.logger import log


class PhoneGPSProvider(GPSProvider):
    """Polls the phone GPS over HTTP. Recovers from transient failures.

    State: ONLINE -> DEGRADED (transient error) -> ONLINE on next success.
    A DEGRADED provider keeps returning the last known fix, so the pipeline
    never loses history permanently on a momentary disconnect.
    """

    def __init__(self, gps_url: str, poll_interval: float = 1.0) -> None:
        self.gps_url = gps_url
        self.poll_interval = poll_interval
        self._available = False
        self._degraded = False
        self._last_data: GPSData | None = None
        self._last_poll = 0.0

    @property
    def is_available(self) -> bool:
        return self._available

    @property
    def is_degraded(self) -> bool:
        return self._degraded

    def initialize(self) -> None:
        log.info("[GPS] Connecting to phone GPS: %s", self.gps_url)
        try:
            resp = httpx.get(self.gps_url, timeout=3)
            if resp.status_code == 200:
                self._available = True
                self._degraded = False
                log.info("[GPS] Phone GPS connected")
            else:
                log.warning("[GPS] Phone GPS not responding — will retry")
        except Exception:
            log.warning("[GPS] Phone GPS unavailable")

    def _unfixed_last_data(self) -> GPSData | None:
        if self._last_data is None:
            return None
        return GPSData(
            latitude=self._last_data.latitude,
            longitude=self._last_data.longitude,
            speed=self._last_data.speed,
            heading=self._last_data.heading,
            source=self._last_data.source,
            accuracy=self._last_data.accuracy,
            hdop=self._last_data.hdop,
            satellites=self._last_data.satellites,
            fixed=False,
        )

    def get_location(self) -> GPSData | None:
        now = time.time()
        if now - self._last_poll < self.poll_interval:
            # Return cached fix within poll interval; downgrade stale cache if degraded.
            return self._unfixed_last_data() if self._degraded else self._last_data

        self._last_poll = now
        try:
            resp = httpx.get(self.gps_url, timeout=2)
            if resp.status_code == 200:
                d = resp.json()
                lat = d.get("latitude")
                lon = d.get("longitude")
                if not is_valid_coordinates(lat, lon):
                    self._degraded = True
                    return self._unfixed_last_data()

                has_valid_fix = bool(d.get("fixed", True))
                accuracy = float(d["accuracy"]) if isinstance(d.get("accuracy"), (int, float)) and not isinstance(d.get("accuracy"), bool) and d["accuracy"] >= 0 else 0.0
                hdop = float(d["hdop"]) if isinstance(d.get("hdop"), (int, float)) and not isinstance(d.get("hdop"), bool) and d["hdop"] >= 0 else 0.0
                satellites = int(d["satellites"]) if isinstance(d.get("satellites"), int) and not isinstance(d.get("satellites"), bool) and d["satellites"] >= 0 else 0

                self._last_data = GPSData(
                    latitude=float(lat),
                    longitude=float(lon),
                    speed=float(d.get("speed", 0) or 0),
                    heading=float(d.get("heading", 0) or 0),
                    source="PHONE",
                    accuracy=accuracy,
                    hdop=hdop,
                    satellites=satellites,
                    fixed=has_valid_fix,
                )
                # Success clears both the degraded and unavailable flags so the
                # provider recovers after any transient (or initial) failure.
                self._available = True
                if self._degraded:
                    self._degraded = False
                    log.info("[GPS] Phone GPS recovered")
                return self._last_data
            else:
                self._degraded = True
                return self._unfixed_last_data()
        except Exception:
            self._degraded = True
            return self._unfixed_last_data()

    def shutdown(self) -> None:
        self._available = False
        log.info("[GPS] Phone GPS disconnected")
