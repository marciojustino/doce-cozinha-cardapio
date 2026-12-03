# Design System — Doce Cozinha (cardápio físico)

Extração e consolidação de identidade visual para o cardápio físico A4 da Doce Cozinha, derivada da logomarca oficial ([`input/marca/logo_transparente.png`](../../input/marca/logo_transparente.png)) e alinhada ao posicionamento intimista e requintado do restaurante.

> **Nota de método:** os valores abaixo são uma extração visual/inferida da marca (cores aproximadas, aspecto e tom) para orientar artefatos de impressão. Devem ser refinados quando houver manual de marca oficial ou medições calibradas.

## Arquivos desta pasta

| Arquivo | Conteúdo |
|---|---|
| [`tokens.yaml`](tokens.yaml) | Tokens de cor, tipografia, espaçamento, componentes e regras de uso. |
| [`brand-tone.md`](brand-tone.md) | Tom de voz visual, público, princípios e diretrizes de aplicação. |
| [`layout-cardapio.md`](layout-cardapio.md) | Especificação de layout do cardápio A4 (capa/cabeçalho, corpo, categorias e itens). |

## Síntese da marca (observada na logomarca)

- **Formato/símbolo:** selo circular com anéis delicados, ícone central de coração entrelaçado a um ramo/trigo — sugere afeto, cuidado artesanal e origem.
- **Paleta percebida:** fundo creme quente, traços e tipografia em marrom profundo, pequenos acentos florais em terracota/ferrugem e detalhes dourados/âmbar.
- **Tipografia percebida:** caixa alta clássica e espaçada no nome, legível e elegante; composição equilibrada e formal sem perder calor humano.
- **Tom:** intimista, acolhedor, artesanal e refinado — adequado a clientes exigentes que valorizam experiência e apresentação.

## Tipografia operacional aprovada para o cardápio

- **Olivia:** `Doce Menu` e textos do cabeçalho recorrente, carregada de `input/marca/Olivia.ttf`.
- **Playfair Display:** preservada nos textos de capa `COZINHA ITALIANA · ALMA MINEIRA` e `Doce Cozinha · Lívia Corrêa`.
- **Playfair Display:** também usada nos títulos de seção do corpo, com acabamento editorial.
- **Montserrat:** categorias/subgrupos e nomes dos itens.
- **Open Sans:** descrições, valores/preços e textos de apoio fora dos cabeçalhos.
- Montserrat, Open Sans e Playfair Display estão embutidas em WOFF2 locais em `gerador-cardapio/assets/fonts/`; Olivia é carregada do arquivo TTF fornecido em `input/marca/`.

## Relação com a configuração operacional

Os tokens operacionais do gerador ficam em [`knowledge-sources/definitions.yaml`](../definitions.yaml). O design system documenta a intenção de marca; quando houver divergência, alinhar `definitions.yaml` e os artefatos do gerador mantendo rastreabilidade (registrar em `.memory/decisions.md`).