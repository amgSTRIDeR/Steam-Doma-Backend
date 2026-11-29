from scripts.filter_adult_games import filter_games, find_sexual_content


def make_record(appid: int, **data: object) -> dict:
    return {
        "appid": appid,
        "app_details": {
            "success": True,
            "data": {
                "steam_appid": appid,
                "type": "game",
                "name": f"Test Game {appid}",
                **data,
            },
        },
    }


def test_removes_games_with_sexual_content() -> None:
    records = [
        make_record(1, short_description="A cute <b>hentai</b> puzzle game."),
        make_record(2, content_descriptors={"ids": [1], "notes": "Frequent Nudity"}),
        make_record(3, detailed_description="Contains Adult Content and dating."),
        make_record(4, about_the_game="Визуальная новелла с эротическими сценами."),
        make_record(5, short_description="A peaceful farming game."),
    ]

    filtered, removed = filter_games({"games": records, "meta": "kept"})

    assert [item["appid"] for item in removed] == [1, 2, 3, 4]
    assert [record["appid"] for record in filtered["games"]] == [5]
    assert filtered["meta"] == "kept"


def test_keeps_violent_mature_games() -> None:
    record = make_record(
        1,
        required_age=18,
        content_descriptors={"notes": "Intense violence, blood, gore and strong language."},
    )

    assert find_sexual_content(record) == []


def test_ignores_age_rating_descriptors() -> None:
    record = make_record(
        1,
        ratings={
            "esrb": {"rating": "t", "descriptors": "Mild Sexual Themes"},
            "dejus": {"rating": "14", "descriptors": "Conteúdo Sexual"},
        },
    )

    assert find_sexual_content(record) == []


def test_ignores_negated_terms_urls_and_partial_words() -> None:
    record = make_record(
        1,
        short_description="No nudity or sexual content. A non-sexual story set in Sussex.",
        website="https://example.com/sexy-screenshot.png",
    )

    assert find_sexual_content(record) == []
