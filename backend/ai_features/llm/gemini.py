from google import genai
from google.genai import types

MAX_TOOL_CALL_ROUNDS = 15


def generate_reply(model: str, api_key: str, messages: list[dict[str, str]], tools=None, tool_executor=None) -> str | None:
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
    declarations = []
    for tool in tools or [] if hasattr(types, "FunctionDeclaration") else []:
        function = tool.get("function", {})
        declarations.append(types.FunctionDeclaration(
            name=function.get("name"), description=function.get("description", ""),
            parameters_json_schema=function.get("parameters", {"type": "object", "properties": {}}),
        ))
    config = types.GenerateContentConfig(
        system_instruction=system_instruction or None,
        tools=[types.Tool(function_declarations=declarations)] if declarations else None,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True) if declarations else None,
    )
    client = genai.Client(api_key=api_key)
    for _ in range(MAX_TOOL_CALL_ROUNDS):
        response = client.models.generate_content(model=model, contents=contents, config=config)
        calls = getattr(response, "function_calls", None) or []
        if not calls or not tool_executor:
            return response.text
        contents.append(response.candidates[0].content)
        function_responses = []
        for call in calls:
            try:
                result = tool_executor(call.name, dict(call.args or {}))
                function_responses.append(types.FunctionResponse(name=call.name, response={"ok": True, "result": result}))
            except Exception as error:
                function_responses.append(types.FunctionResponse(name=call.name, response={"ok": False, "error": str(error)}))
        contents.append(types.Content(role="user", parts=[types.Part(function_response=item) for item in function_responses]))
    raise RuntimeError("The assistant exceeded its inventory tool-call limit.")
