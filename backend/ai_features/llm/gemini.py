from google import genai
from google.genai import types


def generate_reply(model: str, api_key: str, messages: list[dict[str, str]]) -> str | None:
    if not api_key:
        raise ValueError("A Gemini API key is required.")

    system_instruction = "\n\n".join(item["content"] for item in messages if item["role"] == "system")
    contents = [
        {
            "role": "model" if item["role"] == "assistant" else "user",
            "parts": [{"text": item["content"]}],
        }
        for item in messages
        if item["role"] != "system"
    ]
    config = types.GenerateContentConfig(system_instruction=system_instruction) if system_instruction else None
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=config,
    )
    return response.text
