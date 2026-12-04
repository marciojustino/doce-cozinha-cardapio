# AGENTS — Doce Cozinha

Instruções de projeto para os fluxos de **extração/atualização de produtos** e **geração do cardápio físico A4** da Doce Cozinha. Os domínios são separados: dados da loja não se misturam com renderização do cardápio.

## Memória (obrigatória antes de qualquer ação)
1. Ler `.memory/MEMORY.md` **antes de qualquer outra ação**.
2. Consultar, quando pertinente, `.memory/decisions.md`, `.memory/runs.md` e `.memory/backlog.md`.
3. Atualizar a memória de forma **otimizada**: registrar apenas estado, decisões duráveis, resultados relevantes e pendências (caminhos/comandos). Não duplicar YAMLs, imagens, PDFs ou logs completos. Rotacionar `runs.md` (manter resumo das últimas execuções).

## Separação de agentes (modelo vigente)

| Agente | Escopo | Não faz | Definição |
|---|---|---|---|
| **Orquestrador** | Carrega memória, identifica intenção, delega e consolida status. | Não faz scraping nem gera PDF pesado diretamente. | `.github/agents/orquestrador-doce-cozinha.agent.md` |
| **Extração de produtos** | Ao iniciar, abre a loja, seleciona `Todos` e recupera URLs; consolida `lista-links-produtos.txt`. Extrai apenas itens disponíveis, mantém categoria principal e `subcategoria` em todos os YAMLs (nula quando não se aplica), gera relatório, valida e aciona revisor. | Não gera cardápio nem altera design system/tokens/gerador do PDF. Pode atualizar `knowledge-sources/definitions.yaml` para manter o mapeamento e a ordem de categorias/subcategorias. | `.github/agents/extrator-produtos-loja-doce-cozinha.agent.md` |
| **Cardápio físico** | Gera/valida PDF A4 com design system e regras por categoria. | Não extrai da loja, não atualiza inventário/YAMLs/imagens como parte da geração. | `.github/agents/cardapio-fisico-doce-cozinha.agent.md` |
| **Revisor de extração** (subagente) | Auditoria independente loja vs YAML/imagem/log; parecer por produto. | Não edita arquivos nem executa scripts. | `.github/agents/revisor-extracao-produtos-doce-cozinha.agent.md` |

## Boas-vindas por agente
- **Orquestrador:** `Olá, eu sou o agente principal da Doce Cozinha`
- **Extração:** `Olá, eu sou o agente de extração de produtos da Doce Cozinha`
- **Cardápio físico:** `Olá, eu sou o agente de geração de cardápio físico da Doce Cozinha`

## Contratos e fontes compartilhadas
- **Inventário de loja (fonte única):** `lista-links-produtos.txt` (somente produtos com estoque disponível; indisponíveis são removidos pelo fluxo de extração com evidência).
- **Produtos extraídos (fonte de verdade para cardápio):** `input/products/*.yaml`.
- **Imagens de produto:** `input/products/images/`.
- **Relatórios de extração:** `reports/extraction-errors.log` e `reports/extraction/` (HTML interativo com campos completos dos YAMLs, além dos formatos JSON e Markdown).
- **Validação estrutural compartilhada:** `python scripts/validate.py` (inventário ↔ YAMLs ↔ imagens; não prova fidelidade à loja nem layout do PDF).
- **Design/config do cardápio:** `knowledge-sources/definitions.yaml`, `knowledge-sources/design-system/`.
- **Gerador do cardápio:** `gerador-cardapio/gerar_cardapio.py`, `gerador-cardapio/menu.css`, saídas em `gerador-cardapio/`.
- **Consumo de agentes:** ledger em `reports/agents/usage-ledger.jsonl`, relatório HTML em `reports/agents/token-usage-report.html`, gerador em `scripts/report_agent_usage.py`.

## Registro de consumo de agentes

- Para cada bloco de alteração feito com agentes, registre uma linha JSONL em `reports/agents/usage-ledger.jsonl`, agrupada por tarefa/turno, com data, sessão, turno, resumo, caminhos alterados e métricas separadas por modelo.
- Registre `requests`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `reasoning_tokens` e `total_nano_aiu` conforme os dados exatos fornecidos pela telemetria disponível.
- Se a telemetria estiver parcialmente disponível, use `status: "partial"` e `null` somente para os campos ausentes. Se não estiver disponível, use `status: "unavailable"`, `model: null` e valores `null`; não use zero como substituto e nunca estime.
- Não rateie tokens por arquivo. Todos os arquivos de um mesmo bloco de alteração compartilham o consumo medido do bloco.
- Após atualizar o ledger, execute `python scripts/report_agent_usage.py` para regenerar o relatório HTML. Se não houver mudança nos arquivos do projeto, não crie registro de alteração.
- O relatório usa Tailwind via CDN; sua estilização completa requer conexão à internet.

## Regras de integridade
- Nunca inventar nomes, preços, descrições, ingredientes, categorias ou dados de loja.
- Não declarar etapa concluída sem evidência (comando, artefato, validação, parecer ou inspeção).
- Preservar dados de origem e alterações do usuário fora do escopo solicitado.
- Em pedidos mistos (extrair + gerar cardápio), executar em fases separadas e registrar o estado entre fases.
