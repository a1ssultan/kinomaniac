"""Memory experiment: ask the model, without the catalog, for the year and
runtime of 10 films from films.json and compare with the catalog in code.

    uv run memory_check.py [--model qwen3:4b]

Only titles go to the model (Russian title and original title, as in the
catalog). Every call is logged to calls.jsonl with "step": "memory".
Each run is appended to memory_results.json ("runs" list), earlier runs are
kept.
"""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

import config
import kino

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "memory_results.json"
FILM_IDS = ["f-01", "f-06", "f-12", "f-19", "f-22", "f-29", "f-38", "f-40",
            "kz-02", "kz-07"]


class Facts(BaseModel):
    year: int | None = Field(description="год выхода фильма, null если не знаешь")
    minutes: int | None = Field(description="длительность в минутах, null если не знаешь")


def ask(client, model, film):
    names = film["title"]
    if film.get("original_title") and film["original_title"] != film["title"]:
        names += f" / {film['original_title']}"
    messages = [
        {"role": "system", "content": "Ты знаток кино. Отвечай по памяти в "
         "JSON: год выхода фильма и его длительность в минутах. Если не "
         "знаешь, ставь null."},
        {"role": "user", "content": f"Фильм: {names}"},
    ]
    started = time.monotonic()
    outcome, parsed, usage, details = kino.call_model(client, model, messages,
                                                      Facts)
    seconds = round(time.monotonic() - started, 2)
    kino.log_call({"step": "memory", "model": model,
                   "request": {"memory_title": names}, "outcome": outcome,
                   "answer": parsed.model_dump() if parsed else None,
                   "seconds": seconds, "usage": usage,
                   "usd": config.price_usd(client, usage), **details})
    error = None if outcome == "ok" else outcome
    return parsed, error, seconds, names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    args = parser.parse_args()
    model = args.model or config.default_model()
    client = config.make_client()
    kino.RUN = {"source": "memory"}
    by_id = {f["id"]: f for f in kino.load_films()}
    rows = []
    for fid in FILM_IDS:
        film = by_id[fid]
        parsed, error, seconds, names = ask(client, model, film)
        year = parsed.year if parsed else None
        minutes = parsed.minutes if parsed else None
        row = {"id": fid, "asked": names,
               "catalog_year": film["year"], "model_year": year,
               "catalog_minutes": film["minutes"], "model_minutes": minutes,
               "year_wrong": year is not None and year != film["year"],
               "minutes_wrong": minutes is not None
               and minutes != film["minutes"],
               "missing": year is None or minutes is None,
               "error": error, "seconds": seconds}
        rows.append(row)
        print(f"{names:45} год {film['year']} / модель {year}   "
              f"мин {film['minutes']} / модель {minutes}"
              + (f"   ошибка {error}" if error else ""), flush=True)
    summary = {
        "films": len(rows),
        "year_wrong": sum(r["year_wrong"] for r in rows),
        "minutes_wrong": sum(r["minutes_wrong"] for r in rows),
        "missing": sum(r["missing"] for r in rows),
        "films_with_discrepancy": sum(r["year_wrong"] or r["minutes_wrong"]
                                      for r in rows),
        "minutes_off_by_more_than_5": sum(
            r["model_minutes"] is not None
            and abs(r["model_minutes"] - r["catalog_minutes"]) > 5
            for r in rows),
    }
    print(f"\nФильмов: {summary['films']}; неверный год: "
          f"{summary['year_wrong']}; неверная длительность: "
          f"{summary['minutes_wrong']} (из них больше чем на 5 мин: "
          f"{summary['minutes_off_by_more_than_5']}); нет ответа: "
          f"{summary['missing']}; фильмов хотя бы с одним расхождением: "
          f"{summary['films_with_discrepancy']}")
    runs = []
    if OUT.exists():
        saved = json.loads(OUT.read_text(encoding="utf-8"))
        # The first run predates journal logging of memory calls.
        runs = saved["runs"] if "runs" in saved else [
            {**saved, "logged_to_journal": False}]
    runs.append({
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model, "logged_to_journal": True, "summary": summary,
        "rows": rows})
    OUT.write_text(json.dumps({"runs": runs}, ensure_ascii=False, indent=1)
                   + "\n", encoding="utf-8")
    print(f"Сохранено в {OUT.name}")


if __name__ == "__main__":
    main()
