# BLE-LED-AMBILIGHT

Turn your screen into an Ambilight setup. This grabs the average color of
your display in real time and streams it straight to your ELK-BLEDOB LED
strip over Bluetooth: smooth, gamma-corrected, no extra hardware needed.

## Install

```bash
git clone https://github.com/limbogeom/BLE-LED-AMBILIGHT.git
cd BLE-LED-AMBILIGHT
python3 -m venv .venv
source .venv/bin/activate   # .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

### Linux (Wayland)

On Wayland, apps can't read the screen directly, so capture goes through the
PipeWire screen-share portal. Install the system packages first (Fedora shown):

```bash
sudo dnf install python3-gobject gstreamer1-plugins-base pipewire-gstreamer
python3 -m venv --system-site-packages .venv
```

The `--system-site-packages` flag is needed because `gi` (PyGObject) can't be
installed with pip. When you start the program, your desktop will show a
"share your screen" dialog. Pick the monitor you want to mirror.

## Usage

```bash
python main.py
```

That's it. It will scan for your LED strip, connect, and start mirroring your
screen. Tune it with a few flags if you want:

| Flag           | Default        | What it does                                      |
| -------------- | -------------- | ------------------------------------------------- |
| `--device`     | `ELK-BLEDOB`   | BLE device name prefix to scan for                |
| `--monitor`    | `1`            | Which monitor to capture (ignored on Wayland)     |
| `--gamma`      | `0.5`          | Gamma correction                                  |
| `--fps`        | `10`           | Update rate                                       |
| `--smoothing`  | `0.20`         | How much color transitions ease in                |
| `--debug`      | off            | Verbose per-frame logging                         |

## How it works

Screen color → gamma correction + smoothing → packed into the LED strip's
protocol → sent over BLE. Simple pipeline, tuned to avoid flicker while
still feeling responsive.

## Troubleshooting

**The LEDs stay black.** Run with `--debug`. If the log keeps showing
`Color(red=0, green=0, blue=0)`, screen capture is returning black frames.
This is usually a Wayland issue (see the Linux section above).

**The strip isn't found.** Make sure it's powered on and not connected to the
phone app, then check that `--device` matches the start of its Bluetooth name.

## License

MIT. See [LICENSE](LICENSE).
