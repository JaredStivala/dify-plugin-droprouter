"""DropRouter's public model list and free key check."""

import time

import requests
from dify_plugin.errors.model import CredentialsValidateFailedError

BASE_URL = "https://droprouter.com/v1"
HEADERS = {"User-Agent": "dify-plugin-droprouter"}
CACHE_SECONDS = 300

_cache: dict = {"read_at": 0.0, "models": {}}


def chat_models() -> dict[str, dict]:
    """Chat models by ID, with their current prices. Keeps the last good list if a refresh fails."""
    if _cache["models"] and time.monotonic() - _cache["read_at"] < CACHE_SECONDS:
        return _cache["models"]
    try:
        response = requests.get(f"{BASE_URL}/models", headers=HEADERS, timeout=15)
        response.raise_for_status()
        models = {m["id"]: m for m in response.json()["data"] if m.get("type") == "chat"}
    except (requests.RequestException, ValueError, KeyError):
        if _cache["models"]:
            return _cache["models"]
        raise
    _cache.update(read_at=time.monotonic(), models=models)
    return models


def check_key(api_key: str | None) -> None:
    """Check the key without running a model, so it costs nothing."""
    if not api_key:
        raise CredentialsValidateFailedError("Enter a DropRouter API key.")
    try:
        response = requests.get(
            f"{BASE_URL}/key/status",
            headers={**HEADERS, "Authorization": f"Bearer {api_key}"},
            timeout=15,
        )
    except requests.RequestException as error:
        raise CredentialsValidateFailedError("Could not reach DropRouter. Try again.") from error
    if response.status_code == 401:
        raise CredentialsValidateFailedError("DropRouter does not recognize this API key.")
    if response.status_code != 200:
        raise CredentialsValidateFailedError(f"DropRouter returned HTTP {response.status_code}. Try again.")
