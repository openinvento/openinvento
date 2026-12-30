import base64
import json
import logging
import os
from io import BytesIO

import requests
from PIL import Image

from .main import LUCIDE_ARTICLE_ICONS, PROMPT, BaseObjectDetection

logger = logging.getLogger(__name__)


class OpenAIObjectDetection(BaseObjectDetection):
    def __init__(self, model_path: str, api_key: str | None = None, api_url: str | None = None):
        super().__init__(model_path, api_key or "", api_url)

    def load_model(self):
        api_key = self.api_key or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required for OpenAI image analysis.")
        self.api_key = api_key
        return api_key

    def detect_objects(self, image_path: str):
        icon_names = ", ".join(LUCIDE_ARTICLE_ICONS)
        prompt = (
            f"{PROMPT} Return only a JSON object with an 'objects' array. "
            "Each object must contain name, quantity, description, and icon. "
            f"Choose icon from: {icon_names}."
        )
        try:
            with Image.open(image_path) as image:
                image = image.convert("RGB")
                buffer = BytesIO()
                image.save(buffer, format="JPEG")
            image_data = base64.b64encode(buffer.getvalue()).decode("ascii")

            base_url = (self.api_url or "https://api.openai.com/v1").rstrip("/")
            if not base_url.endswith("/v1"):
                base_url = f"{base_url}/v1"
            response = requests.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model_path,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{image_data}"},
                                },
                            ],
                        }
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
                timeout=180,
                allow_redirects=False,
            )
            if 300 <= response.status_code < 400:
                raise RuntimeError("OpenAI server returned a redirect, which is not allowed.")
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            result = json.loads(content)
            if not isinstance(result, dict) or not isinstance(result.get("objects"), list):
                raise ValueError("OpenAI returned an invalid object list.")
            return result
        except Exception as error:
            logger.error("OpenAI image analysis failed: %s", error)
            raise RuntimeError(f"OpenAI image analysis failed: {error}") from error
