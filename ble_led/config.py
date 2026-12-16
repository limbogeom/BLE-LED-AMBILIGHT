from argparse import ArgumentParser, Namespace
import json
from pathlib import Path

DEVICE_PREFIX = "ELK-BLEDOB"

WRITE_UUIDS = (
    "0000fff3-0000-1000-8000-00805f9b34fb",
    "0000ffd9-0000-1000-8000-00805f9b34fb",
)

FPS = 10
SMOOTHING = 0.20
DEFAULT_GAMMA = 0.5

WRITE_WITH_RESPONSE = False
DISCOVERY_TIMEOUT = 5

CALIBRATION_FILE = Path.home() / ".config" / "ble-led" / "calibration.json"
DEFAULT_CALIBRATION: dict[str, float] = {
    "red": 1.0,
    "green": 1.0,
    "blue": 1.0,
}


def load_calibration(path: Path = CALIBRATION_FILE) -> dict[str, float]:
    if not path.exists():
        return DEFAULT_CALIBRATION.copy()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "red": float(data.get("red", 1.0)),
        "green": float(data.get("green", 1.0)),
        "blue": float(data.get("blue", 1.0)),
    }


def save_calibration(
    calibration: dict[str, float], path: Path = CALIBRATION_FILE
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(calibration, indent=2) + "\n", encoding="utf-8")
    return path


def parse_args() -> Namespace:
    parser = ArgumentParser(
        prog="ble-led",
        description="Cross-platform BLE Ambilight for Lotus Lantern controllers.",
    )

    parser.add_argument(
        "--gamma",
        type=float,
        default=DEFAULT_GAMMA,
        help="Gamma correction (>0).",
    )

    parser.add_argument(
        "--fps",
        type=int,
        default=FPS,
        help="Update rate (FPS).",
    )

    parser.add_argument(
        "--device",
        type=str,
        default=DEVICE_PREFIX,
        help="BLE device prefix.",
    )

    parser.add_argument(
        "--monitor",
        type=int,
        default=1,
        help="Monitor index.",
    )

    parser.add_argument(
        "--smoothing",
        type=float,
        default=SMOOTHING,
        help="Color smoothing factor (0.0-1.0).",
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging.",
    )

    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Calibrate wall color reflection in terminal.",
    )

    args = parser.parse_args()

    if args.gamma <= 0:
        parser.error("--gamma must be greater than 0.")

    if args.fps <= 0:
        parser.error("--fps must be greater than 0.")

    if not 0 <= args.smoothing <= 1:
        parser.error("--smoothing must be between 0 and 1.")

    return args