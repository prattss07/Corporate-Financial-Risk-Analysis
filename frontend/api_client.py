import os

import requests

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")


class ApiError(Exception):
    """A readable error message that is safe to show to the user."""


def _request(method: str, path: str, timeout: int = 15, **kwargs) -> requests.Response:
    try:
        response = requests.request(method, f"{API_URL}{path}", timeout=timeout, **kwargs)
    except requests.exceptions.ConnectionError:
        raise ApiError("Cannot reach the API. Is the backend running?")
    except requests.exceptions.Timeout:
        raise ApiError("The API took too long to respond. Please try again.")

    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        if not isinstance(detail, str):        # 422 returns a list of validation errors
            detail = "The request was not valid."
        raise ApiError(detail)
    return response


def health() -> dict:
    return _request("GET", "/health", timeout=3).json()


def companies() -> list[dict]:
    return _request("GET", "/companies").json()


def analyze(ticker: str) -> dict:
    return _request("POST", "/analyze", json={"ticker": ticker}).json()


def ask(ticker: str, question: str) -> dict:
    # The first question after a server restart loads the embedding model, so allow time.
    return _request("POST", "/ask", timeout=120, json={"ticker": ticker, "question": question}).json()


def feedback(payload: dict) -> dict:
    return _request("POST", "/feedback", json=payload).json()


def history(ticker: str, limit: int = 20) -> list[dict]:
    return _request("GET", f"/history/{ticker}", params={"limit": limit}).json()


def export(ticker: str) -> bytes:
    return _request("GET", f"/export/{ticker}", timeout=60).content