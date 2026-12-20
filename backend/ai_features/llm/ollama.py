import requests
from django.conf import settings


def generate_reply(model: str, messages: list[dict[str, str]]) -> str:
    base_url = getattr(settings, "OLLAMA_API_URL", "http://localhost:11434").rstrip("/")
    if not base_url.endswith("/v1"):
        base_url += "/v1"

    response = requests.post(
        f"{base_url}/chat/completions",
        json={"model": model, "messages": messages},
        timeout=60,
        allow_redirects=False,
    )
    if 300 <= response.status_code < 400:
        raise RuntimeError("Ollama server returned a redirect, which is not allowed.")
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]
