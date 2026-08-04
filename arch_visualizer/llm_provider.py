"""LLM Provider 抽象层：支持 OpenAI 和 Anthropic"""
import os
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class LLMResponse:
    content: str
    usage: dict = None


class BaseLLMProvider(ABC):
    @abstractmethod
    async def chat(self, messages: list[dict], temperature: float = 0.3) -> LLMResponse:
        ...

    @abstractmethod
    def name(self) -> str:
        ...


class OpenAIProvider(BaseLLMProvider):
    def __init__(self, model: str = None, api_key: str = None, base_url: str = None):
        from openai import AsyncOpenAI
        self.model = model or os.environ.get("ARCHVIZ_MODEL", "gpt-4o")
        self.client = AsyncOpenAI(
            api_key=api_key or os.environ.get("OPENAI_API_KEY"),
            base_url=base_url or os.environ.get("OPENAI_BASE_URL"),
        )

    def name(self) -> str:
        return f"openai/{self.model}"

    async def chat(self, messages: list[dict], temperature: float = 0.3) -> LLMResponse:
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=8192,
        )
        return LLMResponse(
            content=response.choices[0].message.content,
            usage={"input": response.usage.prompt_tokens, "output": response.usage.completion_tokens},
        )


class AnthropicProvider(BaseLLMProvider):
    def __init__(self, model: str = None, api_key: str = None, base_url: str = None):
        import anthropic
        self.model = model or os.environ.get("ARCHVIZ_MODEL", "claude-sonnet-4-20250514")
        kwargs = {"api_key": api_key or os.environ.get("ANTHROPIC_API_KEY")}
        resolved_base_url = base_url or os.environ.get("ANTHROPIC_BASE_URL")
        if resolved_base_url:
            kwargs["base_url"] = resolved_base_url
        self.client = anthropic.AsyncAnthropic(**kwargs)

    def name(self) -> str:
        return f"anthropic/{self.model}"

    async def chat(self, messages: list[dict], temperature: float = 0.3) -> LLMResponse:
        # 分离 system 消息
        system_content = ""
        chat_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_content += msg["content"] + "\n"
            else:
                chat_messages.append(msg)

        kwargs = {
            "model": self.model,
            "messages": chat_messages,
            "temperature": temperature,
            "max_tokens": 8192,
        }
        if system_content:
            kwargs["system"] = system_content.strip()

        response = await self.client.messages.create(**kwargs)
        return LLMResponse(
            content=response.content[0].text,
            usage={"input": response.usage.input_tokens, "output": response.usage.output_tokens},
        )


def create_provider(provider_name: str = None, model: str = None, base_url: str = None, api_key: str = None) -> BaseLLMProvider:
    """根据配置创建 LLM Provider

    Args:
        provider_name: openai 或 anthropic，为空时自动推断
        model: 模型名称
        base_url: 三方 API 端点地址（如 https://your-proxy.com/v1）
        api_key: API Key（优先于环境变量）
    """
    provider_name = provider_name or os.environ.get("ARCHVIZ_PROVIDER", "").lower()
    base_url = base_url or os.environ.get("ARCHVIZ_BASE_URL")

    # 自动推断 provider
    if not provider_name:
        if api_key or os.environ.get("ANTHROPIC_API_KEY"):
            provider_name = "anthropic"
        elif os.environ.get("OPENAI_API_KEY"):
            provider_name = "openai"
        elif base_url:
            # 有三方端点时默认用 openai 兼容协议
            provider_name = "openai"
        else:
            raise ValueError(
                "未找到 API Key。请在 Web 界面填写 API Key，或设置环境变量:\n"
                "  - OPENAI_API_KEY / ANTHROPIC_API_KEY"
            )

    if provider_name == "anthropic":
        return AnthropicProvider(model=model, base_url=base_url, api_key=api_key)
    elif provider_name == "openai":
        return OpenAIProvider(model=model, base_url=base_url, api_key=api_key)
    else:
        raise ValueError(f"不支持的 provider: {provider_name}，支持: openai, anthropic")
