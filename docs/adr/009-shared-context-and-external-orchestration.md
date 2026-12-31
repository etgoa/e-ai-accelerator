# ADR-009: Contexto compartilhado versionado e orquestração externa consultiva

Data: 2026-12-31
Autor: agy (architect / planner)
Revisão: 3 (esclarece leitor de contexto somente leitura em SC-1 após re-revisão do copilot)
Status: Proposto, aguardando revisão independente e aprovação humana

## Contexto e problema

O uso do `e-ai-accelerator` em múltiplos projetos revelou fragmentação de contexto entre sessões locais (`agy`, `codex`, `copilot`) e participantes externos como o ChatGPT. Quando uma sessão sofre compactação ou troca de agente, decisões previamente aprovadas perdem visibilidade e voltam a ser discutidas. O `SESSION-CONTEXT.md` atual registra apenas o estado da última entrega, enquanto o `shared/DECISIONS.md` guarda decisões técnicas do próprio accelerator. Falta um registro versionado por projeto para decisões aprovadas e um protocolo estruturado para trocar contexto entre o ambiente local e clientes remotos sem ampliar permissões nem duplicar o `orchestrator`.

A solução precisa preservar integralmente os contratos existentes: `docs/contracts/session-event-v1.schema.json` restringe `actor` a `agy`, `codex`, `copilot` e `human` com `additionalProperties: false` e teto de 4096 bytes; `shared/DOMAIN_INDEX.md` proíbe conteúdo específico de projetos consumidores no repositório compartilhado; e o ADR-007 define que o ChatGPT atua apenas com leitura autorizada sobre resumos sanitizados, sem executar comandos nem aprovar liberações.

## Decisões propostas

### 1. Registro de decisões versionado por projeto

Cada projeto consumidor mantém seu próprio arquivo canônico em `<project>/docs/context/decisions.json`, versionado no Git do projeto. Decisões de negócio, produto ou estilo de um projeto nunca entram em `e-ai-accelerator/shared/`.

O formato JSON usa schema fechado (`docs/contracts/decision-registry-v1.schema.json`), validado apenas com a biblioteca padrão do Python (sem dependências externas como PyYAML). Cada entrada contém:

- `id`: identificador estável no formato `DEC-NNN`.
- `title`: título curto da decisão.
- `status`: `proposed`, `approved`, `superseded` ou `deprecated`.
- `scope`: área afetada no projeto (`architecture`, `api`, `data`, `ui`, `infra`, `process` ou `product`).
- `decision`: resumo objetivo do que foi decidido.
- `rationale`: motivação técnica ou operacional.
- `constraints`: lista de restrições que implementadores devem respeitar.
- `approved_by`: ator ou responsável pela aprovação (`human` ou registro referenciado).
- `approved_at`: timestamp UTC (`YYYY-MM-DDTHH:MM:SSZ`) quando `status` for `approved`, `superseded` ou `deprecated`.
- `supersedes`: identificador anterior substituído, quando aplicável.
- `references`: caminhos relativos no repositório do projeto ou referências de PR/Issue.

Projetos sem `docs/context/decisions.json` continuam funcionando normalmente. Os comandos de contexto degradam para leitura apenas de `SESSION-CONTEXT.md` e do estado Git local, emitindo aviso explícito de que não há registro de decisões ativo.

### 2. Context bootstrap e context snapshot determinísticos

Adicionar um subgrupo `orchestrator context` na CLI Python. Os subcomandos `bootstrap`, `snapshot` e o modo padrão de `reconcile` são estritamente observacionais e nunca chamam `handoff.locked` (que abre `e-ai-handoff.lock` com `a+b` e cria arquivo), `handoff.reconcile` nem `lifecycle.inspect_session`. A função `lifecycle.inspect_session` permanece exclusiva para diagnóstico de encerramento (`session inspect` e `session close`), porque exige `Status: done`, sinaliza `handoff_not_done` em sessões ativas e não expõe `roster`, `active_goal` nem linhas de tarefas abertas.

Em vez disso, `orchestrator/context_store.py` implementa um leitor de contexto somente leitura dedicado:

- Identidade Git e state home: reutiliza `lifecycle.local_worktree` (com `Worktree.find` offline e bloqueio de `GIT_*`), `lifecycle.state_home`, `lifecycle.check_home` e `rev-parse --verify HEAD` offline (tratando HEAD `unborn:`).
- Leitor de handoff ativo (`read_handoff_context`): lê `SESSION-CONTEXT.md` diretamente (UTF-8-SIG, arquivo regular não symlink, leitura limitada), aceita sessões ativas em qualquer estado válido (`planning`, `in_progress`, `awaiting_review`, `changes_requested`, `review_complete`, `awaiting_human`, `blocked`, `done`) sem emitir `handoff_not_done`, extrai cabeçalho (suportando os formatos atuais de `Branch / HEAD State`, incluindo `` `<branch>` at `<sha>` `` com anotação adicional, `<branch>` puro, `detached:<sha>` e `unborn:<branch>`), tabela `Active Session Roster` (`roster`), trecho limitado de `Current Goal & Scope` (`active_goal`) e `handoff_hash`.
- Leitor imutável de SQLite (`read_runtime_context`): quando `orchestrator.db` existe sem sidecars `-wal`, `-shm` ou `-journal`, abre exclusivamente com `?mode=ro&immutable=1` e `PRAGMA trusted_schema=OFF`, valida `PRAGMA user_version` e compara `stat` antes e depois da leitura. Consulta `sessions.roster`, linhas `(id, role, status)` de `tasks` onde `status != 'done'` ordenadas por `id` (sem ler `prompt` nem `binding`) e contagem de `handoff_sync`. Se houver sidecars ativos ou mutação concorrente, emite aviso (`runtime_unavailable` ou `runtime_changed`) sem criar lock ou WAL.

- `context bootstrap`: prepara um pacote inicial mínimo para uma sessão nova, retomada após compactação ou troca de agente. Reúne identidade Git (`repository`, `worktree`, `branch`, `head_sha`), cabeçalho e roster de `SESSION-CONTEXT.md`, objetivo ativo, decisões com `status == "approved"` de `docs/context/decisions.json` e resumo de tarefas abertas sem prompts brutos.
- `context snapshot`: gera a mesma fotografia em JSON estruturado e visão Markdown compacta, dentro de um orçamento configurável (`budget_bytes`, padrão 8192 bytes para o bloco Markdown) e filtro opcional de escopo (`scope_filter`). O cabeçalho inclui `snapshot_hash`, `decisions_hash`, `handoff_hash` e `head_sha`. Quando o conteúdo excede o orçamento, decisões `approved` marcadas no escopo ativo e o cabeçalho de handoff têm prioridade; itens excedentes viram ponteiros de caminho com contagem.

Cálculo determinístico do `snapshot_hash`:

- Serialização canônica: `json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")`, precedida pelo prefixo de domínio `b"context-snapshot-v1\0"` e resumida com SHA-256 hexadecimal.
- Campos incluídos em `canonical_payload`: `schema_version`, `repository`, `worktree`, `branch`, `head_sha`, `handoff_hash`, `decisions_hash` (`null` quando ausente), `roster`, `active_goal`, `budget_bytes`, `scope_filter`, `approved_decisions` (ordenadas por `id`), `open_tasks_summary` (ordenadas por `id`) e `omitted_counts`.
- Campos excluídos do hash (voláteis ou diagnósticos): `generated_at`, o próprio `snapshot_hash` e `warnings`.
- Dois snapshots gerados em instantes diferentes sobre o mesmo estado e com os mesmos parâmetros (`budget_bytes`, `scope_filter`) produzem o mesmo `snapshot_hash`.

Nenhum snapshot inclui `tasks.prompt`, `tasks.binding`, `handoff_sync.payload`, caminhos de credenciais, variáveis de ambiente ou conteúdo de arquivos `.env`, `*.pem` ou `*.key`.

### 3. Reconciliação de contexto

Adicionar `orchestrator context reconcile` em modo estritamente observacional por padrão, separando leitura de reparo explícito:

- Modo padrão (`context reconcile`): usa o leitor de contexto somente leitura dedicado (`lifecycle.local_worktree`, `read_handoff_context` e `read_runtime_context`), sem chamar `lifecycle.inspect_session`, `handoff.locked` nem `handoff.reconcile`, para comparar quatro fontes: estado Git atual, `SESSION-CONTEXT.md`, `docs/context/decisions.json` e o `orchestrator.db` local (quando presente e sem sidecars WAL ativos). Emite apenas diagnóstico com códigos estruturados (`handoff_revision_drift`, `roster_mismatch`, `decision_registry_invalid`, `decision_conflict`, `snapshot_stale`, `pending_handoff_sync` e `unfinished_tasks`) e recomendações. Nunca cria lock nem altera arquivos ou filas. Diagnósticos de encerramento continuam separados em `lifecycle.inspect_session`.
- Operações explícitas de reparo e escrita: a recuperação de publicação interrompida permanece delegada ao comando explícito `orchestrator handoff reconcile` (ou a futura flag mutável explícita sob `handoff.locked`). Qualquer atualização de `SESSION-CONTEXT.md` ou promoção de decisão de `proposed` para `approved` exige ação explícita confirmada pelo operador humano com hash esperado.

### 4. ChatGPT como participante externo consultivo

Modelar `chatgpt` em uma constante separada (`EXTERNAL_ACTORS = ("chatgpt",)`), mantendo `orchestrator/models.py:ACTORS` e `docs/contracts/session-event-v1.schema.json` inalterados. Isso evita quebrar bancos, testes ou contratos v1 já adotados.

A integração opera em dois canais com falha fechada:

- Canal offline (disponível após implementação de SC-3): `context export --for chatgpt` gera um pacote sanitizado contendo o snapshot atual, `base_snapshot_hash`, `base_decisions_hash` (`null` quando ausente), `base_head_sha` (SHA de 40/64 hex ou `null` em HEAD `unborn`) e o campo opcional `model_recommendation` (omitido ou `null` enquanto o catálogo de SC-4 não estiver disponível, e preenchido quando SC-4 existir). Na volta, `context import --from chatgpt <arquivo>` valida um envelope JSON fechado contendo obrigatoriamente `base_snapshot_hash` e `base_head_sha` (além de `base_decisions_hash` opcional), `proposed_decisions`, `plan_suggestions` e `open_questions`. A validação compara `base_head_sha` com o `HEAD` atual, `base_snapshot_hash` com o hash recalculado do snapshot local sob os mesmos parâmetros e `base_decisions_hash` (quando informado) com o hash atual de `decisions.json`. Qualquer divergência retorna `stale_conflict` com os códigos específicos (`head_sha_drift`, `snapshot_hash_drift`, `decisions_hash_drift`) e gera apenas prévia de conflito para revisão humana. Nenhuma sugestão importada altera `decisions.json`, `SESSION-CONTEXT.md` ou tarefas automaticamente.
- Canal compartilhado via GitHub: no sentido de leitura, o operador humano versiona e envia manualmente `docs/context/decisions.json` e snapshots sanitizados para o repositório privado do projeto, permitindo leitura pelo ChatGPT com acesso concedido pelo proprietário. Do lado local, a verificação de estado remoto reutiliza `orchestrator github verify` (6A.1/6A.2), que opera em `https://api.github.com` com permissões somente leitura e escopo de um repositório. No sentido de escrita (publicação de resumos em Issue privada), o projeto continua restrito ao contrato de `orchestrator/github_bridge.py` até que o incremento 6B seja qualificado e aprovado separadamente.

Em conformidade com o ADR-007, comentários ou respostas vindas do GitHub ou do ChatGPT são tratados como dados não confiáveis. Nunca disparam execução local, alteração de roster, push, merge, deploy ou limpeza de worktree.

## Alternativas consideradas e rejeitadas

- Usar YAML para o registro de decisões: exigiria biblioteca de terceiros fora da `stdlib`, contrariando o padrão de zero dependências do `orchestrator` e dos testes.
- Armazenar decisões de projetos consumidores em `e-ai-accelerator/shared/`: violaria `shared/DOMAIN_INDEX.md`, misturaria domínios distintos e exporia dados de um projeto em sessões de outros.
- Adicionar `chatgpt` diretamente ao enum `actor` de `session-event-v1.schema.json`: quebraria compatibilidade com o contrato v1 congelado e sugeriria erroneamente que o ChatGPT integra o roster local executável.
- Permitir escrita direta do ChatGPT ou interpretação automática de comandos em comentários de Issue: violaria o ADR-007, os guardrails em `guardrails/policy.json` e a autoridade exclusiva do `release-approver` humano.

## Consequências e compatibilidade

- Projetos consumidores atuais não precisam migrar imediatamente; a adoção de `docs/context/decisions.json` é opcional e incremental.
- Sessões compactadas ou transferidas entre `agy`, `codex` e `copilot` recuperam o mesmo conjunto de decisões aprovadas e hashes verificáveis em um único comando.
- Os contratos ADR-001 a ADR-008, `DENY_GIT_PUSH_ORIGIN`, `release-approver == human` e o bloqueio do incremento 6B permanecem intactos.
- O custo adicional é manter `decisions.json` atualizado quando o humano aprova uma decisão relevante e executar a validação manual na importação de pacotes do ChatGPT.
