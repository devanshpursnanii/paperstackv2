"""Compatibility shim. PaperBrain pipeline now lives in app.ai.paperbrain."""

from app.ai.paperbrain import *  # noqa: F401,F403

if __name__ == "__main__":
    import asyncio

    from app.ai.paperbrain import run_search

    test_query = "transformer attention mechanisms for long sequences"

    async def _main() -> None:
        papers = await run_search(test_query)
        print(f"Results for query: {test_query}")
        print(f"Total papers returned: {len(papers)}")
        for idx, paper in enumerate(papers[:10], start=1):
            print(f"{idx:02d}. {paper.title} | similarity={paper.similarity_score:.4f}")

    asyncio.run(_main())
