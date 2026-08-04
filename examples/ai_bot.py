"""
AI-powered bot example.

Demonstrates:
- LLM integration (OpenAI / Ollama)
- Responding to player chat with AI-generated text
- Using AgentContext to give the LLM situational awareness
- Tool calling: the AI can use "chat", "status", and "move_to" tools

Usage:
    # With OpenAI:
    OPENAI_API_KEY=sk-... python examples/ai_bot.py

    # With Ollama (local, free):
    python examples/ai_bot.py --provider ollama --model llama3
"""

import asyncio
import argparse
import os
from mindpy import Bot, EventTypes, Event
from mindpy.logging import setup_logging, get_logger
from mindpy.llm import LLMManager
from mindpy.ai import AIAgent, AgentContext

setup_logging(level="INFO")
logger = get_logger(__name__)

SYSTEM_PROMPT = """\
You are MindPy, an intelligent Minecraft bot. You are helpful, friendly, and concise.

Rules:
- Reply in a single short sentence (≤ 200 characters).
- If asked to move somewhere, call the move_to tool.
- If asked about your status, report health and position.
- Never break character. You are a Minecraft bot, not a language model.
"""


def build_llm(provider: str, model: str) -> LLMManager:
    llm = LLMManager()
    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY", "")
        if not api_key:
            raise EnvironmentError("Set OPENAI_API_KEY environment variable")
        llm.setup_openai(api_key=api_key, model=model or "gpt-4o-mini")
    elif provider == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise EnvironmentError("Set ANTHROPIC_API_KEY environment variable")
        llm.setup_anthropic(api_key=api_key, model=model or "claude-3-5-haiku-20241022")
    elif provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            raise EnvironmentError("Set GEMINI_API_KEY environment variable")
        llm.setup_gemini(api_key=api_key, model=model or "gemini-1.5-flash")
    elif provider == "ollama":
        llm.setup_ollama(base_url="http://localhost:11434", model=model or "llama3")
    else:
        raise ValueError(f"Unknown provider: {provider}")
    return llm


async def main(args: argparse.Namespace) -> None:
    llm = build_llm(args.provider, args.model)
    agent = AIAgent(llm, system_prompt=SYSTEM_PROMPT)

    bot = Bot(
        host=args.host,
        port=args.port,
        username=args.username,
        protocol_version=765,
    )

    @bot.on(EventTypes.BOT_SPAWNED)
    async def on_spawn(event: Event) -> None:
        await bot.chat(f"AI bot online! Ask me anything. (provider: {args.provider})")

    @bot.on(EventTypes.CHAT_MESSAGE)
    async def on_chat(event: Event) -> None:
        raw: str = event.data.get("raw", "")

        # Skip own messages
        if bot.username in raw:
            return

        logger.info(f"[CHAT] {raw}")

        # Build context for the LLM
        ctx = AgentContext(
            position=bot.state.position,
            health=bot.state.health,
            inventory=[],
            nearby_entities=[],
            chat_history=[],
        )

        try:
            reply = await asyncio.wait_for(
                agent.decide(ctx, user_message=raw),
                timeout=15.0,
            )
            if reply:
                await bot.chat(reply[:200])
        except asyncio.TimeoutError:
            await bot.chat("Hmm, I couldn't think of a reply in time.")
        except Exception as e:
            logger.error(f"LLM error: {e}")
            await bot.chat("Oops, something went wrong on my end.")

    logger.info(f"Starting AI bot ({args.provider}) → {args.host}:{args.port}")
    try:
        async with bot:
            await bot.run()
    except KeyboardInterrupt:
        logger.info("Stopped by user")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MindPy AI bot example")
    parser.add_argument("--host",     default="localhost")
    parser.add_argument("--port",     type=int, default=25565)
    parser.add_argument("--username", default="AIBot")
    parser.add_argument("--provider", default="ollama",
                        choices=["openai", "anthropic", "gemini", "ollama"])
    parser.add_argument("--model",    default="")
    asyncio.run(main(parser.parse_args()))
