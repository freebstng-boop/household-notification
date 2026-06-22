"""
JacobNotifier — runs in the system tray and shows a Windows toast notification
whenever parents submit a message from the local-network web page.

Usage:
    python app.py

Parents open http://<this-PC's-IP>:5000 on their phone and type a message.
"""

import socket
import threading
import io
import sys

from flask import Flask, render_template, request, jsonify
from PIL import Image, ImageDraw
import pystray
from winotify import Notification, audio

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PORT = 5000
APP_ID = "JacobNotifier"
MAX_MESSAGE_LENGTH = 300  # chars — server-side cap

# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------

flask_app = Flask(__name__)


@flask_app.route("/")
def index():
    return render_template("index.html")


@flask_app.route("/notify", methods=["POST"])
def notify():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()

    if not message:
        return jsonify({"ok": False, "error": "Message is empty"}), 400

    # Cap length to prevent abuse
    message = message[:MAX_MESSAGE_LENGTH]

    toast = Notification(
        app_id=APP_ID,
        title="WILLIAMS INTERCOM",
        msg=message,
        duration="short",
    )
    toast.set_audio(audio.Default, loop=False)
    toast.show()

    return jsonify({"ok": True})


def run_flask(icon):
    """Called by pystray in a daemon thread once the tray icon is ready."""
    icon.visible = True
    flask_app.run(host="0.0.0.0", port=PORT, use_reloader=False, threaded=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_local_ip() -> str:
    """Return the machine's LAN IP address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def create_tray_icon() -> Image.Image:
    """Draw a simple bell-shaped icon programmatically (no image file needed)."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Filled red circle background
    margin = 2
    draw.ellipse([margin, margin, size - margin, size - margin], fill=(220, 50, 50, 255))

    # White bell body
    bx, by = size // 2, size // 2
    draw.ellipse([bx - 16, by - 18, bx + 16, by + 10], fill="white")
    draw.rectangle([bx - 16, by - 4, bx + 16, by + 14], fill="white")

    # Bell clapper
    draw.ellipse([bx - 5, by + 10, bx + 5, by + 20], fill="white")

    # Bell top stem
    draw.rectangle([bx - 3, by - 22, bx + 3, by - 15], fill="white")

    return img


# ---------------------------------------------------------------------------
# System tray
# ---------------------------------------------------------------------------

def build_tray_menu(icon: pystray.Icon):
    local_ip = get_local_ip()
    url = f"http://{local_ip}:{PORT}"

    def copy_url(icon, item):
        try:
            import subprocess
            subprocess.run(["clip"], input=url.encode(), check=True)
            # Notify the user that the URL was copied
            toast = Notification(
                app_id=APP_ID,
                title="URL Copied",
                msg=f"Parents can visit:\n{url}",
                duration="short",
            )
            toast.show()
        except Exception:
            pass

    def quit_app(icon, item):
        icon.stop()
        # Give Flask's thread a moment to notice, then force-exit
        threading.Timer(0.5, lambda: sys.exit(0)).start()

    return pystray.Menu(
        pystray.MenuItem(f"JacobNotifier  —  {url}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Copy parent URL to clipboard", copy_url),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_app),
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    icon_image = create_tray_icon()
    local_ip = get_local_ip()

    icon = pystray.Icon(
        name=APP_ID,
        icon=icon_image,
        title=f"JacobNotifier — http://{local_ip}:{PORT}",
        menu=None,  # built below after icon is created
    )

    # Build menu with a reference to the icon for callbacks
    icon.menu = build_tray_menu(icon)

    # pystray runs setup() in a daemon thread; we start Flask there
    icon.run(setup=run_flask)


if __name__ == "__main__":
    main()
