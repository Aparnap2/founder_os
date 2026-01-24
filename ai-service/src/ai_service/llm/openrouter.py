"""OpenRouter LLM Client - Uses httpx for OpenAI-compatible API calls."""

import os
import json
import httpx
from typing import AsyncGenerator, Dict, Any, Optional

def _get_env(key: str, default: str = None) -> str:
    """Get env var, strip quotes if present."""
    val = os.getenv(key, default)
    if val:
        val = val.strip('"').strip("'")
    return val


# Environment variables (swap for OpenRouter)
OPENAI_API_KEY = _get_env("OPENAI_API_KEY")
OPENAI_BASE_URL = _get_env("OPENAI_BASE_URL", "https://openrouter.ai/api/v1/chat/completions")
OPENAI_MODEL = _get_env("OPENAI_MODEL_NAME", "liquid/lfm-2.5-1.2b-thinking:free")


class OpenRouterClient:
    """Simple LLM client using httpx - OpenAI compatible."""

    def __init__(self, api_key: str = None, base_url: str = None, model: str = None):
        self.api_key = api_key or OPENAI_API_KEY
        self.base_url = base_url or OPENAI_BASE_URL
        self.model = model or OPENAI_MODEL
        self.client = httpx.AsyncClient(timeout=60.0)

    async def chat(
        self,
        messages: list,
        model: str = None,
        temperature: float = 0.7,
        max_tokens: int = 1000,
        reasoning: bool = False,
    ) -> Dict[str, Any]:
        """Simple chat completion."""
        response = await self.client.post(
            self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost",
            },
            json={
                "model": model or self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                **({"reasoning": {"enabled": True}} if reasoning else {}),
            },
        )
        response.raise_for_status()
        data = response.json()

        message = data["choices"][0]["message"]
        return {
            "content": message.get("content", ""),
            "reasoning": message.get("reasoning", ""),
            "model": data["model"],
            "usage": data.get("usage", {}),
        }

    async def chat_stream(
        self,
        messages: list,
        model: str = None,
    ) -> AsyncGenerator[str, None]:
        """Stream chat completion."""
        async with self.client.stream(
            "POST",
            self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost",
            },
            json={
                "model": model or self.model,
                "messages": messages,
                "stream": True,
            },
        ) as stream:
            async for chunk in stream.aiter_lines():
                if chunk.startswith("data: "):
                    data = json.loads(chunk[6:])
                    if "choices" in data:
                        content = data["choices"][0].delta.get("content", "")
                        if content:
                            yield content

    async def close(self):
        """Close the client."""
        await self.client.aclose()


# Singleton
_client: Optional[OpenRouterClient] = None


def get_client() -> OpenRouterClient:
    """Get or create client singleton."""
    global _client
    if _client is None:
        _client = OpenRouterClient()
    return _client


async def chat(
    messages: list,
    model: str = None,
    temperature: float = 0.7,
) -> str:
    """Simple chat function."""
    client = get_client()
    result = await client.chat(messages, model, temperature)
    return result["content"]


# Test
if __name__ == "__main__":
    import asyncio

    async def test():
        client = OpenRouterClient()
        result = await client.chat(
            messages=[
                {"role": "system", "content": "You are ExecOps, an intelligent agent."},
                {"role": "user", "content": "What is your purpose? Keep it short."}
            ],
            max_tokens=200,
        )
        print("Content:", result["content"])
        print("Reasoning:", result["reasoning"][:200] if result["reasoning"] else "None")
        await client.close()

    asyncio.run(test())
