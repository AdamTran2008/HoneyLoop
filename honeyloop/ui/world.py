"""The Home and Quests pages: a drawn world, shown by the web engine that Windows already has.
The page is one text built from the files in web/. Nothing is loaded from the internet."""
import base64
import json
import os
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .creatures import DRAWINGS
from .theme import FONT

WEB = Path(__file__).parent / "web"


def page():
    """The whole page as one text."""
    parts = {n: (WEB / n).read_text("utf-8") for n in ("page.html", "page.css", "page.js", "pages.js",
                                                              "bridge.js", "art.js")}
    font = base64.b64encode(Path(FONT).read_bytes()).decode()
    art = parts["art.js"].replace("__ART__", json.dumps(DRAWINGS))
    out = parts["page.html"].replace("__ART__", art).replace("__CSS__", parts["page.css"])
    return out.replace("__JS__", parts["page.js"]).replace(
        "__PAGES__", parts["pages.js"] + parts["bridge.js"]).replace("__FONT__", (
        f"@font-face{{font-family:Fredoka;font-weight:300 700;src:url(data:font/ttf;base64,{font})}}"))


def prepare():
    """Before the first window. Returns False if this computer can't show the page."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return False
    os.environ.setdefault("QT_WEBVIEW_PLUGIN", "webview2")  # not a whole browser of our own
    try:
        from PySide6.QtWebView import QtWebView
        QtWebView.initialize()
        return True
    except (ImportError, RuntimeError):
        return False


class World(QWidget):
    said = Signal(list)  # what was clicked, such as ["wish", "clover"]
    failed = Signal()

    def __init__(self):
        super().__init__()
        from PySide6.QtWebView import QWebView
        self.view, self.ready, self.waiting, self.tries = QWebView(), False, {}, 0
        self.sent = {}
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(QWidget.createWindowContainer(self.view, self))
        self.view.loadHtml(page())
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def show_state(self, state):
        """Sends only what changed."""
        new = {k: v for k, v in state.items() if self.sent.get(k, ...) != v}
        self.sent.update(new)
        self.waiting.update(new)
        if self.ready and self.waiting:
            self.view.runJavaScript(f"HL.show({json.dumps(self.waiting)})", lambda _: None)
            self.waiting = {}

    def cheer(self, what):
        self.waiting["cheer"] = what

    def poll(self):
        if self.ready:
            return self.view.runJavaScript("HL.take()", self.took)
        self.tries += 1
        if self.tries > 150:  # 15 seconds
            self.timer.stop()
            return self.failed.emit()
        self.view.runJavaScript("typeof HL", self.started)

    def started(self, kind):
        if kind == "object" and not self.ready:
            self.ready = True
            self.show_state({})

    def took(self, text):
        for what in json.loads(text or "[]"):
            self.said.emit(what)
