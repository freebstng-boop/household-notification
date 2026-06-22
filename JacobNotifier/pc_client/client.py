"""
JacobNotifier — PC Client
Runs in the Windows system tray. Connects to the Pi server via Server-Sent
Events (SSE) and shows a Windows toast notification whenever a message arrives.

First run: a setup dialog asks for the Pi's IP address.
Config is saved to %APPDATA%\\JacobNotifier\\config.json.

Build to .exe:  build.bat
Run directly:   python client.py
"""

import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog

import pystray
import requests
from PIL import Image, ImageDraw
from winotify import Notification, audio

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

APP_ID = "JacobNotifier"
CONFIG_DIR = os.path.join(os.environ.get("APPDATA", "."), "JacobNotifier")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")


def load_config() -> dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_config(config: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------

def build_server_url(raw: str) -> str:
    """Turn a bare IP or hostname into a full http://host:5000 URL."""
    raw = raw.strip().rstrip("/")
    if not raw.startswith("http"):
        raw = f"http://{raw}"
    # Add default port if none given (no third colon after the scheme slashes)
    scheme_stripped = raw[raw.index("//") + 2:]
    if ":" not in scheme_stripped:
        raw += ":5000"
    return raw


def test_connection(server_url: str) -> bool:
    try:
        r = requests.get(f"{server_url}/status", timeout=5)
        return r.status_code == 200
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Setup dialog helpers (tkinter — always create a fresh Tk root per call)
# ---------------------------------------------------------------------------

def _ask_string(title: str, prompt: str, initial: str = "") -> str | None:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    value = simpledialog.askstring(title, prompt, initialvalue=initial, parent=root)
    root.destroy()
    return value


def _show_info(title: str, message: str) -> None:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    messagebox.showinfo(title, message, parent=root)
    root.destroy()


def _ask_retry_cancel(title: str, message: str) -> bool:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    result = messagebox.askretrycancel(title, message, parent=root)
    root.destroy()
    return bool(result)


# ---------------------------------------------------------------------------
# First-run setup wizard (runs on main thread before pystray starts)
# ---------------------------------------------------------------------------

def first_run_setup() -> dict | None:
    while True:
        raw_ip = _ask_string(
            "JacobNotifier Setup",
            "Enter your Raspberry Pi's IP address\n(e.g.  192.168.1.50)",
            initial="192.168.1.",
        )
        if raw_ip is None:
            return None  # user cancelled

        server_url = build_server_url(raw_ip)

        if test_connection(server_url):
            _show_info("JacobNotifier", f"Connected!\n\nServer: {server_url}")
            return {"server_url": server_url}
        else:
            retry = _ask_retry_cancel(
                "Connection Failed",
                f"Could not reach:\n{server_url}\n\n"
                "Make sure:\n"
                "• The Pi server is running  (python3 server.py)\n"
                "• You are on the same Wi-Fi\n"
                "• The IP address is correct",
            )
            if not retry:
                return None


# ---------------------------------------------------------------------------
# Toast notifications
# ---------------------------------------------------------------------------

def show_toast(message: str) -> None:
    toast = Notification(
        app_id=APP_ID,
        title="📣 Parents are calling!",
        msg=message,
        duration="short",
    )
    toast.set_audio(audio.Default, loop=False)
    toast.show()


# ---------------------------------------------------------------------------
# SSE listener (runs in a daemon thread, auto-reconnects)
# ---------------------------------------------------------------------------

class SSEListener:
    """Connects to the Pi's /events SSE endpoint and dispatches toasts."""

    # Read timeout slightly larger than server's heartbeat interval (25 s)
    _READ_TIMEOUT = 35

    def __init__(self, server_url: str, icon: pystray.Icon):
        self.server_url = server_url
        self.icon = icon
        self._stop = threading.Event()
        self._resp = None
        self._resp_lock = threading.Lock()

    def stop(self) -> None:
        self._stop.set()
        with self._resp_lock:
            if self._resp is not None:
                try:
                    self._resp.close()
                except Exception:
                    pass

    def run(self) -> None:
        while not self._stop.is_set():
            self._set_status("Connecting…")
            try:
                resp = requests.get(
                    f"{self.server_url}/events",
                    stream=True,
                    timeout=(10, self._READ_TIMEOUT),
                    headers={"Accept": "text/event-stream", "Cache-Control": "no-cache"},
                )
                resp.raise_for_status()

                with self._resp_lock:
                    self._resp = resp

                self._set_status("Connected ✓")

                for raw_line in resp.iter_lines():
                    if self._stop.is_set():
                        return
                    if raw_line and raw_line.startswith(b"data: "):
                        try:
                            payload = json.loads(raw_line[6:])
                            show_toast(payload["message"])
                        except (json.JSONDecodeError, KeyError):
                            pass

            except Exception:
                if self._stop.is_set():
                    return
                self._set_status("Disconnected — retrying in 5 s…")
                self._stop.wait(timeout=5)
            finally:
                with self._resp_lock:
                    self._resp = None

    def _set_status(self, status: str) -> None:
        self.icon.title = f"JacobNotifier — {status}"


# ---------------------------------------------------------------------------
# System tray icon
# ---------------------------------------------------------------------------

def create_icon_image() -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    m = 2
    draw.ellipse([m, m, size - m, size - m], fill=(220, 50, 50, 255))
    bx, by = size // 2, size // 2
    draw.ellipse([bx - 16, by - 18, bx + 16, by + 10], fill="white")
    draw.rectangle([bx - 16, by - 4, bx + 16, by + 14], fill="white")
    draw.ellipse([bx - 5, by + 10, bx + 5, by + 20], fill="white")
    draw.rectangle([bx - 3, by - 22, bx + 3, by - 15], fill="white")
    return img


def build_menu(icon: pystray.Icon, listener: SSEListener, config: dict) -> pystray.Menu:
    server_url = config.get("server_url", "")

    def change_server(icon, item):
        """Show IP dialog in a worker thread (safe on Windows), then restart listener."""
        def _change():
            bare = server_url.replace("http://", "").rsplit(":", 1)[0]
            new_raw = _ask_string(
                "Change Server",
                "Enter the Raspberry Pi's IP address:",
                initial=bare,
            )
            if not new_raw:
                return

            new_url = build_server_url(new_raw)
            if not test_connection(new_url):
                _show_info(
                    "Connection Failed",
                    f"Could not reach {new_url}\nThe server address was not changed.",
                )
                return

            config["server_url"] = new_url
            save_config(config)

            # Stop old listener, start a new one with the updated URL
            listener.stop()
            new_listener = SSEListener(new_url, icon)
            threading.Thread(target=new_listener.run, daemon=True).start()

            # Rebuild the menu so it shows the new URL
            icon.menu = build_menu(icon, new_listener, config)

        threading.Thread(target=_change, daemon=True).start()

    def quit_app(icon, item):
        listener.stop()
        icon.stop()
        sys.exit(0)

    return pystray.Menu(
        pystray.MenuItem(f"Server: {server_url}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Change server IP…", change_server),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_app),
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    # 1. Load or create config (tkinter dialogs on the main thread)
    config = load_config()
    if not config.get("server_url"):
        config = first_run_setup()
        if config is None:
            sys.exit(0)
        save_config(config)

    server_url = config["server_url"]

    # 2. Create tray icon
    icon = pystray.Icon(
        name=APP_ID,
        icon=create_icon_image(),
        title="JacobNotifier — Connecting…",
    )

    listener = SSEListener(server_url, icon)
    icon.menu = build_menu(icon, listener, config)

    # 3. pystray's setup callback runs in a daemon thread — start SSE listener there
    def on_ready(icon):
        icon.visible = True
        listener.run()  # blocks until stopped

    icon.run(setup=on_ready)


if __name__ == "__main__":
    main()
