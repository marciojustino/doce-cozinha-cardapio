# Memória do projeto — Doce Cozinha

> Leia este arquivo antes de qualquer outra ação. Consulte os documentos relacionados quando necessário e registre somente contexto útil e durável.

## Objetivo e modelo de trabalho

Manter dois domínios coordenados e separados: (1) sincronização, extração e auditoria do catálogo da loja; (2) geração e validação do cardápio físico A4.

- **Orquestrador:** entende o pedido, encaminha e consolida status; não faz scraping nem renderiza o PDF pesado.
- **Extrator:** sincroniza o inventário com a loja, extrai dados e imagens, atualiza os mapeamentos permitidos, valida estrutura e solicita auditoria independente.
- **Revisor:** compara todos os produtos com as páginas atuais da loja; é independente e não altera arquivos.
- **Gerador de cardápio:** produz/valida PDF e HTML usando apenas o catálogo local e as regras visuais.

## Estado atual — 2026-11-26

- Inventário sincronizado: **58 URLs**; última extração: **58/58 confirmados**, 0 erros; validação estrutural: **58 YAMLs e 58 imagens**.
- Revisão independente: **54 conformes, 4 divergências de identidade do slug e 0 não verificáveis**. A divergência apontada é entre o slug do URL e a identidade atual da página; títulos, preços e demais campos reportados conferiram.
- Classificações confirmadas pelo usuário: uma categoria principal por produto e `subcategoria` obrigatória/nula quando não aplicável; `ppb8058` = Entradas, `bbf0650` = Bebidas / Sucos, `ktz5206` = Bebidas / Sucos, `wfu5561` = Vinhos / Espumantes. URLs de `bzu1643`, `mso1177`, `cvs5147` e `ktz5206` confirmadas como intencionais apesar de slugs descritivos desatualizados.
- Cardápio mais recente: **58 itens, A4 retrato, 8 páginas, sem overflow**; ordem Entradas → Pratos → Sobremesas → Bebidas → Vinhos, divisor “Para acompanhar” e títulos de seção em Playfair Display. O usuário revisou e aprovou a versão em 2026-11-26.
- A migração de classificação está concluída em 58 YAMLs; validação estrutural confirmou 58 YAMLs e 58 imagens. Não foi feita nova extração da loja.
- Os relatórios de extração agora são gerados em HTML interativo, JSON e Markdown. O HTML inclui todos os campos do YAML por produto, status da sincronização, categorias, reclassificações e estado dos arquivos; filtro de texto/categoria/status e impressão. Não executar crawl só para validar o template.
- Tipografia vigente: Olivia (`input/marca/Olivia.ttf`) em `Doce Menu` e no cabeçalho recorrente; Playfair Display nos títulos de seção e em `COZINHA ITALIANA · ALMA MINEIRA` / `Doce Cozinha · Lívia Corrêa`; Montserrat em nomes e subgrupos, Open Sans em descrições, preços e apoio.

## Regras operacionais essenciais

- Todos os agentes devem ler esta memória primeiro e registrar resultados relevantes sem copiar dados completos, imagens, PDFs ou logs.
- Extração: abrir a loja, selecionar `Todos`, coletar URLs e sincronizar `lista-links-produtos.txt`; criar backup quando houver diferenças. Se o crawl vier vazio, preservar o inventário local.
- Produtos com extração confirmada e arquivos válidos podem ser ignorados pelo extrator. Portanto, uma execução do script não prova que todos foram reabertos; o revisor independente deve conferir o inventário completo.
- `python scripts/validate.py` verifica inventário ↔ YAMLs ↔ imagens; não verifica fidelidade à loja nem layout do PDF.
- Pedido combinado segue fases: extração → validação estrutural → revisão independente → geração do cardápio. Não declarar catálogo revisado sem parecer do revisor.
- Cardápio: Entradas, Pratos e Sobremesas exibem imagem; Bebidas e Vinhos são text-only. Descrição só aparece quando preenchida na fonte.

## Design e paginação vigentes

- A4 retrato; capa full-bleed com gradiente preto escurecendo a parte inferior, sem borda, logomarca ao lado de `Doce Menu`.
- Seções na ordem Entradas → Pratos → Sobremesas → Bebidas → Vinhos; divisor “Para acompanhar” antes de Bebidas/Vinhos. Referências externas servem só para inspiração geral; manter identidade e recursos próprios.
- Bebidas: Refrigerantes → Sucos → Água → Cervejas. Vinhos: Vinhos → Espumantes → Serviço. Cervejas e Vinhos fluem sem quebra forçada quando houver espaço.
- Configuração operacional em `knowledge-sources/definitions.yaml`; tokens e especificações em `knowledge-sources/design-system/`; agente e processo completos em `AGENTS.md`, `README.md` e `.github/agents/`.

## Índice da memória

- [decisions.md](decisions.md): decisões duráveis, com status de vigência.
- [runs.md](runs.md): histórico resumido das últimas execuções relevantes.
- [backlog.md](backlog.md): somente pendências abertas e acionáveis.
