#!/usr/bin/env python3
"""Validate product YAML outputs against the sole URL inventory file."""
from pathlib import Path
from urllib.parse import urlparse
import json
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
LIST_PATH = ROOT / "lista-links-produtos.txt"
PRODUCTS_DIR = ROOT / "input" / "products"
issues = []


def read_inventory():
    urls = []
    seen_urls = set()
    for line_number, raw_line in enumerate(LIST_PATH.read_text(encoding="utf-8-sig").splitlines(), start=1):
        url = raw_line.strip()
        if not url or url.startswith("#"):
            continue
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            issues.append(
                f"lista-links-produtos.txt linha {line_number}: URL inválida: {url!r}")
            continue
        if url in seen_urls:
            issues.append(
                f"lista-links-produtos.txt linha {line_number}: URL duplicada: {url}")
            continue
        seen_urls.add(url)
        urls.append(url)
    return urls


def identity(url):
    parts = [part for part in urlparse(url).path.split("/") if part]
    if not parts:
        return None, None
    slug = parts[-1]
    raw_id = slug.split("-", 1)[0].strip()
    return re.sub(r"[^A-Za-z0-9_-]", "_", raw_id), slug


if not LIST_PATH.is_file():
    print(f"ERRO: arquivo de inventário ausente: {LIST_PATH}")
    raise SystemExit(1)

urls = read_inventory()
expected = {}
for url in urls:
    product_id, slug = identity(url)
    if not product_id:
        issues.append(f"Não foi possível derivar o ID/slug da URL: {url}")
        continue
    if product_id in expected and expected[product_id] != url:
        issues.append(f"IDs duplicados no inventário: {product_id}")
    expected[product_id] = url

all_yaml = {p.stem: p for p in PRODUCTS_DIR.glob("*.yaml")}
missing_yaml = sorted(set(expected) - set(all_yaml))
for product_id in missing_yaml:
    issues.append(f"Produto do inventário sem YAML: {product_id}.yaml")

stale_yaml = sorted(set(all_yaml) - set(expected))
if stale_yaml:
    print(
        f"AVISO: {len(stale_yaml)} YAML(s) fora do inventário serão ignorados: {', '.join(stale_yaml)}")

valid_count = 0
for product_id, url in expected.items():
    f = all_yaml.get(product_id)
    if not f:
        continue
    try:
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        issues.append(f"{f.name}: YAML inválido: {exc}")
        continue
    valid_count += 1
    if d.get("id") != product_id:
        issues.append(
            f"{f.name}: ID não corresponde ao inventário ({product_id})")
    if d.get("url") != url:
        issues.append(f"{f.name}: URL difere de lista-links-produtos.txt")
    for key in ["id", "url", "titulo", "preco_brl", "categoria", "subcategoria", "imagem_url", "imagem_arquivo", "status_extracao"]:
        if key not in d:
            issues.append(f"{f.name}: campo ausente {key}")
    category = d.get("categoria")
    subcategory = d.get("subcategoria")
    if category is not None and (
        not isinstance(category, str) or not category.strip()
    ):
        issues.append(f"{f.name}: categoria deve ser texto não vazio ou null")
    if subcategory is not None and (
        not isinstance(subcategory, str) or not subcategory.strip()
    ):
        issues.append(
            f"{f.name}: subcategoria deve ser texto não vazio ou null")
    if subcategory is not None and category is None:
        issues.append(
            f"{f.name}: subcategoria não pode existir sem categoria")
    if d.get("imagem_arquivo") and not (ROOT / d["imagem_arquivo"]).is_file():
        issues.append(f"{f.name}: imagem ausente {d['imagem_arquivo']}")
    if d.get("status_extracao") == "confirmado" and (
        not d.get("titulo") or d.get(
            "preco_brl") is None or not d.get("imagem_arquivo")
    ):
        issues.append(
            f"{f.name}: marcado confirmado, mas faltam campos obrigatórios")

images = list((ROOT / "input" / "products" / "images").glob("*"))
print(f"URLs válidas no arquivo de inventário: {len(urls)}")
print(f"YAMLs correspondentes ao inventário: {valid_count}/{len(expected)}")
print(f"Imagens existentes: {len(images)}")
if issues:
    print("PENDÊNCIAS:")
    print("\n".join("- " + issue for issue in issues))
    raise SystemExit(1)
print("Validação estrutural sem erros detectados. Isso não comprova fidelidade à loja; confira status_extracao.")
