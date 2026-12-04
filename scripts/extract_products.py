#!/usr/bin/env python3
"""Extract Doce Cozinha product data from the specified InfinitePay HTML selectors.

Run from this directory's project root:
    python -m pip install -r requirements.txt
    python scripts/extract_products.py
"""
from pathlib import Path
from urllib.parse import urljoin, urlparse
import re
import argparse
import time
import logging
import traceback
import json
import html
import shutil
from datetime import datetime
import requests
import yaml
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

ROOT = Path(__file__).resolve().parents[1]
STORE_URL = "https://loja.infinitepay.io/docecozinhaliviacorrea"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}


def text_of(soup, selector):
    node = soup.select_one(selector)
    return node.get_text(" ", strip=True) if node else None


def parse_brl(value):
    """Convert Brazilian currency text to float without altering stored source text."""
    if not value:
        return None
    cleaned = re.sub(r"[^0-9,.]", "", value)
    if not cleaned:
        return None
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def has_valid_successful_output(product_file, product_id, product_url):
    try:
        product = yaml.safe_load(product_file.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return False

    if not isinstance(product, dict):
        return False

    image_file = product.get("imagem_arquivo")
    return (
        product.get("id") == product_id
        and product.get("url") == product_url
        and product.get("status_extracao") == "confirmado"
        and not product.get("erros_extracao")
        and "subcategoria" in product
        and bool(product.get("titulo"))
        and product.get("preco_brl") is not None
        and isinstance(image_file, str)
        and bool(image_file)
        and (ROOT / image_file).is_file()
    )


def goto_with_connection_reset_retry(page, url, logger, product_id, *, max_retries=3, base_delay=1.0, timeout=60000):
    """Navigate with exponential backoff only for ERR_CONNECTION_RESET.

    max_retries counts retries after the initial attempt, so the maximum is
    four navigation attempts. Delays are base_delay * 2**retry_number: 1s,
    2s, and 4s by default.
    """
    for attempt in range(max_retries + 1):
        try:
            return page.goto(url, wait_until="load", timeout=timeout)
        except Exception as exc:
            error_text = str(exc)
            is_connection_reset = "ERR_CONNECTION_RESET" in error_text.upper()
            if not is_connection_reset or attempt >= max_retries:
                if is_connection_reset:
                    logger.error(
                        "[PRODUTO %s] ERR_CONNECTION_RESET persistiu após %d tentativa(s) total(is); desistindo. Último erro: %s",
                        product_id, attempt + 1, error_text,
                    )
                raise

            delay = base_delay * (2 ** attempt)
            logger.warning(
                "[PRODUTO %s] ERR_CONNECTION_RESET na tentativa %d/%d. "
                "Nova tentativa em %.1f segundo(s). Erro: %s",
                product_id, attempt + 1, max_retries + 1, delay, error_text,
            )
            time.sleep(delay)


def launch_headless_browser(playwright, logger, progress_prefix):
    """Prefer Google Chrome; fall back to Playwright's bundled Chromium if Chrome is absent."""
    try:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        logger.info(
            "%s NAVEGADOR: Google Chrome headless iniciado.", progress_prefix)
        return browser, "Google Chrome"
    except Exception as chrome_exc:
        message = str(chrome_exc).lower()
        chrome_missing = (
            "distribution 'chrome' is not found" in message
            or 'distribution "chrome" is not found' in message
            or "executable doesn't exist" in message
            or "chrome" in message and "not found" in message
        )
        if not chrome_missing:
            raise

        logger.warning(
            "%s Google Chrome não encontrado (%s). Tentando Chromium headless gerenciado pelo Playwright. ",
            progress_prefix, chrome_exc,
        )
        try:
            browser = playwright.chromium.launch(headless=True)
            logger.info(
                "%s NAVEGADOR: Chromium do Playwright iniciado em modo headless (fallback).",
                progress_prefix,
            )
            return browser, "Chromium do Playwright"
        except Exception as chromium_exc:
            raise RuntimeError(
                "Google Chrome não está instalado/disponível e o Chromium do Playwright também não foi encontrado. "
                "Instale um navegador com `python -m playwright install chromium` (recomendado) ou "
                "`python -m playwright install chrome` para usar o Google Chrome. "
                f"Erro Chrome: {chrome_exc}; erro Chromium: {chromium_exc}"
            ) from chromium_exc


def image_url_from(node, page_url):
    if not node:
        return None
    # Prefer src; lazy-loaded attributes are fallbacks if src is empty or a placeholder.
    candidates = [node.get("src"), node.get(
        "data-src"), node.get("data-lazy-src")]
    for candidate in candidates:
        if candidate and not candidate.startswith("data:"):
            return urljoin(page_url, candidate)
    srcset = node.get("srcset") or node.get("data-srcset")
    if srcset:
        candidate = srcset.split(",")[-1].strip().split()[0]
        if candidate and not candidate.startswith("data:"):
            return urljoin(page_url, candidate)
    return None


def download_image_with_retry(image_url, images_dir, product_id, logger, *, max_retries=3, base_delay=1.0, timeout=30):
    """Download and validate an image, retrying failures with exponential backoff.

    max_retries counts retries after the initial attempt (up to 4 attempts total).
    Delays are 1s, 2s and 4s by default. The image is written atomically only
    after a successful response and validation.
    """
    for attempt in range(max_retries + 1):
        try:
            logger.info(
                "[PRODUTO %s] DOWNLOAD IMAGEM: tentativa %d/%d: %s",
                product_id, attempt + 1, max_retries + 1, image_url,
            )
            response = requests.get(
                image_url, headers=HEADERS, timeout=timeout)
            response.raise_for_status()
            content_type = response.headers.get(
                "content-type", "").split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                raise ValueError(
                    f"Resposta da imagem não é image/* (Content-Type={content_type or 'ausente'})"
                )
            if not response.content:
                raise ValueError("Resposta da imagem está vazia")

            extension = {
                "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
                "image/webp": ".webp", "image/avif": ".avif", "image/gif": ".gif",
            }.get(content_type)
            if not extension:
                path_ext = Path(urljoin(
                    "https://placeholder.invalid/", image_url).split("?", 1)[0]).suffix.lower()
                extension = path_ext if path_ext in {
                    ".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"} else ".img"

            destination = images_dir / f"{product_id}{extension}"
            temporary_destination = destination.with_suffix(
                destination.suffix + ".part")
            try:
                temporary_destination.write_bytes(response.content)
                temporary_destination.replace(destination)
            finally:
                if temporary_destination.exists():
                    temporary_destination.unlink()

            logger.info(
                "[PRODUTO %s] DOWNLOAD IMAGEM concluído na tentativa %d/%d: %s (%d bytes)",
                product_id, attempt + 1, max_retries +
                1, destination.name, len(response.content),
            )
            return destination, len(response.content)
        except Exception as exc:
            if attempt >= max_retries:
                logger.error(
                    "[PRODUTO %s] DOWNLOAD IMAGEM falhou após %d tentativa(s) total(is): %s: %s",
                    product_id, attempt + 1, type(exc).__name__, exc,
                )
                raise
            delay = base_delay * (2 ** attempt)
            logger.warning(
                "[PRODUTO %s] Erro no download da imagem na tentativa %d/%d: %s: %s. "
                "Nova tentativa em %.1f segundo(s).",
                product_id, attempt + 1, max_retries +
                1, type(exc).__name__, exc, delay,
            )
            time.sleep(delay)


def load_product_urls(list_path, logger):
    """Read the sole product inventory source: lista-links-produtos.txt.

    Blank lines and comment lines (#...) are ignored. URLs are deduplicated
    while preserving their original order.
    """
    if not list_path.is_file():
        raise FileNotFoundError(
            f"Arquivo de inventário não encontrado: {list_path}. "
            "Crie lista-links-produtos.txt com uma URL de produto por linha."
        )

    urls = []
    seen = set()
    for line_number, raw_line in enumerate(list_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        candidate = raw_line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        parsed = urlparse(candidate)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            logger.warning(
                "INVENTÁRIO linha %d ignorada: URL inválida: %r", line_number, candidate)
            continue
        if candidate in seen:
            logger.warning(
                "INVENTÁRIO linha %d duplicada; ignorando URL: %s", line_number, candidate)
            continue
        seen.add(candidate)
        urls.append(candidate)

    if not urls:
        raise ValueError(f"Nenhuma URL válida encontrada em {list_path}")
    return urls


def product_identity_from_url(url):
    """Derive the output filename and product ID from a product URL slug."""
    path_parts = [part for part in urlparse(url).path.split("/") if part]
    if not path_parts:
        raise ValueError(f"URL sem slug de produto: {url}")
    slug = path_parts[-1]
    product_id = slug.split("-", 1)[0].strip()
    if not product_id:
        raise ValueError(
            f"Não foi possível derivar o ID do produto da URL: {url}")
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", product_id)
    return safe_id, slug


UNAVAILABLE_PATTERNS = [
    r"produto\s+fora\s+de\s+estoque",
    r"produto\s+n[ãa]o\s+encontrado",
    r"este\s+link\s+n[ãa]o\s+est[áa]\s+dispon[íi]vel",
    r"produto\s+indispon[íi]vel",
    r"item\s+indispon[íi]vel",
    r"esgotado",
    r"n[ãa]o\s+est[áa]\s+mais\s+dispon[íi]vel",
]


def detect_unavailable(page_text: str) -> str | None:
    normalized = " ".join((page_text or "").lower().split())
    for pattern in UNAVAILABLE_PATTERNS:
        if re.search(pattern, normalized):
            return pattern
    return None


def load_definitions(definitions_path: Path) -> dict:
    if not definitions_path.is_file():
        return {}
    data = yaml.safe_load(definitions_path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def save_definitions(definitions_path: Path, definitions: dict) -> None:
    definitions_path.write_text(
        yaml.safe_dump(definitions, allow_unicode=True,
                       sort_keys=False, width=120),
        encoding="utf-8",
    )


def product_mapping(definitions: dict) -> dict[str, tuple[str, str | None]]:
    catalog = definitions.get("catalog", {}) if isinstance(definitions, dict) else {}
    mapping: dict[str, tuple[str, str | None]] = {}
    for category, ids in (catalog.get("category_ids") or {}).items():
        if isinstance(ids, list):
            for pid in ids:
                mapping[str(pid)] = (str(category), None)
    for subgroup, ids in (catalog.get("beverage_groups") or {}).items():
        if isinstance(ids, list):
            for pid in ids:
                mapping[str(pid)] = ("Bebidas", str(subgroup))
    for subgroup, ids in (catalog.get("wine_groups") or {}).items():
        if isinstance(ids, list):
            for pid in ids:
                mapping[str(pid)] = (
                    "Vinhos", None if subgroup == "Vinhos" else str(subgroup))
    return mapping


def remove_product_from_definitions(definitions: dict, product_id: str) -> bool:
    catalog = definitions.get("catalog")
    if not isinstance(catalog, dict):
        return False
    removed = False
    for key in ("category_ids", "beverage_groups", "wine_groups"):
        groups = catalog.get(key)
        if not isinstance(groups, dict):
            continue
        for group_name, ids in groups.items():
            if isinstance(ids, list) and product_id in ids:
                groups[group_name] = [pid for pid in ids if pid != product_id]
                removed = True
    return removed


def add_product_to_definitions(definitions: dict, product_id: str, category: str, subgroup: str | None) -> bool:
    catalog = definitions.get("catalog")
    if not isinstance(catalog, dict):
        return False
    remove_product_from_definitions(definitions, product_id)
    if category == "Bebidas":
        groups = catalog.setdefault("beverage_groups", {})
        target = subgroup or "Refrigerantes"
    elif category == "Vinhos":
        groups = catalog.setdefault("wine_groups", {})
        target = subgroup or "Vinhos"
    else:
        groups = catalog.setdefault("category_ids", {})
        target = category
    if not isinstance(groups, dict):
        return False
    ids = groups.setdefault(target, [])
    if not isinstance(ids, list):
        return False
    if product_id not in ids:
        ids.append(product_id)
    return True


def infer_category(product: dict) -> tuple[str, str | None, str]:
    text = f"{product.get('titulo') or ''} {product.get('descricao') or ''}".lower()
    normalized = " ".join(text.split())

    def has(*patterns):
        return any(re.search(p, normalized) for p in patterns)

    if has(r"\btaxa\b.*\brolha\b", r"\brolha\b"):
        return "Vinhos", "Serviço", "palavra-chave: rolha/serviço"
    if has(r"\bespumante\b", r"\bgaribaldi moscato\b", r"\bbrut\b", r"\bdemi sec\b", r"\bprosecco\b"):
        return "Espumantes", None, "palavra-chave: espumante"
    if has(r"\bta[cç]a\b"):
        return "Vinhos", "Taças", "palavra-chave: vinho servido em taça"
    if has(r"\bros[eé]\b"):
        return "Vinhos", "Rosés", "palavra-chave: rosé"
    if has(r"\bbranco\b", r"\bchardonnay\b", r"\bsauvignon blanc\b", r"\bloureiro\b", r"\bazal\b"):
        return "Vinhos", "Brancos", "palavra-chave: vinho branco/uva"
    if has(
        r"\btinto\b", r"\bcarm[eé]n[eè]re\b", r"\bmalbec\b", r"\bpinot noir\b",
        r"\bmerlot\b", r"\bsangiovese\b", r"\bprimitivo\b", r"\bmontepulciano\b",
        r"\bcabernet sauvignon\b",
    ):
        return "Vinhos", "Tintos", "palavra-chave: vinho tinto/uva"
    if has(r"\bvinho\b", r"\bpinot\b", r"\bmoscat(?:o|el)\b"):
        return "Vinhos", "Outros", "palavra-chave: vinho sem tipo explícito"
    if has(r"\bcerveja\b", r"\blong neck\b", r"\bheineken\b", r"\bstella\b", r"\bbudweiser\b", r"\bchopp\b"):
        return "Bebidas", "Cervejas", "palavra-chave: cerveja/long neck"
    if has(r"\b[áa]gua\b", r"\bcom g[áa]s\b", r"\bsem g[áa]s\b"):
        return "Bebidas", "Água", "palavra-chave: água"
    if has(r"\bsuco\b", r"\bdel valle\b", r"\bintegral\b", r"\blimoneto\b", r"\bshot\b"):
        return "Bebidas", "Sucos", "palavra-chave: suco/shot"
    if has(r"\brefrigerante\b", r"\bcoca\b", r"\bguaran[áa]\b", r"\bsprite\b", r"\bfanta\b", r"\bh2o\b", r"\bt[ôo]nica\b"):
        return "Bebidas", "Refrigerantes", "palavra-chave: refrigerante"
    if has(r"\bsobremesa\b", r"\bbrownie\b", r"\bpetit g[âa]teau\b", r"\bsorvete\b", r"\bsemifreddo\b", r"\bmousse\b", r"\bpudim\b", r"\bcheesecake\b"):
        return "Sobremesas", None, "palavra-chave: sobremesa"
    if has(r"\bentrada\b", r"\btil[áa]pia crocante\b", r"\bbruschetta\b", r"\bcesta\b", r"\bp[ãa]o\b", r"\bpalit", r"\bbolinho\b", r"\bpor[çc][ãa]o\b"):
        return "Entradas", None, "palavra-chave: entrada/porção"
    return "Pratos", None, "fallback: prato (revisar manualmente)"


def remove_url_from_inventory(list_path: Path, url_to_remove: str) -> bool:
    if not list_path.is_file():
        return False
    lines = list_path.read_text(encoding="utf-8-sig").splitlines()
    kept = []
    removed = False
    for line in lines:
        if line.strip() == url_to_remove:
            removed = True
            continue
        kept.append(line)
    if removed:
        list_path.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")
    return removed


def write_extraction_report(report_dir: Path, report: dict) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    json_path = report_dir / f"extraction-report-{timestamp}.json"
    md_path = report_dir / f"extraction-report-{timestamp}.md"
    html_path = report_dir / f"extraction-report-{timestamp}.html"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    sync = report.get("inventory_sync") or {}
    lines = [
        f"# Relatório de Extração - Doce Cozinha",
        "",
        f"- Gerado em: {report['generated_at']}",
        f"- Inventário: {report['inventory_file']}",
        f"- Sincronização loja: {'ok' if sync.get('ok') else 'falhou/não executada'} (Todos selecionado={sync.get('selected_todos')})",
        f"- URLs encontradas na loja: {sync.get('store_urls_count', 0)}",
        f"- URLs adicionadas ao inventário: {len(sync.get('added_urls', []))}",
        f"- URLs removidas do inventário na sincronização: {len(sync.get('removed_urls', []))}",
        f"- Backup do inventário: {sync.get('backup_file') or 'não necessário'}",
        f"- Total no inventário (início): {report['total_inventory_initial']}",
        f"- Total no inventário (final): {report['total_inventory_final']}",
        f"- Extraídos/confirmados: {report['extracted_confirmed']}",
        f"- Ignorados (já confirmados): {report['skipped_confirmed']}",
        f"- Sem estoque/indisponíveis removidos: {report['out_of_stock_removed_count']}",
        f"- Com erros/parciais: {report['products_with_errors']}",
        f"- Sem categoria reclassificados: {report['reclassified_count']}",
        "",
        "## Sincronização do inventário com a loja",
    ]
    if sync.get("error"):
        lines.append(f"- Erro: {sync['error']}")
    if sync.get("added_urls"):
        lines.append("- URLs adicionadas:")
        for u in sync["added_urls"]:
            lines.append(f"  - {u}")
    if sync.get("removed_urls"):
        lines.append("- URLs removidas na sincronização:")
        for u in sync["removed_urls"]:
            lines.append(f"  - {u}")
    if not sync.get("added_urls") and not sync.get("removed_urls") and not sync.get("error"):
        lines.append("- Sem diferenças entre loja e inventário local.")
    lines += ["", "## Produtos sem estoque/indisponíveis (removidos do inventário)"]
    removed = report.get("out_of_stock_removed", [])
    if removed:
        for item in removed:
            lines.append(f"- `{item['id']}` - {item.get('titulo') or '(sem título)'} - {item['url']} - {item['reason']}")
    else:
        lines.append("- Nenhum.")

    lines += ["", "## Produtos extraídos/confirmados"]
    for item in report.get("extracted_products", []):
        lines.append(f"- `{item['id']}` - {item.get('titulo') or '(sem título)'} ({item.get('categoria_mapeada') or 'sem categoria'}) - {item.get('status_extracao')}")

    lines += ["", "## Produtos sem categoria estabelecida/reclassificados"]
    reclassified = report.get("reclassified_products", [])
    if reclassified:
        for item in reclassified:
            lines.append(f"- `{item['id']}` - {item.get('titulo') or '(sem título)'} => {item['categoria']} / {item.get('subgrupo') or '-'} ({item['motivo']})")
    else:
        lines.append("- Nenhum.")

    lines += ["", "## Status na base de arquivos"]
    for item in report.get("file_base_status", []):
        lines.append(f"- `{item['id']}`: status={item.get('status_extracao')} yaml={item.get('yaml_exists')} imagem={item.get('image_exists')} categoria_mapeada={item.get('categoria_mapeada') or '-'}")

    lines += ["", "## Categorias encontradas"]
    for cat, count in report.get("categories_found", {}).items():
        lines.append(f"- {cat}: {count}")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def escape(value) -> str:
        return html.escape(str(value), quote=True)

    def display_value(value) -> str:
        if value is None:
            return '<span class="muted">Não informado</span>'
        if isinstance(value, (dict, list)):
            rendered = json.dumps(value, ensure_ascii=False, indent=2, default=str)
            return f"<pre>{escape(rendered)}</pre>"
        if isinstance(value, bool):
            return "Sim" if value else "Não"
        return escape(value)

    def list_items(items, empty_message: str) -> str:
        if not items:
            return f'<p class="muted">{escape(empty_message)}</p>'
        return "<ul>" + "".join(f"<li>{display_value(item)}</li>" for item in items) + "</ul>"

    def report_table(items, columns) -> str:
        if not items:
            return '<p class="muted">Nenhum registro.</p>'
        header = "".join(f"<th scope=\"col\">{escape(label)}</th>" for _, label in columns)
        rows = []
        for item in items:
            cells = "".join(f"<td>{display_value(item.get(key))}</td>" for key, _ in columns)
            rows.append(f"<tr>{cells}</tr>")
        return f'<div class="table-wrap"><table><thead><tr>{header}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'

    products = report.get("extracted_products", [])
    categories = report.get("categories_found", {})
    category_options = sorted({
        str(item.get("categoria_mapeada") or "Sem categoria")
        for item in products
    })
    status_options = sorted({
        str(item.get("status_extracao") or "Sem status")
        for item in products
    })
    filter_options = "".join(
        f'<option value="{escape(category)}">{escape(category)}</option>'
        for category in category_options
    )
    status_filter_options = "".join(
        f'<option value="{escape(status)}">{escape(status)}</option>'
        for status in status_options
    )
    product_cards = []
    for item in products:
        details = item.get("product_data") or {}
        product_id = item.get("id") or "?"
        title = item.get("titulo") or details.get("titulo") or "(sem título)"
        category = item.get("categoria_mapeada") or "Sem categoria"
        subgroup = (
            details.get("subcategoria")
            if "subcategoria" in details else item.get("subgrupo_mapeado")
        )
        status = item.get("status_extracao") or "Sem status"
        url = item.get("url") or details.get("url")
        image_file = str(details.get("imagem_arquivo") or item.get("imagem_arquivo") or "").replace("\\", "/")
        image_src = ""
        if image_file.startswith("input/products/images/") and ".." not in Path(image_file).parts:
            image_src = "../../" + image_file
        image_html = (
            f'<img class="product-image" src="{escape(image_src)}" alt="" loading="lazy">'
            if image_src else '<div class="product-image image-placeholder" aria-hidden="true">DC</div>'
        )
        search_text = " ".join(str(value) for value in (
            product_id, title, category, subgroup or "", status, url or "",
            details.get("descricao") or "", details.get("preco_texto_fonte") or "",
        ))
        description_html = (
            f'<p class="product-description">{escape(details.get("descricao"))}</p>'
            if details.get("descricao") else ""
        )
        price = details.get("preco_texto_fonte") or details.get("preco_brl") or "Preço não informado"
        detail_rows = "".join(
            f'<div class="detail-row"><dt>{escape(key)}</dt><dd>{display_value(value)}</dd></div>'
            for key, value in details.items()
        ) or '<p class="muted">Este item não possui detalhes do YAML no relatório.</p>'
        safe_url = escape(url) if isinstance(url, str) and url.startswith(("https://", "http://")) else ""
        url_link = (
            f'<a class="source-link" href="{safe_url}" target="_blank" rel="noopener noreferrer">Abrir página da loja ↗</a>'
            if safe_url else '<span class="muted">URL não informada ou inválida</span>'
        )
        product_cards.append(
            f'<article class="product-card" data-product-card data-category="{escape(category)}" '
            f'data-status="{escape(status)}" data-search="{escape(search_text.lower())}">'
            f'<div class="product-main">{image_html}<div class="product-heading">'
            f'<div class="product-kicker">{escape(product_id)} <span class="status-pill">{escape(status)}</span></div>'
            f'<h3>{escape(title)}</h3><p class="classification">{escape(category)}'
            f'{f" · {escape(subgroup)}" if subgroup else ""}</p>'
            f'{description_html}<p class="product-price">{escape(price)}</p>'
            f'{url_link}</div></div><details class="product-details"><summary>Ver todos os campos do produto</summary>'
            f'<dl>{detail_rows}</dl></details></article>'
        )

    category_rows = []
    category_total = sum(categories.values())
    for category, count in sorted(categories.items()):
        percentage = (count / category_total * 100) if category_total else 0
        category_rows.append(
            f'<div class="category-row"><div><strong>{escape(category)}</strong><span>{count} produto(s)</span></div>'
            f'<div class="bar-track"><span style="width:{percentage:.1f}%"></span></div></div>'
        )
    sync_error = sync.get("error")
    sync_state = "Sincronizada" if sync.get("ok") else ("Não executada" if not sync.get("attempted") else "Com falhas")
    generated_at = report.get("generated_at", "Data não informada")
    sync_details = [
        ("Status", sync_state),
        ("URL da loja", sync.get("store_url")),
        ("Tentativa realizada", sync.get("attempted")),
        ("Categoria Todos selecionada", sync.get("selected_todos")),
        ("URLs encontradas na loja", sync.get("store_urls_count", 0)),
        ("URLs no inventário antes", sync.get("existing_urls_count")),
        ("URLs no inventário depois", sync.get("final_urls_count")),
        ("Inventário alterado", sync.get("changed")),
        ("Arquivo de inventário", sync.get("inventory_file") or report.get("inventory_file")),
        ("Backup criado", sync.get("backup_file") or "Não necessário"),
        ("Erro de sincronização", sync_error),
    ]
    sync_rows = "".join(
        f'<div class="detail-row"><dt>{escape(label)}</dt><dd>{display_value(value)}</dd></div>'
        for label, value in sync_details if value is not None
    )
    product_count = len(products)
    html_document = f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>Relatório de extração · Doce Cozinha</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root{{--ink:#1f2923;--muted:#66736b;--cream:#f6f5ef;--paper:#fff;--line:#e4e8e1;--green:#285b43;--mint:#e7f2e9;--gold:#bd8e42;}}
    *{{box-sizing:border-box}} body{{margin:0;background:var(--cream);color:var(--ink);font:15px/1.55 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}}
    a{{color:var(--green)}} .container{{width:min(1180px,calc(100% - 32px));margin:0 auto}}
    .hero{{background:radial-gradient(ellipse at 85% 15%,#4a765d 0,transparent 38%),linear-gradient(125deg,#183a2a,#285b43);color:#fff;padding:42px 0 34px}}
    .eyebrow{{font-size:.76rem;letter-spacing:.14em;text-transform:uppercase;opacity:.78;font-weight:700}} h1{{font-size:clamp(2rem,4vw,3.2rem);line-height:1.05;margin:.55rem 0;font-weight:750;letter-spacing:-.04em}}
    .hero-subtitle{{color:#e2eee5;margin:.65rem 0 0}} .hero-meta{{margin-top:22px;display:flex;flex-wrap:wrap;gap:8px}}
    .meta-chip,.status-pill{{border:1px solid #ffffff3b;background:#ffffff16;padding:5px 10px;border-radius:999px;font-size:.78rem}}
    main{{padding:28px 0 56px}} .section{{margin:26px 0}} .section-head{{display:flex;justify-content:space-between;align-items:end;gap:14px;margin-bottom:12px}}
    h2{{font-size:1.3rem;letter-spacing:-.02em;margin:0;font-weight:750}} h3{{font-size:1.04rem;line-height:1.3;margin:3px 0 6px;font-weight:700;overflow-wrap:anywhere}}
    .muted{{color:var(--muted)}} .metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:12px}}
    .metric,.panel,.product-card{{background:var(--paper);border:1px solid var(--line);border-radius:16px;box-shadow:0 6px 22px #263b2b08}}
    .metric{{padding:17px}} .metric-label{{color:var(--muted);font-size:.8rem}} .metric-value{{font-size:1.75rem;font-weight:760;letter-spacing:-.04em;margin-top:3px}}
    .panel{{padding:18px}} .two-col{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}
    .detail-row{{display:grid;grid-template-columns:minmax(140px, .7fr) minmax(0,1.3fr);gap:12px;padding:9px 0;border-bottom:1px solid var(--line)}}
    .detail-row:last-child{{border-bottom:0}} dt{{font-weight:650;color:#445249;overflow-wrap:anywhere}} dd{{margin:0;min-width:0;overflow-wrap:anywhere}}
    pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7f4;padding:10px;border-radius:8px;font-size:.78rem;margin:0}}
    .toolbar{{display:flex;flex-wrap:wrap;gap:9px;margin:12px 0}} input,select,button{{font:inherit;border:1px solid #d5ddd5;border-radius:10px;background:#fff;padding:9px 12px;color:var(--ink)}}
    input{{flex:1;min-width:220px}} button{{cursor:pointer;font-weight:650}} button:hover{{background:var(--mint)}}
    .product-list{{display:grid;gap:11px}} .product-card{{overflow:hidden}} .product-main{{padding:16px;display:flex;gap:14px;align-items:flex-start}}
    .product-image{{width:78px;height:78px;object-fit:cover;background:#eef2ed;border-radius:12px;flex:none}} .image-placeholder{{display:grid;place-items:center;color:var(--green);font-weight:800}}
    .product-heading{{min-width:0;flex:1}} .product-kicker{{font-size:.8rem;color:var(--muted);font-weight:650;display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
    .status-pill{{border-color:#d7e8d9;background:var(--mint);color:#285b43;font-weight:650;padding:2px 8px}} .classification{{margin:0;color:var(--green);font-weight:650;font-size:.88rem}}
    .product-description{{margin:8px 0 0;color:#58665d}} .product-price{{font-weight:750;margin:8px 0 0}} .source-link{{display:inline-block;margin-top:6px;font-size:.84rem;font-weight:650;text-decoration:none}}
    .product-details{{border-top:1px solid var(--line);padding:0 16px}} summary{{cursor:pointer;font-weight:650;color:var(--green);padding:11px 0}} .product-details dl{{margin:0 0 14px}}
    .category-row{{margin:15px 0}} .category-row>div:first-child{{display:flex;justify-content:space-between;gap:12px;font-size:.9rem}} .bar-track{{height:8px;background:#edf0eb;border-radius:99px;margin-top:6px;overflow:hidden}}
    .bar-track span{{display:block;height:100%;background:linear-gradient(90deg,#285b43,#8bb18f);border-radius:99px}}
    .table-wrap{{overflow-x:auto;background:var(--paper);border:1px solid var(--line);border-radius:14px}} table{{width:100%;border-collapse:collapse;min-width:650px}}
    th,td{{padding:11px 13px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);overflow-wrap:anywhere}} th{{font-size:.78rem;text-transform:uppercase;letter-spacing:.05em;color:#526159;background:#f6f8f5}}
    tbody tr:last-child td{{border-bottom:0}} ul{{padding-left:22px;margin:8px 0}} li{{padding:3px 0;overflow-wrap:anywhere}}
    .actions{{display:flex;gap:8px;flex-wrap:wrap}} .empty{{padding:24px;text-align:center;background:#fff;border:1px dashed #cbd6cc;border-radius:14px;color:var(--muted)}}
    .sr-only{{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}}
    footer{{color:var(--muted);font-size:.82rem;padding:16px 0 0;border-top:1px solid var(--line)}} .hidden{{display:none!important}}
    @media(max-width:720px){{.two-col{{grid-template-columns:1fr}}.detail-row{{grid-template-columns:1fr;gap:3px}}.hero{{padding:32px 0 26px}}.product-image{{width:60px;height:60px}}}}
    @media print{{body{{background:#fff}}.hero{{background:#285b43!important;print-color-adjust:exact}}.toolbar,.actions{{display:none!important}}.product-card,.panel,.metric{{box-shadow:none;break-inside:avoid}}.product-details{{display:block}}.product-details summary{{display:none}}}}
  </style>
</head>
<body>
  <header class="hero"><div class="container mx-auto">
    <div class="eyebrow">Doce Cozinha · Operações de catálogo</div>
    <h1>Relatório de extração</h1>
    <p class="hero-subtitle">Visão detalhada da sincronização, dos produtos processados e do estado dos arquivos locais.</p>
    <div class="hero-meta"><span class="meta-chip">Gerado: {escape(generated_at)}</span><span class="meta-chip">Inventário: {escape(report.get("inventory_file", "—"))}</span><span class="meta-chip">{product_count} item(ns) no relatório</span></div>
  </div></header>
  <main class="container mx-auto">
    <section class="section" aria-label="Resumo">
      <div class="metrics">
        <div class="metric transition-shadow hover:shadow-lg"><div class="metric-label">Inventário inicial → final</div><div class="metric-value">{report.get("total_inventory_initial", 0)} → {report.get("total_inventory_final", 0)}</div></div>
        <div class="metric"><div class="metric-label">Extraídos / confirmados</div><div class="metric-value">{report.get("extracted_confirmed", 0)}</div></div>
        <div class="metric"><div class="metric-label">Ignorados já confirmados</div><div class="metric-value">{report.get("skipped_confirmed", 0)}</div></div>
        <div class="metric"><div class="metric-label">Erros / produtos parciais</div><div class="metric-value">{report.get("total_errors", 0)} / {report.get("products_with_errors", 0)}</div></div>
        <div class="metric"><div class="metric-label">Removidos por indisponibilidade</div><div class="metric-value">{report.get("out_of_stock_removed_count", 0)}</div></div>
        <div class="metric"><div class="metric-label">Reclassificados</div><div class="metric-value">{report.get("reclassified_count", 0)}</div></div>
      </div>
    </section>
    <section class="section"><div class="section-head"><h2>Sincronização do inventário</h2><span class="status-pill">{escape(sync_state)}</span></div>
      <div class="two-col"><div class="panel"><dl>{sync_rows}</dl></div><div class="panel">
        <h3>URLs adicionadas</h3>{list_items(sync.get("added_urls", []), "Nenhuma URL adicionada.")}
        <h3>URLs removidas na sincronização</h3>{list_items(sync.get("removed_urls", []), "Nenhuma URL removida.")}
      </div></div>
    </section>
    <section class="section"><div class="section-head"><h2>Produtos extraídos e confirmados</h2><span id="visible-count" class="muted">{product_count} produto(s)</span></div>
      <div class="toolbar" role="search">
        <label class="sr-only" for="search">Buscar produtos</label><input id="search" type="search" placeholder="Buscar por nome, ID, categoria, preço ou URL…" autocomplete="off">
        <label class="sr-only" for="category-filter">Filtrar por categoria</label><select id="category-filter"><option value="">Todas as categorias</option>{filter_options}</select>
        <label class="sr-only" for="status-filter">Filtrar por status</label><select id="status-filter"><option value="">Todos os status</option>{status_filter_options}</select>
        <button class="transition-colors hover:bg-emerald-50 focus:ring-2 focus:ring-emerald-700" id="expand-all" type="button">Expandir detalhes</button><button class="transition-colors hover:bg-emerald-50 focus:ring-2 focus:ring-emerald-700" id="collapse-all" type="button">Recolher detalhes</button>
      </div>
      <div id="product-list" class="product-list">{"".join(product_cards) if product_cards else '<div class="empty">Nenhum produto no relatório.</div>'}</div>
      <div id="no-results" class="empty hidden">Nenhum produto corresponde aos filtros.</div>
    </section>
    <section class="section"><div class="two-col">
      <div><div class="section-head"><h2>Distribuição por categoria</h2></div><div class="panel">{"".join(category_rows) if category_rows else '<p class="muted">Sem categorias registradas.</p>'}</div></div>
      <div><div class="section-head"><h2>Produtos reclassificados</h2></div>{report_table(report.get("reclassified_products", []), [("id", "ID"), ("titulo", "Produto"), ("categoria", "Categoria"), ("subgrupo", "Subcategoria"), ("motivo", "Motivo")])}</div>
    </div></section>
    <section class="section"><div class="section-head"><h2>Indisponíveis removidos</h2></div>
      {report_table(report.get("out_of_stock_removed", []), [("id", "ID"), ("titulo", "Produto"), ("url", "URL"), ("reason", "Evidência / motivo")])}
    </section>
    <section class="section"><div class="section-head"><h2>Estado da base de arquivos</h2><span class="muted">{len(report.get("file_base_status", []))} registro(s)</span></div>
      {report_table(report.get("file_base_status", []), [("id", "ID"), ("titulo", "Produto"), ("status_extracao", "Status"), ("yaml_exists", "YAML"), ("image_exists", "Imagem"), ("categoria_mapeada", "Categoria")])}
    </section>
    <section class="section"><div class="section-head"><h2>Arquivos do relatório</h2></div>
      <div class="panel actions"><a class="source-link" href="{escape(json_path.name)}" download>Baixar dados completos (JSON)</a><a class="source-link" href="{escape(md_path.name)}">Abrir versão Markdown</a><button class="transition-colors hover:bg-emerald-50" type="button" onclick="window.print()">Imprimir / salvar PDF</button></div>
    </section>
    <footer>Relatório gerado automaticamente pelo fluxo de extração da Doce Cozinha. O status de extração não substitui a revisão independente da loja.</footer>
  </main>
  <script>
    const searchInput = document.getElementById("search");
    const categoryFilter = document.getElementById("category-filter");
    const statusFilter = document.getElementById("status-filter");
    const productCards = Array.from(document.querySelectorAll("[data-product-card]"));
    const visibleCount = document.getElementById("visible-count");
    const noResults = document.getElementById("no-results");
    function applyFilters() {{
      const query = searchInput.value.trim().toLocaleLowerCase("pt-BR");
      const category = categoryFilter.value;
      const status = statusFilter.value;
      let visible = 0;
      for (const card of productCards) {{
        const matches = (!query || card.dataset.search.includes(query))
          && (!category || card.dataset.category === category)
          && (!status || card.dataset.status === status);
        card.classList.toggle("hidden", !matches);
        if (matches) visible += 1;
      }}
      visibleCount.textContent = `${{visible}} de ${{productCards.length}} produto(s)`;
      noResults.classList.toggle("hidden", visible !== 0);
    }}
    searchInput.addEventListener("input", applyFilters);
    categoryFilter.addEventListener("change", applyFilters);
    statusFilter.addEventListener("change", applyFilters);
    document.getElementById("expand-all").addEventListener("click", () => productCards.forEach(card => {{ if (!card.classList.contains("hidden")) card.querySelector("details").open = true; }}));
    document.getElementById("collapse-all").addEventListener("click", () => productCards.forEach(card => card.querySelector("details").open = false));
  </script>
</body>
</html>
"""
    html_path.write_text(html_document, encoding="utf-8")
    return html_path


def _is_store_product_url(url: str, store_url: str) -> bool:
    parsed = urlparse(url)
    store_parsed = urlparse(store_url)
    if parsed.netloc != store_parsed.netloc:
        return False
    store_path = store_parsed.path.rstrip("/")
    path = parsed.path.rstrip("/")
    if not path.startswith(store_path + "/"):
        return False
    slug = path[len(store_path) + 1:].strip("/")
    if not slug or "/" in slug:
        return False
    # Product slugs in this store have id-prefix like abc1234-name
    return bool(re.match(r"^[A-Za-z0-9]+-", slug))


def crawl_store_product_urls(store_url: str, logger: logging.Logger) -> dict:
    """Open the store, select 'Todos', and collect all product URLs."""
    result = {
        "store_url": store_url,
        "ok": False,
        "selected_todos": False,
        "urls": [],
        "error": None,
    }
    logger.info("INVENTÁRIO LOJA: abrindo %s para recuperar URLs de produtos...", store_url)
    try:
        with sync_playwright() as playwright:
            browser, browser_name = launch_headless_browser(playwright, logger, "[LOJA]")
            page = browser.new_page(user_agent=HEADERS["User-Agent"], locale="pt-BR")
            try:
                response = goto_with_connection_reset_retry(
                    page, store_url, logger, "LOJA", max_retries=3, base_delay=1.0, timeout=60000,
                )
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"Loja retornou HTTP {response.status}")
                try:
                    page.wait_for_load_state("networkidle", timeout=30000)
                except PlaywrightTimeoutError:
                    logger.warning("[LOJA] networkidle timeout; prosseguindo.")
                page.wait_for_timeout(1000)

                # Try to select "Todos" category/filter
                todos_selectors = [
                    "button:has-text('Todos')",
                    "a:has-text('Todos')",
                    "[role='tab']:has-text('Todos')",
                    "[role='button']:has-text('Todos')",
                ]
                for sel in todos_selectors:
                    try:
                        loc = page.locator(sel)
                        count = loc.count()
                        for i in range(count):
                            candidate = loc.nth(i)
                            txt = (candidate.inner_text() or "").strip().lower()
                            if txt == "todos" or txt.startswith("todos"):
                                candidate.click(timeout=5000)
                                result["selected_todos"] = True
                                logger.info("[LOJA] Categoria 'Todos' selecionada via seletor: %s", sel)
                                try:
                                    page.wait_for_load_state("networkidle", timeout=15000)
                                except PlaywrightTimeoutError:
                                    pass
                                page.wait_for_timeout(1000)
                                break
                        if result["selected_todos"]:
                            break
                    except Exception as exc:
                        logger.warning("[LOJA] Falha ao tentar seletor %s: %s", sel, exc)
                if not result["selected_todos"]:
                    logger.warning("[LOJA] Não foi possível clicar explicitamente em 'Todos'; tentando coletar produtos visíveis na página.")

                # Scroll to load all products
                seen_count = 0
                stable_rounds = 0
                for _ in range(40):
                    hrefs = page.eval_on_selector_all(
                        "a[href]",
                        "els => els.map(e => e.href)"
                    )
                    current = {h.split("?")[0].rstrip("/") for h in hrefs if _is_store_product_url(h, store_url)}
                    if len(current) == seen_count:
                        stable_rounds += 1
                    else:
                        stable_rounds = 0
                        seen_count = len(current)
                    if stable_rounds >= 3:
                        break
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    page.wait_for_timeout(1200)
                    try:
                        page.wait_for_load_state("networkidle", timeout=5000)
                    except PlaywrightTimeoutError:
                        pass

                hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
                urls = []
                seen = set()
                for h in hrefs:
                    clean = h.split("?")[0].rstrip("/")
                    if not _is_store_product_url(clean, store_url):
                        continue
                    if clean in seen:
                        continue
                    seen.add(clean)
                    urls.append(clean)
                result["urls"] = urls
                result["ok"] = True
                logger.info("[LOJA] URLs de produtos encontradas na loja: %d (Todos selecionado=%s)", len(urls), result["selected_todos"])
            finally:
                browser.close()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        logger.error("[LOJA] Falha ao recuperar URLs da loja: %s", result["error"])
    return result


def sync_inventory_from_store(
    list_path: Path,
    reports_dir: Path,
    store_urls: list[str],
    logger: logging.Logger,
    *,
    definitions_path: Path | None = None,
    products_dir: Path | None = None,
    images_dir: Path | None = None,
) -> dict:
    """Consolidate store URLs into lista-links-produtos.txt, backing up on differences."""
    existing = []
    if list_path.exists():
        existing = [ln.strip() for ln in list_path.read_text(encoding="utf-8-sig").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    existing_set = set(existing)
    store_set = set(store_urls)

    added = [u for u in store_urls if u not in existing_set]
    removed = [u for u in existing if u not in store_set]
    changed = bool(added or removed)

    backup_file = None
    removed_artifacts = []
    if changed:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_file = reports_dir / f"lista-links-produtos.backup-{ts}.txt"
        if list_path.exists():
            shutil.copy2(list_path, backup_file)
            logger.info("INVENTÁRIO: backup criado em %s", backup_file)
        content = "\n".join(store_urls) + ("\n" if store_urls else "")
        list_path.write_text(content, encoding="utf-8")
        logger.info("INVENTÁRIO: consolidado com URLs da loja. Adicionadas=%d Removidas=%d Total=%d", len(added), len(removed), len(store_urls))

        # Clean up local artifacts for URLs removed from store inventory
        if removed and (definitions_path or products_dir or images_dir):
            definitions = load_definitions(definitions_path) if definitions_path else None
            defs_changed = False
            for url in removed:
                try:
                    pid, _ = product_identity_from_url(url)
                except Exception:
                    continue
                item = {"id": pid, "url": url, "yaml_removed": False, "image_removed": False, "definition_removed": False}
                if definitions is not None and remove_product_from_definitions(definitions, pid):
                    defs_changed = True
                    item["definition_removed"] = True
                if products_dir:
                    ypath = products_dir / f"{pid}.yaml"
                    if ypath.exists():
                        ypath.unlink()
                        item["yaml_removed"] = True
                if images_dir:
                    for img in images_dir.glob(f"{pid}.*"):
                        try:
                            img.unlink()
                            item["image_removed"] = True
                        except OSError:
                            pass
                removed_artifacts.append(item)
            if defs_changed and definitions is not None and definitions_path:
                save_definitions(definitions_path, definitions)
            if removed_artifacts:
                logger.info("INVENTÁRIO: artefatos locais limpos para %d URL(s) removidas na sincronização.", len(removed_artifacts))
    else:
        logger.info("INVENTÁRIO: sem diferenças entre loja e %s (%d URLs).", list_path.name, len(existing))

    return {
        "inventory_file": str(list_path.relative_to(ROOT)) if list_path.exists() else str(list_path),
        "store_urls_count": len(store_urls),
        "existing_urls_count": len(existing),
        "added_urls": added,
        "removed_urls": removed,
        "removed_artifacts": removed_artifacts,
        "changed": changed,
        "backup_file": str(backup_file.relative_to(ROOT)) if backup_file else None,
        "final_urls_count": len(store_urls) if changed else len(existing),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Extrai o catálogo da loja ou um único produto pelo ID.")
    parser.add_argument(
        "--product-id",
        help="Reextrai somente este ID e não sincroniza o inventário completo.",
    )
    args = parser.parse_args(argv)
    targeted_product_id = args.product_id.strip().lower() if args.product_id else None

    products_dir = ROOT / "input" / "products"
    images_dir = ROOT / "input" / "products" / "images"
    reports_dir = ROOT / "reports"
    extraction_report_dir = reports_dir / "extraction"
    list_path = ROOT / "lista-links-produtos.txt"
    definitions_path = ROOT / "knowledge-sources" / "definitions.yaml"
    products_dir.mkdir(parents=True, exist_ok=True)
    images_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    extraction_report_dir.mkdir(parents=True, exist_ok=True)

    log_path = reports_dir / "extraction-errors.log"
    # Each run starts a fresh log so errors are easy to diagnose.
    logger = logging.getLogger("doce_cozinha_extractor")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    inventory_sync_report = {
        "attempted": True,
        "ok": False,
        "store_url": STORE_URL,
        "selected_todos": False,
        "store_urls_count": 0,
        "added_urls": [],
        "removed_urls": [],
        "changed": False,
        "backup_file": None,
        "error": None,
    }
    if targeted_product_id:
        inventory_sync_report["attempted"] = False
        inventory_sync_report["error"] = (
            "Modo pontual: crawl e sincronização integral não executados.")
        logger.info(
            "MODO PONTUAL: reextração limitada ao produto %s.",
            targeted_product_id,
        )
    else:
        try:
            crawl = crawl_store_product_urls(STORE_URL, logger)
            inventory_sync_report["ok"] = crawl.get("ok", False)
            inventory_sync_report["selected_todos"] = crawl.get("selected_todos", False)
            inventory_sync_report["store_urls_count"] = len(crawl.get("urls", []))
            inventory_sync_report["error"] = crawl.get("error")
            if crawl.get("ok") and crawl.get("urls"):
                sync = sync_inventory_from_store(
                    list_path, reports_dir, crawl["urls"], logger,
                    definitions_path=definitions_path, products_dir=products_dir, images_dir=images_dir,
                )
                inventory_sync_report.update(sync)
            elif crawl.get("ok") and not crawl.get("urls"):
                inventory_sync_report["ok"] = False
                inventory_sync_report["error"] = "Crawl da loja retornou 0 URLs; inventário local preservado por segurança."
                logger.warning("INVENTÁRIO: %s", inventory_sync_report["error"])
            else:
                logger.warning("INVENTÁRIO: crawl da loja falhou; seguindo com %s existente. Erro: %s", list_path.name, crawl.get("error"))
        except Exception as exc:
            inventory_sync_report["error"] = f"{type(exc).__name__}: {exc}"
            logger.error("INVENTÁRIO: falha inesperada ao sincronizar loja: %s", inventory_sync_report["error"])

    try:
        product_urls = load_product_urls(list_path, logger)
    except Exception as exc:
        logger.error("Não foi possível ler o inventário de produtos %s: %s: %s",
                     list_path, type(exc).__name__, exc)
        raise SystemExit(1)

    definitions = load_definitions(definitions_path)
    category_map = product_mapping(definitions)
    initial_inventory_count = len(product_urls)
    out_of_stock_removed = []
    reclassified_products = []
    extracted_products = []

    # Detect duplicate IDs, since each ID becomes the YAML/image filename.
    identities = []
    ids_seen = {}
    for url in product_urls:
        product_id, slug = product_identity_from_url(url)
        if product_id in ids_seen and ids_seen[product_id] != url:
            logger.error(
                "Inventário inválido: URLs distintas geram o mesmo ID de produto %r: %s e %s",
                product_id, ids_seen[product_id], url,
            )
            raise SystemExit(1)
        ids_seen[product_id] = url
        identities.append((product_id, slug, url))

    if targeted_product_id:
        identities = [
            identity for identity in identities
            if identity[0] == targeted_product_id
        ]
        if not identities:
            logger.error(
                "MODO PONTUAL: produto %s não consta em lista-links-produtos.txt.",
                targeted_product_id,
            )
            raise SystemExit(1)

    source_ids = {product_id for product_id, _, _ in identities}
    stale_yaml_files = [] if targeted_product_id else [
        p for p in products_dir.glob("*.yaml")
        if p.stem not in source_ids
    ]
    if stale_yaml_files:
        logger.warning(
            "Existem %d YAML(s) que não constam em lista-links-produtos.txt; serão ignorados e não serão extraídos: %s",
            len(stale_yaml_files), ", ".join(p.name for p in stale_yaml_files),
        )

    total_errors = 0
    products_with_errors = 0
    extracted_ok = 0
    skipped_successfully = 0
    logger.info(
        "Inventário exclusivo: %s | %d URL(s) válida(s). A extração usará somente este arquivo. Log detalhado: %s",
        list_path.name, len(identities), log_path,
    )

    total_products = len(identities)
    for product_index, (product_id, slug, product_url) in enumerate(identities, start=1):
        product_file = products_dir / f"{product_id}.yaml"
        progress_prefix = f"[{product_index}/{total_products} | {product_index / total_products:.0%}] [PRODUTO {product_id}]"
        if (
            not targeted_product_id
            and has_valid_successful_output(product_file, product_id, product_url)
        ):
            skipped_successfully += 1
            existing = yaml.safe_load(product_file.read_text(encoding="utf-8")) or {}
            mapped = category_map.get(product_id)
            if not mapped and existing.get("titulo"):
                inferred_category, inferred_subgroup, reason = infer_category(existing)
                add_product_to_definitions(definitions, product_id, inferred_category, inferred_subgroup)
                save_definitions(definitions_path, definitions)
                category_map = product_mapping(definitions)
                mapped = category_map.get(product_id)
                reclassified_products.append({
                    "id": product_id,
                    "titulo": existing.get("titulo"),
                    "categoria": inferred_category,
                    "subgrupo": inferred_subgroup,
                    "motivo": reason,
                })
                logger.info("%s CATEGORIA INFERIDA (confirmado): %s / %s (%s)", progress_prefix, inferred_category, inferred_subgroup or "-", reason)
            if mapped and (
                existing.get("categoria") != mapped[0]
                or existing.get("subcategoria") != mapped[1]
            ):
                existing["categoria"] = mapped[0]
                existing["subcategoria"] = mapped[1]
                product_file.write_text(yaml.safe_dump(existing, allow_unicode=True, sort_keys=False), encoding="utf-8")
            extracted_products.append({
                "id": product_id,
                "titulo": existing.get("titulo"),
                "url": existing.get("url"),
                "status_extracao": existing.get("status_extracao"),
                "categoria_mapeada": mapped[0] if mapped else existing.get("categoria"),
                "subgrupo_mapeado": mapped[1] if mapped else None,
                "imagem_arquivo": existing.get("imagem_arquivo"),
                "product_data": existing,
            })
            logger.info(
                "%s IGNORADO: extração confirmada e saída validada.", progress_prefix)
            continue

        # Build each run's input exclusively from the URL inventory. Existing YAML
        # files are outputs only; they never determine which products are extracted.
        product = {
            "id": product_id,
            "slug": slug,
            "url": product_url,
            "titulo": None,
            "descricao": None,
            "preco_brl": None,
            "preco_texto_fonte": None,
            "categoria": None,
            "subcategoria": None,
            "imagem_url": None,
            "imagem_arquivo": None,
        }
        errors = []
        warnings = []
        logger.info("%s INICIANDO; URL: %s", progress_prefix,
                    product_url or "AUSENTE")

        try:
            if not product_url:
                raise ValueError("Campo 'url' ausente ou vazio no YAML")

            # Use Chrome headless so client-side JavaScript can render product details.
            # page.goto(wait_until="load") waits for the browser's load event, meaning
            # the document and its dependent resources have completed the page-load phase.
            # Then wait for networkidle (best effort) and the product-specific selectors.
            try:
                logger.info(
                    "%s CARREGAMENTO 1/4: iniciando navegador headless via Playwright (preferência: Google Chrome)...", progress_prefix)
                with sync_playwright() as playwright:
                    browser, browser_name = launch_headless_browser(
                        playwright, logger, progress_prefix)
                    page = browser.new_page(
                        user_agent=HEADERS["User-Agent"],
                        locale="pt-BR",
                    )
                    response = None
                    try:
                        logger.info(
                            "%s CARREGAMENTO 2/5: navegando para a página do produto e aguardando o evento load...", progress_prefix)
                        response = goto_with_connection_reset_retry(
                            page,
                            product_url,
                            logger,
                            product_id,
                            max_retries=3,
                            base_delay=1.0,
                            timeout=60000,
                        )
                        if response is not None and response.status >= 400:
                            raise RuntimeError(
                                f"Página retornou HTTP {response.status}")
                        logger.info(
                            "%s CARREGAMENTO 3/5: evento load concluído; HTTP=%s; URL final=%s",
                            progress_prefix,
                            response.status if response is not None else "não informado",
                            page.url,
                        )
                        # networkidle is an additional stabilization step, not a substitute
                        # for the required load event. Some sites keep analytics connections
                        # open indefinitely, so a timeout here is logged but does not abort.
                        logger.info(
                            "%s CARREGAMENTO 4/5: aguardando estabilização de rede (networkidle)...", progress_prefix)
                        try:
                            page.wait_for_load_state(
                                "networkidle", timeout=60000)
                            logger.info(
                                "%s Rede estabilizada: estado=networkidle", progress_prefix)
                        except PlaywrightTimeoutError as exc:
                            msg = f"Timeout aguardando networkidle após o evento load: {exc}; prosseguindo para aguardar os seletores do produto."
                            warnings.append(msg)
                            logger.warning("%s %s", progress_prefix, msg)
                    except PlaywrightTimeoutError as exc:
                        # A load-event timeout may mean some resources did not finish.
                        # Try DOM readiness and product selectors, and keep the timeout visible.
                        msg = f"Timeout aguardando o evento load após 60s: {exc}; tentando aguardar DOM e seletores do produto antes de extrair."
                        warnings.append(msg)
                        logger.warning("%s %s", progress_prefix, msg)
                        try:
                            page.wait_for_load_state(
                                "domcontentloaded", timeout=15000)
                        except PlaywrightTimeoutError:
                            logger.warning(
                                "%s Timeout também ao aguardar domcontentloaded; tentando aguardar os seletores.", progress_prefix)

                    title_selector = 'h1[data-testid="product-name-txt"]'
                    price_selector = 'p[data-testid="product-amount-txt"]'
                    description_selector = 'p[data-testid="accordion-item-content"]'
                    image_selector = 'img[alt="image-product"]'

                    logger.info(
                        "%s CARREGAMENTO 5/5: aguardando elementos HTML do produto...", progress_prefix)
                    selector_found = False
                    for selector in (title_selector, price_selector, image_selector):
                        try:
                            page.locator(selector).first.wait_for(
                                state="attached", timeout=12000)
                            selector_found = True
                            logger.info("%s ELEMENTO PRONTO: %s",
                                        progress_prefix, selector)
                        except PlaywrightTimeoutError:
                            logger.warning(
                                "%s ELEMENTO PENDENTE (timeout de 12s): %s", progress_prefix, selector)

                    # Give any immediate client-side rendering a short chance to settle,
                    # then extract from the browser's current DOM, not the initial response.
                    logger.info(
                        "%s Página carregada; aguardando estabilização final do DOM (0,5s)...", progress_prefix)
                    page.wait_for_timeout(500)
                    html = page.content()
                    final_url = page.url
                    status_code = response.status if response is not None else None
                    browser.close()
            except Exception as exc:
                detail = f"Falha ao carregar página no navegador headless via Playwright: {type(exc).__name__}: {exc}"
                if "playwright install chromium" in str(exc).lower() or "distribution 'chrome' is not found" in str(exc).lower():
                    detail += " | Instale o Chromium com `python -m playwright install chromium` ou o Chrome com `python -m playwright install chrome`."
                errors.append(detail)
                logger.error("[PRODUTO %s] %s", product_id, detail)
                raise

            logger.info("%s EXTRAINDO: HTML renderizado obtido; HTTP %s; URL final: %s; %d bytes de HTML",
                        progress_prefix, status_code if status_code is not None else "não informado", final_url, len(html))
            if targeted_product_id:
                canonical_id, canonical_slug = product_identity_from_url(final_url)
                if canonical_id == product_id and final_url != product_url:
                    inventory_text = list_path.read_text(encoding="utf-8-sig")
                    updated_inventory = inventory_text.replace(
                        product_url,
                        final_url,
                        1,
                    )
                    list_path.write_text(
                        updated_inventory,
                        encoding="utf-8",
                        newline="",
                    )
                    product_url = final_url
                    slug = canonical_slug
                    product["slug"] = canonical_slug
                    product["url"] = final_url
                    logger.info(
                        "%s URL CANÔNICA: inventário e YAML serão atualizados para %s",
                        progress_prefix,
                        final_url,
                    )
            soup = BeautifulSoup(html, "html.parser")
            page_text = soup.get_text(" ", strip=True)
            unavailable_reason = detect_unavailable(page_text)
            if unavailable_reason:
                logger.warning(
                    "%s INDISPONÍVEL/FORA DE ESTOQUE detectado (%s). Removendo do inventário e da base local.",
                    progress_prefix, unavailable_reason,
                )
                remove_url_from_inventory(list_path, product_url)
                removed_from_defs = remove_product_from_definitions(definitions, product_id)
                if removed_from_defs:
                    save_definitions(definitions_path, definitions)
                    category_map = product_mapping(definitions)
                if product_file.exists():
                    product_file.unlink()
                for img in images_dir.glob(f"{product_id}.*"):
                    try:
                        img.unlink()
                    except OSError:
                        logger.warning("%s Falha ao remover imagem %s", progress_prefix, img)
                out_of_stock_removed.append({
                    "id": product_id,
                    "url": product_url,
                    "titulo": text_of(soup, title_selector),
                    "reason": unavailable_reason,
                })
                continue

            # Selectors supplied by the user. The title uses data-testid (hyphen), as specified for the product page.
            title = text_of(soup, title_selector)
            price_text = text_of(soup, price_selector)
            description = text_of(soup, description_selector)
            image_node = soup.select_one(image_selector)
            image_url = image_url_from(image_node, final_url)

            if title:
                product["titulo"] = title
                product.pop("titulo_fonte_inferida", None)
                logger.info("[PRODUTO %s] OK título: %s", product_id, title)
            else:
                msg = f"Título não encontrado pelo seletor {title_selector}"
                errors.append(msg)
                logger.error("[PRODUTO %s] CAMPO AUSENTE: %s", product_id, msg)

            if price_text:
                product["preco_texto_fonte"] = price_text
                parsed = parse_brl(price_text)
                if parsed is not None:
                    product["preco_brl"] = parsed
                    logger.info(
                        "[PRODUTO %s] OK preço: texto=%r; valor_numérico=%.2f", product_id, price_text, parsed)
                else:
                    product["preco_brl"] = None
                    msg = f"Preço localizado, mas não convertido para BRL: {price_text!r}"
                    errors.append(msg)
                    logger.error("[PRODUTO %s] %s", product_id, msg)
            else:
                product["preco_brl"] = None
                product["preco_texto_fonte"] = None
                msg = f"Preço não encontrado pelo seletor {price_selector}"
                errors.append(msg)
                logger.error("[PRODUTO %s] CAMPO AUSENTE: %s", product_id, msg)

            product["descricao"] = description if description else None
            if description:
                logger.info("[PRODUTO %s] OK descrição: %s",
                            product_id, description)

            if image_url:
                product["imagem_url"] = image_url
                logger.info("[PRODUTO %s] OK URL da imagem: %s",
                            product_id, image_url)
                try:
                    destination, image_size = download_image_with_retry(
                        image_url,
                        images_dir,
                        product_id,
                        logger,
                        max_retries=3,
                        base_delay=1.0,
                        timeout=30,
                    )
                    product["imagem_arquivo"] = str(
                        destination.relative_to(ROOT))
                    logger.info(
                        "[PRODUTO %s] OK imagem baixada: %s (%d bytes)",
                        product_id, product["imagem_arquivo"], image_size,
                    )
                except Exception as exc:
                    msg = f"Falha ao baixar/salvar imagem {image_url} após retentativas: {type(exc).__name__}: {exc}"
                    errors.append(msg)
                    product["imagem_arquivo"] = None
                    logger.error("[PRODUTO %s] %s", product_id, msg)
            else:
                product["imagem_url"] = None
                product["imagem_arquivo"] = None
                msg = f"Imagem não encontrada pelo seletor {image_selector} ou sem src/data-src/srcset válido"
                errors.append(msg)
                logger.error("[PRODUTO %s] CAMPO AUSENTE: %s", product_id, msg)

            # Helpful diagnostic if none of the expected fields appears in the response HTML.
            found_count = sum(bool(x) for x in (
                title, price_text, description, image_url))
            if found_count == 0:
                warnings.append(
                    "Nenhum dos quatro seletores encontrou dados; a página pode depender de JavaScript, ter mudado de estrutura ou apresentar bloqueio/HTML inesperado.")
                for warning in warnings:
                    logger.warning("[PRODUTO %s] %s", product_id, warning)

            product["seletores_html"] = {
                "titulo": title_selector,
                "preco": price_selector,
                "descricao": description_selector,
                "imagem": image_selector,
            }
            product["status_extracao"] = "confirmado" if not errors else "parcial"
            product["erros_extracao"] = errors
            product["avisos_extracao"] = warnings

            mapped = category_map.get(product_id)
            inferred_info = None
            if not mapped and product.get("titulo"):
                inferred_category, inferred_subgroup, reason = infer_category(product)
                add_product_to_definitions(definitions, product_id, inferred_category, inferred_subgroup)
                save_definitions(definitions_path, definitions)
                category_map = product_mapping(definitions)
                mapped = category_map.get(product_id)
                inferred_info = {
                    "id": product_id,
                    "titulo": product.get("titulo"),
                    "categoria": inferred_category,
                    "subgrupo": inferred_subgroup,
                    "motivo": reason,
                }
                reclassified_products.append(inferred_info)
                logger.info("%s CATEGORIA INFERIDA: %s / %s (%s)", progress_prefix, inferred_category, inferred_subgroup or "-", reason)

            if mapped:
                product["categoria"] = mapped[0]
                product["subcategoria"] = mapped[1]
                categoria_obs = (
                    f"Categoria/subcategoria mapeadas em definitions.yaml: {mapped[0]}"
                    + (f" / {mapped[1]}" if mapped[1] else "")
                    + "."
                )
            else:
                product["categoria"] = None
                product["subcategoria"] = None
                categoria_obs = "Categoria/subcategoria não estabelecidas; produto sem mapeamento em definitions.yaml."

            product["observacoes"] = (
                "A URL de origem veio exclusivamente de lista-links-produtos.txt. "
                "Título, preço, descrição e imagem foram buscados nos seletores HTML configurados. "
                + categoria_obs
            )
        except Exception as exc:
            if not errors:
                errors.append(
                    f"Falha ao processar página: {type(exc).__name__}: {exc}")
                logger.error("[PRODUTO %s] Falha ao processar página: %s: %s", product_id, type(
                    exc).__name__, exc)
            product["status_extracao"] = "falha_acesso"
            product["erros_extracao"] = errors
            product["avisos_extracao"] = warnings
            product["observacoes"] = f"Não foi possível concluir a extração: {type(exc).__name__}: {exc}"

        product_file.write_text(yaml.safe_dump(
            product, allow_unicode=True, sort_keys=False), encoding="utf-8")
        count = len(product.get("erros_extracao", []))
        total_errors += count
        if count:
            products_with_errors += 1
            logger.error(
                "%s CONCLUÍDO COM FALHAS: %d erro(s). Consulte erros_extracao no YAML.", progress_prefix, count)
        else:
            extracted_ok += 1
            logger.info("%s CONCLUÍDO: EXTRAÇÃO COMPLETA.", progress_prefix)

        mapped = category_map.get(product_id)
        extracted_products.append({
            "id": product_id,
            "titulo": product.get("titulo"),
            "url": product.get("url"),
            "status_extracao": product.get("status_extracao"),
            "categoria_mapeada": mapped[0] if mapped else product.get("categoria"),
            "subgrupo_mapeado": mapped[1] if mapped else None,
            "imagem_arquivo": product.get("imagem_arquivo"),
            "product_data": product,
        })
        time.sleep(0.3)

    # Recarrega inventário final (pode ter sido alterado por remoções de indisponíveis)
    try:
        final_inventory = load_product_urls(list_path, logger)
    except Exception:
        final_inventory = []
    final_ids = []
    for url in final_inventory:
        try:
            pid, _ = product_identity_from_url(url)
            final_ids.append(pid)
        except Exception:
            pass

    file_base_status = []
    for pid in sorted(set(final_ids) | {p.stem for p in products_dir.glob('*.yaml')}):
        ypath = products_dir / f"{pid}.yaml"
        ydata = {}
        if ypath.exists():
            try:
                ydata = yaml.safe_load(ypath.read_text(encoding="utf-8")) or {}
            except Exception:
                ydata = {}
        img = ydata.get("imagem_arquivo")
        mapped = product_mapping(load_definitions(definitions_path)).get(pid)
        file_base_status.append({
            "id": pid,
            "yaml_exists": ypath.exists(),
            "image_exists": bool(img) and (ROOT / str(img)).exists(),
            "status_extracao": ydata.get("status_extracao"),
            "titulo": ydata.get("titulo"),
            "categoria_mapeada": mapped[0] if mapped else ydata.get("categoria"),
        })

    categories_found = {}
    for item in file_base_status:
        if item["id"] in final_ids:
            cat = item.get("categoria_mapeada") or "Sem categoria"
            categories_found[cat] = categories_found.get(cat, 0) + 1

    report = {
        "generated_at": datetime.now().isoformat(),
        "inventory_file": str(list_path.relative_to(ROOT)),
        "inventory_sync": inventory_sync_report,
        "total_inventory_initial": initial_inventory_count,
        "total_inventory_final": len(final_inventory),
        "extracted_confirmed": extracted_ok + skipped_successfully,
        "skipped_confirmed": skipped_successfully,
        "products_with_errors": products_with_errors,
        "total_errors": total_errors,
        "out_of_stock_removed_count": len(out_of_stock_removed),
        "out_of_stock_removed": out_of_stock_removed,
        "reclassified_count": len(reclassified_products),
        "reclassified_products": reclassified_products,
        "extracted_products": extracted_products,
        "categories_found": dict(sorted(categories_found.items())),
        "file_base_status": file_base_status,
    }
    report_path = write_extraction_report(extraction_report_dir, report)

    logger.info("=" * 72)
    logger.info("RESUMO FINAL: %d produto(s) no inventário inicial; %d no inventário final; %d completo(s); %d ignorado(s) já confirmado(s); %d removido(s) por indisponibilidade; %d com erro(s); %d erro(s) no total; %d reclassificado(s).",
                initial_inventory_count, len(final_inventory), extracted_ok + skipped_successfully, skipped_successfully,
                len(out_of_stock_removed), products_with_errors, total_errors, len(reclassified_products))
    logger.info("Relatório interativo HTML: %s", report_path)
    logger.info(
        "Relatórios complementares JSON e Markdown: %s, %s",
        report_path.with_suffix(".json"),
        report_path.with_suffix(".md"),
    )
    logger.info("Log detalhado salvo em: %s", log_path)


if __name__ == "__main__":
    main()
