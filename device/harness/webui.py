"""Host-side loader for the on-device web console assets.

The UI sources live beside this module as ``webui_index.html``,
``webui_app.css`` and ``webui_app.js``. The running server streams those files
directly from flash and does not import this module, keeping roughly 193 KB of
UI text out of the MicroPython heap. Host tests and tools can keep importing
``INDEX_HTML``/``APP_CSS``/``APP_JS`` with the same contents as before.
"""


def _asset_text(name):
    path = str(globals().get("__file__", "/harness/webui.py")).replace("\\", "/")
    directory = path.rsplit("/", 1)[0] if "/" in path else "."
    with open(directory + "/" + name, "rb") as stream:
        return stream.read().decode("utf-8")


INDEX_HTML = _asset_text("webui_index.html")
APP_CSS = _asset_text("webui_app.css")
APP_JS = _asset_text("webui_app.js")
