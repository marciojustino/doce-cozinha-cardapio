# Layout do cardápio físico — A4 (Doce Cozinha)

## Formato
- **Tamanho:** A4 retrato (210 × 297 mm).
- **Saída principal:** PDF de qualidade profissional para impressão/revisão (`gerador-cardapio/menu-livia-correa.pdf`), com HTML intermediário (`gerador-cardapio/menu-livia-correa.html`).
- **Fontes de dados:** `input/products/*.yaml` (nome/título, descrição, preço, imagem/caminho, categoria conforme mapeamento em `knowledge-sources/definitions.yaml`).

## Cabeçalho / capa
- Imagem de abertura **intimista**, aplicada em **full-bleed** (100% no topo e laterais da página).
- **Gradiente vertical preto** escurecendo na parte inferior (base mais escura, topo mais transparente), preservando legibilidade do título.
- Sem borda decorativa no header.
- **Logomarca** (`input/marca/logo_transparente.png`) ao lado do título **`Doce Menu`**.
- Identidade discreta (nome da casa/assinatura) pode compor o conjunto, sem competir com o título.

## Tipografia
- **Título `Doce Menu` e cabeçalho recorrente:** Olivia, a partir de `input/marca/Olivia.ttf`.
- **Textos de assinatura da capa:** Playfair Display preservada em `COZINHA ITALIANA · ALMA MINEIRA` e `Doce Cozinha · Lívia Corrêa`.
- **Títulos de seção:** Playfair Display, em estilo editorial.
- **Subgrupos e nomes dos itens:** Montserrat.
- **Descrições e valores:** Open Sans.
- **Textos de apoio e interface fora dos cabeçalhos:** Open Sans.
- Montserrat, Open Sans e Playfair Display ficam em `gerador-cardapio/assets/fonts/` (WOFF2); Olivia é carregada de `input/marca/Olivia.ttf` para reprodução fiel no PDF.

## Corpo (disposição)
Organização hierárquica por categoria:

```text
Categoria
  └─ Subgrupo (quando aplicável)
      └─ Item
```

- Ordem das categorias: Entradas → Pratos → Sobremesas → Bebidas → Vinhos, conforme `knowledge-sources/definitions.yaml` (`catalog.category_order`).
- Antes de Bebidas e Vinhos, exibir o marcador visual discreto **“Para acompanhar”** uma única vez.
- **Bebidas:** subgrupos na sequência `Refrigerantes`, `Sucos`, `Água`, `Cervejas`, exibidos um após o outro; só quebra para nova página se não couber na página atual.
- **Vinhos:** subgrupos na sequência `Vinhos`, `Espumantes`, `Serviço`, exibidos um após o outro; só quebra para nova página se não couber na página atual.
- **Fluxo Bebidas → Vinhos:** Cervejas e Vinhos seguem na mesma ordem sem forçar quebra de página; a quebra ocorre apenas se não houver espaço na página atual.
- Demais categorias seguem a paginação normal do gerador, sem forçar comportamento especial além do layout padrão.

## Regras por tipo de item

| Categorias | Imagem | Nome | Descrição | Valor |
|---|:---:|:---:|:---:|:---:|
| Entradas, Pratos, Sobremesas | Sim | Sim | Somente se preenchida na fonte | Sim |
| Bebidas, Vinhos | Não | Sim | Somente se preenchida na fonte | Sim |

## Componentes e acabamento
- Imagens de comida com moldura/borda sutil e raio discreto conforme tokens (`design.components.food_image`).
- Títulos de seção em Playfair Display sobre a paleta original da Doce Cozinha; imagens de comida permanecem retangulares, sem reproduzir motivos gráficos de referências externas.
- Linhas sem imagem com altura mínima e padding vertical configurados (`design.components.text_only_row`), permitindo expansão natural para descrições mais longas.
- Preços alinhados e destacados com cor de acento; separadores/regras sutis.
- Paginação sem overflow de área útil A4; cabeçalhos/rodapés de página conforme template do gerador.

## Validação esperada
- Conferir presença de logomarca, título `Doce Menu` e cabeçalho recorrente em Olivia; preservar Playfair Display nos dois textos de assinatura da capa; capa full-bleed sem borda, gradiente preto escurecendo na base, títulos/categorias/nomes em Montserrat e descrições/valores/textos de apoio em Open Sans, imagens apenas nas categorias permitidas, ordem/sequência de subgrupos de bebidas e vinhos (Vinhos → Espumantes → Serviço), fluxo sem quebra forçada entre Cervejas/Vinhos/Serviço quando houver espaço, campos obrigatórios, contagem por categoria, legibilidade/contraste e ausência de cortes.
