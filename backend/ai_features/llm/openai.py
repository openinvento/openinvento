import requests


def generate_reply(model: str, api_key: str, messages: list[dict[str, str]]) -> str:
    if not api_key:
        raise ValueError("An OpenAI API key is required.")

    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        json={"model": model, "messages": messages},
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=60,
        allow_redirects=False,
    )
    if 300 <= response.status_code < 400:
        raise RuntimeError("OpenAI server returned a redirect, which is not allowed.")
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]
