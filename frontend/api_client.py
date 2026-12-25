import os
import time

import requests

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")


class ApiError(Exception):
    """A readable error message that is safe to show to the user."""


def _friendly_detail(response: requests.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, str):
        return detail
    if response.status_code == 422:
        return "Please check your input and try again."
    if response.status_code >= 500:
        return "The server had a problem. Please try again in a moment."
    return "The request could not be completed."


def _request(method: str, path: str, timeout: int = 15, retries: int = 0, **kwargs) -> requests.Response:
    """retries > 0 only for GETs: repeating a POST could save twice."""
    last_error = None
    for attempt in range(retries + 1):
        try:
            response = requests.request(method, f"{API_URL}{path}", timeout=timeout, **kwargs)
            break
        except requests.exceptions.ConnectionError:
            last_error = ApiError("Cannot reach the API. Is the backend running?")
        except requests.exceptions.Timeout:
            last_error = ApiError("The API took too long to respond. Please try again.")
        if attempt < retries:
            time.sleep(0.5)
    else:
        raise last_error

    if response.status_code >= 400:
        raise ApiError(_friendly_detail(response))
    return response


def health() -> dict:
    return _request("GET", "/health", timeout=3, retries=1).json()


def companies() -> list[dict]:
    return _request("GET", "/companies", retries=1).json()


def analyze(ticker: str) -> dict:
    return _request("POST", "/analyze", json={"ticker": ticker}).json()


def ask(ticker: str, question: str) -> dict:
    # The server gives up after 90 s, so this must be longer to show the server's own message.
    return _request("POST", "/ask", timeout=120, json={"ticker": ticker, "question": question}).json()


def feedback(payload: dict) -> dict:
    return _request("POST", "/feedback", json=payload).json()


def history(ticker: str, limit: int = 20) -> list[dict]:
    return _request("GET", f"/history/{ticker}", params={"limit": limit}, retries=1).json()


def export(ticker: str) -> bytes:
    return _request("GET", f"/export/{ticker}", timeout=60, retries=1).content