from __future__ import annotations

import logging

from ble_led.color import Color
from ble_led.gamma import GammaCorrection

logger = logging.getLogger("ble-led")


class ColorProcessor:

    def __init__(
        self,
        gamma: GammaCorrection,
        smoothing: float,
        calibration: dict[str, float] | None = None,
    ):
        self.gamma = gamma
        self.smoothing = smoothing
        self.calibration = calibration or {"red": 1.0, "green": 1.0, "blue": 1.0}
        self.previous = Color()

    def process(self, color: Color) -> Color:
        calibrated = Color(
            color.red * self.calibration.get("red", 1.0),
            color.green * self.calibration.get("green", 1.0),
            color.blue * self.calibration.get("blue", 1.0),
        ).clamp()

        corrected = Color(
            self.gamma.apply(int(calibrated.red)),
            self.gamma.apply(int(calibrated.green)),
            self.gamma.apply(int(calibrated.blue)),
        )

        logger.debug("Color %s -> %s", color, corrected)

        self.previous.smooth(
            corrected,
            self.smoothing,
        )

        logger.debug("Smoothing: %s", self.previous)

        return Color(
            *self.previous.to_int()
        )