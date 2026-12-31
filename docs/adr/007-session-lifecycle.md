# ADR-007 — Encerramento local e acompanhamento por Issue privada

Proposto em 30/12/2026 por Codex (planner). A decisão cabe ao responsável humano.

## Problema

O orchestrator da Fase 2 controla tentativas de tarefas. Seu roster pode sobreviver ao processo. Um registro de sessão, um lease vencido ou um arquivo marcado como concluído não comprovam que todos pararam. O arquivo atual fica na própria árvore que se pretende retirar. O histórico de tarefas contém prompts e não serve como mensagem para terceiros.

## Decisão proposta

Ampliar a CLI Python em modo assistido. A sessão recebe identidade própria por execução. O SQLite local guarda transições, evidências e entregas pendentes. A mesma transação confirma o fato e enfileira seu evento. Um arquivo externo verificado permite concluir o encerramento mesmo sem GitHub. A remoção continua sendo uma decisão posterior por worktree, em outra operação humana.

O agente estratégico, por exemplo ChatGPT com acesso de leitura concedido pelo proprietário, acompanha uma Issue privada por projeto. Só recebe resumos autorizados. Não há leitor de comandos, sincronização de comentários para o executor, credencial compartilhada ou promessa de acompanhamento automático. Um pedido de aprovação apenas aponta uma pendência. A autorização continua no controle humano existente.

## Alternativas e custos

- Um script independente duplicaria a identidade, os locks e a recuperação da Fase 2. Hooks de saída falham em interrupções e dependem do cliente, inclusive no Windows (ADR-006).
- Usar o GitHub como fonte primária tornaria o fechamento dependente da rede. Publicar o handoff inteiro revelaria contexto privado. Um serviço central exigiria outra fronteira de confiança.
- A fila local exige retenção, recuperação e reconciliação de entregas incertas. Não garante entrega única nem coordena clones em máquinas distintas. Hash detecta corrupção, sem proteger contra adulteração por quem controla o perfil. GitHub pode mudar de visibilidade depois do envio. Projetos que exigem sigilo permanente devem manter a ponte desligada.

## Consequências

Manter ADR-003 a ADR-006, os limites de shared/BUDGET.md, o catálogo MCP e DENY_GIT_PUSH_ORIGIN intactos. Nenhum hook, perfil ou permissão muda. O arquivo externo contém o original completo e exige armazenamento privado. A política atual de arquivo interno continua disponível para uso legado. Adoção do novo fluxo depende de aprovação do [plano](../plans/session-lifecycle.md), inclusive da futura atualização das instruções de handoff.
