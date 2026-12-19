import pytest
import requests

from frontend import api_client


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def test_connection_error_is_friendly(monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.exceptions.ConnectionError()
    monkeypatch.setattr(api_client.requests, "request", refuse)
    with pytest.raises(api_client.ApiError, match="Cannot reach the API"):
        api_client.analyze("INFY")


def test_timeout_is_friendly(monkeypatch):
    def slow(*args, **kwargs):
        raise requests.exceptions.Timeout()
    monkeypatch.setattr(api_client.requests, "request", slow)
    with pytest.raises(api_client.ApiError, match="too long"):
        api_client.analyze("INFY")


def test_server_error_without_detail_is_friendly(monkeypatch):
    monkeypatch.setattr(api_client.requests, "request", lambda *a, **k: FakeResponse(500))
    with pytest.raises(api_client.ApiError, match="server had a problem"):
        api_client.analyze("INFY")