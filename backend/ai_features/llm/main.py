def generate_reply(provider: str, model: str, api_key: str, messages: list[dict], tools=None, tool_executor=None):
    if provider == "openai":
        from .openai import generate_reply as generate_openai_reply

        return generate_openai_reply(model, api_key, messages, tools)
    if provider == "ollama":
        from .ollama import generate_reply as generate_ollama_reply

        return generate_ollama_reply(model, messages, tools)
    if provider == "gemini":
        from .gemini import generate_reply as generate_gemini_reply

        return generate_gemini_reply(model, api_key, messages, tools=tools, tool_executor=tool_executor)
    raise ValueError(f"Unsupported LLM provider: {provider}")
