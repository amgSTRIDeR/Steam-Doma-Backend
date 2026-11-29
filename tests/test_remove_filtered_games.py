import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from pymongo import AsyncMongoClient

from scripts.remove_filtered_games import read_report_appids, remove_filtered_games


def write_report(path: Path, appids: list[object]) -> None:
    path.write_text(
        json.dumps([{"appid": appid, "name": f"Game {appid}"} for appid in appids]),
        encoding="utf-8",
    )


def test_read_report_appids_skips_invalid_ids(tmp_path: Path) -> None:
    path = tmp_path / "removed.json"
    write_report(path, [200, 100, 100, "300", None, -1])

    assert read_report_appids(path) == [100, 200]


def test_removes_only_reported_games(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_name = f"steam_doma_remove_test_{uuid4().hex}"

    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("MONGO_DB_NAME", db_name)

    path = tmp_path / "removed.json"
    write_report(path, [100, 300])

    async def scenario() -> None:
        client = AsyncMongoClient(os.environ["MONGO_URI"])

        try:
            games = client[db_name]["games"]
            await games.insert_many(
                [
                    {"steam_appid": 100, "source": "steam", "name": "Removed"},
                    {"steam_appid": 200, "source": "steam", "name": "Kept"},
                ]
            )

            assert await remove_filtered_games(path, apply=False) == 0
            assert await games.count_documents({}) == 2

            assert await remove_filtered_games(path, apply=True) == 1
            remaining = [game["steam_appid"] async for game in games.find({})]
            assert remaining == [200]

        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(scenario())
