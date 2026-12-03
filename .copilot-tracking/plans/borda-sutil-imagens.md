# Execucao: borda sutil nas imagens do cardapio

## Objetivo
Adicionar uma borda discreta e moderna às imagens de produtos no cardápio A4, regenerar HTML/PDF e refazer as verificações pertinentes.

## Estado conhecido
- `gerador-cardapio/menu.css` define `.product-image` com 25 x 24 mm, `overflow: hidden` e `background: var(--paper-deep)`.
- `knowledge-sources/definitions.yaml` define `design.palette.rule: "#D8CEBD"`; o gerador injeta esse token como `--rule`.
- `box-sizing: border-box` é global, então uma borda adicionada ao frame não aumenta suas dimensões externas.
- O gerador já valida fonte, imagens, quantidade de itens e overflow A4. O validador estrutural é `scripts/validate.py`.

## Escopo
1. Confirmar o conteúdo atual de `gerador-cardapio/menu.css` antes da edição.
2. Adicionar somente em `.product-image` uma borda `0.25mm solid var(--rule)` e raio delicado de `1mm`, mantendo dimensões e crop atuais.
3. Rodar em chamadas separadas:
   - `python gerador-cardapio/gerar_cardapio.py --check`
   - `python gerador-cardapio/gerar_cardapio.py`
   - `python scripts/validate.py`
4. Inspecionar o PDF recém-gerado para confirmar moldura visível, imagens corretamente recortadas, legibilidade, contagem de produtos e ausência de overflow.

## Limites
- Não alterar dados de produtos, `definitions.yaml`, Python, inventário ou imagens-fonte.
- Preservar alterações recentes de usuário; não reverter mudanças alheias.
- Saída esperada: `gerador-cardapio/menu-livia-correa.pdf` e HTML de revisão correspondente.

## Recuperação
Se o PDF não passar no check de overflow, reavaliar o efeito da borda no contêiner fixo; não reduzir conteúdo nem mudar dimensões sem necessidade. Corrigir apenas o CSS relacionado e repetir geração e validação.
