"""
JacobNotifier — Pi Server
Runs on a Raspberry Pi (or any always-on Linux box).
Serves the parent web page and streams notifications to connected PC clients
via Server-Sent Events (SSE).

Install:  pip3 install flask
Run:      python3 server.py

Parents open  http://<pi-ip>:5000   on their phone.
Jacob's PC client connects to  http://<pi-ip>:5000/events  automatically.
"""

import json
import queue
import threading

from flask import Flask, Response, jsonify, render_template, request, stream_with_context

app = Flask(__name__)

PORT = 5000
MAX_MESSAGE_LENGTH = 300
HEARTBEAT_INTERVAL = 25  # seconds — keeps NAT/proxy connections alive

# ---------------------------------------------------------------------------
# Subscriber registry (one Queue per connected PC client)
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_subscribers: list[queue.Queue] = []


def _add_subscriber() -> queue.Queue:
    q: queue.Queue = queue.Queue()
    with _lock:
        _subscribers.append(q)
    return q


def _remove_subscriber(q: queue.Queue) -> None:
    with _lock:
        try:
            _subscribers.remove(q)
        except ValueError:
            pass


def _broadcast(payload: str) -> int:
    """Put payload onto every subscriber queue. Returns number of active clients."""
    with _lock:
        targets = list(_subscribers)
    for q in targets:
        q.put(payload)
    return len(targets)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/notify", methods=["POST"])
def notify():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()

    if not message:
        return jsonify({"ok": False, "error": "Message is empty"}), 400

    message = message[:MAX_MESSAGE_LENGTH]
    count = _broadcast(json.dumps({"message": message}))

    return jsonify({"ok": True, "delivered_to": count})


@app.route("/events")
def events():
    """SSE endpoint — Jacob's PC client keeps a persistent GET connection here."""
    q = _add_subscriber()

    def stream():
        try:
            while True:
                try:
                    data = q.get(timeout=HEARTBEAT_INTERVAL)
                    yield f"data: {data}\n\n"
                except queue.Empty:
                    # Heartbeat comment keeps the connection alive through NAT / proxies
                    yield ": heartbeat\n\n"
        finally:
            _remove_subscriber(q)

    return Response(
        stream_with_context(stream()),
        content_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.route("/status")
def status():
    with _lock:
        count = len(_subscribers)
    return jsonify({"ok": True, "connected_clients": count})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(f"JacobNotifier server starting on port {PORT}...")
    print("Parents should visit http://<this-pi-ip>:5000")
    app.run(host="0.0.0.0", port=PORT, threaded=True)
