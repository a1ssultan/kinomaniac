"""Statistics from calls.jsonl: outcomes, tokens, cost, latency.

    uv run show.py
    uv run show.py --source check      # only rows written by check.py

A row is one model call, except rows with "called": false (the choice step
skipped because the filters left no candidates). User queries are counted by
rows of the final step ("choice"), so the filters call is not counted twice.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

JOURNAL = Path(__file__).resolve().parent / "calls.jsonl"


def load(path):
    rows, broken = [], 0
    if not path.exists():
        return rows, broken
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            broken += 1
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            broken += 1
    return rows, broken


def tokens(rows, field):
    return sum((r.get("usage") or {}).get(field) or 0 for r in rows)


def block(title, rows):
    calls = [r for r in rows if r.get("called", True)]
    queries = [r for r in rows if r.get("step", "choice") == "choice"]
    usd = [r["usd"] for r in calls if isinstance(r.get("usd"), (int, float))]
    unknown_price = sum(1 for r in calls if r.get("usd") is None)
    seconds = [r["seconds"] for r in calls
               if isinstance(r.get("seconds"), (int, float))]
    with_usage = [r for r in calls if r.get("usage")]
    print(f"\n{title}")
    print(f"  запросов пользователя: {len(queries)}, вызовов модели: "
          f"{len(calls)}")
    print("  исходы запросов: " + ", ".join(
        f"{k} {v}" for k, v in Counter(r.get("outcome")
                                       for r in queries).most_common()))
    print(f"  токены: вход {tokens(calls, 'prompt_tokens')}, выход "
          f"{tokens(calls, 'completion_tokens')}, всего "
          f"{tokens(calls, 'total_tokens')} "
          f"(usage есть у {len(with_usage)} из {len(calls)} вызовов)")
    if with_usage:
        print(f"  в среднем на вызов: вход "
              f"{tokens(with_usage, 'prompt_tokens') / len(with_usage):.0f}, "
              f"выход "
              f"{tokens(with_usage, 'completion_tokens') / len(with_usage):.0f}")
    total = sum(usd)
    print(f"  цена API: ${total:.4f}, в среднем ${total / len(calls):.6f} "
          f"на вызов" if calls else "  цена API: $0")
    if unknown_price:
        print(f"  без цены (облачная модель без таблицы цен или заглушка): "
              f"{unknown_price}")
    if seconds:
        print(f"  время: в среднем {sum(seconds) / len(seconds):.1f} с на "
              f"вызов, максимум {max(seconds):.1f} с, всего "
              f"{sum(seconds):.0f} с")
    rejected = sum(len(r.get("rejected") or []) for r in rows)
    violations = sum(len(r.get("violations") or []) for r in rows)
    print(f"  отклонённых чужих id: {rejected}, отсечённых нарушений условий: "
          f"{violations}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal", type=Path, default=JOURNAL)
    parser.add_argument("--source", help="cli / check (field 'source')")
    args = parser.parse_args()
    rows, broken = load(args.journal)
    if not rows:
        print(f"Журнал {args.journal.name} пуст или не найден. Запустите "
              f"uv run kino.py \"запрос\" или uv run check.py.")
        return
    if args.source:
        rows = [r for r in rows if r.get("source") == args.source]
    print(f"Журнал {args.journal.name}: строк {len(rows)}"
          + (f", битых строк пропущено {broken}" if broken else ""))
    block("Всего", rows)
    by_model = defaultdict(list)
    for r in rows:
        by_model[str(r.get("model"))].append(r)
    for model, model_rows in sorted(by_model.items()):
        block(f"Модель {model}", model_rows)
    steps = Counter(r.get("step", "choice") for r in rows
                    if r.get("called", True))
    if len(steps) > 1 or "filters" in steps:
        print("\nВызовы по шагам: " + ", ".join(
            f"{k} {v}" for k, v in steps.items()))
        for step in sorted(steps):
            step_rows = [r for r in rows if r.get("step", "choice") == step
                         and r.get("called", True)]
            print(f"  {step}: исходы " + ", ".join(
                f"{k} {v}" for k, v in Counter(
                    r.get("outcome") for r in step_rows).most_common())
                  + f"; в среднем {sum(r.get('seconds') or 0 for r in step_rows) / len(step_rows):.1f} с, "
                  f"вход {tokens(step_rows, 'prompt_tokens') / len(step_rows):.0f}, "
                  f"выход {tokens(step_rows, 'completion_tokens') / len(step_rows):.0f} токенов")
        skipped = sum(1 for r in rows if r.get("called") is False)
        if skipped:
            print(f"  выбор пропущен (фильтры не оставили кандидатов): "
                  f"{skipped}")
    sources = Counter(r.get("source", "?") for r in rows)
    print("\nИсточник строк: " + ", ".join(f"{k} {v}"
                                           for k, v in sources.items()))


if __name__ == "__main__":
    main()
