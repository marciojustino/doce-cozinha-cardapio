#!/usr/bin/env python3
"""Render the Doce Cozinha product catalog as a print-ready A4 PDF."""
from __future__ import annotations

import argparse
import html
import math
import mimetypes
import os
import re
from collections import Counter
from pathlib import Path

import yaml
from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = Path(__file__).resolve().parent
PRODUCTS_DIR = ROOT / "input" / "products"
DEFINITIONS_PATH = ROOT / "knowledge-sources" / "definitions.yaml"
CSS_PATH = OUTPUT_DIR / "menu.css"
ASSETS_DIR = OUTPUT_DIR / "assets"
LOGO_SOURCE_PATH = ROOT / "input" / "marca" / "logo_transparente.png"
LOGO_PATH = ASSETS_DIR / "logo.webp"
HTML_PATH = OUTPUT_DIR / "menu-livia-correa.html"
PDF_PATH = OUTPUT_DIR / "menu-livia-correa.pdf"


def load_definitions() -> dict[str, object]:
    data = yaml.safe_load(DEFINITIONS_PATH.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError(
            f"Configuração de cardápio inválida: {DEFINITIONS_PATH}")
    document = data.get("document")
    if not isinstance(document, dict) or document.get("page_size") != "A4" or document.get("orientation") != "portrait" or not document.get("title"):
        raise ValueError(
            "O documento deve definir título e formato A4 retrato.")
    design = data.get("design")
    if not isinstance(design, dict):
        raise ValueError("Configuração sem a seção design.")
    palette = design.get("palette")
    typography = design.get("typography")
    if not isinstance(palette, dict) or not isinstance(typography, dict):
        raise ValueError("Paleta ou tipografia inválida na configuração.")
    palette_keys = {
        "paper", "paper-deep", "olive", "olive-dark", "gold", "rust",
        "ink", "muted", "rule",
    }
    if not palette_keys.issubset(palette):
        raise ValueError("A paleta não define todas as cores necessárias.")
    if any(not isinstance(palette[key], str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", palette[key]) for key in palette_keys):
        raise ValueError(
            "As cores da paleta devem usar o formato hexadecimal #RRGGBB.")
    allowed = {
        "display": {"Montserrat"},
        "section": {"Playfair Display"},
        "body": {"Open Sans"},
        "interface": {"Open Sans"},
        "header": {"Olivia"},
    }
    for key, values in allowed.items():
        if typography.get(key) not in values:
            raise ValueError(
                f"Tipografia n?o suportada em design.typography.{key}: {typography.get(key)!r}.")
    components = design.get("components")
    if not isinstance(components, dict):
        raise ValueError("Configuração sem regras de componentes.")
    for component, keys in {
        "food_image": ("border_width", "border_radius"),
        "text_only_row": ("min_height", "vertical_padding"),
    }.items():
        values = components.get(component)
        if not isinstance(values, dict):
            raise ValueError(f"Configuração inválida para {component}.")
        for key in keys:
            value = values.get(key)
            if not isinstance(value, str) or not re.fullmatch(r"\d+(?:\.\d+)?mm", value) or float(value[:-2]) <= 0:
                raise ValueError(
                    f"Medida inválida em {component}.{key}; use milímetros positivos.")
    catalog = data.get("catalog")
    expected_categories = ["Entradas", "Pratos",
                           "Sobremesas", "Bebidas", "Vinhos"]
    if not isinstance(catalog, dict) or catalog.get("category_order") != expected_categories:
        raise ValueError(
            "A ordem de categorias deve seguir o padrão aprovado.")
    display = catalog.get("product_display")
    if not isinstance(display, dict):
        raise ValueError(
            "Configuração sem regras de apresentação dos produtos.")
    food_categories = display.get("food_categories")
    text_categories = display.get("text_only_categories")
    if food_categories != ["Entradas", "Pratos", "Sobremesas"] or text_categories != ["Bebidas", "Vinhos"]:
        raise ValueError(
            "As categorias com e sem imagem não correspondem ao padrão aprovado.")
    if display.get("required_fields") != {
        "food": ["image", "name", "price"],
        "text_only": ["name", "price"],
    } or display.get("optional_fields") != ["description"]:
        raise ValueError(
            "Campos obrigatórios e opcionais inválidos na configuração.")

    beverage_groups = catalog.get("beverage_groups")
    wine_groups = catalog.get("wine_groups")
    beverage_order = catalog.get("beverage_order")
    wine_order = catalog.get("wine_order")
    if not isinstance(beverage_groups, dict) or not isinstance(wine_groups, dict):
        raise ValueError("Configuração de grupos de bebidas/vinhos inválida.")
    if beverage_order != list(beverage_groups.keys()):
        raise ValueError("beverage_order deve refletir a ordem de beverage_groups.")
    if wine_order != list(wine_groups.keys()):
        raise ValueError("wine_order deve refletir a ordem de wine_groups.")
    flow_groups = catalog.get("flow_groups", [])
    if not isinstance(flow_groups, list) or any(
        not isinstance(group, list) or not all(isinstance(item, str) for item in group)
        for group in flow_groups
    ):
        raise ValueError("flow_groups deve ser uma lista de listas de categorias.")
    section_group_headings = catalog.get("section_group_headings", {})
    if not isinstance(section_group_headings, dict) or any(
        category not in expected_categories or not isinstance(title, str) or not title.strip()
        for category, title in section_group_headings.items()
    ):
        raise ValueError("section_group_headings deve mapear categorias para títulos não vazios.")
    return data


def placement_map(definitions: dict[str, object]) -> dict[str, tuple[str, str | None]]:
    catalog = definitions.get("catalog")
    if not isinstance(catalog, dict):
        raise ValueError("Configuração sem a seção catalog.")

    placements: dict[str, tuple[str, str | None]] = {}
    category_ids = catalog.get("category_ids")
    beverage_groups = catalog.get("beverage_groups")
    wine_groups = catalog.get("wine_groups")
    if not isinstance(category_ids, dict) or not isinstance(beverage_groups, dict) or not isinstance(wine_groups, dict):
        raise ValueError("Configuração de categorias ou produtos inválida.")

    for category, product_ids in category_ids.items():
        if not isinstance(product_ids, list):
            raise ValueError(f"Lista de produtos inválida para {category}.")
        placements.update({str(product_id): (str(category), None)
                           for product_id in product_ids})
    for subsection, product_ids in beverage_groups.items():
        if not isinstance(product_ids, list):
            raise ValueError(f"Lista de bebidas inválida para {subsection}.")
        placements.update({product_id: ("Bebidas", subsection)
                           for product_id in map(str, product_ids)})
    for subsection, product_ids in wine_groups.items():
        if not isinstance(product_ids, list):
            raise ValueError(f"Lista de vinhos inválida para {subsection}.")
        subcategory = None if subsection == "Vinhos" else str(subsection)
        placements.update({str(product_id): ("Vinhos", subcategory)
                           for product_id in product_ids})

    expected_count = (
        sum(len(ids) for ids in category_ids.values() if isinstance(ids, list))
        + sum(len(ids) for ids in beverage_groups.values() if isinstance(ids, list))
        + sum(len(ids) for ids in wine_groups.values() if isinstance(ids, list))
    )
    if len(placements) != expected_count:
        raise ValueError(
            "Um produto está classificado em mais de uma categoria.")
    return placements


def load_products(allow_incomplete: bool = False) -> list[dict[str, object]]:
    definitions = load_definitions()
    catalog = definitions["catalog"]
    assert isinstance(catalog, dict)
    placements = placement_map(definitions)
    files = sorted(PRODUCTS_DIR.glob("*.yaml"))
    if not files:
        raise ValueError(f"Nenhum produto encontrado em {PRODUCTS_DIR}")

    products = []
    skipped_ids: set[str] = set()
    for path in files:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        product_id = str(data.get("id") or path.stem)
        if product_id not in placements:
            raise ValueError(
                f"Produto sem classificação: {product_id} ({path.name})")
        status = str(data.get("status_extracao") or "").strip().lower()
        title = str(data.get("titulo") or "").strip()
        price = str(data.get("preco_texto_fonte") or "").strip()
        if not price and data.get("preco_brl") is not None:
            price = f"R$ {float(data['preco_brl']):,.2f}".replace(
                ",", "X").replace(".", ",").replace("X", ".")
        image_value = str(data.get("imagem_arquivo") or "").replace("\\", "/")
        image_path = (ROOT / image_value).resolve() if image_value else (ROOT /
                                                                         "input" / "products" / "images" / f"{product_id}.webp")
        image_path = image_path.resolve()
        incomplete_reason = None
        if status and status != "confirmado":
            incomplete_reason = f"status_extracao={status}"
        elif not title or not price:
            incomplete_reason = "título/preço ausente"
        elif not image_path.is_relative_to(ROOT) or not image_path.is_file():
            incomplete_reason = f"imagem ausente/inválida ({image_value})"
        if incomplete_reason:
            if allow_incomplete:
                skipped_ids.add(product_id)
                print(
                    f"Aviso: produto ignorado ({product_id}, {path.name}): {incomplete_reason}", flush=True)
                continue
            if status and status != "confirmado":
                raise ValueError(
                    f"Produto com status não confirmado: {product_id} ({path.name}, {status})")
            if not title or not price:
                raise ValueError(
                    f"Produto sem título ou preço: {product_id} ({path.name})")
            raise ValueError(
                f"Imagem ausente ou fora do projeto: {product_id} ({image_value})")
        if "subcategoria" not in data:
            raise ValueError(
                f"Produto sem o campo subcategoria: {product_id} ({path.name})")
        category = data.get("categoria")
        subsection = data.get("subcategoria")
        expected_category, expected_subsection = placements[product_id]
        if not isinstance(category, str) or not category.strip():
            raise ValueError(
                f"Produto sem categoria principal: {product_id} ({path.name})")
        if subsection is not None and (
            not isinstance(subsection, str) or not subsection.strip()
        ):
            raise ValueError(
                f"Subcategoria inválida: {product_id} ({path.name})")
        if (category, subsection) != (expected_category, expected_subsection):
            raise ValueError(
                f"Classificação divergente em {path.name}: "
                f"{category} / {subsection or '-'}; esperada "
                f"{expected_category} / {expected_subsection or '-'}.")
        description = " ".join(str(data.get("descricao") or "").split())
        products.append({
            "id": product_id,
            "title": title,
            "price": price,
            "description": description,
            "image": image_path,
            "category": category,
            "subsection": subsection,
        })

    found_ids = {str(product["id"]) for product in products}
    unrepresented = sorted(set(placements) - found_ids - skipped_ids)
    if unrepresented:
        raise ValueError(
            f"Classificações sem YAML correspondente: {', '.join(unrepresented)}")
    if skipped_ids:
        print(
            f"Aviso: {len(skipped_ids)} produto(s) incompleto(s) ignorado(s): {', '.join(sorted(skipped_ids))}",
            flush=True)
    return products


def relative_asset(path: Path) -> str:
    return html.escape(Path(os.path.relpath(path, OUTPUT_DIR)).as_posix(), quote=True)


def prepare_images(products: list[dict[str, object]]) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    design = load_definitions()["design"]
    assert isinstance(design, dict)
    palette = design["palette"]
    assert isinstance(palette, dict)
    paper_color = str(palette["paper"])
    for product in products:
        source_path = product["image"]
        assert isinstance(source_path, Path)
        with Image.open(source_path) as source:
            corrected = ImageOps.exif_transpose(source).convert("RGBA")
            background = Image.new("RGBA", corrected.size, paper_color)
            background.alpha_composite(corrected)
            optimized = background.convert("RGB")

            thumbnail = optimized.copy()
            thumbnail.thumbnail((360, 360), Image.Resampling.LANCZOS)
            image_path = ASSETS_DIR / f"{product['id']}.webp"
            thumbnail.save(image_path, format="WEBP", quality=78, method=6)
            product["image"] = image_path

            if product["id"] == "aks4688":
                hero = optimized.copy()
                hero.thumbnail((1200, 900), Image.Resampling.LANCZOS)
                hero_path = ASSETS_DIR / "aks4688-hero.webp"
                hero.save(hero_path, format="WEBP", quality=84, method=6)
                product["hero_image"] = hero_path

    with Image.open(LOGO_SOURCE_PATH) as source:
        logo = ImageOps.exif_transpose(source).convert("RGBA")
        alpha_bounds = logo.getchannel("A").point(
            lambda value: 255 if value >= 16 else 0
        ).getbbox()
        if alpha_bounds:
            logo = logo.crop(alpha_bounds)
        background = Image.new("RGBA", logo.size, paper_color)
        background.alpha_composite(logo)
        logo = background.convert("RGB")
        logo.thumbnail((480, 480), Image.Resampling.LANCZOS)
        logo.save(LOGO_PATH, format="WEBP", quality=88, method=6)


def estimated_card_height(product: dict[str, object], food_categories: set[str]) -> float:
    title_lines = max(1, math.ceil(len(str(product["title"])) / 54))
    description = str(product["description"])
    description_lines = math.ceil(len(description) / 115) if description else 0
    if str(product.get("category")) in food_categories:
        return max(28.0, 17.0 + title_lines * 4.3 + description_lines * 3.6)
    base = 9.0 + title_lines * 4.0
    if description_lines:
        base += 1.5 + description_lines * 3.4
    return max(16.0, base)


def grouped_products(products: list[dict[str, object]]) -> list[tuple[str, str | None, list[dict[str, object]]]]:
    catalog = load_definitions()["catalog"]
    assert isinstance(catalog, dict)
    category_order = catalog["category_order"]
    beverage_order = catalog.get("beverage_order", [])
    wine_order = catalog.get("wine_order", [])
    assert isinstance(category_order, list)
    assert isinstance(beverage_order, list)
    assert isinstance(wine_order, list)
    groups = []
    for category in category_order:
        if category == "Bebidas":
            for subsection in beverage_order:
                items = [
                    product for product in products if product["subsection"] == subsection]
                if items:
                    groups.append((category, subsection, sorted(
                        items, key=lambda item: str(item["title"]).casefold())))
        elif category == "Vinhos":
            for subsection in wine_order:
                items = [
                    product for product in products
                    if product["category"] == category
                    and (product["subsection"] or "Vinhos") == subsection
                ]
                if items:
                    groups.append((category, subsection, sorted(
                        items, key=lambda item: str(item["title"]).casefold())))
        else:
            items = [
                product for product in products if product["category"] == category]
            if items:
                groups.append((category, None, sorted(
                    items, key=lambda item: str(item["title"]).casefold())))
    return groups


def _flow_group_for(category: str, flow_groups: list[list[str]]) -> tuple[str, ...] | None:
    for group in flow_groups:
        if category in group:
            return tuple(group)
    return None


def paginate(groups: list[tuple[str, str | None, list[dict[str, object]]]], food_categories: set[str]) -> list[dict[str, object]]:
    catalog = load_definitions()["catalog"]
    category_order = catalog["category_order"]
    flow_groups = catalog.get("flow_groups", [])
    section_group_headings = catalog.get("section_group_headings", {})
    assert isinstance(category_order, list)
    assert isinstance(flow_groups, list)
    assert isinstance(section_group_headings, dict)
    normalized_flow = [list(g) for g in flow_groups if isinstance(g, list)]

    pages: list[dict[str, object]] = []
    page: dict[str, object] | None = None
    used = 0.0
    current_flow: tuple[str, ...] | None = None
    displayed_group_headings: set[str] = set()

    def new_budget() -> float:
        return 194.0 if not pages else 218.0

    for category in category_order:
        category_groups = [group for group in groups if group[0] == category]
        if not category_groups:
            continue

        category_flow = _flow_group_for(category, normalized_flow)
        can_continue = (
            page is not None
            and current_flow is not None
            and category_flow is not None
            and category_flow == current_flow
        )
        if not can_continue:
            if page is not None:
                pages.append(page)
            page = None
            used = 0.0

        for _, subsection, items in category_groups:
            remaining = list(items)
            while remaining:
                if page is None:
                    page = {"sections": []}
                    used = 0.0
                    current_flow = category_flow

                sections = page["sections"]
                assert isinstance(sections, list)
                if not sections or sections[-1]["category"] != category:
                    section: dict[str, object] = {
                        "category": category, "groups": []}
                    group_heading = section_group_headings.get(category)
                    if isinstance(group_heading, str) and category not in displayed_group_headings:
                        section["group_heading"] = group_heading
                        displayed_group_headings.add(category)
                        used += 8.0
                    sections.append(section)
                    used += 10.0

                section = sections[-1]
                page_groups = section["groups"]
                assert isinstance(page_groups, list)
                same_group = bool(
                    page_groups and page_groups[-1]["subsection"] == subsection)
                heading_height = 0.0 if same_group or subsection is None else 11.0
                card_height = estimated_card_height(remaining[0], food_categories)
                if used + heading_height + card_height > new_budget() and any(s["groups"] for s in sections):
                    pages.append(page)
                    page = None
                    used = 0.0
                    current_flow = category_flow
                    continue

                if not same_group:
                    page_groups.append({"subsection": subsection, "items": []})
                    used += heading_height
                page_groups[-1]["items"].append(remaining.pop(0))
                used += card_height

    if page is not None:
        pages.append(page)
    return pages


def product_markup(product: dict[str, object], food_categories: set[str]) -> str:
    title = html.escape(str(product["title"]))
    description = str(product["description"])
    description_markup = f'<p class="description">{html.escape(description)}</p>' if description else ""
    is_food = product["category"] in food_categories
    row_class = "product-row--food" if is_food else "product-row--text"
    image_markup = ""
    if is_food:
        image_path = relative_asset(product["image"])
        image_markup = f'<div class="product-image"><img src="{image_path}" alt="{title}"></div>'
    return (
        f'<article class="product-row {row_class}">'
        f'{image_markup}'
        f'<div class="product-copy"><h3>{title}</h3>{description_markup}</div>'
        f'<p class="price">{html.escape(str(product["price"]))}</p>'
        '</article>'
    )


def page_markup(page_data: dict[str, object], page_number: int, page_count: int, hero: str, menu_title: str, food_categories: set[str]) -> str:
    section_intros = load_definitions()["catalog"]["section_intros"]
    assert isinstance(section_intros, dict)
    is_cover = page_number == 1
    logo = relative_asset(LOGO_PATH)
    if is_cover:
        header = (
            f'<header class="cover" style="--hero-image: url(\'{hero}\')">'
            '<div class="cover-shade"></div>'
            '<div class="cover-copy">'
            '<div class="cover-title-row">'
            f'<div class="logo-window cover-logo"><img src="{logo}" alt="Doce Cozinha"></div>'
            f'<h1>{html.escape(menu_title)}</h1>'
            '</div>'
            '<p class="cover-caption">COZINHA ITALIANA · ALMA MINEIRA</p>'
            '<p class="brand-kicker">Doce Cozinha · Lívia Corrêa</p>'
            '</div>'
            '</header>'
        )
    else:
        header = (
            '<header class="running-header">'
            f'<div class="logo-window running-logo"><img src="{logo}" alt=""></div>'
            '<span class="running-brand">Doce Cozinha</span>'
            f'<span class="running-title">{html.escape(menu_title)}</span>'
            '</header>'
        )

    sections = page_data.get("sections")
    assert isinstance(sections, list)
    section_markup_parts = []
    for idx, section in enumerate(sections):
        category = str(section["category"])
        page_groups = section["groups"]
        assert isinstance(page_groups, list)
        kicker = f"CARDÁPIO · {page_number:02d}" if idx == 0 else category.upper()
        intro = str(section_intros.get(category, ""))
        group_heading = section.get("group_heading")
        group_heading_markup = (
            f'<p class="section-group-heading">{html.escape(str(group_heading))}</p>'
            if group_heading else ""
        )
        group_markup = []
        for group in page_groups:
            subsection = group["subsection"]
            items = group["items"]
            assert isinstance(items, list)
            subheading = f'<h3 class="subsection-title">{html.escape(str(subsection))}</h3>' if subsection else ""
            group_markup.append(subheading + '<div class="product-list">' +
                                "".join(product_markup(item, food_categories) for item in items) + '</div>')
        section_markup_parts.append(
            f'<section class="menu-section" data-category="{html.escape(category)}">'
            + group_heading_markup
            + '<div class="section-heading">'
            f'<div><p class="section-kicker">{html.escape(kicker)}</p><h2>{html.escape(category)}</h2></div>'
            f'<p class="section-intro">{html.escape(intro)}</p>'
            '</div>'
            + "".join(group_markup)
            + '</section>'
        )

    return (
        '<section class="page">'
        f'{header}<main class="page-content">{"".join(section_markup_parts)}</main>'
        f'<footer class="page-footer"><span>DOCE COZINHA · LÍVIA CORREA</span><span>{page_number:02d} / {page_count:02d}</span></footer>'
        '</section>'
    )

def build_html(products: list[dict[str, object]]) -> str:
    if not CSS_PATH.is_file() or not LOGO_PATH.is_file():
        raise ValueError("Não encontrei menu.css ou a logomarca configurada.")
    definitions = load_definitions()
    design = definitions["design"]
    assert isinstance(design, dict)
    palette = design["palette"]
    assert isinstance(palette, dict)
    components = design["components"]
    assert isinstance(components, dict)
    document = definitions["document"]
    assert isinstance(document, dict)
    catalog = definitions["catalog"]
    assert isinstance(catalog, dict)
    display = catalog["product_display"]
    assert isinstance(display, dict)
    food_categories = set(display["food_categories"])
    image_rules = components["food_image"]
    text_row_rules = components["text_only_row"]
    assert isinstance(image_rules, dict) and isinstance(text_row_rules, dict)
    css_palette_names = {
        "paper": "paper", "paper-deep": "paper-deep", "olive": "olive",
        "olive-dark": "olive-dark", "gold": "gold", "rust": "rust",
        "ink": "ink", "muted": "muted", "rule": "rule",
    }
    palette_css = "".join(
        f"--{name}: {palette[value]};" for value, name in css_palette_names.items())
    component_css = (
        f"--food-image-border-width: {image_rules['border_width']};"
        f"--food-image-border-radius: {image_rules['border_radius']};"
        f"--text-row-min-height: {text_row_rules['min_height']};"
        f"--text-row-vertical-padding: {text_row_rules['vertical_padding']};"
    )
    typography = design["typography"]
    assert isinstance(typography, dict)
    font_stacks = {
        "Montserrat": '"Montserrat", Arial, Helvetica, sans-serif',
        "Open Sans": '"Open Sans", Arial, Helvetica, sans-serif',
        "Playfair Display": '"Playfair Display", Georgia, "Times New Roman", serif',
        "Olivia": '"Olivia", Georgia, "Times New Roman", serif',
    }
    typography_css = (
        f"--font-display: {font_stacks[str(typography['display'])]};"
        f"--font-section: {font_stacks[str(typography['section'])]};"
        f"--font-body: {font_stacks[str(typography['body'])]};"
        f"--font-interface: {font_stacks[str(typography['interface'])]};"
        f"--font-header: {font_stacks[str(typography['header'])]};"
    )
    design_styles = f"<style>:root{{{palette_css}{typography_css}{component_css}}}</style>"
    groups = grouped_products(products)
    pages = paginate(groups, food_categories)
    hero_product = next(
        (product for product in products if product["id"] == "aks4688"), None)
    hero = relative_asset(hero_product["hero_image"]) if hero_product else ""
    menu_title = str(document["title"])
    page_html = "".join(page_markup(page_data, index, len(pages), hero, menu_title, food_categories)
                        for index, page_data in enumerate(pages, start=1))
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(menu_title)} · Doce Cozinha</title>'
        f'<link rel="stylesheet" href="menu.css">{design_styles}</head><body>'
        f'{page_html}</body></html>'
    )


def check_catalog(products: list[dict[str, object]]) -> None:
    category_order = load_definitions()["catalog"]["category_order"]
    assert isinstance(category_order, list)
    counts = Counter(str(product["category"]) for product in products)
    print(f"Produtos classificados: {len(products)}")
    for category in category_order:
        print(f"{category}: {counts[category]}")
    print("Imagens locais conferidas: todos os produtos")


def render_pdf(allow_incomplete: bool = False) -> None:
    from playwright.sync_api import sync_playwright

    definitions = load_definitions()
    products = load_products(allow_incomplete=allow_incomplete)
    check_catalog(products)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    prepare_images(products)
    print(f"Imagens otimizadas em {ASSETS_DIR.relative_to(ROOT)}.", flush=True)
    HTML_PATH.write_text(build_html(products), encoding="utf-8")
    print("HTML preparado; iniciando Chromium...", flush=True)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as error:
            raise RuntimeError(
                "Chromium do Playwright não está disponível. Execute: "
                "python -m playwright install chromium"
            ) from error
        with browser:
            page = browser.new_page(
                viewport={"width": 1240, "height": 1754}, device_scale_factor=1)
            page.goto(HTML_PATH.as_uri(), wait_until="networkidle")
            print("HTML carregado; verificando imagens e paginação...", flush=True)
            font_metrics = page.evaluate(
                """() => document.fonts.ready.then(() => {
                    const familyFor = selector => {
                        const element = document.querySelector(selector);
                        return element ? getComputedStyle(element).fontFamily : "";
                    };
                    const fontSizeFor = selector => {
                        const element = document.querySelector(selector);
                        return element ? getComputedStyle(element).fontSize : "";
                    };
                    return {
                        loaded: document.fonts.check('16pt Montserrat')
                            && document.fonts.check('16pt Open Sans')
                            && document.fonts.check('16pt Olivia')
                            && document.fonts.check('16pt "Playfair Display"'),
                        families: {
                            header: [".cover h1", ".running-brand",
                                ".running-title"].map(familyFor),
                            cover_details: [".brand-kicker", ".cover-caption"]
                                .map(familyFor),
                            section: [".section-heading h2"].map(familyFor),
                            display: [".subsection-title", ".product-copy h3"]
                                .map(familyFor),
                            body: [".description", ".price", ".section-kicker",
                                ".page-footer"].map(familyFor)
                        },
                        running_header_sizes: [
                            fontSizeFor(".running-brand"),
                            fontSizeFor(".running-title")
                        ]
                    };
                })"""
            )
            if not font_metrics["loaded"]:
                raise RuntimeError(
                    "Uma ou mais fontes Montserrat, Open Sans, Olivia ou Playfair Display não carregaram para impressão.")
            expected_families = {
                "header": "Olivia",
                "cover_details": "Playfair Display",
                "section": "Playfair Display",
                "display": "Montserrat",
                "body": "Open Sans",
            }
            for role, expected_family in expected_families.items():
                actual_families = font_metrics["families"][role]
                if not actual_families or any(
                    family.split(",")[0].strip().strip('"').lower()
                    != expected_family.lower()
                    for family in actual_families
                ):
                    raise RuntimeError(
                        f"Família tipográfica incorreta para {role}: "
                        f"{actual_families}; esperada {expected_family}.")
            brand_size, title_size = font_metrics["running_header_sizes"]
            if not brand_size or brand_size != title_size:
                raise RuntimeError(
                    "Os textos Doce Cozinha e Doce Menu no cabeçalho devem ter o mesmo tamanho: "
                    f"{brand_size} e {title_size}.")
            page.emulate_media(media="print")
            images_loaded = page.locator("img").evaluate_all(
                "images => images.every(image => image.complete && image.naturalWidth > 0)"
            )
            if not images_loaded:
                raise RuntimeError(
                    "Uma ou mais imagens não carregaram no documento de impressão.")
            expected_count = len(products)
            rendered_count = page.locator(".product-row").count()
            if rendered_count != expected_count:
                raise RuntimeError(
                    f"Esperados {expected_count} itens; encontrados {rendered_count} no HTML.")
            catalog = definitions["catalog"]
            design = definitions["design"]
            assert isinstance(catalog, dict) and isinstance(design, dict)
            display = catalog["product_display"]
            components = design["components"]
            palette = design["palette"]
            assert isinstance(display, dict) and isinstance(
                components, dict) and isinstance(palette, dict)
            food_categories = set(display["food_categories"])
            text_categories = set(display["text_only_categories"])
            rendered_rows = page.locator(".product-row").evaluate_all(
                """rows => rows.map(row => ({
                    category: row.closest('.menu-section').dataset.category,
                    imageCount: row.querySelectorAll('.product-image img').length,
                    hasName: Boolean(row.querySelector('.product-copy h3')?.textContent.trim()),
                    hasPrice: Boolean(row.querySelector('.price')?.textContent.trim()),
                    hasDescription: Boolean(row.querySelector('.description')?.textContent.trim())
                }))""")
            expected_counts = Counter(
                str(product["category"]) for product in products)
            rendered_counts = Counter(
                str(row["category"]) for row in rendered_rows)
            if rendered_counts != expected_counts:
                raise RuntimeError(
                    f"Categorias renderizadas divergentes: {dict(rendered_counts)}; esperadas {dict(expected_counts)}.")
            for row in rendered_rows:
                category = str(row["category"])
                expected_image_count = 1 if category in food_categories else 0
                if category not in food_categories | text_categories:
                    raise RuntimeError(
                        f"Categoria sem regra de apresentação: {category}.")
                if not row["hasName"] or not row["hasPrice"]:
                    raise RuntimeError(
                        f"Item sem nome ou preço na categoria {category}.")
                if row["imageCount"] != expected_image_count:
                    raise RuntimeError(
                        f"Quantidade de imagens incorreta na categoria {category}.")
            expected_descriptions = sum(
                bool(str(product["description"])) for product in products)
            rendered_descriptions = page.locator(".description").count()
            if rendered_descriptions != expected_descriptions:
                raise RuntimeError(
                    f"Esperadas {expected_descriptions} descrições; encontradas {rendered_descriptions}.")

            style_metrics = page.evaluate(
                """() => {
                    const root = getComputedStyle(document.documentElement);
                    const image = getComputedStyle(document.querySelector('.product-image'));
                    const textRow = getComputedStyle(document.querySelector('.product-row--text'));
                    const pageRect = document.querySelector('.page').getBoundingClientRect();
                    return {
                        borderWidth: image.borderTopWidth,
                        borderStyle: image.borderTopStyle,
                        borderColor: image.borderTopColor,
                        borderRadius: image.borderTopLeftRadius,
                        ruleColor: root.getPropertyValue('--rule').trim(),
                        textRowMinHeight: textRow.minHeight,
                        textRowPaddingTop: textRow.paddingTop,
                        textRowPaddingBottom: textRow.paddingBottom,
                        pageWidth: pageRect.width,
                        pageHeight: pageRect.height
                    };
                }""")
            image_rules = components["food_image"]
            text_row_rules = components["text_only_row"]

            def matches_mm(actual: str, expected: str) -> bool:
                expected_px = float(expected.removesuffix("mm")) * 96 / 25.4
                return abs(float(actual.removesuffix("px")) - expected_px) <= 0.75

            expected_rgb = tuple(
                int(str(palette["rule"])[index:index + 2], 16)
                for index in (1, 3, 5))
            expected_border_color = f"rgb({expected_rgb[0]}, {expected_rgb[1]}, {expected_rgb[2]})"
            if (
                not matches_mm(
                    style_metrics["borderWidth"], image_rules["border_width"])
                or not matches_mm(style_metrics["borderRadius"], image_rules["border_radius"])
                or style_metrics["borderStyle"] != "solid"
                or style_metrics["borderColor"] != expected_border_color
            ):
                raise RuntimeError(
                    "A borda das imagens diverge da configuração visual.")
            if (
                not matches_mm(
                    style_metrics["textRowMinHeight"], text_row_rules["min_height"])
                or not matches_mm(style_metrics["textRowPaddingTop"], text_row_rules["vertical_padding"])
                or not matches_mm(style_metrics["textRowPaddingBottom"], text_row_rules["vertical_padding"])
            ):
                raise RuntimeError(
                    "O espaçamento das linhas sem imagem diverge da configuração.")
            if (
                not matches_mm(f"{style_metrics['pageWidth']}px", "210mm")
                or not matches_mm(f"{style_metrics['pageHeight']}px", "297mm")
            ):
                raise RuntimeError(
                    "As páginas renderizadas não correspondem ao formato A4 retrato.")
            overflows = page.locator(".page-content").evaluate_all(
                "pages => pages.map((page, index) => ({index: index + 1, overflow: page.scrollHeight - page.clientHeight}))"
            )
            overflowing_pages = [
                entry for entry in overflows if entry["overflow"] > 3]
            if overflowing_pages:
                numbers = ", ".join(str(entry["index"])
                                    for entry in overflowing_pages)
                raise RuntimeError(
                    f"Conteúdo ultrapassa a área útil A4 nas páginas: {numbers}")
            print(
                f"Validação de apresentação: {rendered_count} itens, campos e categorias corretos; borda e espaçamento conferidos; A4 retrato, {len(overflows)} páginas sem overflow.", flush=True)
            page.pdf(path=str(PDF_PATH), print_background=True,
                     prefer_css_page_size=True)
            print("Arquivo PDF gravado.", flush=True)
        print(f"PDF gerado: {PDF_PATH.relative_to(ROOT)}")
        print(f"HTML de revisão: {HTML_PATH.relative_to(ROOT)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="confere classificação e imagens sem renderizar PDF")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="ignora produtos com status_extracao não confirmado ou dados incompletos (uso excepcional, com aviso)")
    args = parser.parse_args()
    try:
        products = load_products(allow_incomplete=args.allow_incomplete)
        if args.check:
            check_catalog(products)
            return 0
        render_pdf(allow_incomplete=args.allow_incomplete)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Erro: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
