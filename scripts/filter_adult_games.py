"""Remove games with sexual content from the Steam JSON dataset before seeding.

The dataset has no reliable flags for sexual content, so records are matched by
keywords in all of their text fields. Mature games rated for violence, gore or
language are intentionally kept: only sexual-content terms are matched.
"""

import argparse
import html
import json
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

# Each entry is matched as a whole word, case-insensitively.
SEXUAL_CONTENT_TERMS = [
    r"sex(?:ual(?:ly|ity)?|y|ier|iest)?",
    r"nud(?:e|es|ity)",
    r"naked(?:ness)?",
    r"hentai",
    r"ecchi",
    r"eroge",
    r"erotic(?:a|ism|ally)?",
    r"porn(?:o|ography|ographic)?",
    r"xxx",
    r"nsfw",
    r"lewd",
    r"fetish(?:es)?",
    r"bdsm",
    r"orgasms?",
    r"masturbat\w*",
    r"strip(?:per|pers|tease)",
    r"topless",
    r"lingerie",
    r"genitals?",
    r"boobs?",
    r"breasts?",
    r"adult\s+content",
    r"секс\w*",
    r"эрот\w*",
    r"хентай\w*",
    r"порн\w*",
    r"обнаж\w*",
    r"контент\w*\s+для\s+взрослых",
]

TERM_PATTERN = re.compile(
    r"\b(?:" + "|".join(SEXUAL_CONTENT_TERMS) + r")\b",
    re.IGNORECASE,
)

# A negation up to three words before a term ("no nudity", "non-sexual",
# "without any sexual content") means the text states the content is absent.
NEGATION_PATTERN = re.compile(
    r"\b(?:no|not|non|without|zero|free\s+of|без|нет|никакого|никаких)\W+(?:\w+\W+){0,2}$",
    re.IGNORECASE,
)

# Age-rating descriptors (ESRB, DEJUS, PEGI, ...) flag mild themes in many mainstream
# games, so they are not used as evidence of sexual content.
SKIPPED_FIELD_PREFIX = "app_details.data.ratings."

HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
NEGATION_WINDOW = 40
SNIPPET_RADIUS = 50


@dataclass(frozen=True)
class TermMatch:
    field: str
    term: str
    snippet: str


def iter_strings(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Yield (field path, text) for every string nested in a JSON value."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from iter_strings(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_strings(item, f"{path}[{index}]")


def to_plain_text(text: str) -> str:
    return " ".join(html.unescape(HTML_TAG_PATTERN.sub(" ", text)).split())


def find_sexual_content(record: object) -> list[TermMatch]:
    """Return non-negated sexual-content terms found anywhere in a record."""
    matches = []

    for field, raw_text in iter_strings(record):
        if field.startswith(SKIPPED_FIELD_PREFIX):
            continue

        # URLs (images, videos, websites) are not descriptive text.
        if raw_text.startswith(("http://", "https://")):
            continue

        text = to_plain_text(raw_text)

        for match in TERM_PATTERN.finditer(text):
            preceding = text[max(0, match.start() - NEGATION_WINDOW) : match.start()]

            if NEGATION_PATTERN.search(preceding):
                continue

            start = max(0, match.start() - SNIPPET_RADIUS)
            end = min(len(text), match.end() + SNIPPET_RADIUS)

            matches.append(
                TermMatch(
                    field=field,
                    term=match.group(0),
                    snippet=text[start:end],
                )
            )

    return matches


def record_label(record: object) -> tuple[object, object]:
    """Return (appid, name) of a raw Steam record for reporting."""
    if not isinstance(record, dict):
        return None, None

    details = record.get("app_details")
    data = details.get("data") if isinstance(details, dict) else None
    name = data.get("name") if isinstance(data, dict) else None

    return record.get("appid"), name


def filter_games(payload: dict) -> tuple[dict, list[dict]]:
    """Split dataset records into kept ones and a report of removed ones."""
    records = payload.get("games")

    if not isinstance(records, list):
        raise ValueError("Expected a games array")

    kept = []
    removed = []

    for record in records:
        matches = find_sexual_content(record)

        if not matches:
            kept.append(record)
            continue

        appid, name = record_label(record)
        removed.append(
            {
                "appid": appid,
                "name": name,
                "terms": sorted({match.term.lower() for match in matches}),
                "matches": [asdict(match) for match in matches],
            }
        )

    return {**payload, "games": kept}, removed


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Write a copy of the Steam dataset without games with sexual content."
    )
    parser.add_argument("input", type=Path, help="Path to the source Steam JSON dataset")
    parser.add_argument("output", type=Path, help="Path for the filtered dataset")
    parser.add_argument(
        "--report",
        type=Path,
        help="Optional path for a JSON report of removed games and matched text",
    )
    args = parser.parse_args()

    for path in (args.output, args.report):
        if path is not None and path.exists():
            raise SystemExit(f"Refusing to overwrite existing file: {path}")

    with args.input.open(encoding="utf-8") as file:
        payload = json.load(file)

    if not isinstance(payload, dict):
        raise SystemExit("Expected a JSON object")

    filtered, removed = filter_games(payload)

    with args.output.open("w", encoding="utf-8") as file:
        json.dump(filtered, file, ensure_ascii=False)

    if args.report is not None:
        with args.report.open("w", encoding="utf-8") as file:
            json.dump(removed, file, ensure_ascii=False, indent=2)

    print(f"Total records: {len(payload['games'])}")
    print(f"Removed records: {len(removed)}")
    print(f"Kept records: {len(filtered['games'])}")

    for item in removed:
        print(f"  - {item['appid']} {item['name']!r}: {', '.join(item['terms'])}")


if __name__ == "__main__":
    main()
