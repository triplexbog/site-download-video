from __future__ import annotations

import asyncio

from dotenv import load_dotenv

from bot.app import run_bot


def main() -> None:
    load_dotenv()
    asyncio.run(run_bot())


if __name__ == "__main__":
    main()
