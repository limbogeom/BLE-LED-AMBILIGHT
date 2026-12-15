from __future__ import annotations

import logging
import random

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

from ble_led.color import Color  # noqa: E402

logger = logging.getLogger("ble-led")

Gst.init(None)

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"

# Frames are scaled down by GStreamer, so averaging is very cheap.
# Keep WIDTH a multiple of 4 so rows have no padding.
WIDTH, HEIGHT = 64, 36


class ScreenCapture:

    def __init__(self, monitor: int = 1):
        # NOTE: on Wayland the monitor is chosen in the system dialog,
        # so this argument is kept only for compatibility.
        self.monitor = monitor
        self.last = Color()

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
        logger.info("Wayland screen capture started")

    # ---------- portal helpers ----------

    def _request(self, method, build_args):
        token = "t%d" % random.randint(0, 10**9)
        request_path = f"{PORTAL_PATH}/request/{self.sender}/{token}"
        result = {}

        def on_response(conn, sender, path, iface, signal, params, *rest):
            code, data = params.unpack()
            result["code"] = code
            result["data"] = data
            self.loop.quit()

        sub = self.bus.signal_subscribe(
            PORTAL, "org.freedesktop.portal.Request", "Response",
            request_path, None, Gio.DBusSignalFlags.NONE, on_response,
        )
        try:
            self.bus.call_sync(
                PORTAL, PORTAL_PATH, SCREENCAST, method,
                build_args(token), None, Gio.DBusCallFlags.NONE, -1,
            )
            self.loop.run()
        finally:
            self.bus.signal_unsubscribe(sub)

        if result.get("code") != 0:
            raise RuntimeError(
                f"Portal call {method} failed or was cancelled (code {result.get('code')})"
            )
        return result["data"]

    def _create_session(self):
        v = GLib.Variant

        data = self._request("CreateSession", lambda t: v("(a{sv})", ({
            "handle_token": v("s", t),
            "session_handle_token": v("s", "s" + t),
        },)))
        self.session = data["session_handle"]

        self._request("SelectSources", lambda t: v("(oa{sv})", (self.session, {
            "handle_token": v("s", t),
            "types": v("u", 1),         # 1 = monitor
            "cursor_mode": v("u", 1),   # 1 = hide cursor
            "multiple": v("b", False),
        })))

    def _start_stream(self):
        v = GLib.Variant

        data = self._request("Start", lambda t: v("(osa{sv})", (
            self.session, "", {"handle_token": v("s", t)},
        )))
        node_id = data["streams"][0][0]

        res, fd_list = self.bus.call_with_unix_fd_list_sync(
            PORTAL, PORTAL_PATH, SCREENCAST, "OpenPipeWireRemote",
            v("(oa{sv})", (self.session, {})), None,
            Gio.DBusCallFlags.NONE, -1, None, None,
        )
        fd = fd_list.get(res.unpack()[0])
        return node_id, fd

    # ---------- public API (same as before) ----------

    def close(self):
        try:
            self.pipeline.set_state(Gst.State.NULL)
        except Exception:
            pass
        try:
            self.bus.call_sync(
                PORTAL, self.session, "org.freedesktop.portal.Session",
                "Close", None, None, Gio.DBusCallFlags.NONE, -1,
            )
        except Exception:
            pass

    def grab(self):
        """Returns raw RGB bytes (WIDTH*HEIGHT*3) or None if no new frame."""
        sample = self.sink.emit("try-pull-sample", 100 * Gst.MSECOND)
        if sample is None:
            return None

        buf = sample.get_buffer()
        ok, info = buf.map(Gst.MapFlags.READ)
        if not ok:
            return None
        try:
            return bytes(info.data)
        finally:
            buf.unmap(info)

    def average_color(self) -> Color:
        try:
            rgb = self.grab()
            if rgb is None:
                # no new frame yet: keep the last colour instead of flashing black
                return self.last.copy()

            pixels = len(rgb) // 3
            self.last = Color(
                sum(rgb[0::3]) // pixels,
                sum(rgb[1::3]) // pixels,
                sum(rgb[2::3]) // pixels,
            )
            return self.last.copy()

        except Exception as e:
            logger.exception("Screen capture failed: %s", e)
            return self.last.copy()
