#!/usr/bin/env python3
"""Run deterministic catalog and menu checks with a compact JSON result."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_step(name: str, command: list[str]) -> dict[str, object]:
    environment = os.environ.copy()
    environment["PYTHONUTF8"] = "1"
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            check=False,
        )
    except OSError as error:
        return {
            "name": name,
            "ok": False,
            "exit_code": None,
            "warnings": [],
            "diagnostics": [str(error)],
            "output": "",
        }
    output = "\n".join(
        part.strip() for part in (result.stdout, result.stderr) if part.strip()
    )
    warnings = [
        line.strip()[:400]
        for line in output.splitlines()
        if line.strip().lower().startswith(("aviso:", "aviso "))
    ]
    step: dict[str, object] = {
        "name": name,
        "ok": result.returncode == 0,
        "exit_code": result.returncode,
        "warnings": warnings,
        "output": output,
    }
    if result.returncode:
        step["diagnostics"] = compact_lines(output)
    return step


def match_count(pattern: str, output: str) -> int | None:
    match = re.search(pattern, output)
    return int(match.group(1)) if match else None


def compact_lines(output: str, limit: int = 12) -> list[str]:
    lines = output.splitlines()
    diagnostics = lines[-limit:]
    if len(lines) > limit:
        diagnostics.insert(
            0, f"... {len(lines) - limit} linhas anteriores omitidas; "
            "execute o comando da etapa diretamente para o log completo.")
    return [
        line if len(line) <= 400 else line[:397] + "..."
        for line in diagnostics
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "workflow",
        choices=("catalog", "verify", "generate"),
        help="catalog: estrutural; verify: catálogo + pré-check; generate: valida e gera",
    )
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="encaminha ao gerador a autorização explícita para ignorar itens incompletos",
    )
    args = parser.parse_args()
    if args.allow_incomplete and args.workflow == "catalog":
        parser.error("--allow-incomplete só se aplica a verify ou generate")

    generator_options = (
        ["--allow-incomplete"] if args.allow_incomplete else []
    )
    commands = {
        "catalog_validation": [
            sys.executable, str(ROOT / "scripts" / "validate.py"),
        ],
        "menu_preflight": [
            sys.executable,
            str(ROOT / "gerador-cardapio" / "gerar_cardapio.py"),
            "--check",
            *generator_options,
        ],
        "menu_generation": [
            sys.executable,
            str(ROOT / "gerador-cardapio" / "gerar_cardapio.py"),
            *generator_options,
        ],
    }
    steps = [run_step("catalog_validation", commands["catalog_validation"])]
    if steps[-1]["ok"] and args.workflow in {"verify", "generate"}:
        steps.append(run_step("menu_preflight", commands["menu_preflight"]))
    if steps[-1]["ok"] and args.workflow == "generate":
        steps.append(run_step("menu_generation", commands["menu_generation"]))

    all_output = "\n".join(str(step.get("output", "")) for step in steps)
    result: dict[str, object] = {
        "schema_version": 1,
        "workflow": args.workflow,
        "ok": all(step["ok"] for step in steps),
        "steps": steps,
        "summary": {
            "inventory_urls": match_count(
                r"URLs[^\n]*:\s*(\d+)", all_output),
            "catalog_products": match_count(
                r"YAMLs correspondentes[^\n]*:\s*(\d+)", all_output),
            "catalog_expected": match_count(
                r"YAMLs correspondentes[^\n]*:\s*\d+/(\d+)", all_output),
            "images": match_count(r"Imagens existentes:\s*(\d+)", all_output),
        },
    }
    if args.workflow in {"verify", "generate"}:
        preflight_output = "\n".join(
            str(step.get("output", "")) for step in steps
            if step["name"] == "menu_preflight")
        result["summary"]["classified_products"] = match_count(
            r"Produtos classificados:\s*(\d+)", preflight_output)
    if args.workflow == "generate" and result["ok"]:
        generation_step = next(
            step for step in steps if step["name"] == "menu_generation")
        generation_output = str(generation_step.get("output", ""))
        validation = re.search(
            r"Valida[^\n]*:\s*(\d+) itens,.*?A4 retrato,\s*(\d+) [^\s]+ sem overflow\.",
            generation_output,
        )
        if validation:
            result["summary"]["rendered_products"] = int(validation.group(1))
            result["summary"]["pages"] = int(validation.group(2))
            result["summary"]["visual_approval"] = "pending_user_review"
        else:
            result["ok"] = False
            generation_step["ok"] = False
            generation_step["exit_code"] = 1
            generation_step["diagnostics"] = [
                "A geração terminou, mas não foi possível ler o resumo de validação do gerador."
            ]
        result["summary"]["pdf"] = "gerador-cardapio/menu-livia-correa.pdf"
        result["summary"]["html"] = "gerador-cardapio/menu-livia-correa.html"

    for step in steps:
        step.pop("output", None)
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
