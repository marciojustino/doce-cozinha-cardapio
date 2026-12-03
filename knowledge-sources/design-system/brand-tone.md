# Tom e diretrizes de marca — Doce Cozinha

## Posicionamento
- **Essência:** cozinha afetiva com apresentação cuidadosa — encontro entre aconchego e sofisticação.
- **Experiência desejada:** conquistar o cliente pelos olhos antes do paladar, com calma, clareza e desejo.

## Público
- Clientes da Doce Cozinha em contexto intimista.
- Perfil mais exigente e requintado: valoriza qualidade percebida, legibilidade, equilíbrio visual e detalhes bem acabados.

## Princípios visuais
1. **Calor refinado:** paleta quente (cremes, marrons, terracota) equilibrada por verdes profundos e dourados discretos; evitar cores saturadas ou contrastes agressivos.
2. **Hierarquia serena:** categorias bem marcadas, nomes e preços fáceis de localizar, descrições concisas e opcionais.
3. **Respiro e elegância:** margens generosas, ritmo consistente entre itens, poucos elementos competindo por atenção.
4. **Autenticidade artesanal:** detalhes que remetam ao cuidado da casa (texturas suaves, linhas finas, tipografia com personalidade) sem poluir.
5. **Impressão profissional:** alto contraste de leitura, imagens nítidas e bem recortadas, paginação A4 sem overflow.
6. **Referências com identidade própria:** usar apenas princípios gerais de hierarquia e ritmo visual; manter a paleta, tipografia, fotografia e elementos gráficos próprios da Doce Cozinha.

## Linguagem e conteúdo
- Não inventar descrições, ingredientes, categorias ou preços; usar exclusivamente os dados em `input/products/*.yaml`.
- Descrição exibida somente quando preenchida na fonte.
- Nomenclatura e acentuação preservadas conforme os arquivos de produto.

## Aplicação no cardápio físico
- **Cabeçalho/capa:** imagem intimista com gradiente vertical que esmaece suavemente para garantir leitura; logomarca ao lado do título `Doce Menu`.
- **Corpo:** organização por categoria (`categoria -> itens`) na ordem definida em `knowledge-sources/definitions.yaml`.
- **Títulos de seção:** Playfair Display; nomes de produtos, subgrupos e descrições preservam suas famílias tipográficas próprias.
- **Itens com imagem:** Entradas, Pratos e Sobremesas — imagem, nome, descrição (se houver) e valor.
- **Itens sem imagem:** Bebidas e Vinhos — nome, descrição (se houver) e valor, em leitura tipográfica clara.