#!/usr/bin/env python3
"""Render the Doce Cozinha product catalog as a print-ready A4 PDF."""
from __future__ import annotations

import argparse
import html
import math
import mimetypes
import os
import re
import unicodedata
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
        "ink", "muted", "rule", "section-rule", "price",
    }
    if not palette_keys.issubset(palette):
        raise ValueError("A paleta não define todas as cores necessárias.")
    if any(not isinstance(palette[key], str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", palette[key]) for key in palette_keys):
        raise ValueError(
            "As cores da paleta devem usar o formato hexadecimal #RRGGBB.")
    allowed = {
        "display": {"Lato"},
        "section": {"Lato"},
        "body": {"Open Sans"},
        "interface": {"Open Sans"},
        "header": {"Lato"},
    }
    for key, values in allowed.items():
        if typography.get(key) not in values:
            raise ValueError(
                f"Tipografia n?o suportada em design.typography.{key}: {typography.get(key)!r}.")
    font_sizes = typography.get("sizes")
    typography_roles = {
        "section", "product", "description", "price", "cover_title",
        "cover_detail", "running_header", "section_group", "section_intro",
        "subsection", "footer",
    }
    if not isinstance(font_sizes, dict) or set(font_sizes) != typography_roles or any(
        not isinstance(value, str)
        or not re.fullmatch(r"\d+(?:\.\d+)?pt", value)
        or float(value[:-2]) <= 0
        for value in font_sizes.values()
    ):
        raise ValueError("Tamanhos tipográficos inválidos na configuração.")
    font_weights = typography.get("weights")
    if not isinstance(font_weights, dict) or set(font_weights) != typography_roles or any(
        type(value) is not int or value < 100 or value > 900
        for value in font_weights.values()
    ):
        raise ValueError("Pesos tipográficos inválidos na configuração.")
    letter_spacing = typography.get("letter_spacing")
    if not isinstance(letter_spacing, dict) or set(letter_spacing) != {
        "section", "product", "cover_title", "cover_detail", "running_header",
        "section_group", "subsection", "footer",
    } or any(
        not isinstance(value, str)
        or not re.fullmatch(r"\d+(?:\.\d+)?em", value)
        for value in letter_spacing.values()
    ):
        raise ValueError("Espaçamento tipográfico inválido na configuração.")
    line_heights = typography.get("line_heights")
    if not isinstance(line_heights, dict) or set(line_heights) != {
        "cover_title", "running_title", "section", "product", "description",
        "section_intro",
    } or any(
        not isinstance(value, str)
        or not re.fullmatch(r"\d+(?:\.\d+)?", value)
        or float(value) <= 0
        for value in line_heights.values()
    ):
        raise ValueError("Entrelinhas tipográficas inválidas na configuração.")
    styles = typography.get("styles")
    if not isinstance(styles, dict) or styles != {"section_intro": "italic"}:
        raise ValueError("Estilos tipográficos inválidos na configuração.")
    components = design.get("components")
    if not isinstance(components, dict):
        raise ValueError("Configuração sem regras de componentes.")
    component_measurements = {
        "page": (
            "width", "height", "padding_top", "padding_right",
            "padding_bottom", "padding_left",
        ),
        "cover": (
            "min_height", "margin_bottom", "padding_top", "padding_bottom",
            "stack_gap", "title_gap", "logo_width", "logo_height",
            "title_max_width",
        ),
        "running_header": (
            "min_height", "margin_bottom", "logo_width", "logo_height",
            "logo_margin_right", "title_margin_left", "logo_image_scale",
        ),
        "section_group_heading": ("margin_bottom",),
        "food_image": ("width", "height", "border_width", "border_radius"),
        "text_only_row": ("min_height", "vertical_padding"),
        "section_heading": (
            "dot_size", "rule_width", "dot_gap", "gap_after_divider",
            "stack_gap", "margin_bottom", "rule_min_width",
        ),
        "section_intro": ("max_width",),
        "subsection": ("margin_top", "margin_bottom"),
        "product_row": (
            "divider_width", "food_divider_offset", "image_column", "gap",
            "min_height", "padding_top", "padding_bottom",
        ),
        "description": ("margin_top",),
        "price": ("min_width", "margin_left"),
        "footer": ("min_height", "margin_top", "padding_top", "rule_width"),
        "pagination": (
            "first_page_budget", "following_page_budget",
            "group_heading_height", "section_heading_height",
            "subsection_heading_height",
        ),
    }
    if set(components) != set(component_measurements):
        raise ValueError("Os componentes visuais não correspondem ao esquema suportado.")
    for component, keys in component_measurements.items():
        values = components.get(component)
        if not isinstance(values, dict) or set(values) != set(keys):
            raise ValueError(f"Configuração inválida para {component}.")
        for key in keys:
            value = values.get(key)
            is_logo_scale = component == "running_header" and key == "logo_image_scale"
            pattern = r"\d+(?:\.\d+)?%" if is_logo_scale else r"\d+(?:\.\d+)?mm"
            unit_length = 1 if is_logo_scale else 2
            if (
                not isinstance(value, str)
                or not re.fullmatch(pattern, value)
                or float(value[:-unit_length]) <= 0
            ):
                raise ValueError(
                    f"Medida inválida em {component}.{key}.")
    catalog = data.get("catalog")
    expected_categories = ["Entradas", "Pratos", "Sobremesas",
                           "Bebidas", "Vinhos", "Espumantes"]
    if not isinstance(catalog, dict) or catalog.get("category_order") != expected_categories:
        raise ValueError(
            "A ordem de categorias deve seguir o padrão aprovado.")
    display = catalog.get("product_display")
    if not isinstance(display, dict):
        raise ValueError(
            "Configuração sem regras de apresentação dos produtos.")
    food_categories = display.get("food_categories")
    text_categories = display.get("text_only_categories")
    if food_categories != ["Entradas", "Pratos", "Sobremesas"] or text_categories != ["Bebidas", "Vinhos", "Espumantes"]:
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


def alphabetical_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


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
                        items, key=lambda item: alphabetical_key(str(item["title"])))))
        elif category == "Vinhos":
            for subsection in wine_order:
                items = [
                    product for product in products
                    if product["category"] == category
                    and (product["subsection"] or "Vinhos") == subsection
                ]
                if items:
                    groups.append((category, subsection, sorted(
                        items, key=lambda item: alphabetical_key(str(item["title"])))))
        else:
            items = [
                product for product in products if product["category"] == category]
            if items:
                groups.append((category, None, sorted(
                    items, key=lambda item: alphabetical_key(str(item["title"])))))
    return groups


def _flow_group_for(category: str, flow_groups: list[list[str]]) -> tuple[str, ...] | None:
    for group in flow_groups:
        if category in group:
            return tuple(group)
    return None


def paginate(groups: list[tuple[str, str | None, list[dict[str, object]]]], food_categories: set[str]) -> list[dict[str, object]]:
    definitions = load_definitions()
    catalog = definitions["catalog"]
    design = definitions["design"]
    assert isinstance(design, dict)
    components = design["components"]
    assert isinstance(components, dict)
    pagination_rules = components["pagination"]
    assert isinstance(pagination_rules, dict)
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
        key = "first_page_budget" if not pages else "following_page_budget"
        return float(str(pagination_rules[key]).removesuffix("mm"))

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
                        used += float(
                            str(pagination_rules["group_heading_height"]).removesuffix("mm"))
                    sections.append(section)
                    used += float(
                        str(pagination_rules["section_heading_height"]).removesuffix("mm"))

                section = sections[-1]
                page_groups = section["groups"]
                assert isinstance(page_groups, list)
                same_group = bool(
                    page_groups and page_groups[-1]["subsection"] == subsection)
                heading_height = (
                    0.0 if same_group or subsection is None
                    else float(str(
                        pagination_rules["subsection_heading_height"]
                    ).removesuffix("mm"))
                )
                card_height = estimated_card_height(remaining[0], food_categories)
                if used + heading_height + card_height > new_budget() and any(s["groups"] for s in sections):
                    if sections and not sections[-1]["groups"]:
                        empty_section = sections.pop()
                        if empty_section.get("group_heading"):
                            displayed_group_headings.discard(category)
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


def page_markup(page_data: dict[str, object], page_number: int, page_count: int, menu_title: str, food_categories: set[str]) -> str:
    section_intros = load_definitions()["catalog"]["section_intros"]
    assert isinstance(section_intros, dict)
    is_cover = page_number == 1
    logo = relative_asset(LOGO_PATH)
    if is_cover:
        header = (
            '<header class="cover">'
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
    for section in sections:
        category = str(section["category"])
        page_groups = section["groups"]
        assert isinstance(page_groups, list)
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
            '<div class="section-title-row">'
            f'<h2>{html.escape(category)}</h2>'
            '<span class="section-title-dot" aria-hidden="true"></span>'
            '<span class="section-title-rule" aria-hidden="true"></span>'
            '</div>'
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
    css_palette_names = {
        "paper": "paper", "paper-deep": "paper-deep", "olive": "olive",
        "olive-dark": "olive-dark", "gold": "gold", "rust": "rust",
        "ink": "ink", "muted": "muted", "rule": "rule",
        "section-rule": "section-rule", "price": "price",
    }
    palette_css = "".join(
        f"--{name}: {palette[value]};" for value, name in css_palette_names.items())
    component_css = "".join(
        f"--{component.replace('_', '-')}-{key.replace('_', '-')}: {value};"
        for component, rules in components.items()
        for key, value in rules.items()
    )
    typography = design["typography"]
    assert isinstance(typography, dict)
    font_sizes = typography["sizes"]
    font_weights = typography["weights"]
    letter_spacing = typography["letter_spacing"]
    assert isinstance(font_sizes, dict)
    assert isinstance(font_weights, dict)
    assert isinstance(letter_spacing, dict)
    font_stacks = {
        "Lato": '"Lato", Arial, Helvetica, sans-serif',
        "Open Sans": '"Open Sans", Arial, Helvetica, sans-serif',
    }
    font_size_variables = {
        "section": "section-title", "product": "product-title",
        "description": "description", "price": "price",
        "cover_title": "cover-title", "cover_detail": "cover-detail",
        "running_header": "running-header", "section_group": "section-group",
        "section_intro": "section-intro", "subsection": "subsection",
        "footer": "footer",
    }
    font_weight_variables = font_size_variables
    typography_css = "".join(
        f"--font-{key.replace('_', '-')}: {font_stacks[str(typography[key])]};"
        for key in ("display", "section", "body", "interface", "header")
    )
    typography_css += "".join(
        f"--{variable}-size: {font_sizes[role]};"
        for role, variable in font_size_variables.items()
    )
    typography_css += "".join(
        f"--{variable}-weight: {font_weights[role]};"
        for role, variable in font_weight_variables.items()
    )
    typography_css += "".join(
        f"--{role.replace('_', '-')}-letter-spacing: {value};"
        for role, value in typography["letter_spacing"].items()
    )
    typography_css += "".join(
        f"--{role.replace('_', '-')}-line-height: {value};"
        for role, value in typography["line_heights"].items()
    )
    typography_css += "".join(
        f"--{role.replace('_', '-')}-font-style: {value};"
        for role, value in typography["styles"].items()
    )
    design_styles = f"<style>:root{{{palette_css}{typography_css}{component_css}}}</style>"
    groups = grouped_products(products)
    pages = paginate(groups, food_categories)
    menu_title = str(document["title"])
    page_html = "".join(page_markup(page_data, index, len(pages), menu_title, food_categories)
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
    design = definitions["design"]
    assert isinstance(design, dict)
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
                    const styleFor = selector => {
                        const element = document.querySelector(selector);
                        return element ? getComputedStyle(element) : null;
                    };
                    const titleRows = [...document.querySelectorAll(".section-title-row")];
                    return {
                        loaded: document.fonts.check('300 16pt Lato')
                            && document.fonts.check('400 16pt "Open Sans"'),
                        families: {
                            header: [".cover h1", ".running-brand",
                                ".running-title"].map(familyFor),
                            cover_details: [".brand-kicker", ".cover-caption"]
                                .map(familyFor),
                            section: [".section-heading h2"].map(familyFor),
                            display: [".subsection-title", ".product-copy h3",
                                ".price"]
                                .map(familyFor),
                            body: [".description", ".section-intro",
                                ".page-footer"].map(familyFor),
                            interface: [".section-group-heading", ".page-footer"]
                                .map(familyFor)
                        },
                        running_header_sizes: [
                            styleFor(".running-brand")?.fontSize,
                            styleFor(".running-title")?.fontSize
                        ],
                        weights: {
                            section: styleFor(".section-heading h2")?.fontWeight,
                            product: styleFor(".product-copy h3")?.fontWeight,
                            description: styleFor(".description")?.fontWeight,
                            price: styleFor(".price")?.fontWeight,
                            cover_title: styleFor(".cover h1")?.fontWeight,
                            cover_detail: styleFor(".cover-caption")?.fontWeight,
                            running_header: styleFor(".running-brand")?.fontWeight,
                            section_group: styleFor(".section-group-heading")?.fontWeight,
                            section_intro: styleFor(".section-intro")?.fontWeight,
                            subsection: styleFor(".subsection-title")?.fontWeight,
                            footer: styleFor(".page-footer")?.fontWeight
                        },
                        sizes: {
                            section: styleFor(".section-heading h2")?.fontSize,
                            product: styleFor(".product-copy h3")?.fontSize,
                            description: styleFor(".description")?.fontSize,
                            price: styleFor(".price")?.fontSize,
                            cover_title: styleFor(".cover h1")?.fontSize,
                            cover_detail: styleFor(".cover-caption")?.fontSize,
                            running_header: styleFor(".running-brand")?.fontSize,
                            section_group: styleFor(".section-group-heading")?.fontSize,
                            section_intro: styleFor(".section-intro")?.fontSize,
                            subsection: styleFor(".subsection-title")?.fontSize,
                            footer: styleFor(".page-footer")?.fontSize
                        },
                        letterSpacing: {
                            section: styleFor(".section-heading h2")?.letterSpacing,
                            product: styleFor(".product-copy h3")?.letterSpacing,
                            cover_title: styleFor(".cover h1")?.letterSpacing,
                            cover_detail: styleFor(".cover-caption")?.letterSpacing,
                            running_header: styleFor(".running-brand")?.letterSpacing,
                            section_group: styleFor(".section-group-heading")?.letterSpacing,
                            subsection: styleFor(".subsection-title")?.letterSpacing,
                            footer: styleFor(".page-footer")?.letterSpacing
                        },
                        lineHeights: {
                            cover_title: styleFor(".cover h1")?.lineHeight,
                            running_title: styleFor(".running-title")?.lineHeight,
                            section: styleFor(".section-heading h2")?.lineHeight,
                            product: styleFor(".product-copy h3")?.lineHeight,
                            description: styleFor(".description")?.lineHeight,
                            section_intro: styleFor(".section-intro")?.lineHeight
                        },
                        fontStyles: {
                            section_intro: styleFor(".section-intro")?.fontStyle
                        },
                        colors: {
                            section: styleFor(".section-heading h2")?.color,
                            dot: styleFor(".section-title-dot")?.backgroundColor,
                            sectionRule: styleFor(".section-title-rule")?.borderTopColor,
                            product: styleFor(".product-copy h3")?.color,
                            description: styleFor(".description")?.color,
                            price: styleFor(".price")?.color,
                            itemRule: getComputedStyle(
                                document.querySelector(".product-row--food"),
                                "::after"
                            ).borderTopColor,
                            imageBorder: styleFor(".product-image")?.borderTopColor
                        },
                        titleStructureValid: titleRows.length > 0
                            && titleRows.every(row =>
                                row.children.length === 3
                                && row.children[0].matches("h2")
                                && row.children[1].matches(".section-title-dot")
                                && row.children[2].matches(".section-title-rule")
                            ),
                        dividerBordersRemoved: (() => {
                            const header = styleFor(".running-header");
                            const groupHeading = styleFor(".section-group-heading");
                            return Boolean(header && groupHeading)
                                && header.borderBottomStyle === "none"
                                && header.borderBottomWidth === "0px"
                                && groupHeading.borderBottomStyle === "none"
                                && groupHeading.borderBottomWidth === "0px";
                        })(),
                        logoCentered: (() => {
                            const page = document.querySelector(".page").getBoundingClientRect();
                            const logo = document.querySelector(".cover-logo").getBoundingClientRect();
                            return Math.abs(
                                (logo.left + logo.right) / 2
                                - (page.left + page.right) / 2
                            ) < 1;
                        })(),
                        pageBackground: getComputedStyle(
                            document.querySelector(".page")
                        ).backgroundColor
                    };
                })"""
            )
            if not font_metrics["loaded"]:
                raise RuntimeError(
                    "Lato Light ou Open Sans não carregou para impressão.")
            typography = design["typography"]
            assert isinstance(typography, dict)
            expected_families = {
                "header": typography["header"],
                "cover_details": typography["body"],
                "section": typography["section"],
                "display": typography["display"],
                "body": typography["body"],
                "interface": typography["interface"],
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
            configured_weights = typography["weights"]
            assert isinstance(configured_weights, dict)
            expected_weights = {
                role: str(weight) for role, weight in configured_weights.items()
            }
            if font_metrics["weights"] != expected_weights:
                raise RuntimeError(
                    f"Pesos tipográficos divergentes: {font_metrics['weights']}; "
                    f"esperados {expected_weights}.")
            brand_size, title_size = font_metrics["running_header_sizes"]
            if not brand_size or brand_size != title_size:
                raise RuntimeError(
                    "Os textos Doce Cozinha e Doce Menu no cabeçalho devem ter o mesmo tamanho: "
                    f"{brand_size} e {title_size}.")
            if not font_metrics["logoCentered"] or font_metrics["pageBackground"] != "rgb(255, 255, 255)":
                raise RuntimeError(
                    "A capa deve ter logomarca centralizada e fundo branco.")
            if not font_metrics["titleStructureValid"]:
                raise RuntimeError(
                    "Cada título de categoria deve ter título, ponto dourado e filete vinho nessa ordem.")
            if not font_metrics["dividerBordersRemoved"]:
                raise RuntimeError(
                    "As linhas inferiores do cabeçalho e de “Para acompanhar” devem estar removidas.")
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
            empty_sections = page.locator(".menu-section").evaluate_all(
                """sections => sections
                    .filter(section => section.querySelectorAll(".product-row").length === 0)
                    .map(section => section.dataset.category)"""
            )
            if empty_sections:
                raise RuntimeError(
                    f"Seções sem produtos na paginação: {', '.join(empty_sections)}.")

            style_metrics = page.evaluate(
                """() => {
                    const styleFor = selector =>
                        getComputedStyle(document.querySelector(selector));
                    const rectFor = selector =>
                        document.querySelector(selector).getBoundingClientRect();
                    const image = styleFor('.product-image');
                    const textRow = styleFor('.product-row--text');
                    const foodRow = styleFor('.product-row--food');
                    const foodRowElement = document.querySelector('.product-row--food');
                    const pageRect = rectFor('.page');
                    const cover = styleFor('.cover');
                    const runningHeader = styleFor('.running-header');
                    const runningLogo = styleFor('.running-logo');
                    const runningLogoRect = rectFor('.running-logo');
                    const runningImageRect = rectFor('.running-logo img');
                    const coverLogoRect = rectFor('.cover-logo');
                    const footer = styleFor('.page-footer');
                    const sectionTitleRule = styleFor('.section-title-rule');
                    const sectionTitleDot = styleFor('.section-title-dot');
                    const itemRule = getComputedStyle(foodRowElement, '::after');
                    const foodText = foodRowElement.querySelector('.product-copy');
                    const textRule = getComputedStyle(
                        document.querySelector('.product-row--text'), '::after');
                    return {
                        borderWidth: image.borderTopWidth,
                        borderStyle: image.borderTopStyle,
                        borderColor: image.borderTopColor,
                        borderRadius: image.borderTopLeftRadius,
                        foodImageWidth: image.width,
                        foodImageHeight: image.height,
                        textRowMinHeight: textRow.minHeight,
                        textRowPaddingTop: textRow.paddingTop,
                        textRowPaddingBottom: textRow.paddingBottom,
                        foodRowGap: foodRow.gap,
                        foodRowMinHeight: foodRow.minHeight,
                        foodRowPaddingTop: foodRow.paddingTop,
                        foodRowPaddingBottom: foodRow.paddingBottom,
                        foodRowImageColumn: foodRow.gridTemplateColumns.split(' ')[0],
                        foodDividerWidth: itemRule.borderTopWidth,
                        foodDividerLeft: itemRule.left,
                        foodTextLeft: foodText.getBoundingClientRect().left
                            - foodRowElement.getBoundingClientRect().left,
                        textDividerLeft: textRule.left,
                        sectionDotSize: sectionTitleDot.width,
                        sectionRuleWidth: sectionTitleRule.borderTopWidth,
                        sectionHeadingDotGap: styleFor(
                            '.section-title-row').gap,
                        sectionRuleMinWidth: sectionTitleRule.minWidth,
                        sectionGapAfterDivider: styleFor(
                            '.menu-section + .menu-section').marginTop,
                        sectionGroupMarginBottom: styleFor(
                            '.section-group-heading').marginBottom,
                        sectionHeadingStackGap: styleFor('.section-heading').gap,
                        sectionHeadingMarginBottom: styleFor(
                            '.section-heading').marginBottom,
                        sectionIntroMaxWidth: styleFor('.section-intro').maxWidth,
                        subsectionMarginTop: styleFor('.subsection-title').marginTop,
                        subsectionMarginBottom: styleFor(
                            '.subsection-title').marginBottom,
                        descriptionMarginTop: styleFor('.description').marginTop,
                        priceMinWidth: styleFor('.price').minWidth,
                        priceMarginLeft: styleFor('.price').marginLeft,
                        pagePaddingTop: styleFor('.page').paddingTop,
                        pagePaddingRight: styleFor('.page').paddingRight,
                        pagePaddingBottom: styleFor('.page').paddingBottom,
                        pagePaddingLeft: styleFor('.page').paddingLeft,
                        coverMinHeight: cover.minHeight,
                        coverMarginBottom: cover.marginBottom,
                        coverPaddingTop: cover.paddingTop,
                        coverPaddingBottom: cover.paddingBottom,
                        coverStackGap: styleFor('.cover-copy').gap,
                        coverTitleGap: styleFor('.cover-title-row').gap,
                        coverLogoWidth: coverLogoRect.width + 'px',
                        coverLogoHeight: coverLogoRect.height + 'px',
                        coverTitleMaxWidth: styleFor('.cover h1').maxWidth,
                        runningHeaderMinHeight: runningHeader.minHeight,
                        runningHeaderMarginBottom: runningHeader.marginBottom,
                        runningLogoWidth: runningLogo.width,
                        runningLogoHeight: runningLogo.height,
                        runningLogoMarginRight: runningLogo.marginRight,
                        runningLogoImageScale: runningImageRect.width
                            / runningLogoRect.width * 100,
                        runningTitleMarginLeft: styleFor('.running-title').marginLeft,
                        footerMinHeight: footer.minHeight,
                        footerMarginTop: footer.marginTop,
                        footerPaddingTop: footer.paddingTop,
                        footerRuleWidth: footer.borderTopWidth,
                        pageWidth: pageRect.width + 'px',
                        pageHeight: pageRect.height + 'px'
                    };
                }""")
            def matches_mm(actual: str, expected: str) -> bool:
                expected_px = float(expected.removesuffix("mm")) * 96 / 25.4
                return abs(float(actual.removesuffix("px")) - expected_px) <= 0.75

            def matches_pt(actual: str, expected: str) -> bool:
                expected_px = float(expected.removesuffix("pt")) * 96 / 72
                return abs(float(actual.removesuffix("px")) - expected_px) <= 0.75

            def matches_percent(actual: float, expected: str) -> bool:
                return abs(actual - float(expected.removesuffix("%"))) <= 0.75

            def css_rgb(value: object) -> str:
                color = str(value)
                channels = tuple(
                    int(color[index:index + 2], 16)
                    for index in (1, 3, 5))
                return f"rgb({channels[0]}, {channels[1]}, {channels[2]})"

            font_sizes = typography["sizes"]
            assert isinstance(font_sizes, dict)
            expected_colors = {
                "section": "olive",
                "dot": "gold",
                "sectionRule": "section-rule",
                "product": "rust",
                "description": "muted",
                "price": "price",
                "itemRule": "rule",
                "imageBorder": "paper-deep",
            }
            for role, palette_key in expected_colors.items():
                if font_metrics["colors"][role] != css_rgb(palette[palette_key]):
                    raise RuntimeError(
                        f"Cor divergente em {role}: {font_metrics['colors'][role]}; "
                        f"esperada {css_rgb(palette[palette_key])}.")
            for role, expected_size in font_sizes.items():
                if not matches_pt(font_metrics["sizes"][role], expected_size):
                    raise RuntimeError(
                        f"Tamanho de fonte divergente em {role}: "
                        f"{font_metrics['sizes'][role]}; esperado {expected_size}.")
            if (
                float(font_sizes["price"].removesuffix("pt"))
                <= float(font_sizes["description"].removesuffix("pt"))
            ):
                raise RuntimeError(
                    "O preço deve ter corpo maior que a descrição.")
            line_heights = typography["line_heights"]
            assert isinstance(line_heights, dict)
            line_height_sizes = {
                "cover_title": "cover_title",
                "running_title": "running_header",
                "section": "section",
                "product": "product",
                "description": "description",
                "section_intro": "section_intro",
            }
            for role, expected_ratio in line_heights.items():
                actual_ratio = (
                    float(font_metrics["lineHeights"][role].removesuffix("px"))
                    / float(font_metrics["sizes"][line_height_sizes[role]].removesuffix("px"))
                )
                if abs(actual_ratio - float(expected_ratio)) > 0.01:
                    raise RuntimeError(
                        f"Entrelinha divergente em {role}: {actual_ratio}; "
                        f"esperada {expected_ratio}.")
            configured_letter_spacing = typography["letter_spacing"]
            assert isinstance(configured_letter_spacing, dict)
            for role, expected_spacing in configured_letter_spacing.items():
                font_size_px = float(
                    font_metrics["sizes"][role].removesuffix("px"))
                expected_px = font_size_px * float(
                    expected_spacing.removesuffix("em"))
                actual_px = float(
                    font_metrics["letterSpacing"][role].removesuffix("px"))
                if abs(actual_px - expected_px) > 0.75:
                    raise RuntimeError(
                        f"Espaçamento entre letras divergente em {role}: "
                        f"{actual_px}px; esperado {expected_px}px.")
            configured_styles = typography["styles"]
            assert isinstance(configured_styles, dict)
            for role, expected_style in configured_styles.items():
                if font_metrics["fontStyles"][role] != expected_style:
                    raise RuntimeError(
                        f"Estilo tipográfico divergente em {role}: "
                        f"{font_metrics['fontStyles'][role]}; esperado {expected_style}.")
            layout_metric_bindings = {
                "page": {
                    "width": "pageWidth", "height": "pageHeight",
                    "padding_top": "pagePaddingTop",
                    "padding_right": "pagePaddingRight",
                    "padding_bottom": "pagePaddingBottom",
                    "padding_left": "pagePaddingLeft",
                },
                "cover": {
                    "min_height": "coverMinHeight",
                    "margin_bottom": "coverMarginBottom",
                    "padding_top": "coverPaddingTop",
                    "padding_bottom": "coverPaddingBottom",
                    "stack_gap": "coverStackGap", "title_gap": "coverTitleGap",
                    "logo_width": "coverLogoWidth",
                    "logo_height": "coverLogoHeight",
                    "title_max_width": "coverTitleMaxWidth",
                },
                "running_header": {
                    "min_height": "runningHeaderMinHeight",
                    "margin_bottom": "runningHeaderMarginBottom",
                    "logo_width": "runningLogoWidth",
                    "logo_height": "runningLogoHeight",
                    "logo_margin_right": "runningLogoMarginRight",
                    "title_margin_left": "runningTitleMarginLeft",
                },
                "section_group_heading": {
                    "margin_bottom": "sectionGroupMarginBottom",
                },
                "food_image": {
                    "width": "foodImageWidth", "height": "foodImageHeight",
                    "border_width": "borderWidth", "border_radius": "borderRadius",
                },
                "text_only_row": {
                    "min_height": "textRowMinHeight",
                    "vertical_padding": "textRowPaddingTop",
                },
                "section_heading": {
                    "dot_size": "sectionDotSize", "rule_width": "sectionRuleWidth",
                    "dot_gap": "sectionHeadingDotGap",
                    "gap_after_divider": "sectionGapAfterDivider",
                    "stack_gap": "sectionHeadingStackGap",
                    "margin_bottom": "sectionHeadingMarginBottom",
                    "rule_min_width": "sectionRuleMinWidth",
                },
                "section_intro": {"max_width": "sectionIntroMaxWidth"},
                "subsection": {
                    "margin_top": "subsectionMarginTop",
                    "margin_bottom": "subsectionMarginBottom",
                },
                "product_row": {
                    "divider_width": "foodDividerWidth",
                    "food_divider_offset": "foodDividerLeft",
                    "image_column": "foodRowImageColumn",
                    "gap": "foodRowGap", "min_height": "foodRowMinHeight",
                    "padding_top": "foodRowPaddingTop",
                    "padding_bottom": "foodRowPaddingBottom",
                },
                "description": {"margin_top": "descriptionMarginTop"},
                "price": {
                    "min_width": "priceMinWidth",
                    "margin_left": "priceMarginLeft",
                },
                "footer": {
                    "min_height": "footerMinHeight",
                    "margin_top": "footerMarginTop",
                    "padding_top": "footerPaddingTop",
                    "rule_width": "footerRuleWidth",
                },
            }
            for component, metric_bindings in layout_metric_bindings.items():
                rules = components[component]
                assert isinstance(rules, dict)
                for key, metric_name in metric_bindings.items():
                    if not matches_mm(
                        style_metrics[metric_name], str(rules[key])
                    ):
                        raise RuntimeError(
                            f"Medida divergente em {component}.{key}: "
                            f"{style_metrics[metric_name]}; esperado {rules[key]}.")
            text_padding_bottom = style_metrics["textRowPaddingBottom"]
            if not matches_mm(
                text_padding_bottom, str(components["text_only_row"]["vertical_padding"])
            ):
                raise RuntimeError(
                    "O padding inferior das linhas sem imagem diverge da configuração.")
            if (
                style_metrics["borderStyle"] != "solid"
                or style_metrics["borderColor"] != css_rgb(palette["paper-deep"])
            ):
                raise RuntimeError(
                    "A borda das imagens diverge da configuração visual.")
            if not matches_percent(
                style_metrics["runningLogoImageScale"],
                str(components["running_header"]["logo_image_scale"]),
            ):
                raise RuntimeError(
                    "A escala da logomarca do cabeçalho diverge da configuração.")
            if (
                abs(
                    float(style_metrics["foodDividerLeft"].removesuffix("px"))
                    - float(style_metrics["foodTextLeft"])
                ) > 0.75
                or abs(float(style_metrics["textDividerLeft"].removesuffix("px"))) > 0.75
            ):
                raise RuntimeError(
                    "O alinhamento dos divisores diverge da configuração.")
            if (
                str(components["page"]["width"]) != "210mm"
                or str(components["page"]["height"]) != "297mm"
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
                f"Validação de apresentação: {rendered_count} itens, tipografia, paleta, títulos, preços e divisores conferidos; A4 retrato, {len(overflows)} páginas sem overflow.", flush=True)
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
