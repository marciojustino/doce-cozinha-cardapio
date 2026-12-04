# Design System — Doce Cozinha (cardápio físico)

Sistema visual do cardápio físico A4 da Doce Cozinha: preserva a logomarca oficial ([`input/marca/logo_transparente.png`](../../input/marca/logo_transparente.png)) e aplica uma adaptação editorial original inspirada no guia Italia Taste fornecido pelo usuário.

> **Nota de método:** os valores abaixo são uma extração visual/inferida da marca (cores aproximadas, aspecto e tom) para orientar artefatos de impressão. Devem ser refinados quando houver manual de marca oficial ou medições calibradas.

## Arquivos desta pasta

| Arquivo | Conteúdo |
|---|---|
| [`tokens.yaml`](tokens.yaml) | Tokens de cor, tipografia, espaçamento, componentes e regras de uso. |
| [`brand-tone.md`](brand-tone.md) | Tom de voz visual, público, princípios e diretrizes de aplicação. |
| [`layout-cardapio.md`](layout-cardapio.md) | Especificação de layout do cardápio A4 (capa/cabeçalho, corpo, categorias e itens). |

## Síntese da marca (observada na logomarca)

- **Formato/símbolo:** selo circular com anéis delicados, ícone central de coração entrelaçado a um ramo/trigo — sugere afeto, cuidado artesanal e origem.
- **Paleta da logomarca:** fundo creme quente, traços e tipografia em marrom profundo, pequenos acentos florais em terracota/ferrugem e detalhes dourados/âmbar. A paleta operacional do cardápio é a aproximação documentada no guia Italia Taste.
- **Tipografia percebida:** caixa alta clássica e espaçada no nome, legível e elegante; composição equilibrada e formal sem perder calor humano.
- **Tom:** intimista, acolhedor, artesanal e refinado — adequado a clientes exigentes que valorizam experiência e apresentação.

## Tipografia operacional do cardápio

- **Lato Light, peso 300:** `Doce Menu`, cabeçalho recorrente, títulos de seção, subgrupos, nomes de produtos e preços.
- **Open Sans, peso 400:** descrições, assinaturas da capa, frases de apoio e rodapés.
- Lato Light e Open Sans são carregadas de arquivos WOFF2 locais em `gerador-cardapio/assets/fonts/`; a licença SIL Open Font License da Lato acompanha os arquivos.
- A referência não identifica a família original; Lato Light é uma aproximação tipográfica, não uma identificação do template.
- O cardápio preserva fundo branco, logomarca original centralizada e fotografias locais com recorte circular.

## Relação com a configuração operacional

Os tokens operacionais do gerador ficam em [`knowledge-sources/definitions.yaml`](../definitions.yaml). O design system documenta a intenção de marca; quando houver divergência, alinhar `definitions.yaml` e os artefatos do gerador mantendo rastreabilidade (registrar em `.memory/decisions.md`).