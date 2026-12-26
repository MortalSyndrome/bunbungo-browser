"""Download handling for BunbunGo, with persistent download history."""
import json
import os
import shutil
import time

from PyQt6.QtCore import QObject, QProcess, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest

_STATE = QWebEngineDownloadRequest.DownloadState
_MAX_HISTORY = 200


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class DownloadItem:
    """One download (live or restored from history)."""

    def __init__(self, request, did, record=None):
        self.request = request
        if request is not None:
            self.id = did
            self.url = request.url().toString()
            self.name = request.downloadFileName()
            self.path = os.path.join(request.downloadDirectory(), self.name)
            self.received = request.receivedBytes()
            self.total = request.totalBytes()
            self.state = "downloading"
            self.started = time.time()
            self.finished = 0.0
        else:
            rec = record if isinstance(record, dict) else {}
            self.id = did
            self.url = str(rec.get("url") or "")
            self.name = os.path.basename(str(rec.get("name") or "download")) or "download"
            self.path = str(rec.get("path") or "")
            self.received = _as_int(rec.get("received"), 0)
            self.total = _as_int(rec.get("total"), 0)
            state = rec.get("state") or "completed"
            if state not in ("completed", "cancelled", "interrupted"):
                state = "interrupted"
            self.state = state
            self.started = _as_float(rec.get("started"), time.time()) or time.time()
            self.finished = _as_float(rec.get("finished"), 0.0)
        self._samples = [(time.time(), self.received)]

    @property
    def is_active(self):
        return self.state == "downloading"

    @property
    def is_finished(self):
        return self.state == "completed"

    def progress(self):
        if self.total and self.total > 0:
            return max(0.0, min(1.0, self.received / self.total))
        return 0.0

    def speed(self):
        now = time.time()
        self._samples = [(t, b) for t, b in self._samples if now - t < 4.0]
        self._samples.append((now, self.received))
        if len(self._samples) < 2:
            return 0.0
        t0, b0 = self._samples[0]
        t1, b1 = self._samples[-1]
        if t1 - t0 <= 0.05:
            return 0.0
        return max(0.0, (b1 - b0) / (t1 - t0))

    def to_record(self):
        return {
            "id": self.id,
            "url": self.url,
            "name": self.name,
            "path": self.path,
            "received": _as_int(self.received, 0),
            "total": _as_int(self.total, 0),
            "state": self.state if self.state != "downloading" else "interrupted",
            "started": self.started,
            "finished": self.finished,
        }


def human_size(n):
    if n is None or n < 0:
        return "—"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(n)} {unit}"
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def human_speed(bps):
    if bps <= 0:
        return ""
    return human_size(bps) + "/s"


class DownloadManager(QObject):
    itemChanged = pyqtSignal(object)
    listChanged = pyqtSignal()

    def __init__(self, profile, store, persist=True, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.store = store
        self.items = []
        self._next_id = 1
        self.history_path = os.path.join(store.dir, "downloads.json") if getattr(store, "dir", None) else ""
        self.persist = bool(persist and self.history_path)
        self._load_history()
        if profile is not None:
            profile.downloadRequested.connect(self._on_requested)

    # ---- persistence
    def _load_history(self):
        if not self.persist or not os.path.exists(self.history_path):
            return
        try:
            with open(self.history_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, TypeError):
            return
        if isinstance(data, dict):
            data = data.get("items")
        if not isinstance(data, list):
            return
        items = []
        used_ids = set()
        for rec in data:
            if not isinstance(rec, dict) or not rec.get("name"):
                continue
            did = _as_int(rec.get("id"), 0)
            if did <= 0 or did in used_ids:
                did = 0
            item = DownloadItem(None, did, rec)
            items.append(item)
            if did > 0:
                used_ids.add(did)
        next_free = max(used_ids, default=0) + 1
        for item in items:
            if item.id <= 0:
                item.id = next_free
                next_free += 1
        items.sort(key=lambda it: (it.finished or it.started or 0), reverse=True)
        self.items = items[:_MAX_HISTORY]
        self._next_id = max([i.id for i in self.items] + [next_free - 1, 0]) + 1

    def _save_history(self):
        if not self.persist or not self.history_path:
            return
        try:
            records = [item.to_record() for item in self.items[:_MAX_HISTORY]]
            os.makedirs(os.path.dirname(self.history_path), exist_ok=True)
            tmp = self.history_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(records, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.history_path)
        except OSError:
            pass

    # ---- live downloads
    def _unique_name(self, directory, name):
        name = os.path.basename(name) or "download"
        base, ext = os.path.splitext(name)
        candidate = name
        i = 1
        while os.path.exists(os.path.join(directory, candidate)):
            candidate = f"{base} ({i}){ext}"
            i += 1
        return candidate

    def _on_requested(self, request):
        directory = os.path.abspath(os.path.expanduser(self.store.get("download_dir") or "~/Downloads"))
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError:
            pass
        request.setDownloadDirectory(directory)
        suggested = request.suggestedFileName() or request.downloadFileName() or "download"
        name = self._unique_name(directory, suggested)
        request.setDownloadFileName(name)
        item = DownloadItem(request, self._next_id)
        self._next_id += 1
        request.accept()
        self.items.insert(0, item)
        request.receivedBytesChanged.connect(lambda _value=0, it=item: self._on_progress(it))
        request.totalBytesChanged.connect(lambda _value=0, it=item: self._on_progress(it))
        request.stateChanged.connect(lambda st=0, it=item: self._on_state(it, st))
        self._save_history()
        self.itemChanged.emit(item)
        self.listChanged.emit()

    def _on_progress(self, item):
        if not item.is_active:
            return
        item.received = item.request.receivedBytes()
        item.total = item.request.totalBytes()
        item.speed()
        self.itemChanged.emit(item)

    def _on_state(self, item, state):
        if state == _STATE.DownloadCompleted:
            item.state = "completed"
            item.received = item.total or item.request.receivedBytes()
            item.finished = time.time()
        elif state == _STATE.DownloadCancelled:
            item.state = "cancelled"
            item.finished = time.time()
        elif state == _STATE.DownloadInterrupted:
            item.state = "interrupted"
            item.finished = time.time()
        elif state == _STATE.DownloadInProgress:
            item.state = "downloading"
        self._save_history()
        self.itemChanged.emit(item)
        self.listChanged.emit()

    def cancel(self, item):
        if item.request is not None:
            try:
                item.request.cancel()
            except Exception:
                pass

    def remove(self, item):
        if item.is_active:
            self.cancel(item)
        if item in self.items:
            self.items.remove(item)
            self._save_history()
            self.listChanged.emit()

    def clear_finished(self):
        before = len(self.items)
        self.items = [i for i in self.items if i.is_active]
        if len(self.items) != before:
            self._save_history()
            self.listChanged.emit()

    # ---- opening files
    def open_folder(self):
        folder = os.path.abspath(os.path.expanduser(self.store.get("download_dir") or "~/Downloads"))
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
        if os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def open_file(self, item):
        if item.path and os.path.exists(item.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(item.path))

    def reveal(self, item):
        """Reveal the downloaded file in the system file manager."""
        path = os.path.abspath(item.path) if item.path else ""
        if path and os.path.exists(path) and shutil.which("dbus-send"):
            try:
                uri = QUrl.fromLocalFile(path).toString()
                res = QProcess.startDetached(
                    "dbus-send",
                    [
                        "--session",
                        "--dest=org.freedesktop.FileManager1",
                        "--type=method_call",
                        "/org/freedesktop/FileManager1",
                        "org.freedesktop.FileManager1.ShowItems",
                        f"array:string:{uri}",
                        "string:",
                    ],
                )
                ok = res[0] if isinstance(res, tuple) else bool(res)
                if ok:
                    return
            except Exception:
                pass
        folder = os.path.dirname(path) if path else ""
        if not folder or not os.path.isdir(folder):
            folder = os.path.abspath(os.path.expanduser(self.store.get("download_dir") or "~/Downloads"))
        if os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
