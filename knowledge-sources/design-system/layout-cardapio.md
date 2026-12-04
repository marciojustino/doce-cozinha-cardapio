# Layout do cardápio físico — A4 (Doce Cozinha)

> Base visual Italia Taste e refinamentos (preços de 11 pt, respiro de 2 mm após divisores, remoção dos filetes inferiores do cabeçalho e de “Para acompanhar”, e títulos de categoria em 22 pt) revisados e aprovados pelo usuário em 2026-12-04. Reutilizar esta especificação nas próximas gerações.

## Formato
- **Tamanho:** A4 retrato (210 × 297 mm).
- **Saída principal:** PDF de qualidade profissional para impressão/revisão (`gerador-cardapio/menu-livia-correa.pdf`), com HTML intermediário (`gerador-cardapio/menu-livia-correa.html`).
- **Fontes de dados:** `input/products/*.yaml` (nome/título, descrição, preço, imagem/caminho, categoria conforme mapeamento em `knowledge-sources/definitions.yaml`).
- **Fonte operacional dos valores visuais:** `knowledge-sources/definitions.yaml`. O gerador injeta tipografia e medidas no CSS e valida os estilos computados; este documento e `tokens.yaml` descrevem o padrão, mas não substituem a configuração executável.

## Cabeçalho / capa
- Fundo branco uniforme, sem textura, gradiente, moldura ou sombra decorativa.
- Logomarca original (`input/marca/logo_transparente.png`) centralizada acima do título `Doce Menu`, com amplo respiro.
- `Doce Menu` e o cabeçalho recorrente usam Lato Light em verde botânico; a logomarca continua sendo a da Doce Cozinha, não a do template de referência.
- Cabeçalhos recorrentes discretos nas páginas seguintes, sem filete inferior, mantendo marca e paginação legíveis.
- Preservar a assinatura da marca sem inserir endereços, contatos ou informações que não existam na fonte.

## Tipografia
- **Títulos de seção, `Doce Menu`, subgrupos, nomes e preços:** Lato Light (peso 300), carregada localmente de `gerador-cardapio/assets/fonts/`.
- **Descrições, frases de apoio e rodapés:** Open Sans regular (peso 400), carregada localmente.
- A referência não identifica a família original; Lato Light é uma aproximação tipográfica aprovada, não uma identificação da fonte do Italia Taste.
- A licença SIL Open Font License da Lato acompanha os arquivos locais.
- **Títulos de seção:** 22 pt, caixa alta, peso 300, espaçamento de letras 0,12em.
- **Nomes dos itens:** 9 pt, caixa alta, peso 300, espaçamento de letras 0,04em.
- **Descrições:** 8,2 pt, peso 400, entrelinha entre 1,35 e 1,5.
- **Preços:** 11 pt, peso 300, maiores que a descrição e próximos ao tamanho do nome; sempre alinhados à direita.

## Corpo (disposição)
Organização hierárquica por categoria:

```text
Categoria
  └─ Subgrupo (quando aplicável)
      └─ Item
```

- Ordem das categorias: Entradas → Pratos → Sobremesas → Bebidas → Vinhos → Espumantes, conforme `knowledge-sources/definitions.yaml` (`catalog.category_order`).
- Os textos de introdução das categorias vêm de `catalog.section_intros`; não inventar nem reescrever conteúdo durante a geração.
- Exibir o agrupador **“Para acompanhar”** uma única vez antes de Bebidas, conforme `catalog.section_group_headings`, sem filete inferior.
- Cada título de categoria usa uma faixa horizontal: nome em verde botânico, ponto âmbar imediatamente após o título e filete vinho/terracota estendendo-se à direita. O título fica em caixa alta, leve e mais destacado que nomes de produtos.
- Quando uma categoria vier logo após outra seção com filete divisor, deixar 2 mm de respiro vertical entre o filete e a categoria seguinte.
- **Bebidas:** subgrupos na sequência `Refrigerantes`, `Sucos`, `Água`, `Cervejas`, exibidos um após o outro; só quebra para nova página se não couber na página atual.
- **Vinhos:** subgrupos na sequência `Tintos`, `Brancos`, `Rosés`, `Taças`, `Outros`, `Serviço`; grupos sem produtos não aparecem. Os nomes são ordenados alfabeticamente, sem distinção entre maiúsculas e acentos.
- **Espumantes:** categoria principal separada, depois de Vinhos; nomes ordenados alfabeticamente, sem distinção entre maiúsculas e acentos.
- **Fluxo Bebidas → Vinhos → Espumantes:** as três categorias seguem sem quebra forçada se houver espaço.
- Demais categorias seguem a paginação normal do gerador, sem forçar comportamento especial além do layout padrão.

## Regras por tipo de item

| Categorias | Imagem | Nome | Descrição | Valor |
|---|:---:|:---:|:---:|:---:|
| Entradas, Pratos, Sobremesas | Sim, circular | Sim | Somente se preenchida na fonte | Sim |
| Bebidas, Vinhos, Espumantes | Não | Sim | Somente se preenchida na fonte | Sim |

## Componentes e acabamento
- Imagens de comida com recorte circular uniforme, contorno neutro sutil e sem distorção conforme tokens (`design.components.food_image`).
- Aplicar a paleta aproximada do guia: verde `#30745B`, linha de categoria `#8E4C4B`, nomes `#A66A79`, ponto `#F7B560`, preços `#D9B875`, descrições `#929292` e fundo `#FFFFFF`. Os valores são referências visuais; preservar contraste suficiente em impressão.
- Sob cada produto, usar filete verde fino alinhado ao começo da coluna textual. Nas linhas com imagem, não iniciar o filete sob a fotografia; nas linhas sem imagem, iniciar no recuo principal.
- Manter composição própria e logomarca Doce Cozinha; não copiar logo, texto ou grafismos exclusivos do template de referência.
- Linhas sem imagem com altura mínima e padding vertical configurados (`design.components.text_only_row`), permitindo expansão natural para descrições mais longas.
- Preços em champagne suave, 11 pt, sem negrito, alinhados à direita em uma coluna constante; separadores finos e sem caixas ou cartões.
- Paginação sem overflow de área útil A4; cabeçalhos/rodapés de página conforme template do gerador.

## Validação esperada
- Conferir fundo branco, logo centralizado, cabeçalho recorrente sem filete inferior, “Para acompanhar” sem filete inferior, fonte Lato Light carregada e pesos leves, títulos de categoria 22 pt com ponto âmbar e filete vinho à direita, cores semânticas, preços 11 pt regulares, respiro de 2 mm entre categorias após filete divisor, filetes de item alinhados à coluna de texto, fotos circulares somente nas categorias alimentares, ordem configurada, campos, contagem, legibilidade e paginação A4 sem overflow.
- A validação técnica não equivale a aprovação visual: após uma nova geração, apresentar os artefatos ao usuário e aguardar confirmação explícita antes de registrar a versão como aprovada.
