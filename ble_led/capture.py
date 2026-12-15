from __future__ import annotations

import logging
import os
import random
import sys

from ble_led.color import Color

logger = logging.getLogger("ble-led")

# Wayland backend: small frame, scaled down by GStreamer so averaging is cheap.
WIDTH, HEIGHT = 64, 36


def _is_wayland() -> bool:
    return sys.platform.startswith("linux") and (
        os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        or bool(os.environ.get("WAYLAND_DISPLAY"))
    )


def _average_rgb(rgb: bytes) -> Color:
    pixels = len(rgb) // 3
    return Color(
        sum(rgb[0::3]) // pixels,
        sum(rgb[1::3]) // pixels,
        sum(rgb[2::3]) // pixels,
    )


class _MSSBackend:
    """Windows, macOS, Linux X11."""

    def __init__(self, monitor: int):
        from mss import mss

        self.monitor = monitor
        self.sct = mss()

    def average_color(self) -> Color:
        img = self.sct.grab(self.sct.monitors[self.monitor])
        return _average_rgb(img.rgb)

    def close(self):
        self.sct.close()


class _WaylandBackend:
    """Linux Wayland, via xdg-desktop-portal ScreenCast + PipeWire."""

    PORTAL = "org.freedesktop.portal.Desktop"
    PATH = "/org/freedesktop/portal/desktop"
    SCREENCAST = "org.freedesktop.portal.ScreenCast"

    def __init__(self):
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gio, GLib, Gst

        self.Gio, self.GLib, self.Gst = Gio, GLib, Gst
        Gst.init(None)

        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.sender = self.bus.get_unique_name()[1:].replace(".", "_")
        self.loop = GLib.MainLoop()
        self.session = None

        self._create_session()
        node_id, fd = self._start_stream()

        self.pipeline = Gst.parse_launch(
            f"pipewiresrc fd={fd} path={node_id} ! videoconvert ! videoscale ! "
            f"video/x-raw,format=RGB,width={WIDTH},height={HEIGHT} ! "
            "appsink name=sink max-buffers=1 drop=true sync=false"
        )
        self.sink = self.pipeline.get_by_name("sink")
        self.pipeline.set_state(Gst.State.PLAYING)

    def _request(self, method, build_args):
        Gio, GLib = self.Gio, self.GLib
        token = "t%d" % random.randint(0, 10**9)
        request_path = f"{self.PATH}/request/{self.sender}/{token}"
        result = {}

        def on_response(conn, sender, path, iface, signal, params, *rest):
            code, data = params.unpack()
            result["code"], result["data"] = code, data
            self.loop.quit()

        sub = self.bus.signal_subscribe(
            self.PORTAL, "org.freedesktop.portal.Request", "Response",
            request_path, None, Gio.DBusSignalFlags.NONE, on_response,
        )
        try:
            self.bus.call_sync(
                self.PORTAL, self.PATH, self.SCREENCAST, method,
                build_args(token), None, Gio.DBusCallFlags.NONE, -1,
            )
            self.loop.run()
        finally:
            self.bus.signal_unsubscribe(sub)

        if result.get("code") != 0:
            raise RuntimeError(f"Portal call {method} failed or was cancelled")
        return result["data"]

    def _create_session(self):
        v = self.GLib.Variant
        data = self._request("CreateSession", lambda t: v("(a{sv})", ({
            "handle_token": v("s", t),
            "session_handle_token": v("s", "s" + t),
        },)))
        self.session = data["session_handle"]

        self._request("SelectSources", lambda t: v("(oa{sv})", (self.session, {
            "handle_token": v("s", t),
            "types": v("u", 1),
            "cursor_mode": v("u", 1),
            "multiple": v("b", False),
        })))

    def _start_stream(self):
        v, Gio = self.GLib.Variant, self.Gio
        data = self._request("Start", lambda t: v("(osa{sv})", (
            self.session, "", {"handle_token": v("s", t)},
        )))
        node_id = data["streams"][0][0]

        res, fd_list = self.bus.call_with_unix_fd_list_sync(
            self.PORTAL, self.PATH, self.SCREENCAST, "OpenPipeWireRemote",
            v("(oa{sv})", (self.session, {})), None,
            Gio.DBusCallFlags.NONE, -1, None, None,
        )
        return node_id, fd_list.get(res.unpack()[0])

    def average_color(self):
        Gst = self.Gst
        sample = self.sink.emit("try-pull-sample", 100 * Gst.MSECOND)
        if sample is None:
            return None  # no new frame yet

        buf = sample.get_buffer()
        ok, info = buf.map(Gst.MapFlags.READ)
        if not ok:
            return None
        try:
            return _average_rgb(bytes(info.data))
        finally:
            buf.unmap(info)

    def close(self):
        try:
            self.pipeline.set_state(self.Gst.State.NULL)
        except Exception:
            pass
        try:
            self.bus.call_sync(
                self.PORTAL, self.session, "org.freedesktop.portal.Session",
                "Close", None, None, self.Gio.DBusCallFlags.NONE, -1,
            )
        except Exception:
            pass


class ScreenCapture:

    def __init__(self, monitor: int = 1):
        self.monitor = monitor
        self.last = Color()

        if _is_wayland():
            logger.info("Wayland detected: using PipeWire portal capture")
            self.backend = _WaylandBackend()
        else:
            logger.info("Using mss capture")
            self.backend = _MSSBackend(monitor)

    def close(self):
        self.backend.close()

    def average_color(self) -> Color:
        try:
            color = self.backend.average_color()
            if color is not None:
                self.last = color
        except Exception as e:
            logger.exception("Screen capture failed: %s", e)
        return self.last.copy()