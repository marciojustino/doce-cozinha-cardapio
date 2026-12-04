# Memória do projeto — Doce Cozinha

> Leia este arquivo antes de qualquer outra ação. Consulte os documentos relacionados quando necessário e registre somente contexto útil e durável.

## Objetivo e modelo de trabalho

Manter dois domínios coordenados e separados: (1) sincronização, extração e auditoria do catálogo da loja; (2) geração e validação do cardápio físico A4.

- **Orquestrador:** entende o pedido, encaminha e consolida status; não faz scraping nem renderiza o PDF pesado.
- **Extrator:** sincroniza o inventário com a loja, extrai dados e imagens, atualiza os mapeamentos permitidos, valida estrutura e solicita auditoria independente.
- **Revisor:** compara todos os produtos com as páginas atuais da loja; é independente e não altera arquivos.
- **Gerador de cardápio:** produz/valida PDF e HTML usando apenas o catálogo local e as regras visuais.

## Estado atual — 2026-12-04
- Regeneração após a atualização pontual de `cvs5147`, às 18:06: `python scripts/menu_workflow.py generate` passou com 57 URLs/YAMLs/imagens, 57 classificados/renderizados e paginação sem overflow. Saídas atualizadas: `gerador-cardapio/menu-livia-correa.html` (26.396 bytes) e `.pdf` (4.380.850 bytes); PDF verificado em 9 páginas A4 retrato. HTML contém 57 linhas de produto, 20 fotos de alimentos e 37 itens text-only; o título e o preço de `cvs5147` estão presentes. Padrão visual preservado; aprovação visual continua pendente.
- Extração/sincronização de 17:51: `Todos` retornou 57 URLs; o inventário tinha 58 e terminou com 57 após remoção na sincronização de `dzb3999` (artefatos locais/mapeamento limpos; não classificado como indisponibilidade confirmada). Os 57 restantes foram ignorados pelo extrator como previamente confirmados, portanto 0 foram reextraídos ao vivo. `validate.py` passou com 57 URLs, 57 YAMLs e 57 imagens.
- Revisão independente de todos os 57 produtos: **52 CONFERE, 5 DIVERGENTE, 0 NÃO VERIFICÁVEL**. As divergências de URL/slug são `bzu1643`, `mso1177`, `cvs5147`, `ktz5206` e `hxm9327`; identidade/título/preço atuais conferem com os YAMLs, mas slugs antigos conflitam com a página para os cinco. O revisor não conseguiu inspecionar visualmente os pixels das imagens locais. O status “confirmado” do relatório do extrator não significa revisão atual, pois 57/57 foram ignorados.
- Classificações vigentes: uma categoria principal por produto e `subcategoria` obrigatória/nula quando não aplicável; Espumantes é categoria principal separada de Vinhos. Contagens: Vinhos 14 e Espumantes 4. Vinhos agrupados por Tintos, Brancos, Rosés, Taças, Outros e Serviço, com nomes em ordem alfabética dentro dos grupos.
- Padrão visual vigente: **57 produtos, A4 retrato, 9 páginas, sem overflow**; ordem Entradas → Pratos → Sobremesas → Bebidas → Vinhos → Espumantes, texto “Para acompanhar” preservado, capa branca com logomarca centralizada e fotos de comida circulares. Mantêm-se os refinamentos aprovados: sem filetes inferiores no cabeçalho recorrente e em “Para acompanhar”, títulos de categoria de 22 pt, preços de 11 pt e respiro de 2 mm após filetes divisores. Novas gerações exigem aprovação visual explícita.
- Runner determinístico `scripts/menu_workflow.py` valida catálogo, faz pré-check e gera sem scraping; a geração corrente passou para os 57 produtos. Os artefatos HTML/PDF foram inspecionados tecnicamente e aguardam revisão visual do usuário.
- Classificações permanecem consistentes nos 57 YAMLs; `validate.py` passou. A aprovação do catálogo permanece distinta da validação técnica da geração.
- Os relatórios de extração agora são gerados em HTML interativo, JSON e Markdown. O HTML inclui todos os campos do YAML por produto, status da sincronização, categorias, reclassificações e estado dos arquivos; filtro de texto/categoria/status e impressão. Não executar crawl só para validar o template.
- Relatório de consumo dos agentes disponível em `reports/agents/token-usage-report.html`, gerado de `reports/agents/usage-ledger.jsonl` por `python scripts/report_agent_usage.py`. Retrospecto após esta execução: 22 registros em 10 sessões, 69.732.766 tokens de entrada+saída e 152.362.433.500 nano-AIU; o turno atual está marcado indisponível e não altera as métricas medidas. A atribuição é por tarefa/turno, nunca por arquivo.
- Estilo vigente: Lato Light 300 em `Doce Menu`, cabeçalho, títulos, subgrupos, nomes e preços; Open Sans 400 em descrições e apoio. Títulos de categoria em 22 pt, verde botânico, com ponto âmbar e filete vinho à direita; sem filetes inferiores no cabeçalho recorrente e no texto “Para acompanhar”; nomes rosa queimado, preços champagne 11 pt e filetes verdes sob os itens alinhados à coluna textual; após filetes divisores entre categorias, aplicar respiro vertical de 2 mm. Lato WOFF2 e licença OFL estão em `gerador-cardapio/assets/fonts/`.

## Regras operacionais essenciais

- Todos os agentes devem ler esta memória primeiro e registrar resultados relevantes sem copiar dados completos, imagens, PDFs ou logs.
- Extração: abrir a loja, selecionar `Todos`, coletar URLs e sincronizar `lista-links-produtos.txt`; criar backup quando houver diferenças. Se o crawl vier vazio, preservar o inventário local.
- Produtos com extração confirmada e arquivos válidos podem ser ignorados pelo extrator. Portanto, uma execução do script não prova que todos foram reabertos; o revisor independente deve conferir o inventário completo.
- `python scripts/validate.py` verifica inventário ↔ YAMLs ↔ imagens; não verifica fidelidade à loja nem layout do PDF.
- Para tarefas determinísticas do cardápio, prefira `python scripts/menu_workflow.py catalog|verify|generate` e leia o resumo JSON; investigue logs/fontes completas somente em caso de falha ou mudança de código. Não automatizar extração/sincronização sem solicitação explícita.
- Para alterações feitas por agentes, registre um bloco de tarefa/turno em `reports/agents/usage-ledger.jsonl` e gere `reports/agents/token-usage-report.html`; use métricas exatas quando disponíveis e `null`/indisponível quando não, sem estimar ou distribuir tokens por arquivo. O relatório usa Tailwind CDN.
- Pedido combinado segue fases: extração → validação estrutural → revisão independente → geração do cardápio. Não declarar catálogo revisado sem parecer do revisor.
- Cardápio: Entradas, Pratos e Sobremesas exibem imagem; Bebidas, Vinhos e Espumantes são text-only. Descrição só aparece quando preenchida na fonte.

## Design e paginação vigentes

- A4 retrato; capa branca com logomarca centralizada, sem foto de capa; fotos de comida circulares. Lato Light em títulos, nomes e preços; Open Sans nas descrições e apoio.
- Paleta operacional do guia Italia Taste: fundo `#FFFFFF`, verde `#30745B`, linha de seção `#8E4C4B`, nomes `#A66A79`, ponto `#F7B560`, preços `#D9B875` e descrições `#929292`. Valores são aproximações visuais; manter legibilidade na impressão.
- Seções na ordem Entradas → Pratos → Sobremesas → Bebidas → Vinhos → Espumantes; texto “Para acompanhar” antes da seção de Bebidas, sem filete inferior. Referências externas servem só para inspiração geral; manter identidade e recursos próprios.
- Bebidas: Refrigerantes → Sucos → Água → Cervejas. Vinhos: Tintos → Brancos → Rosés → Taças → Outros → Serviço; produtos alfabéticos dentro de cada grupo. Cervejas, Vinhos e Espumantes fluem sem quebra forçada quando houver espaço.
- Configuração operacional em `knowledge-sources/definitions.yaml`; tokens e especificações em `knowledge-sources/design-system/`; agente e processo completos em `AGENTS.md`, `README.md` e `.github/agents/`.

## Índice da memória

- [decisions.md](decisions.md): decisões duráveis, com status de vigência.
- [runs.md](runs.md): histórico resumido das últimas execuções relevantes.
- [backlog.md](backlog.md): somente pendências abertas e acionáveis.
