import asyncio

from datapilot.services.gemini_service import GeminiService


async def main() -> None:
    service = GeminiService()

    response = await service.generate_text(
        "Explain web scraping in exactly two simple sentences."
    )

    print("\nGemini Response:")
    print(response)


if __name__ == "__main__":
    asyncio.run(main())
