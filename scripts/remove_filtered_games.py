"""Delete games listed in a filter_adult_games.py report from the database.

Runs as a dry run unless --apply is passed.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from pymongo import AsyncMongoClient


def read_report_appids(path: Path) -> list[int]:
    """Return unique Steam app IDs from a filter_adult_games.py report."""
    with path.open(encoding="utf-8") as file:
        report = json.load(file)

    if not isinstance(report, list):
        raise ValueError("Expected a JSON array of removed games")

    appids = {
        item["appid"]
        for item in report
        if isinstance(item, dict) and type(item.get("appid")) is int and item["appid"] > 0
    }

    if not appids:
        raise ValueError("No valid app IDs found in report")

    return sorted(appids)


async def remove_filtered_games(report_path: Path, apply: bool) -> int:
    """Delete matching games and return how many were deleted (0 on a dry run)."""
    appids = read_report_appids(report_path)

    database_provider = os.getenv("DATABASE_PROVIDER", "local").strip().lower()

    database_name = os.environ["MONGO_DB_NAME"]

    if database_provider == "azure":
        client = AsyncMongoClient(
            os.environ["AZURE_DOCUMENTDB_URI"],
            username=os.environ["AZURE_DOCUMENTDB_USERNAME"],
            password=os.environ["AZURE_DOCUMENTDB_PASSWORD"],
            serverSelectionTimeoutMS=10000,
        )
    elif database_provider == "local":
        client = AsyncMongoClient(
            os.environ["MONGO_URI"],
            serverSelectionTimeoutMS=5000,
        )
    else:
        raise ValueError(f"Unsupported database provider: {database_provider}")

    try:
        await client.admin.command("ping")

        games = client[database_name]["games"]
        query = {"source": "steam", "steam_appid": {"$in": appids}}

        print(f"Database provider: {database_provider}")
        print(f"Database name: {database_name}")
        print(f"App IDs in report: {len(appids)}")

        matched = [
            game
            async for game in games.find(query, {"steam_appid": 1, "name": 1}).sort(
                "steam_appid", 1
            )
        ]

        print(f"Matching games in database: {len(matched)}")

        for game in matched:
            print(f"  - {game['steam_appid']} {game.get('name')!r}")

        if not apply:
            print("Dry run: no changes made")
            return 0

        result = await games.delete_many(query)

        print(f"Deleted games: {result.deleted_count}")

        return result.deleted_count

    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Delete games listed in a filter_adult_games.py report from the database."
    )
    parser.add_argument("report", type=Path, help="Path to the removed-games JSON report")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Delete the games; without this flag only a dry run is performed",
    )

    args = parser.parse_args()

    asyncio.run(remove_filtered_games(args.report, args.apply))
