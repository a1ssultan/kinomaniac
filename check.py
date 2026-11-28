"""Run queries.json through the real model and score expectations.

    uv run check.py                       # default model, one run
    uv run check.py --model qwen3:4b --repeat 3
    uv run check.py --resume RUN_ID       # continue an interrupted run

Every model call goes through kino.pick and is logged to calls.jsonl with a
run_id. Per-query verdicts are appended to results.jsonl (one line per query
per run), so an interrupted benchmark can be resumed without losing runs.

A query passes when:
- expect.no_match is true -> outcome is no_match;
- expect.must is given     -> outcome ok, at least one must id shown,
                              no forbid id shown;
- otherwise                -> outcome ok or no_match, no forbid id shown.
"""

import argparse
import contextlib
import io
import json
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import config
import kino

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results.jsonl"


def passed(expect, outcome, ids):
    shown = {str(i) for i in ids}
    if any(str(i) in shown for i in expect.get("forbid", [])):
        return False
    if expect.get("no_match"):
        return outcome == "no_match"
    if expect.get("must"):
        return outcome == "ok" and any(str(i) in shown for i in expect["must"])
    return outcome in ("ok", "no_match")


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def run_once(client, model, films, queries, run_id, verbose):
    done = {r["query"] for r in read_jsonl(RESULTS) if r["run_id"] == run_id}
    kino.RUN = {"source": "check", "run_id": run_id}
    for n, item in enumerate(queries, 1):
        query, expect = item["query"], item.get("expect") or {}
        if query in done:
            continue
        started = time.monotonic()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            outcome, ids = kino.pick(client, model, query, films)
        seconds = round(time.monotonic() - started, 2)
        ok = passed(expect, outcome, ids)
        if verbose:
            print(out.getvalue().rstrip())
        print(f"[{n:2}/{len(queries)}] {'PASS' if ok else 'FAIL'} "
              f"{outcome:13} {seconds:6.1f}s {query[:60]}  -> {ids}",
              flush=True)
        with open(RESULTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "run_id": run_id, "model": model, "query": query,
                "expect": expect, "outcome": outcome, "ids": ids,
                "passed": ok, "seconds": seconds}, ensure_ascii=False) + "\n")


def summary(run_ids, queries):
    texts = {q["query"] for q in queries}
    results = [r for r in read_jsonl(RESULTS)
               if r["run_id"] in run_ids and r["query"] in texts]
    calls = [r for r in read_jsonl(kino.JOURNAL) if r.get("run_id") in run_ids]
    outcomes = Counter(r["outcome"] for r in results)
    other = {k: v for k, v in outcomes.items()
             if k not in ("ok", "no_match", "invalid")}
    rejected = sum(len(r.get("rejected") or []) for r in calls)
    violations = sum(len(r.get("violations") or []) for r in calls)
    with_expect = [r for r in results if r["expect"]]
    good = sum(r["passed"] for r in with_expect)
    print("\n=== Итог ===")
    print(f"Прогонов: {len(run_ids)} ({', '.join(run_ids)}), "
          f"запросов: {len(results)}, вызовов модели: "
          f"{sum(r.get('called', True) for r in calls)}")
    print(f"ok: {outcomes.get('ok', 0)}  no_match: "
          f"{outcomes.get('no_match', 0)}  invalid: "
          f"{outcomes.get('invalid', 0)}  другие: {other or 0}")
    print(f"Чужих id поймала проверка: {rejected}")
    print(f"Нарушений условий отсекла проверка: {violations}")
    if with_expect:
        print(f"Ожидания: пройдено {good} из {len(with_expect)} "
              f"({100 * good / len(with_expect):.0f}%)")
    seconds = [r["seconds"] for r in results]
    if seconds:
        print(f"Время: всего {sum(seconds):.0f} с, в среднем "
              f"{sum(seconds) / len(seconds):.1f} с на запрос")
    failed = [r for r in with_expect if not r["passed"]]
    if failed:
        print("\nНе пройдены:")
        for r in failed:
            print(f"  [{r['run_id']}] {r['query']!r}: исход {r['outcome']}, "
                  f"показаны {r['ids']}, ожидание {r['expect']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", help="model name (default from .env)")
    parser.add_argument("--repeat", type=int, default=1,
                        help="how many runs of the whole set")
    parser.add_argument("--resume", help="continue this run_id")
    parser.add_argument("--queries", default=str(ROOT / "queries.json"))
    parser.add_argument("--verbose", action="store_true",
                        help="print the recommendations as well")
    args = parser.parse_args()
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    films = kino.load_films()
    model = args.model or config.default_model()
    client = config.make_client()
    print(f"Модель {model}, запросов {len(queries)}, прогонов {args.repeat}")
    run_ids = []
    for n in range(args.repeat):
        run_id = args.resume if args.resume and n == 0 else (
            f"{datetime.now():%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}")
        run_ids.append(run_id)
        print(f"\n--- прогон {n + 1}/{args.repeat}: {run_id}")
        run_once(client, model, films, queries, run_id, args.verbose)
    summary(run_ids, queries)


if __name__ == "__main__":
    main()
