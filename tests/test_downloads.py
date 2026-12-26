"""Unit tests for download helpers, filenames and progress math."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "files"))

from unittest import mock  # noqa: E402

from PyQt6.QtCore import QUrl  # noqa: E402
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest  # noqa: E402

from bunbungo_downloads import (  # noqa: E402
    DownloadItem,
    DownloadManager,
    human_size,
    human_speed,
)
from bunbungo_store import Store  # noqa: E402


class FakeRequest:
    def __init__(self, directory, name, received=0, total=0):
        self._url = QUrl("https://example.com/file.bin")
        self._dir = directory
        self._name = name
        self._received = received
        self._total = total

    def url(self):
        return self._url

    def downloadDirectory(self):
        return self._dir

    def downloadFileName(self):
        return self._name

    def receivedBytes(self):
        return self._received

    def totalBytes(self):
        return self._total


class HelpersTestCase(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual(human_size(None), "—")
        self.assertEqual(human_size(-5), "—")
        self.assertEqual(human_size(0), "0 B")
        self.assertEqual(human_size(1023), "1023 B")
        self.assertEqual(human_size(1024), "1.0 KB")
        self.assertEqual(human_size(1536), "1.5 KB")
        self.assertEqual(human_size(1024**2), "1.0 MB")
        self.assertEqual(human_size(int(1.5 * 1024**2)), "1.5 MB")
        self.assertEqual(human_size(1024**3), "1.0 GB")
        self.assertEqual(human_size(1024**4), "1.0 TB")

    def test_human_speed(self):
        self.assertEqual(human_speed(0), "")
        self.assertEqual(human_speed(-1), "")
        self.assertEqual(human_speed(2048), "2.0 KB/s")
        self.assertEqual(human_speed(1024**2), "1.0 MB/s")


class FilenameTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bunbungo-dl-", dir="/tmp")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _mgr():
        # _unique_name only needs the directory and does not touch Qt state.
        return DownloadManager.__new__(DownloadManager)

    def test_unique_names(self):
        mgr = self._mgr()
        self.assertEqual(mgr._unique_name(self.tmp, "file.txt"), "file.txt")
        open(os.path.join(self.tmp, "file.txt"), "w").close()
        self.assertEqual(mgr._unique_name(self.tmp, "file.txt"), "file (1).txt")
        open(os.path.join(self.tmp, "file (1).txt"), "w").close()
        self.assertEqual(mgr._unique_name(self.tmp, "file.txt"), "file (2).txt")

    def test_name_sanitizing(self):
        mgr = self._mgr()
        self.assertEqual(mgr._unique_name(self.tmp, "../evil.txt"), "evil.txt")
        self.assertEqual(mgr._unique_name(self.tmp, "/tmp/absolute.bin"), "absolute.bin")
        self.assertEqual(mgr._unique_name(self.tmp, ""), "download")
        self.assertEqual(mgr._unique_name(self.tmp, "no-extension"), "no-extension")


class DownloadItemTestCase(unittest.TestCase):
    def test_progress(self):
        req = FakeRequest("/tmp", "file.bin", received=50, total=100)
        item = DownloadItem(req, 1)
        self.assertEqual(item.progress(), 0.5)
        self.assertTrue(item.is_active)
        self.assertFalse(item.is_finished)

        req._total = 0
        item2 = DownloadItem(req, 2)
        self.assertEqual(item2.progress(), 0.0)

        # Progress is clamped when the engine reports received > total.
        req._total = 100
        req._received = 150
        item3 = DownloadItem(req, 3)
        self.assertEqual(item3.progress(), 1.0)

    def test_state_flags_and_speed(self):
        req = FakeRequest("/tmp", "file.bin", received=100, total=100)
        item = DownloadItem(req, 1)
        item.state = "completed"
        self.assertFalse(item.is_active)
        self.assertTrue(item.is_finished)

        now = time.time()
        item.received = 4096
        item._samples = [(now - 2.0, 0)]
        bps = item.speed()
        self.assertGreater(bps, 0)
        self.assertLess(bps, 4096)

    def test_speed_without_samples(self):
        req = FakeRequest("/tmp", "file.bin", received=100, total=100)
        item = DownloadItem(req, 1)
        item._samples = [(time.time(), 100)]
        self.assertEqual(item.speed(), 0.0)

    def test_restored_item_and_record(self):
        item = DownloadItem(
            None,
            7,
            {
                "id": 7,
                "url": "https://example.com/a.bin",
                "name": "a.bin",
                "path": "/tmp/a.bin",
                "received": 2048,
                "total": 4096,
                "state": "completed",
                "started": 100.0,
                "finished": 120.0,
            },
        )
        self.assertIsNone(item.request)
        self.assertTrue(item.is_finished)
        self.assertFalse(item.is_active)
        self.assertEqual(item.progress(), 0.5)
        self.assertEqual(item.speed(), 0.0)
        rec = item.to_record()
        self.assertEqual(rec["id"], 7)
        self.assertEqual(rec["name"], "a.bin")
        self.assertEqual(rec["state"], "completed")
        # Unknown/unfinished stored states become interrupted, names and numbers stay safe.
        weird = DownloadItem(None, 8, {"name": "../../x.bin", "state": "downloading", "received": "bad"})
        self.assertEqual(weird.name, "x.bin")
        self.assertEqual(weird.state, "interrupted")
        self.assertEqual(weird.received, 0)
        rec2 = weird.to_record()
        self.assertEqual(rec2["state"], "interrupted")
        bad_state = DownloadItem(None, 9, {"name": "x", "state": "weird"})
        self.assertEqual(bad_state.state, "interrupted")


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, fn):
        self.slots.append(fn)

    def emit(self, *args):
        for fn in list(self.slots):
            fn(*args)


class FakeDownloadRequest:
    """Small stand-in for QWebEngineDownloadRequest's signals and methods."""

    def __init__(self, name="file.bin", directory="/tmp"):
        self._url = QUrl("https://example.com/" + name)
        self._dir = directory
        self._name = name
        self._received = 0
        self._total = 0
        self.accepted = False
        self.cancelled = False
        self.receivedBytesChanged = _Signal()
        self.totalBytesChanged = _Signal()
        self.stateChanged = _Signal()

    def url(self):
        return self._url

    def downloadDirectory(self):
        return self._dir

    def downloadFileName(self):
        return self._name

    def suggestedFileName(self):
        return self._name

    def setDownloadDirectory(self, directory):
        self._dir = directory

    def setDownloadFileName(self, name):
        self._name = name

    def accept(self):
        self.accepted = True

    def cancel(self):
        self.cancelled = True

    def receivedBytes(self):
        return self._received

    def totalBytes(self):
        return self._total


class FakeProfile:
    def __init__(self):
        self.downloadRequested = _Signal()


class DownloadManagerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bunbungo-dlmgr-", dir="/tmp")
        self.store = Store(os.path.join(self.tmp, "config"))
        self.dl_dir = os.path.join(self.tmp, "downloads")
        self.store.set("download_dir", self.dl_dir)
        self.profile = FakeProfile()
        self.mgr = DownloadManager(self.profile, self.store)
        self.items = []
        self.mgr.itemChanged.connect(self.items.append)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _start(self, name="file.bin"):
        req = FakeDownloadRequest(name)
        self.profile.downloadRequested.emit(req)
        return req, self.mgr.items[0]

    def test_request_accepts_and_tracks_lifecycle(self):
        req, item = self._start("photo.png")
        self.assertTrue(req.accepted)
        self.assertEqual(req.downloadDirectory(), self.dl_dir)
        self.assertTrue(os.path.isdir(self.dl_dir))
        self.assertEqual(item.state, "downloading")
        self.assertTrue(item.is_active)
        self.assertEqual(self.mgr.items[0], item)
        self.assertEqual(self.items[-1], item)

        req._total = 1000
        req._received = 400
        req.receivedBytesChanged.emit()
        self.assertEqual(item.total, 1000)
        self.assertEqual(item.received, 400)
        self.assertAlmostEqual(item.progress(), 0.4)

        state = QWebEngineDownloadRequest.DownloadState
        req._received = 1000
        req.stateChanged.emit(state.DownloadCompleted)
        self.assertEqual(item.state, "completed")
        self.assertFalse(item.is_active)
        self.assertTrue(item.is_finished)
        self.assertGreater(item.finished, 0)
        self.assertEqual(item.received, 1000)

        # History is persisted immediately.
        path = os.path.join(self.store.dir, "downloads.json")
        self.assertTrue(os.path.exists(path))
        with open(path, "r", encoding="utf-8") as f:
            records = json.load(f)
        self.assertEqual(records[0]["name"], "photo.png")
        self.assertEqual(records[0]["state"], "completed")

        # A fresh manager restores the history.
        mgr2 = DownloadManager(FakeProfile(), self.store)
        self.assertEqual(len(mgr2.items), 1)
        restored = mgr2.items[0]
        self.assertEqual(restored.name, "photo.png")
        self.assertEqual(restored.state, "completed")
        self.assertEqual(restored.received, 1000)
        self.assertIsNone(restored.request)
        self.assertTrue(restored.is_finished)

    def test_unique_filename_and_cancel_remove(self):
        os.makedirs(self.dl_dir, exist_ok=True)
        open(os.path.join(self.dl_dir, "dup.txt"), "w").close()
        open(os.path.join(self.dl_dir, "dup (1).txt"), "w").close()
        req, item = self._start("dup.txt")
        self.assertEqual(req.downloadFileName(), "dup (2).txt")
        self.assertEqual(item.name, "dup (2).txt")
        self.mgr.cancel(item)
        self.assertTrue(req.cancelled)
        self.mgr.remove(item)
        self.assertEqual(self.mgr.items, [])
        self.assertEqual(DownloadManager(FakeProfile(), self.store).items, [])

    def test_clear_finished_keeps_active(self):
        req1, done = self._start("one.bin")
        req2, active = self._start("two.bin")
        self.mgr._on_state(done, QWebEngineDownloadRequest.DownloadState.DownloadCompleted)
        self.mgr.clear_finished()
        self.assertEqual(self.mgr.items, [active])
        self.assertEqual([i.name for i in DownloadManager(FakeProfile(), self.store).items], ["two.bin"])

        # Cancelled and interrupted also count as finished and are removed.
        self.mgr._on_state(active, QWebEngineDownloadRequest.DownloadState.DownloadCancelled)
        self.assertTrue(active.is_finished is False)
        self.assertEqual(active.state, "cancelled")
        self.mgr.clear_finished()
        self.assertEqual(self.mgr.items, [])
        self.assertEqual(DownloadManager(FakeProfile(), self.store).items, [])

    def test_private_manager_does_not_persist(self):
        priv = DownloadManager(FakeProfile(), self.store, persist=False)
        self.assertEqual(priv.items, [])
        req = FakeDownloadRequest("secret.bin")
        priv.profile.downloadRequested.emit(req)
        self.assertEqual(len(priv.items), 1)
        req.stateChanged.emit(QWebEngineDownloadRequest.DownloadState.DownloadCompleted)
        # No downloads history was created by the private manager.
        self.assertFalse(os.path.exists(os.path.join(self.store.dir, "downloads.json")))
        self.assertEqual(DownloadManager(FakeProfile(), self.store).items, [])

    def test_reveal_uses_dbus_then_falls_back(self):
        os.makedirs(self.dl_dir, exist_ok=True)
        path = os.path.join(self.dl_dir, "movie.mp4")
        open(path, "w").close()
        item = DownloadItem(None, 1, {"name": "movie.mp4", "path": path, "state": "completed"})
        with mock.patch("bunbungo_downloads.shutil.which", return_value="/usr/bin/dbus-send"):
            with mock.patch("bunbungo_downloads.QProcess.startDetached", return_value=(True, 0)) as start:
                self.mgr.reveal(item)
                self.assertEqual(start.call_count, 1)
                args = start.call_args[0][1]
                self.assertIn("org.freedesktop.FileManager1.ShowItems", args)
                self.assertEqual(args[-1], "string:")
                self.assertEqual(args[-2], "array:string:file://" + path)
        with mock.patch("bunbungo_downloads.shutil.which", return_value=None):
            with mock.patch("bunbungo_downloads.QDesktopServices.openUrl") as open_url:
                self.mgr.reveal(item)
                open_url.assert_called_once()
                self.assertEqual(open_url.call_args[0][0].toLocalFile(), self.dl_dir)
        # Missing file opens its remembered folder.
        missing = DownloadItem(None, 2, {"name": "gone.bin", "path": os.path.join(self.dl_dir, "gone.bin")})
        with mock.patch("bunbungo_downloads.shutil.which", return_value=None):
            with mock.patch("bunbungo_downloads.QDesktopServices.openUrl") as open_url:
                self.mgr.reveal(missing)
                open_url.assert_called_once()
                self.assertEqual(open_url.call_args[0][0].toLocalFile(), self.dl_dir)

    def test_open_folder_and_file(self):
        with mock.patch("bunbungo_downloads.QDesktopServices.openUrl") as open_url:
            self.mgr.open_folder()
            open_url.assert_called_once()
            self.assertEqual(open_url.call_args[0][0].toLocalFile(), self.dl_dir)
        path = os.path.join(self.dl_dir, "doc.pdf")
        open(path, "w").close()
        item = DownloadItem(None, 1, {"name": "doc.pdf", "path": path, "state": "completed"})
        with mock.patch("bunbungo_downloads.QDesktopServices.openUrl") as open_url:
            self.mgr.open_file(item)
            open_url.assert_called_once()
            self.assertEqual(open_url.call_args[0][0].toLocalFile(), path)
        # Missing files are ignored.
        with mock.patch("bunbungo_downloads.QDesktopServices.openUrl") as open_url:
            self.mgr.open_file(DownloadItem(None, 2, {"name": "none.bin", "path": "/no/such/file"}))
            open_url.assert_not_called()

    def test_history_file_sanitizes_entries(self):
        path = os.path.join(self.store.dir, "downloads.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {"name": ""},
                    "bad",
                    {"name": "ok.bin", "id": "nope", "state": "completed", "received": 5, "total": 10},
                    {"name": "dup.bin", "id": 1},
                    {"name": "dup2.bin", "id": 1},
                ],
                f,
            )
        mgr = DownloadManager(FakeProfile(), self.store)
        names = [i.name for i in mgr.items]
        self.assertEqual(set(names), {"ok.bin", "dup.bin", "dup2.bin"})
        ids = [i.id for i in mgr.items]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(isinstance(i, int) and i > 0 for i in ids))


if __name__ == "__main__":
    unittest.main()
