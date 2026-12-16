from __future__ import annotations

import asyncio
from dataclasses import dataclass
import sys

from ble_led.ble import BLEController
from ble_led.config import load_calibration, save_calibration
from ble_led.protocol import RGBColor, pack_color


@dataclass(frozen=True)
class CalibrationColor:
    name: str
    rgb: tuple[int, int, int]


TEST_COLORS: tuple[CalibrationColor, ...] = (
    CalibrationColor("White", (255, 255, 255)),
    CalibrationColor("Red", (255, 0, 0)),
    CalibrationColor("Green", (0, 255, 0)),
    CalibrationColor("Blue", (0, 0, 255)),
    CalibrationColor("Yellow", (255, 255, 0)),
    CalibrationColor("Cyan", (0, 255, 255)),
    CalibrationColor("Magenta", (255, 0, 255)),
)

CHANNELS: tuple[str, ...] = ("red", "green", "blue")
STEP = 0.05


def _read_key_blocking() -> str:
    if sys.platform.startswith("win"):
        import msvcrt

        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            ext = msvcrt.getwch()
            mapping = {
                "H": "UP",
                "P": "DOWN",
                "M": "RIGHT",
                "K": "LEFT",
            }
            return mapping.get(ext, "")
        if ch == "\r":
            return "ENTER"
        if ch == "\x03":
            return "CTRL_C"
        if ch == "\x1b":
            return "ESC"
        if ch == "\t":
            return "TAB"
        return ch

    import termios
    import tty

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            # Read escape sequence if available
            seq = sys.stdin.read(2)
            mapping = {
                "[A": "UP",
                "[B": "DOWN",
                "[C": "RIGHT",
                "[D": "LEFT",
            }
            return mapping.get(seq, "ESC")
        if ch in ("\r", "\n"):
            return "ENTER"
        if ch == "\x03":
            return "CTRL_C"
        if ch == "\t":
            return "TAB"
        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


async def read_key() -> str:
    return await asyncio.to_thread(_read_key_blocking)


async def calibrate_colors(ble: BLEController) -> None:
    scales = load_calibration()
    color_idx = 0
    channel_idx = 1  # Start on green to compensate for green wall tint

    def current_rgb() -> RGBColor:
        base_r, base_g, base_b = TEST_COLORS[color_idx].rgb
        return RGBColor(
            round(base_r * scales["red"]),
            round(base_g * scales["green"]),
            round(base_b * scales["blue"]),
        ).clamp()

    def render_status() -> None:
        preset = TEST_COLORS[color_idx]
        active_ch = CHANNELS[channel_idx]
        out = current_rgb()
        line = (
            f"\r\033[K"
            f"[{preset.name}] (Up/Down) | "
            f"Channel: {active_ch.upper()} [r/g/b/Tab] | "
            f"R:{scales['red']:.2f} G:{scales['green']:.2f} B:{scales['blue']:.2f} (Left/Right) | "
            f"Out:({out.red},{out.green},{out.blue}) | Enter=Save"
        )
        sys.stdout.write(line)
        sys.stdout.flush()

    await ble.write(pack_color(current_rgb()))
    render_status()

    while True:
        key = await read_key()

        if key == "ENTER":
            saved_path = save_calibration(scales)
            sys.stdout.write(f"\nCalibration saved to {saved_path}\n")
            sys.stdout.flush()
            break

        if key in ("CTRL_C", "ESC"):
            sys.stdout.write("\nCalibration cancelled without saving.\n")
            sys.stdout.flush()
            break

        if key == "UP":
            color_idx = (color_idx + 1) % len(TEST_COLORS)
        elif key == "DOWN":
            color_idx = (color_idx - 1) % len(TEST_COLORS)
        elif key == "RIGHT":
            ch = CHANNELS[channel_idx]
            scales[ch] = round(min(2.0, scales[ch] + STEP), 2)
        elif key == "LEFT":
            ch = CHANNELS[channel_idx]
            scales[ch] = round(max(0.0, scales[ch] - STEP), 2)
        elif key == "TAB":
            channel_idx = (channel_idx + 1) % len(CHANNELS)
        elif key.lower() in CHANNELS:
            channel_idx = CHANNELS.index(key.lower())
        else:
            continue

        await ble.write(pack_color(current_rgb()))
        render_status()