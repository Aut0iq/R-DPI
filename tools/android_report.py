"""Summarize manually recorded Android runs. No network or device access."""

import argparse
import csv
import math
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


FIELDS = (
    "series", "scenario", "version", "run", "status", "elapsed_ms",
    "delivered_bytes", "probes_sent", "rtt_ms", "ready_ms", "first_request_ms",
)


def duration(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("ожидалось конечное неотрицательное время в мс")
    return number


def count(value):
    number = int(value)
    if number < 0:
        raise ValueError("отрицательный счётчик")
    return number


@dataclass(frozen=True)
class Run:
    status: str
    elapsed: float
    delivered: int | None
    sent: int
    responses: tuple[float, ...]
    ready: float | None
    first: float | None

    @classmethod
    def parse(cls, row):
        status = row["status"]
        if status not in {"ok", "timeout", "error"}:
            raise ValueError("status должен быть ok, timeout или error")
        elapsed = duration(row["elapsed_ms"])
        if elapsed == 0:
            raise ValueError("elapsed_ms должен быть больше нуля")
        delivered = count(row["delivered_bytes"]) if row["delivered_bytes"] else None
        sent = count(row["probes_sent"])
        responses = tuple(map(duration, row["rtt_ms"].split()))
        if len(responses) > sent:
            raise ValueError("число ответов больше числа запросов")
        ready = duration(row["ready_ms"]) if row["ready_ms"] else None
        first = duration(row["first_request_ms"]) if row["first_request_ms"] else None
        return cls(status, elapsed, delivered, sent, responses, ready, first)


def load(source, versions):
    reader = csv.DictReader(source, strict=True)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("ожидается заголовок из tools/android-runs.csv")
    groups = defaultdict(lambda: {v: {} for v in versions})
    for row in reader:
        try:
            if None in row or None in row.values():
                raise ValueError("неверное количество полей")
            row = {k: v.strip() for k, v in row.items()}
            if any(not row[key] for key in FIELDS[:4]):
                raise ValueError("пропущен идентификатор серии, сценария, версии или прогона")
            if row["version"] not in versions:
                raise ValueError("неожиданная версия " + row["version"])
            key = row["series"], row["scenario"]
            runs = groups[key][row["version"]]
            if row["run"] in runs:
                raise ValueError("дублируется номер прогона")
            runs[row["run"]] = Run.parse(row)
        except ValueError as exc:
            raise ValueError(f"строка {reader.line_num} — {exc}") from exc
    if not groups:
        raise ValueError("в файле пока нет измерений")
    return groups


def percentile(samples, percent):
    """Nearest rank. Missing responses are counted outside the latency sample."""
    rank = (len(samples) * percent + 99) // 100
    return sorted(samples)[rank - 1] if samples else None


def median(values):
    return statistics.median(values) if values else None


def goodput(records):
    if not records or any(run.delivered is None for run in records):
        return None
    # A parallel transfer is one row with a shared interval, not one row per file.
    return sum(run.delivered for run in records) * 8 / (
        1000 * sum(run.elapsed for run in records)
    )


def summarize(runs):
    records = list(runs.values())
    answers = [ms for run in records for ms in run.responses]
    sent = sum(run.sent for run in records)
    p95s = [percentile(run.responses, 95) for run in records if run.responses]
    ready = [run.ready for run in records if run.ready is not None]
    first = [run.first for run in records if run.first is not None]
    complete = [run.elapsed for run in records if run.status == "ok"]
    return {
        "Прогоны": len(records),
        "Завершены": sum(run.status == "ok" for run in records),
        "Тайм-ауты": sum(run.status == "timeout" for run in records),
        "Ошибки": sum(run.status == "error" for run in records),
        "Ответы / запросы": f"{len(answers)} / {sent}",
        "Без ответа, %": (sent - len(answers)) * 100 / sent if sent else None,
        "Прогоны с запросами без единого ответа": sum(
            run.sent > 0 and not run.responses for run in records
        ),
        "Прогоны с p95": len(p95s),
        "Медиана p95 прогонов, мс": median(p95s),
        "p50 всех ответов, мс": percentile(answers, 50),
        "p95 всех ответов, мс": percentile(answers, 95),
        "Максимум RTT, мс": max(answers, default=None),
        "Медиана времени успешных попыток, мс": median(complete),
        "Суммарное время всех попыток, мс": sum(run.elapsed for run in records),
        "Полезная скорость, Мбит/с": goodput(records),
        "Прогоны с READY": len(ready),
        "Медиана времени до READY, мс": median(ready),
        "Прогоны с успешным запросом": len(first),
        "Медиана времени до первого ответа, мс": median(first),
    }


def show(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def heading(value):
    return " ".join(value.split()).replace("|", "&#124;")


def run_table(pair, versions):
    print("### Исходные прогоны\n")
    print("| № | Версия | Исход | Время, мс | Байт | Мбит/с | Ответы | p95, мс | READY, мс | Первый ответ, мс |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    run_ids = dict.fromkeys(key for name in versions for key in pair[name])
    for key in run_ids:
        for name in versions:
            run = pair[name].get(key)
            prefix = f"| {heading(key)} | {heading(name)} |"
            if run is None:
                print(prefix, "нет строки | — | — | — | — | — | — | — |")
                continue
            print(prefix, " | ".join((
                run.status,
                show(run.elapsed),
                show(run.delivered),
                show(goodput([run])),
                f"{len(run.responses)} / {run.sent}",
                show(percentile(run.responses, 95)),
                show(run.ready),
                show(run.first),
            )), "|")
    print()


def report(groups, before, after, details):
    for (series, scenario), pair in sorted(groups.items()):
        print(f"## {heading(series)} · {heading(scenario)}\n")
        missing = pair[before].keys() ^ pair[after].keys()
        if missing:
            print("Неполная серия. Номера без пары — " +
                  ", ".join(heading(item) for item in sorted(missing)) + ".\n")
        left, right = summarize(pair[before]), summarize(pair[after])
        print(f"| Показатель | {heading(before)} | {heading(after)} |")
        print("| --- | ---: | ---: |")
        for key in left:
            print(f"| {key} | {show(left[key])} | {show(right[key])} |")
        print()
        if details:
            run_table(pair, (before, after))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--before", default="0.4.21")
    parser.add_argument("--after", default="candidate")
    parser.add_argument("--runs", action="store_true", help="показать каждую попытку рядом с парной")
    args = parser.parse_args()
    if args.before == args.after:
        parser.error("укажите две разные версии")
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as source:
            groups = load(source, (args.before, args.after))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    sys.stdout.reconfigure(encoding="utf-8")
    report(groups, args.before, args.after, args.runs)


if __name__ == "__main__":
    main()
