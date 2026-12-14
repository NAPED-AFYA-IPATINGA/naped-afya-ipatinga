"""Gera índices do portfólio a partir dos arquivos de ações e projetos."""
from __future__ import annotations

from collections import Counter
from datetime import date
from html import escape
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
ACOES = ROOT / "acoes"
PROJETOS = ROOT / "projetos"
OUT = ROOT / "generated"
MESES = ROOT / "meses"
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def fail(message: str) -> None:
    print(f"\nPublicação interrompida: {message}\n", file=sys.stderr)
    raise SystemExit(1)


def qmd_data(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", raw, re.S)
    if not match:
        fail(f"{path.relative_to(ROOT)} não tem cabeçalho YAML válido.")
    data: dict = {}
    for line in match.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            fail(f"{path.relative_to(ROOT)} tem cabeçalho inválido na linha: {line}")
        key, raw_value = line.split(":", 1)
        key, raw_value = key.strip(), raw_value.strip()
        if raw_value in {"null", ""}:
            value = None
        elif raw_value.startswith("[") and raw_value.endswith("]"):
            value = [item.strip().strip('"\'') for item in raw_value[1:-1].split(",") if item.strip()]
        elif raw_value.startswith('"') and raw_value.endswith('"'):
            value = raw_value[1:-1]
        elif re.fullmatch(r"-?\d+", raw_value):
            value = int(raw_value)
        elif re.fullmatch(r"-?\d+(\.\d+)?", raw_value):
            value = float(raw_value)
        else:
            value = raw_value
        data[key] = value
    return data, match.group(2)


def action_records() -> list[dict]:
    records = []
    for path in sorted(ACOES.glob("*.qmd")):
        if path.name.startswith("_"):
            continue
        data, _ = qmd_data(path)
        required = ["title", "description", "date", "categories", "status"]
        missing = [field for field in required if not data.get(field)]
        if missing:
            fail(f"{path.relative_to(ROOT)} sem campo obrigatório: {', '.join(missing)}.")
        try:
            when = date.fromisoformat(str(data["date"]))
        except ValueError:
            fail(f"{path.relative_to(ROOT)} tem data inválida: {data['date']}.")
        prefix = re.match(r"(\d{4})-(\d{2})-", path.name)
        if not prefix or (int(prefix.group(1)), int(prefix.group(2))) != (when.year, when.month):
            fail(f"{path.relative_to(ROOT)} deve começar por {when:%Y-%m}- para coincidir com date.")
        if data["status"] != "publicado":
            continue
        minutes = data.get("minutos-capacitacao")
        if minutes is not None and (not isinstance(minutes, int) or minutes <= 0):
            fail(f"{path.relative_to(ROOT)} precisa de um inteiro positivo em minutos-capacitacao.")
        cats = data["categories"] if isinstance(data["categories"], list) else [data["categories"]]
        records.append({**data, "categories": cats, "when": when, "source": path, "url": f"acoes/{path.stem}.html"})
    return sorted(records, key=lambda r: (r["when"], r.get("ordem") or 999), reverse=True)


def project_records() -> list[dict]:
    records = []
    for path in sorted(PROJETOS.glob("*.qmd")):
        if path.name.startswith("_"):
            continue
        data, _ = qmd_data(path)
        if not data.get("title") or not data.get("description"):
            fail(f"{path.relative_to(ROOT)} precisa de title e description.")
        records.append({**data, "source": path, "url": f"projetos/{path.stem}.html"})
    return records


def link(record: dict, from_dir: Path = ROOT) -> str:
    target = ROOT / record["url"]
    return target.relative_to(from_dir).as_posix() if from_dir == ROOT else Path("..").joinpath(record["url"]).as_posix()


def badges(record: dict) -> str:
    return "".join(f'<span class="tag">{escape(str(category))}</span>' for category in record["categories"])


def position_style(record: dict) -> str:
    """Enquadramento da capa: fotos centralizam nas pessoas; artes seguem pelo topo (título)."""
    position = str(record.get("image-position") or "").strip()
    return f' style="object-position: {escape(position)}"' if position else ""


def action_card(record: dict, from_dir: Path = ROOT) -> str:
    image = record.get("image") or "fotos/hero-workshop-demo.png"
    image_path = image if from_dir == ROOT else "../" + image
    date_label = record.get("date-label") or record["when"].strftime('%d/%m/%Y')
    return f'''<article class="action-card">
  <a class="card-image" href="{link(record, from_dir)}"><img src="{escape(image_path)}" alt="{escape(record.get('image-alt') or record['title'])}"{position_style(record)} loading="lazy"></a>
  <div class="card-body"><div class="card-meta">{escape(str(date_label))}</div>{badges(record)}
  <h3><a href="{link(record, from_dir)}">{escape(record['title'])}</a></h3><p>{escape(record['description'])}</p></div>
</article>'''


def project_card(record: dict) -> str:
    image = record.get("image")
    image_html = ""
    if image:
        image_html = f'<img class="project-card-image" src="{escape(str(image))}" alt="{escape(str(record.get("image-alt") or record["title"]))}" loading="lazy">'
    label = escape(str(record.get("label") or "Projeto demonstrativo"))
    cta = escape(str(record.get("cta") or "Ver estrutura →"))
    return f'<a class="project-card" href="{record["url"]}">{image_html}<span>{label}</span><h2>{escape(record["title"])}</h2><p>{escape(record["description"])}</p><b>{cta}</b></a>'


def metrics(records: list[dict]) -> dict:
    axes = {c for r in records for c in r["categories"]}
    participants = sum(int(r.get("participantes") or 0) for r in records)
    training = [r["minutos-capacitacao"] for r in records if r.get("minutos-capacitacao")]
    return {"actions": len(records), "axes": len(axes), "participants": participants, "training_minutes": sum(training), "training_records": len(training), "months": len({(r['when'].year, r['when'].month) for r in records})}


def metric_grid(m: dict, *, project_count: int | None = None) -> str:
    participation_label = "participação informada" if m["participants"] == 1 else "participações informadas"
    duration = f"{round(m['training_minutes'] / 60)}h"
    third = (project_count, "projetos no portfólio") if project_count is not None else (m["participants"], participation_label)
    cards = [
        (m["actions"], "ações registradas", "journal-text"),
        (m["months"], "meses cobertos", "calendar3"),
        (*third, "layers"),
        (duration if m["training_records"] else "—", "horas de capacitação docente", "clock-history"),
    ]
    content = []
    for value, label, icon in cards:
        badge = f'<i class="metric-icon bi bi-{icon}" aria-hidden="true"></i>' if project_count is not None else ""
        content.append(f"  <div>{badge}<strong>{value}</strong><span>{label}</span></div>")
    return '<div class="metric-grid">\n' + "\n".join(content) + "\n</div>"


def write(name: str, content: str) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(content.strip() + "\n", encoding="utf-8")


def make_month_pages(records: list[dict]) -> None:
    grouped: dict[tuple[int, int], list[dict]] = {}
    for r in records:
        grouped.setdefault((r["when"].year, r["when"].month), []).append(r)
    for (year, month), items in grouped.items():
        filename = f"{year}-{month:02}.qmd"
        body = "\n".join(action_card(r, MESES) for r in items)
        page = f'''---
title: "{MONTHS[month - 1].title()} de {year}"
description: "Ações do NAPED Afya Ipatinga em {MONTHS[month - 1]} de {year}."
---

<div class="page-kicker">Linha do tempo · {year}</div>

<div class="action-grid">{body}</div>
'''
        (MESES / filename).write_text(page, encoding="utf-8")


def make_project_action_lists(records: list[dict], projects: list[dict]) -> None:
    """Gera uma ramificação de ações para cada projeto publicado."""
    for project in projects:
        keys = {str(project["title"]).strip().casefold()}
        if project.get("project-key"):
            keys.add(str(project["project-key"]).strip().casefold())
        related = [r for r in records if str(r.get("projeto") or "").strip().casefold() in keys]
        if related:
            content = '<div class="action-grid">' + "\n".join(action_card(r, PROJETOS) for r in related) + "</div>"
        else:
            content = '<div class="empty-state">Ainda não há ações vinculadas a este projeto.</div>'
        write(f'projeto-{project["source"].stem}.md', content)


ACERVO = ROOT / "acervo"
SEMESTRES = {1: ("Primeiro semestre", "janeiro a junho"), 2: ("Segundo semestre", "julho a dezembro")}


def periodo(record: dict) -> tuple[int, int]:
    """Ano e semestre do acervo. Pela data, salvo quando a ação traz `semestre: "AAAA.S"`
    (ex.: a SDD 2027.1, realizada em dezembro de 2026, entra em 2027.1)."""
    manual = str(record.get("semestre") or "").strip()
    if manual:
        m = re.fullmatch(r"(\d{4})\.([12])", manual)
        if not m:
            fail(f"{record['source'].relative_to(ROOT)} tem semestre inválido: {manual} (use AAAA.1 ou AAAA.2).")
        return int(m.group(1)), int(m.group(2))
    return record["when"].year, 1 if record["when"].month <= 6 else 2


def make_acervo(records: list[dict]) -> None:
    """Organiza o acervo por ano (guia) e semestre (subdivisão), a partir da data de cada ação."""
    ACERVO.mkdir(exist_ok=True)
    years = list(range(2026, max(2027, max(periodo(r)[0] for r in records)) + 1))
    year_items = []
    for year in years:
        in_year = [r for r in records if periodo(r)[0] == year]
        sections, sem_items = [], []
        for sem in (1, 2):
            subset = [r for r in in_year if periodo(r)[1] == sem]
            name, span = SEMESTRES[sem]
            code = f"{year}.{sem}"
            grid = ('<div class="action-grid">' + "\n".join(action_card(r, ACERVO) for r in subset) + "</div>") if subset else '<div class="empty-state">Ainda não há ações registradas neste semestre.</div>'
            count = f"{len(subset)} ações" if len(subset) != 1 else "1 ação"
            (ACERVO / f"{year}-{sem}.qmd").write_text(f'''---
title: "Acervo · {code}"
description: "Ações do NAPED Afya Ipatinga no {name.lower()} de {year} ({span})."
---

<div class="page-kicker">Acervo · {year} · {name}</div>

Ações realizadas de **{span} de {year}**, das mais recentes para as mais antigas. Cada ação entra no semestre pela data em que aconteceu; as ações de preparação de um semestre, como a SDD, entram no semestre a que se referem.

{grid}
''', encoding="utf-8")
            sem_items.append(f'<li><a href="{year}-{sem}.html"><strong>{code} · {name}</strong><span>{count}</span><b>Ver ações →</b></a></li>')
            sections.append(f'<h2 id="s{year}-{sem}">{code} · {name}</h2>\n<p class="filter-note">{span.capitalize()} de {year} · {count}</p>\n{grid}')
        (ACERVO / f"{year}.qmd").write_text(f'''---
title: "Acervo {year}"
description: "Ações do NAPED Afya Ipatinga em {year}, divididas em {year}.1 e {year}.2."
---

<div class="page-kicker">Acervo · {year}</div>

<ul class="month-list">{"".join(sem_items)}</ul>

{chr(10).join(sections)}
''', encoding="utf-8")
        total = f"{len(in_year)} ações" if len(in_year) != 1 else "1 ação"
        year_items.append(f'<li><a href="acervo/{year}.html"><strong>{year} · {year}.1 e {year}.2</strong><span>{total}</span><b>Abrir ano →</b></a></li>')
    write("acervo.md", '<ul class="month-list">' + "".join(year_items) + "</ul>")


def main() -> None:
    records = action_records()
    projects = project_records()
    if not records:
        fail("Não há ações publicadas para gerar o portfólio.")
    m = metrics(records)
    by_month = Counter((r["when"].year, r["when"].month) for r in records)
    by_axis = Counter(c for r in records for c in r["categories"])
    write("home.md", metric_grid(m, project_count=len(projects)))
    write("recentes.md", '<div class="action-grid">' + "\n".join(action_card(r) for r in records[:3]) + "</div>")
    write("acoes.md", '<div class="action-grid">' + "\n".join(action_card(r) for r in records) + "</div>")
    month_items = "".join(f'<li><a href="meses/{year}-{month:02}.html"><strong>{MONTHS[month-1].title()} de {year}</strong><span>{count} ações</span><b>Ver ações →</b></a></li>' for (year, month), count in sorted(by_month.items()))
    write("meses.md", '<ul class="month-list">' + month_items + "</ul>")
    project_cards = "".join(project_card(p) for p in projects)
    write("projetos.md", '<div class="project-grid">' + project_cards + "</div>")
    bars = "".join(f'<div class="bar-row"><span>{escape(axis)}</span><i style="width:{count / max(by_axis.values()) * 100:.0f}%"></i><b>{count}</b></div>' for axis, count in by_axis.most_common())
    rows = "".join(f'<tr><td>{escape(str(r.get("date-label") or r["when"].strftime("%d/%m/%Y")))}</td><td><a href="{r["url"]}">{escape(r["title"])}</a></td><td>{escape(", ".join(r["categories"]))}</td><td>{escape(str(r.get("publico") or "—"))}</td></tr>' for r in records)
    write("resultados.md", metric_grid(m) + f'<h2>Volume por eixo</h2><div class="bar-chart">{bars}</div><p class="coverage-note">A carga horária de capacitação docente foi apurada em {m["training_records"]} dos {m["actions"]} registros. Uma ação pode pertencer a mais de um eixo.</p><h2>Todas as ações</h2><div class="table-wrap"><table><thead><tr><th>Data</th><th>Ação</th><th>Eixos</th><th>Público</th></tr></thead><tbody>{rows}</tbody></table></div>')
    sdd = next((r for r in records if r["source"].stem == "2026-07-sdd-semana-desenvolvimento-docente"), None)
    if sdd is None:
        fail("A ação da SDD de 01/07/2026 não foi encontrada para gerar as comprovações.")
    evidence = f'<article class="evidence-card"><span>Lista de presença · 01/07/2026</span><h2>{escape(sdd["title"])}</h2><p>Registro de participação da programação da Semana de Desenvolvimento Docente realizada em 01/07/2026.</p><a href="{sdd["url"]}">Abrir ação →</a></article>'
    write("comprovacoes.md", '<div class="evidence-grid">' + evidence + "</div>")
    for semester, filename in ((1, "2026-1.md"), (2, "2026-2.md")):
        subset = [r for r in records if periodo(r) == (2026, semester)]
        sm = metrics(subset)
        write(filename, metric_grid(sm) + '<div class="action-grid">' + "\n".join(action_card(r, ROOT / "em-numeros") for r in subset) + "</div>")
    make_month_pages(records)
    make_acervo(records)
    make_project_action_lists(records, projects)
    print(f"Gerados {len(records)} registros, {len(projects)} projetos e {len(by_month)} páginas mensais.")


if __name__ == "__main__":
    main()
