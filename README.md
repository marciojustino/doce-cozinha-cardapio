# Doce Cozinha — processo agêntico

Este projeto mantém dois fluxos coordenados, mas separados: **extração e auditoria do catálogo da loja** e **geração do cardápio físico A4**. O orquestrador encaminha cada pedido ao agente responsável; os agentes especializados preservam a fonte dos dados, validam as etapas e registram estado e pendências na memória do projeto.

## Agentes e responsabilidades

| Agente | Responsabilidade | Definição |
|---|---|---|
| Orquestrador | Lê a memória, identifica a intenção, encaminha o pedido e consolida resultados e pendências. Não faz scraping nem renderiza o PDF pesado diretamente. | `.github/agents/orquestrador-doce-cozinha.agent.md` |
| Extrator de produtos | Sincroniza URLs com a loja, extrai dados e imagens, remove itens indisponíveis, infere mapeamentos ausentes, valida a estrutura e solicita revisão independente. | `.github/agents/extrator-produtos-loja-doce-cozinha.agent.md` |
| Revisor de extração | Confere, produto por produto, a página atual da loja contra os YAMLs e evidências. É independente e não altera arquivos. | `.github/agents/revisor-extracao-produtos-doce-cozinha.agent.md` |
| Gerador de cardápio físico | Valida dados e regras visuais e produz o HTML/PDF A4. Não atualiza o catálogo da loja. | `.github/agents/cardapio-fisico-doce-cozinha.agent.md` |

Cada agente de uso direto exibe sua mensagem de boas-vindas definida em `AGENTS.md` e na respectiva especificação.

## Memória e fontes de verdade

- Agentes leem `.memory/MEMORY.md` **antes de qualquer outra ação**; consultam `decisions.md`, `runs.md` e `backlog.md` quando pertinente e registram apenas decisões duráveis, resultados e pendências.
- `lista-links-produtos.txt`: inventário ativo de URLs de produtos.
- `input/products/*.yaml`: dados extraídos e uma categoria principal por produto; todos têm `subcategoria`, que usa `null` quando não se aplica. `input/products/images/`: imagens de produtos.
- `knowledge-sources/definitions.yaml`: ordem de categorias/subcategorias, mapeamentos e configuração operacional do cardápio.
- `knowledge-sources/design-system/`: tokens, tom e especificação de layout.
- `gerador-cardapio/`: gerador, CSS, fontes locais e artefatos HTML/PDF.

## Fluxo de extração e auditoria

Execute a partir da raiz do projeto em um ambiente com acesso à loja:

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
python scripts/extract_products.py
python scripts/validate.py
```

O comando `python scripts/extract_products.py` inicia abrindo a loja `https://loja.infinitepay.io/docecozinhaliviacorrea`, seleciona a categoria `Todos` e coleta as URLs dos produtos. Compara o resultado com `lista-links-produtos.txt`; se houver diferenças, cria um backup em `reports/` e consolida o inventário. Um crawl sem URLs não substitui o inventário local.

Em seguida, o extrator processa os produtos disponíveis. Páginas identificadas como indisponíveis, fora de estoque ou não encontradas são removidas do inventário, do mapeamento e da base local correspondente, com evidência registrada. Cada produto mantém uma única `categoria` principal e um campo `subcategoria` (nulo se não aplicável); produtos não recebem múltiplas categorias, evitando duplicação no cardápio. Para produtos sem classificação mapeada, o extrator tenta inferir uma categoria/subcategoria existente a partir dos dados disponíveis; essa classificação deve ser revisada. Categorias e subcategorias são mapeamentos do projeto, não dados presumidos como extraídos da página quando não há seletor correspondente.

O script tenta usar Chrome headless e recorre ao Chromium do Playwright quando necessário. Executa JavaScript, aguarda o DOM, coleta título, preço, descrição quando disponível e imagem. Avisos e erros são registrados em `reports/extraction-errors.log`; cada execução também produz relatórios HTML interativo, JSON e Markdown em `reports/extraction/`. O HTML apresenta os campos completos dos YAMLs dos produtos, sincronização, classificações, erros/avisos, status dos arquivos e filtros por texto, categoria e status.

Produtos que já têm extração confirmada e arquivos válidos podem ser ignorados pelo extrator para evitar reprocessamento. Portanto, uma execução bem-sucedida do script não significa que todos os produtos foram reabertos ao vivo; a revisão independente verifica todo o inventário atual.

Depois da execução:

1. Leia o resumo, o log e o relatório de extração; verifique status e erros/parciais.
2. Execute `python scripts/validate.py`. Esse validador verifica correspondência entre inventário, YAMLs e imagens; **não confirma** fidelidade à loja nem layout do PDF.
3. Solicite a revisão independente ao agente revisor. Ele compara todos os produtos com as páginas atuais e retorna `CONFERE`, `DIVERGENTE` ou `NÃO VERIFICÁVEL`, sem editar o projeto.
4. Trate divergências e itens não verificáveis como pendências. Não declare o catálogo revisado/aprovado apenas com base no scraper ou no validador.

## Fluxo de geração do cardápio

Quando o pedido for somente gerar ou validar o cardápio, use o catálogo existente e execute:

```bash
python scripts/menu_workflow.py catalog
python scripts/menu_workflow.py verify
python scripts/menu_workflow.py generate
```

O runner executa subprocessos determinísticos e retorna um resumo JSON compacto: `catalog` verifica inventário/YAMLs/imagens; `verify` também executa o pré-check do gerador; `generate` executa as validações e, se passarem, gera HTML/PDF. Use apenas o modo correspondente ao pedido. Para itens incompletos, `--allow-incomplete` só pode ser usado com autorização explícita do usuário e é encaminhado ao gerador.

Esse caminho reduz chamadas repetidas e evita carregar logs extensos no contexto do agente; em sucesso, consulte o resumo. Em falha, use os diagnósticos incluídos para investigar apenas a etapa necessária.

A geração técnica não representa aprovação visual. Apresente o HTML/PDF recém-gerado e aguarde confirmação explícita do usuário antes de registrar a versão como aprovada. O runner não faz scraping nem sincroniza o inventário.

Quando o pedido combinar atualização de catálogo e geração, mantenha as fases separadas: **crawl/extração → validação estrutural → revisão independente → geração do cardápio**, registrando o resultado de cada etapa. Se o usuário autorizar gerar com dados incompletos, `--allow-incomplete` permite ignorar produtos parciais e reporta as exclusões.

## Relatório de consumo de agentes

Alterações feitas com agentes devem ser registradas por bloco de tarefa/turno em `reports/agents/usage-ledger.jsonl`, sem ratear tokens entre arquivos. Inclua as métricas exatas por modelo quando a telemetria as fornecer; use `partial` ou `unavailable` e valores `null` para dados ausentes, nunca estimativas nem zeros substitutos.

Após atualizar o ledger, gere novamente o relatório compartilhável:

```bash
python scripts/report_agent_usage.py
```

O relatório HTML responsivo fica em `reports/agents/token-usage-report.html`, com resumo, filtros, métricas por alteração/modelo e acumulados cronológicos. Ele usa Tailwind via CDN, portanto a estilização completa precisa de conexão à internet. O histórico retrospectivo inclui somente sessões e eventos de consumo preservados na telemetria local.

### Especificação visual vigente

- A base Italia Taste e os refinamentos atuais foram revisados e aprovados pelo usuário em 2026-12-04. Preservar os tokens abaixo nas próximas gerações; só alterar mediante solicitação explícita.
- PDF em formato **A4 retrato**, com fundo branco, abertura editorial limpa, logomarca original centralizada e paginação sem overflow.
- **Lato Light** nos títulos de seção e `Doce Menu`, nomes de produtos, subgrupos e preços; **Open Sans regular** em descrições, assinaturas da capa e textos de apoio. As fontes WOFF2 são locais; a licença OFL da Lato fica em `gerador-cardapio/assets/fonts/OFL-Lato.txt`.
- Títulos de categoria em verde botânico de 22 pt, com ponto âmbar e filete vinho à direita; sem filete inferior no cabeçalho recorrente ou em “Para acompanhar”. Nomes em rosa queimado, descrições cinza, preços champagne em 11 pt sem negrito e separadores verdes alinhados à coluna textual. Categorias após filetes divisores têm 2 mm de respiro vertical. Tokens e medidas estão em `knowledge-sources/definitions.yaml`.
- Entradas, Pratos e Sobremesas: foto local circular, nome, descrição somente se houver na fonte e valor. Bebidas, Vinhos e Espumantes: nome, descrição somente se houver e valor, sem imagem.
- Categorias e sequências seguem `knowledge-sources/definitions.yaml`; Vinhos segue Tintos → Brancos → Rosés → Taças → Outros → Serviço; Espumantes é categoria principal. Produtos são ordenados alfabeticamente dentro de cada grupo.
- Bebidas, Vinhos e Espumantes fluem sem quebra forçada quando houver espaço.

## Artefatos e integridade

- Relatórios e logs de extração: `reports/extraction/` e `reports/extraction-errors.log`.
- Saída padrão do cardápio: `gerador-cardapio/menu-livia-correa.pdf` e `gerador-cardapio/menu-livia-correa.html`.
- Nunca invente ou complete nomes, descrições, ingredientes, preços ou categorias. Preserve alterações do usuário fora do escopo.
- Não declare uma etapa concluída sem evidência do comando, artefato, validação, parecer ou inspeção correspondente.

As instruções de coordenação e contratos comuns estão em `AGENTS.md`; cada arquivo de agente contém o procedimento detalhado do seu domínio.
