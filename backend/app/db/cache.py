import hashlib
import json
import logging
import os
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from app.config import MONGO_URL, ALERT_CACHE_PATH

logger = logging.getLogger(__name__)

@contextmanager
def _process_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class AlertCache:
    _lock = threading.RLock()

    def __init__(self):
        self.path = Path(ALERT_CACHE_PATH)
        self.alerts_path = self.path.with_name(f"{self.path.stem}.alerts.json")
        self.mongo = MongoClient(MONGO_URL, serverSelectionTimeoutMS=500).get_database("supply_chain") if MONGO_URL else None

    @staticmethod
    def hash(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def _read(path: Path) -> dict:
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    @classmethod
    def _write_entry(cls, path: Path, key: str, value: dict):
        with cls._lock, _process_lock(path.with_name(path.name + ".lock")):
            data = cls._read(path)
            data[key] = value
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                                 delete=False) as handle:
                    temporary = Path(handle.name)
                    json.dump(data, handle, ensure_ascii=False)
                os.replace(temporary, path)
            finally:
                if temporary is not None and temporary.exists():
                    temporary.unlink()

    def get(self, text: str):
        key = self.hash(text)
        with self._lock:
            local = self._read(self.path).get(key)
        if local is not None:
            return local
        if self.mongo is not None:
            try:
                row = self.mongo.alert_cache.find_one({"_id": key})
                if row:
                    return row["value"]
            except PyMongoError as exc:
                logger.warning("MongoDB cache unavailable; using local JSON: %s", exc)
        return None

    def put(self, text: str, value: dict):
        key = self.hash(text)
        self._write_entry(self.path, key, value)
        if self.mongo is not None:
            try:
                self.mongo.alert_cache.replace_one({"_id": key}, {"_id": key, "value": value}, upsert=True)
            except PyMongoError as exc:
                logger.warning("MongoDB cache unavailable; saved locally: %s", exc)

    def record_alert(self, thread_id: str, trigger: dict):
        document = {
            "text": trigger.get("alert_text", ""),
            "supplier_id": trigger["supplier_id"],
            "sku_id": trigger["sku_id"],
            "region": trigger.get("region", ""),
            "received_at": datetime.now(timezone.utc).isoformat(),
        }
        self._write_entry(self.alerts_path, thread_id, document)
        if self.mongo is not None:
            try:
                self.mongo.alerts.replace_one({"_id": thread_id}, {"_id": thread_id, **document}, upsert=True)
            except PyMongoError as exc:
                logger.warning("MongoDB alert store unavailable; saved locally: %s", exc)
