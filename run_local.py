"""Open the local survey workspace, reusing an existing server if possible."""
import json
import threading
import time
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn

URL = "http://127.0.0.1:8001/"


def ready() -> bool:
    try:
        with urlopen(URL + "api/health", timeout=1) as response:
            data = json.load(response)
        return data.get("status") == "ok" and "synthetic_rows" in data
    except (URLError, OSError, ValueError):
        return False


def open_when_ready() -> None:
    for _ in range(80):
        if ready():
            webbrowser.open(URL)
            return
        time.sleep(0.25)


if __name__ == "__main__":
    if ready():
        webbrowser.open(URL)
    else:
        print(f"Speedwise opens at {URL}  Keep this window open. Press Ctrl+C to stop.")
        threading.Thread(target=open_when_ready, daemon=True).start()
        uvicorn.run("api.index:app", host="127.0.0.1", port=8001)

