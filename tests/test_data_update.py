import json

import requests

from src.utils.update.data_update_manager import DataUpdateManager


class DummyResp:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if not (200 <= self.status_code < 300):
            raise requests.RequestException(f"status {self.status_code}")

    def json(self):
        return self._payload


def test_update_writes_file(monkeypatch, path_config):
    # Prepare a sample payload and the sandboxed destination file
    sample_payload = {"test": 1}
    equipment_file = path_config.equipment_data

    # Mock the session's get (DataUpdateManager uses requests.Session) to
    # return our payload instead of hitting the network.
    def fake_get(self, url, timeout=6):
        return DummyResp(sample_payload, 200)

    monkeypatch.setattr(requests.Session, "get", fake_get)

    mgr = DataUpdateManager()
    # Override the local path and remote source for equipment only
    mgr.local_paths = {"equipment": equipment_file}
    mgr.remote_sources = {"equipment": "https://example.com/equipment.json"}
    mgr.retries = 1
    mgr.retry_backoff = 0

    mgr.update()

    assert equipment_file.exists()
    assert json.loads(equipment_file.read_text(encoding="utf-8")) == sample_payload
