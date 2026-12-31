"""Независимая сверка JSON с Реестрами порядка вывода ТЕ 3.5.0 и 3.6.0."""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path


SOURCE = "TE_3.5.0_C.md"
PIN = "https://github.com/GVP04/TE/blob/b6ee6692e8f6bdc56cb0c662650197331eb640de/" + SOURCE
PIN_SHA256 = "8335d9582336421629ca7d82a63651acb4373a1a1324f6d3eef8d30fa302e93c"
LINK = re.compile(r"\[([^\[\]\n]*)\]\(([^)\n]+)\)")
PAIR = re.compile(r"(?:ТЕ (?:3\.5\.0 C · )?)?([A-Z0-9_-]+) / (?:ТЕ · )?(РВ-[0-9]{3})")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rv(record_id):
    require(re.fullmatch(r"РВ-[0-9]{3}", record_id), f"Неверный номер записи {record_id!r}")
    return "rv-" + record_id[3:]


def render_record(row, units, earlier):
    rid = row["id"]
    require(isinstance(row["bases"], list), f"{rid} — требуется список оснований")
    bases = []
    for unit, base in row["bases"]:
        require(units.get(unit) == base and base in earlier,
                f"{rid} — ошибочное или более позднее основание {unit} / {base}")
        bases.append(f"[{unit} / {base}](#{rv(base)})")
    return (
        f'| <a id="{rv(rid)}"></a>{rid} | [{row["unit"]}](#{row["anchor"]}) | '
        f'{row["title"]}<br>**{row["status"]}** | {row["method"]} | '
        f'{"<br>".join(bases) or "—"} | {row["date"]} |'
    )


def render_alias(row):
    return (
        f'| [{row["id"]}](#{row["anchor"]}) | {row["title"]} | '
        f'[{row["target_text"]}](#{row["target_anchor"]}) | '
        f'[{row["record"]}](#{rv(row["record"])}) |'
    )


def inline(anchor):
    return "" if anchor is None else f'<a id="{anchor}"></a>'


def verify_tables(lines, data):
    tables = {
        "names": ("| Идентификатор | Имя | Формулировка |",
                  lambda r: (r["id"], inline(r["anchor"]) + r["title"], r["definition"])),
        "questions": ("| Q-N | Вопрос | Статус |",
                      lambda r: (inline(r["inline_anchor"]) + r["id"], r["question"], r["status"])),
        "deviations": ("| Предмет | Изменение | Статус и основание |",
                       lambda r: (r["subject"], r["change"], r["status"])),
    }
    for key, (header, cells) in tables.items():
        numbers = []
        for i, line in enumerate(lines):
            if line == header:
                j = i + 2
                while j < len(lines) and lines[j].startswith("|"):
                    numbers.append(j + 1)
                    j += 1
        require(numbers and len(data[key]) == len(numbers), f"{key} — неверное число строк")
        for number, row in zip(numbers, data[key], strict=True):
            restored = "| " + " | ".join(cells(row)) + " |"
            require(type(row["line"]) is int and row["line"] == number and lines[number - 1] == restored,
                    f"{key}, строка {number} — расхождение Markdown и JSON")
        print(f"{key} — дословно сверено строк {len(numbers)}")


def verify_sections(lines, data):
    def compare(n, text):
        require(lines[n - 1:n - 1 + text.count("\n") + 1] == text.split("\n"),
                f"Расхождение фрагмента со строки {n}")

    def check(section):
        compare(section["line"], section["heading"])
        for row in section.get("rows", []):
            cells = [f"`{v}`" if k == "guid" else v for k, v in row.items() if k != "line"]
            compare(row["line"], "| " + " | ".join(cells) + " |")
        for item in section.get("text", []):
            compare(item["line"], item["markdown"])
        for child in section.get("subsections", []):
            check(child)

    for section in data["bottom_registers"].values():
        check(section)
    for name in ("bottom_draft", "level_index", "application_register", "sources"):
        if name == "bottom_draft" and data["source"]["edition"] == "3.6.0":
            require(data[name] is None and '<a id="draft-bottom"></a>' not in lines,
                    "Черновик о включении имени в дно исключён")
            continue
        check(data[name])
    for item in [data["question_impact"]] + [q["detail"] for q in data["questions"] if "detail" in q]:
        compare(item["line"], item["markdown"])


def verify_register(source, data):
    lines = source.split("\n")
    start = lines.index('<a id="derivation-register"></a>')
    end = lines.index('<a id="sec-semantic"></a>', start)
    # Отбираем строки таблиц без разбора ячеек исходника.
    body = [(i + 1, lines[i]) for i in range(start, end)
            if lines[i].startswith("|") and not lines[i].startswith(("|---", "| Идентификатор "))]
    records, aliases = data["records"], data["aliases"]
    edition = data["source"]["edition"]
    count = {"3.5.0": 125, "3.6.0": 128}[edition]
    require(lines[2].strip() == f"**Редакция:** {edition}.", "Редакция JSON не совпадает с Markdown")
    require(len(records) == count and len(aliases) == 4 and len(body) == count + 4,
            f"Ожидаются {count} записей и 4 привязки имён")
    if edition == "3.6.0":
        require(all(r["status"] == "К" for r in records)
                and sum(len(r["bases"]) for r in records) == 351, "Статусы или основания ТЕ 3.6.0")
        order = list(range(1, 126))
        order.remove(101)
        order.insert(order.index(105), 101)
        order.remove(76)
        order[67:67] = [126, 127, 128, 129]
        require([r["id"] for r in records] == [f"РВ-{n:03}" for n in order],
                "Нарушена последовательность записей ТЕ 3.6.0")
    anchors = Counter(re.findall(r'<a id="([^"]+)"></a>', source))
    locations = {key: n for n, line in enumerate(lines, 1)
                 for key in re.findall(r'<a id="([^"]+)"></a>', line)}
    require(locations == data["anchors"] and all(v == 1 for v in anchors.values()),
            "Указатель якорей не совпадает с Markdown")
    for fragment in re.findall(r"\]\(#([^)]*)\)", source):
        require(fragment in locations, f"Неразрешённая ссылка #{fragment}")
    units = {r["unit"]: r["id"] for r in records}
    units.update({r["id"]: r["record"] for r in aliases})
    require(len(units) == count + 4, "Повтор смыслового идентификатора")
    targets = {r["id"]: r["anchor"] for r in records}
    earlier = set()
    levels = {lines.index(f'<a id="derivation-{n}"></a>', start, end) + 1: n for n in range(1, 5)}
    for index, ((number, text), row) in enumerate(zip(body, records + aliases, strict=True), 1):
        require(type(row["line"]) is int and row["line"] == number,
                f'{row["id"]} — неверный номер строки, ожидается {number}')
        require(anchors[row["anchor"]] == 1, f'Строка {number} — не найден уникальный якорь')
        if index <= len(records):
            level = levels[max(n for n in levels if n < number)]
            require(type(row["level"]) is int and row["level"] == level,
                    f"Строка {number} — ожидается уровень {level}")
            require(row["id"] not in earlier and anchors[rv(row["id"])] == 1,
                    f"Строка {number} — ошибка номера или якоря записи")
            restored = render_record(row, units, earlier)
            earlier.add(row["id"])
        else:
            require(targets.get(row["record"]) == row["target_anchor"],
                    f"Строка {number} — неверная привязка имени")
            restored = render_alias(row)
        require(text == restored, f'Строка {number} ({row["id"]}) — расхождение Markdown и JSON')
    print(f"Сверены дословно записи ({len(records)}) и привязки имён ({len(aliases)})")
    verify_tables(lines, data)
    verify_sections(lines, data)
    return units, anchors, {r.get("unit", r["id"]): r["anchor"] for r in records + aliases}


def documents(path):
    if path.suffix.lower() == ".md":
        yield path.name, path.read_text(encoding="utf-8")
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.filename.lower().endswith(".md"):
                    yield entry.filename, archive.read(entry).decode("utf-8")
    else:
        raise ValueError(f"{path} — требуется Markdown или ZIP")


def verify_consumer(path, units, anchors, unit_anchors):
    if path.suffix.lower() == ".json":
        external = []
        for record in json.loads(path.read_text(encoding="utf-8")):
            for group in record["groups"]:
                for unit, rid in group["bases"]:
                    if unit.startswith("MATH-") and rid.startswith("MATH-РВ-"):
                        continue
                    require(units.get(unit) == rid, f"{record['id']} — неверная пара {unit} / {rid}")
                    external.append((unit, rid))
        require(external, "Реестр TE-MATH не содержит внешних оснований ТЕ")
        print(f"{path.name} — пар оснований ТЕ {len(external)}, различных {len(set(external))}")
        return
    links = fragments = pairs = split_pairs = 0
    for name, text in documents(path):
        for number, line in enumerate(text.splitlines(), 1):
            location = f"{name}, строка {number}"
            found = 0
            previous = None
            for match in LINK.finditer(line):
                prior, previous = previous, match
                label, url = match.groups()
                file, delimiter, anchor = url.partition("#")
                pair = PAIR.fullmatch(label)
                if file != PIN and not pair:
                    continue
                require(file == PIN, f"{location} — неверная ссылка на ТЕ у пары {label}")
                found += 1
                links += 1
                if delimiter:
                    require(anchors[anchor] == 1, f"{location} — нет уникального якоря #{anchor}")
                    fragments += 1
                if pair:
                    unit, rid = pair.groups()
                    require(units.get(unit) == rid and anchor == rv(rid),
                            f"{location} — неверная пара или ссылка {label} → #{anchor}")
                    pairs += 1
                elif anchor.startswith("rv-") or "РВ-" in label:
                    require(rv(label) == anchor, f"{location} — неверная ссылка {label} → #{anchor}")
                    if prior and line[prior.end():match.start()].strip() == "/":
                        unit = prior[1].removeprefix("ТЕ ").split("·")[0]
                        require(units.get(unit) == label and prior[2] == PIN + "#" + unit_anchors[unit],
                                f"{location} — неверные раздельные ссылки {unit} / {label}")
                        split_pairs += 1
            require(found == line.count("/" + SOURCE), f"{location} — не проверена ссылка на {SOURCE}")
    require(links, f"{path} — ссылки на закреплённый файл ТЕ отсутствуют")
    print(f"{path.name} — ссылок на ТЕ {links}, с якорями {fragments}, "
          f"пар в одной ссылке {pairs}, в двух ссылках {split_pairs}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, metavar="SOURCE.md")
    parser.add_argument("output", type=Path, metavar="OUTPUT.json")
    parser.add_argument("--consumer", type=Path, action="append", default=[], metavar="FILE",
                        help="проверить ссылки на ТЕ в Markdown, ZIP или реестре TE-MATH (JSON) (можно повторять)")
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    data = json.loads(args.output.read_text(encoding="utf-8"))
    require(data["source"]["file"] == args.source.name, "Имя источника в JSON не совпадает")
    require(data["source"]["sha256"] == digest, "SHA-256 источника в JSON не совпадает (LF)")
    require(args.source.name != SOURCE or digest == PIN_SHA256, "Изменён закреплённый источник ТЕ")
    units, anchors, unit_anchors = verify_register(source, data)
    for path in args.consumer:
        require(args.source.name == SOURCE and digest == PIN_SHA256,
                "Для проверки прикладных ссылок требуется закреплённая редакция ТЕ 3.5.0 C")
        verify_consumer(path, units, anchors, unit_anchors)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile, RuntimeError) as error:
        sys.exit(f"Ошибка проверки — {error}")
