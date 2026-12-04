#!/usr/bin/env python3
"""Generate a distributable HTML report from the agent usage JSONL ledger."""

from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal
import html
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEDGER = ROOT / "reports" / "agents" / "usage-ledger.jsonl"
DEFAULT_OUTPUT = ROOT / "reports" / "agents" / "token-usage-report.html"
USAGE_METRICS = (
    "requests",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
    "total_nano_aiu",
)
METRIC_LABELS = {
    "requests": "Chamadas",
    "input_tokens": "Entrada",
    "output_tokens": "Saída",
    "cache_read_tokens": "Cache lido",
    "cache_write_tokens": "Cache gravado",
    "reasoning_tokens": "Raciocínio",
    "total_nano_aiu": "Consumo",
}


def _validate_metric(value: object, path: Path, line_number: int, name: str) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ValueError(f"{path}:{line_number}: '{name}' deve ser inteiro não negativo ou null.")


def load_ledger(path: Path) -> list[dict]:
    changes = []
    seen_ids = set()

    with path.open("r", encoding="utf-8") as ledger_file:
        for line_number, raw_line in enumerate(ledger_file, start=1):
            if not raw_line.strip():
                continue
            try:
                change = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: JSON inválido: {exc.msg}") from exc
            if not isinstance(change, dict):
                raise ValueError(f"{path}:{line_number}: cada linha deve conter um objeto JSON.")

            change_id = change.get("change_id")
            if not isinstance(change_id, str) or not change_id.strip():
                raise ValueError(f"{path}:{line_number}: 'change_id' ausente ou inválido.")
            if change_id in seen_ids:
                raise ValueError(f"{path}:{line_number}: change_id duplicado: {change_id}.")
            seen_ids.add(change_id)

            for key in ("session_id", "title"):
                if not isinstance(change.get(key), str) or not change[key].strip():
                    raise ValueError(f"{path}:{line_number}: '{key}' ausente ou inválido.")
            if not isinstance(change.get("turn_index"), int) or change["turn_index"] < 0:
                raise ValueError(f"{path}:{line_number}: 'turn_index' deve ser inteiro não negativo.")
            try:
                datetime.strptime(change.get("date", ""), "%Y-%m-%d")
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{line_number}: 'date' deve usar YYYY-MM-DD.") from exc

            files = change.get("files")
            if not isinstance(files, list) or any(not isinstance(item, str) or not item for item in files):
                raise ValueError(f"{path}:{line_number}: 'files' deve ser uma lista de caminhos.")

            usage = change.get("usage")
            if not isinstance(usage, list) or not usage:
                raise ValueError(f"{path}:{line_number}: 'usage' deve conter ao menos um registro.")
            for model_usage in usage:
                if not isinstance(model_usage, dict):
                    raise ValueError(f"{path}:{line_number}: cada item de 'usage' deve ser um objeto.")
                status = model_usage.get("status")
                if status not in {"measured", "partial", "unavailable"}:
                    raise ValueError(f"{path}:{line_number}: status de uso inválido: {status!r}.")
                model = model_usage.get("model")
                if model is not None and not isinstance(model, str):
                    raise ValueError(f"{path}:{line_number}: 'model' deve ser texto ou null.")
                if status == "measured" and not model:
                    raise ValueError(f"{path}:{line_number}: uso medido requer o nome do modelo.")
                if status == "unavailable" and model is not None:
                    raise ValueError(f"{path}:{line_number}: uso indisponível não pode inventar modelo.")
                for metric in USAGE_METRICS:
                    if metric not in model_usage:
                        raise ValueError(f"{path}:{line_number}: métrica '{metric}' ausente.")
                    _validate_metric(model_usage[metric], path, line_number, metric)
                    if status == "measured" and model_usage[metric] is None:
                        raise ValueError(f"{path}:{line_number}: uso medido requer '{metric}'.")
                    if status == "unavailable" and model_usage[metric] is not None:
                        raise ValueError(f"{path}:{line_number}: uso indisponível deve usar null.")

            changes.append(change)

    return changes


def _sum_metric(usages: list[dict], metric: str) -> tuple[int | None, bool]:
    values = [usage.get(metric) for usage in usages]
    available = [value for value in values if value is not None]
    if not available:
        return None, False
    complete = len(available) == len(values) and all(usage["status"] == "measured" for usage in usages)
    return sum(available), complete


def _format_integer(value: int | None) -> str:
    if value is None:
        return "Indisponível"
    return f"{value:,}".replace(",", ".")


def _format_aiu(nano_aiu: int | None) -> str:
    if nano_aiu is None:
        return "Indisponível"
    formatted = f"{Decimal(nano_aiu) / Decimal(1_000_000_000):,.3f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def _format_metric(value: int | None, metric: str) -> str:
    if metric == "total_nano_aiu":
        return _format_aiu(value)
    return _format_integer(value)


def _status_suffix(complete: bool, value: int | None) -> str:
    if value is None:
        return ""
    if complete:
        return ""
    return ' <span class="ml-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-800">parcial</span>'


def build_report_data(changes: list[dict]) -> tuple[list[dict], dict]:
    rows = []
    ordered_changes = sorted(changes, key=lambda item: (item["date"], item["change_id"]))
    cumulative_tokens = 0
    cumulative_aiu = 0
    has_cumulative_tokens = False
    has_cumulative_aiu = False
    cumulative_tokens_complete = True
    cumulative_aiu_complete = True

    for change in ordered_changes:
        usages = change["usage"]
        metrics = {}
        completeness = {}
        for metric in USAGE_METRICS:
            metrics[metric], completeness[metric] = _sum_metric(usages, metric)

        known_token_parts = [
            metrics["input_tokens"],
            metrics["output_tokens"],
        ]
        known_token_parts = [value for value in known_token_parts if value is not None]
        total_tokens = sum(known_token_parts) if known_token_parts else None
        token_complete = all(
            completeness[metric] for metric in ("input_tokens", "output_tokens")
        )

        if total_tokens is not None:
            cumulative_tokens += total_tokens
            has_cumulative_tokens = True
        cumulative_tokens_complete = cumulative_tokens_complete and token_complete

        aiu = metrics["total_nano_aiu"]
        if aiu is not None:
            cumulative_aiu += aiu
            has_cumulative_aiu = True
        cumulative_aiu_complete = cumulative_aiu_complete and completeness["total_nano_aiu"]

        rows.append({
            **change,
            "metrics": metrics,
            "completeness": completeness,
            "total_tokens": total_tokens,
            "token_complete": token_complete,
            "cumulative_tokens": cumulative_tokens if has_cumulative_tokens else None,
            "cumulative_tokens_complete": cumulative_tokens_complete,
            "cumulative_aiu": cumulative_aiu if has_cumulative_aiu else None,
            "cumulative_aiu_complete": cumulative_aiu_complete,
        })

    totals = {}
    all_usages = [usage for change in ordered_changes for usage in change["usage"]]
    for metric in USAGE_METRICS:
        totals[metric], totals[f"{metric}_complete"] = _sum_metric(all_usages, metric)
    known_token_parts = [
        totals["input_tokens"],
        totals["output_tokens"],
    ]
    known_token_parts = [value for value in known_token_parts if value is not None]
    totals["total_tokens"] = sum(known_token_parts) if known_token_parts else None
    totals["total_tokens_complete"] = (
        totals["input_tokens_complete"] and totals["output_tokens_complete"]
    )
    totals["changes"] = len(ordered_changes)
    totals["sessions"] = len({change["session_id"] for change in ordered_changes})
    totals["first_date"] = ordered_changes[0]["date"] if ordered_changes else None
    totals["last_date"] = ordered_changes[-1]["date"] if ordered_changes else None
    return rows, totals


def _metric_cell(value: int | None, metric: str, complete: bool, text_class: str = "text-slate-800") -> str:
    rendered = html.escape(_format_metric(value, metric))
    return f'<span class="whitespace-nowrap font-medium {text_class}">{rendered}</span>{_status_suffix(complete, value)}'


def _render_usage_details(usages: list[dict]) -> str:
    if len(usages) == 1 and usages[0]["status"] == "measured":
        usage = usages[0]
        return (
            '<span class="text-xs text-slate-600">'
            f'{html.escape(usage["model"])} · {_format_integer(usage["requests"])} chamadas'
            "</span>"
        )

    parts = []
    for usage in usages:
        if usage["status"] == "unavailable":
            parts.append(
                '<div class="rounded-lg border border-amber-200 bg-amber-50 p-3">'
                '<div class="font-semibold text-amber-900">Métricas indisponíveis</div>'
                '<div class="mt-1 text-xs text-amber-800">Não foram estimadas.</div></div>'
            )
            continue
        model = html.escape(usage.get("model") or "Modelo não identificado")
        status_text = "Parcial" if usage["status"] == "partial" else "Medido"
        parts.append(
            '<div class="rounded-lg border border-slate-200 bg-white p-3">'
            f'<div class="flex items-center justify-between gap-3"><span class="font-semibold text-slate-900">{model}</span>'
            f'<span class="text-xs text-slate-500">{status_text}</span></div>'
            '<div class="mt-2 grid grid-cols-2 gap-2 text-xs text-slate-600 sm:grid-cols-3">'
            f'<span>Chamadas: {_format_integer(usage.get("requests"))}</span>'
            f'<span>Entrada: {_format_integer(usage.get("input_tokens"))}</span>'
            f'<span>Saída: {_format_integer(usage.get("output_tokens"))}</span>'
            f'<span>Cache lido: {_format_integer(usage.get("cache_read_tokens"))}</span>'
            f'<span>Cache gravado: {_format_integer(usage.get("cache_write_tokens"))}</span>'
            f'<span>Raciocínio: {_format_integer(usage.get("reasoning_tokens"))}</span>'
            f'<span>Consumo: {_format_aiu(usage.get("total_nano_aiu"))} AIU</span>'
            f'<span class="sm:col-span-2">Total bruto: {_format_integer(usage.get("total_nano_aiu"))} nano-AIU</span>'
            '</div></div>'
        )
    return (
        '<details class="mt-2"><summary class="cursor-pointer text-xs font-semibold text-emerald-800">'
        'Detalhes por modelo</summary><div class="mt-2 grid gap-2">'
        + "".join(parts)
        + "</div></details>"
    )


def render_html(rows: list[dict], totals: dict, generated_at: str) -> str:
    model_names = sorted({
        usage["model"]
        for row in rows
        for usage in row["usage"]
        if usage.get("model")
    })
    model_options = "".join(
        f'<option value="{html.escape(model, quote=True)}">{html.escape(model)}</option>'
        for model in model_names
    )

    table_rows = []
    for row in rows:
        files = row["files"]
        files_html = (
            '<details><summary class="cursor-pointer text-xs font-semibold text-emerald-800">'
            f'{len(files)} arquivo(s)</summary><ul class="mt-2 space-y-1 text-xs text-slate-600">'
            + "".join(f"<li>{html.escape(file_path)}</li>" for file_path in files)
            + "</ul></details>"
        )
        usage_html = _render_usage_details(row["usage"])
        models = " ".join(usage.get("model") or "indisponivel" for usage in row["usage"])
        search_text = " ".join(
            [row["title"], row["change_id"], *files, *[usage.get("model") or "" for usage in row["usage"]]]
        )
        table_rows.append(
            f'<tr class="usage-row align-top hover:bg-emerald-50/50" '
            f'data-search="{html.escape(search_text, quote=True).lower()}" '
            f'data-models="{html.escape(models, quote=True)}">'
            '<td class="whitespace-nowrap px-4 py-4 text-sm text-slate-600">'
            f'{html.escape(row["date"])}<div class="mt-1 text-[11px] text-slate-400">turno {row["turn_index"]}</div></td>'
            '<td class="min-w-[19rem] px-4 py-4">'
            f'<div class="font-semibold leading-5 text-slate-900">{html.escape(row["title"])}</div>'
            f'<div class="mt-1 font-mono text-[10px] text-slate-400">{html.escape(row["change_id"])}</div>'
            f'<div class="mt-2">{usage_html}</div></td>'
            f'<td class="min-w-[9rem] px-4 py-4">{files_html}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["requests"], "requests", row["completeness"]["requests"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["input_tokens"], "input_tokens", row["completeness"]["input_tokens"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["output_tokens"], "output_tokens", row["completeness"]["output_tokens"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["total_tokens"], "input_tokens", row["token_complete"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["cache_read_tokens"], "cache_read_tokens", row["completeness"]["cache_read_tokens"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["cache_write_tokens"], "cache_write_tokens", row["completeness"]["cache_write_tokens"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["reasoning_tokens"], "reasoning_tokens", row["completeness"]["reasoning_tokens"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["metrics"]["total_nano_aiu"], "total_nano_aiu", row["completeness"]["total_nano_aiu"])}'
            f'<div class="mt-1 text-[10px] text-slate-400">{_format_integer(row["metrics"]["total_nano_aiu"])} nano-AIU</div></td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["cumulative_tokens"], "input_tokens", row["cumulative_tokens_complete"])}</td>'
            f'<td class="px-4 py-4 text-right text-sm">{_metric_cell(row["cumulative_aiu"], "total_nano_aiu", row["cumulative_aiu_complete"])}</td>'
            "</tr>"
        )

    first_date = totals["first_date"] or "—"
    last_date = totals["last_date"] or "—"
    generated_label = html.escape(generated_at)
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>Consumo de IA por alteração · Doce Cozinha</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="min-h-screen bg-slate-100 text-slate-800 antialiased">
  <header class="bg-slate-950 text-white">
    <div class="mx-auto max-w-[1600px] px-5 py-10 sm:px-8 lg:py-14">
      <div class="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div class="mb-3 inline-flex items-center gap-2 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-3 py-1 text-xs font-semibold tracking-wide text-emerald-200">
            <span class="h-2 w-2 rounded-full bg-emerald-400"></span> RELATÓRIO DE USO DE IA
          </div>
          <h1 class="text-3xl font-semibold tracking-tight sm:text-4xl">Consumo por alteração</h1>
          <p class="mt-3 max-w-2xl text-sm leading-6 text-slate-300">
            Tokens, cache e consumo de processamento associados às alterações registradas no projeto.
          </p>
        </div>
        <div class="text-sm text-slate-300">
          <div>Período: <span class="font-semibold text-white">{html.escape(first_date)} — {html.escape(last_date)}</span></div>
          <div class="mt-1">Gerado em {generated_label}</div>
        </div>
      </div>
    </div>
  </header>

  <main class="mx-auto max-w-[1600px] space-y-8 px-5 py-8 sm:px-8">
    <section aria-label="Resumo do consumo" class="grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
      <article class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-xs font-semibold uppercase tracking-wider text-slate-500">Blocos de alteração</div>
        <div class="mt-3 text-3xl font-semibold tracking-tight text-slate-950">{_format_integer(totals["changes"])}</div>
        <div class="mt-2 text-xs text-slate-500">em {_format_integer(totals["sessions"])} sessões locais</div>
      </article>
      <article class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-xs font-semibold uppercase tracking-wider text-slate-500">Chamadas de IA</div>
        <div class="mt-3 text-3xl font-semibold tracking-tight text-slate-950">{_metric_cell(totals["requests"], "requests", totals["requests_complete"])}</div>
        <div class="mt-2 text-xs text-slate-500">registradas nas alterações</div>
      </article>
      <article class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-xs font-semibold uppercase tracking-wider text-slate-500">Tokens de entrada</div>
        <div class="mt-3 text-3xl font-semibold tracking-tight text-slate-950">{_metric_cell(totals["input_tokens"], "input_tokens", totals["input_tokens_complete"])}</div>
        <div class="mt-2 text-xs text-slate-500">inclui chamadas registradas</div>
      </article>
      <article class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-xs font-semibold uppercase tracking-wider text-slate-500">Tokens de saída</div>
        <div class="mt-3 text-3xl font-semibold tracking-tight text-slate-950">{_metric_cell(totals["output_tokens"], "output_tokens", totals["output_tokens_complete"])}</div>
        <div class="mt-2 text-xs text-slate-500">raciocínio aparece à parte</div>
      </article>
      <article class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-xs font-semibold uppercase tracking-wider text-slate-500">Tokens entrada + saída</div>
        <div class="mt-3 text-3xl font-semibold tracking-tight text-slate-950">{_metric_cell(totals["total_tokens"], "input_tokens", totals["total_tokens_complete"])}</div>
        <div class="mt-2 text-xs text-slate-500">cache e raciocínio não são somados de novo</div>
      </article>
      <article class="rounded-2xl border border-emerald-200 bg-emerald-950 p-5 text-white shadow-sm">
        <div class="text-xs font-semibold uppercase tracking-wider text-emerald-200">Consumo de processamento</div>
        <div class="mt-3 text-3xl font-semibold tracking-tight">{_metric_cell(totals["total_nano_aiu"], "total_nano_aiu", totals["total_nano_aiu_complete"], "text-white")}</div>
        <div class="mt-2 text-xs text-emerald-200">{_format_integer(totals["total_nano_aiu"])} nano-AIU</div>
      </article>
    </section>

    <section class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
      <div class="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h2 class="text-xl font-semibold tracking-tight text-slate-950">Detalhamento por alteração</h2>
          <p class="mt-1 text-sm text-slate-500">Acumulados seguem a ordem cronológica; vários arquivos no mesmo turno compartilham o mesmo consumo.</p>
        </div>
        <div class="flex flex-col gap-3 sm:flex-row">
          <label class="block">
            <span class="mb-1 block text-xs font-semibold text-slate-600">Buscar</span>
            <input id="usage-search" type="search" placeholder="Alteração, arquivo ou sessão"
              class="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100 sm:w-72">
          </label>
          <label class="block">
            <span class="mb-1 block text-xs font-semibold text-slate-600">Modelo</span>
            <select id="model-filter" class="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100 sm:w-56">
              <option value="">Todos os modelos</option>{model_options}
            </select>
          </label>
        </div>
      </div>
      <div class="mt-5 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
        <span id="visible-count">{len(rows)} alteração(ões)</span>
        <span>Filtros afetam a tabela; cartões exibem o total do relatório.</span>
      </div>
      <div class="mt-3 overflow-x-auto rounded-xl border border-slate-200">
        <table class="min-w-[1550px] w-full border-collapse text-left">
          <thead class="bg-slate-50 text-[10px] uppercase tracking-wider text-slate-500">
            <tr>
              <th class="px-4 py-3 font-semibold">Data</th>
              <th class="px-4 py-3 font-semibold">Alteração / modelo</th>
              <th class="px-4 py-3 font-semibold">Arquivos</th>
              <th class="px-4 py-3 text-right font-semibold">Chamadas</th>
              <th class="px-4 py-3 text-right font-semibold">Entrada</th>
              <th class="px-4 py-3 text-right font-semibold">Saída</th>
              <th class="px-4 py-3 text-right font-semibold">Tokens total</th>
              <th class="px-4 py-3 text-right font-semibold">Cache lido</th>
              <th class="px-4 py-3 text-right font-semibold">Cache gravado</th>
              <th class="px-4 py-3 text-right font-semibold">Raciocínio</th>
              <th class="px-4 py-3 text-right font-semibold">AIU</th>
              <th class="px-4 py-3 text-right font-semibold">Tokens acum.</th>
              <th class="px-4 py-3 text-right font-semibold">AIU acum.</th>
            </tr>
          </thead>
          <tbody id="usage-rows" class="divide-y divide-slate-100">
            {''.join(table_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="grid gap-5 lg:grid-cols-2">
      <article class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <h2 class="text-base font-semibold text-slate-950">Como ler as métricas</h2>
        <ul class="mt-3 space-y-2 text-sm leading-6 text-slate-600">
          <li><strong class="text-slate-800">Tokens total</strong> = entrada + saída; cache e raciocínio são detalhados separadamente e não se somam novamente.</li>
          <li><strong class="text-slate-800">AIU</strong> é apresentado em AIU e em seu valor bruto de nano-AIU (`total_nano_aiu`).</li>
          <li><strong class="text-slate-800">Parcial / indisponível</strong> identifica métricas incompletas; nenhum valor ausente é estimado.</li>
          <li>O uso é atribuído ao turno/tarefa, não dividido artificialmente entre arquivos editados.</li>
        </ul>
      </article>
      <article class="rounded-2xl border border-amber-200 bg-amber-50 p-5 shadow-sm sm:p-6">
        <h2 class="text-base font-semibold text-amber-950">Escopo e limitações</h2>
        <p class="mt-3 text-sm leading-6 text-amber-900">
          Este retrospecto inclui somente telemetria local preservada para alterações do projeto entre
          {html.escape(first_date)} e {html.escape(last_date)}. Foram reunidas {_format_integer(totals["sessions"])}
          sessões disponíveis, incluindo a cópia histórica do projeto. Sessões sem dados de uso não aparecem como consumo zero.
        </p>
        <p class="mt-2 text-sm leading-6 text-amber-900">
          A lista histórica de arquivos vem do registro local de primeira ocorrência por sessão; um arquivo alterado novamente em outro turno pode não reaparecer nessa linha. A associação de consumo é por tarefa/turno, nunca por arquivo.
        </p>
        <p class="mt-2 text-xs leading-5 text-amber-800">
          O estilo completo usa Tailwind via CDN e requer conexão à internet. Ledger: <code>usage-ledger.jsonl</code>.
        </p>
      </article>
    </section>
    <footer class="pb-5 text-center text-xs text-slate-400">Doce Cozinha · Relatório de consumo de agentes · {_format_integer(totals["changes"])} alterações registradas</footer>
  </main>
  <script>
    const searchInput = document.getElementById("usage-search");
    const modelFilter = document.getElementById("model-filter");
    const usageRows = Array.from(document.querySelectorAll(".usage-row"));
    const visibleCount = document.getElementById("visible-count");
    function filterRows() {{
      const term = searchInput.value.trim().toLowerCase();
      const model = modelFilter.value;
      let visible = 0;
      for (const row of usageRows) {{
        const matchesText = row.dataset.search.includes(term);
        const models = row.dataset.models.split(" ");
        const matchesModel = !model || models.includes(model);
        row.hidden = !(matchesText && matchesModel);
        if (!row.hidden) visible += 1;
      }}
      visibleCount.textContent = `${{visible}} alteração(ões)`;
    }}
    searchInput.addEventListener("input", filterRows);
    modelFilter.addEventListener("change", filterRows);
  </script>
</body>
</html>
"""


def generate_report(ledger_path: Path, output_path: Path) -> dict:
    changes = load_ledger(ledger_path)
    rows, totals = build_report_data(changes)
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_html(rows, totals, generated_at), encoding="utf-8")
    return totals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER, help="Arquivo JSONL com o ledger de uso.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Destino do relatório HTML.")
    args = parser.parse_args(argv)

    try:
        totals = generate_report(args.ledger, args.output)
    except (OSError, ValueError) as exc:
        print(f"Erro ao gerar relatório: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({
        "ok": True,
        "report": str(args.output),
        "changes": totals["changes"],
        "sessions": totals["sessions"],
        "input_tokens": totals["input_tokens"],
        "output_tokens": totals["output_tokens"],
        "total_tokens": totals["total_tokens"],
        "total_nano_aiu": totals["total_nano_aiu"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
