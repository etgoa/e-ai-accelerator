# Shared Context e orquestração inteligente no `e-ai-accelerator`

Data: 2026-12-31
Autor: agy (architect / planner)
Revisão: 3 (esclarece leitor de contexto somente leitura em SC-1 após re-revisão do copilot)
Status: Proposto, aguardando revisão independente (Copilot CLI ou Codex) e aprovação humana
Base analisada: branch `docs/quickstart-from-project` em `9483eab` (`main` em `9595016`, pós PR #1 `b647f88` e PR #2 `9595016`)

## 1. Diagnóstico da arquitetura atual

O `e-ai-accelerator` já entrega uma base local sólida em Python (`stdlib` apenas, sem dependências externas) e documentação versionada. O ambiente inspecionado neste checkout (Windows 11 ARM64, Python 3.12 ARM64, `agy 1.6.7`, `gh` instalado) confirma o seguinte estado operacional:

- Regras e padrões em `shared/`: `ENGINEERING_PLAYBOOK.md`, `ROLES_AND_HANDOFFS.md`, `FULLSTACK_KNOWLEDGE_BASE.md`, `DOMAIN_INDEX.md` (proíbe glossários ou decisões de projetos consumidores no repositório compartilhado), `MCP_REGISTRY.md`, `MEMORY.md`, `DECISIONS.md` (ADR-001 a ADR-006), `TEAM_MEMORY.md` e `BUDGET.md`. O `BUDGET.md` atual controla apenas o tamanho de arquivos de instrução (24.000 bytes / 20.000 tokens no AGY, 32.768 bytes no Codex e teto de autoria de 4 KB por `AGENTS.md`).
- Telemetria de cota já existente em `shared/personal/statusline.py`: implementa coleta assíncrona com lock e cache em arquivo (TTL de 120 segundos) sobre `agy usage --json` (que leva cerca de 37 a 45 segundos), separando os pools `Gemini Models` e `Claude and GPT models` nas janelas `5h` e `weekly`.
- Guardrails em `guardrails/`: `policy.json`, `core.py`, `adapters.py` e `attribution.py`. `DENY_GIT_PUSH_ORIGIN` e o bloqueio de leitura de credenciais continuam ativos. No Windows, os hooks do AGY permanecem com `"enabled": false` por causa do ADR-006 (flashes de console via `cmd /c`).
- Bootstrap de projetos em `scripts/init_project.py` e `templates/project/`: mescla `AGENTS.md` com blocos delimitados, preserva `SESSION-CONTEXT.md` existente e audita `.gitignore`.
- Orquestrador local em `orchestrator/`:
  - `models.py`: `ROLES = ("architect", "planner", "implementer", "test-lead", "reviewer", "release-approver")`, `ACTORS = ("agy", "codex", "copilot", "human")` e cinco presets de roster (`agy-arch-codex-impl`, `codex-arch-agy-impl`, `tri-tool`, `solo-agy`, `solo-codex`).
  - `store.py`: SQLite em modo WAL com `PRAGMA trusted_schema=OFF`, `PRAGMA foreign_keys=ON`, collation `e_ai_writer_v1` e tabelas legadas `sessions`, `tasks` (`id, worktree, role, prompt, status, attempt, fence, expires, binding`), `events` e `handoff_sync`.
  - `router.py`: 20 linhas. Sempre devolve `mode: "assist"` com tarefa e roster, sem classificação, seleção de modelo, segregação de revisão ou leitura de orçamento.
  - `handoff.py`: identidade de worktree (`Worktree.find`), lock privado (`e-ai-handoff.lock`), publicação atômica com hash esperado (`publish`) e reconciliação de gravação interrompida (`reconcile`).
  - `lifecycle.py`, `closure.py`, `archive.py`, `eligibility.py`: inspeção offline somente leitura (`session inspect`), fechamento recuperável com arquivo externo privado (`session close` / `session rescue`) e parecer de elegibilidade de worktree (`worktree identity` / `worktree eligibility`).
  - `telemetry.py` e `telemetry_db.py`: migrações SQLite `user_version` `0 -> 1` (`runs`, `participants`, `facts`, `quarantine` e 12 triggers de guarda) e `1 -> 2` (`receipts`, `runs.state` com `open`, `closing`, `archived`, `runs.proof` e triggers de reserva). Ponto crítico: `telemetry_db.version(db)` rejeita qualquer `user_version` fora de `(0, 1, 2)` e exige igualdade exata do SQL dos 12 triggers em `sqlite_master`. O contrato `docs/contracts/session-event-v1.schema.json` fecha `actor` em `["agy", "codex", "copilot", "human"]` com `additionalProperties: false` e limite de 4096 bytes.
  - `github_bridge.py`: simulador offline de ponte para Issue privada (incremento 3), com fila em memória e relógio virtual. Sem transporte real nem fila persistente.
  - `github_read.py`, `github_live.py`, `github_qualification.py`, `scripts/github_app_6a1_issuer.mjs` e `scripts/github_app_config.mjs`: qualificação sintética (`github qualify`) e leitura fixa em `https://api.github.com` (`github verify`, 11 leituras, escopo de um repositório, permissões `contents`, `metadata` e `pull_requests` somente leitura, topologias `merge_at_tip` e `merge_plus_one`). A 6A.2 RC generalizou a configuração do emissor por JSON local fora do Git e publicou a documentação em GitHub Pages (`https://etgoa.github.io/e-ai-accelerator/`). `authorized`, `lifecycle_clearance` e `bridge_enabled` permanecem `false`; o incremento 6B (escrita) segue desabilitado e fora deste escopo.
- Baseline de verificação registrado na 6A.2 (`docs/release-status.md` e `SESSION-CONTEXT.md`): 135/135 testes Python (`unittest`), 31/31 em `test_github_read.py`, 4/4 testes Node em `scripts/github_app_config.test.mjs` e `github qualify` retornando `local_pass` (9 leituras sintéticas e 15 redirects bloqueados). No CI (`.github/workflows/validate.yml`), o job Linux roda a suíte Python completa e o job Windows roda `test_github_read.py`, `github qualify` e checagens Node/JSON/PowerShell, porque os testes de arquivo NTFS (`test_archive.py` e `test_eligibility.py`) dependem de DACLs específicas que runners Windows hospedados e sandboxes restritos não reproduzem.

## 2. Gap analysis

| Frente | Estado atual | Lacuna identificada | Impacto operacional | Componente base a reutilizar |
| :--- | :--- | :--- | :--- | :--- |
| A. Shared Context | `SESSION-CONTEXT.md` registra apenas o turno recente; `shared/DECISIONS.md` guarda decisões do accelerator; `handoff.py` e `lifecycle.py` validam hash e Git. | Falta um registro versionado de decisões por projeto (`docs/context/decisions.json`), bootstrap e snapshot com orçamento de tamanho, e comando de reconciliação unificado. | Perda de continuidade após compactação ou troca de agente e rediscussão de decisões já aprovadas (Problema 1). | `handoff.py`, `lifecycle.py`, `store.py`, `scripts/init_project.py`. |
| B. External Orchestration | `ACTORS` cobre apenas `agy`, `codex`, `copilot` e `human`; `github_live.py` faz leitura fixa (6A.1/6A.2); `github_bridge.py` é apenas simulador (incremento 3). | Falta protocolo estruturado de exportação e importação para ChatGPT como participante externo consultivo, com detecção de snapshot obsoleto e uso seguro do GitHub como canal de leitura. | Fragmentação entre sessões remotas no ChatGPT e o checkout local, gerando retrabalho e cópia manual desestruturada (Problema 1). | `github_live.py`, `github_bridge.py`, `telemetry.py`, `session-event-v1.schema.json`. |
| C. Intelligent Task Routing | `router.py` devolve sempre `assist` com tarefa e roster; `PRESETS` são estáticos. | Falta classificação por complexidade, risco, capacidade e escopo; falta segregação automática `implementer != reviewer`; falta escalonamento determinístico. | Tarefas simples chegam ao agente ou nível errado; risco de concentrar implementação e revisão no mesmo ator (Problemas 1 e 2). | `router.py`, `models.py`, `store.py`. |
| D. Model & Budget Awareness | `shared/BUDGET.md` limita apenas tamanho de instruções; `statusline.py` já consulta `agy usage --json` em cache assíncrono. | Não há catálogo de modelos por tier e pool de franquia, nem sinalização de pressão de cota para `openai-shared` (ChatGPT/Codex) e `github-copilot`, nem receitas manuais quando não há flag CLI. | Consumo acelerado da franquia compartilhada entre ChatGPT e Codex em tarefas que não exigem modelos premium (Problema 2). | `shared/personal/statusline.py`, `shared/BUDGET.md`, `store.py` (em SC-6). |

## 3. Proposta arquitetural

### Visão geral

```mermaid
flowchart TB
    Human["Operador humano (release-approver)"]
    ProjDocs["Projeto consumidor: SESSION-CONTEXT.md e docs/context/decisions.json"]
    CLI["orchestrator CLI (context, budget, task route/dispatch)"]
    Core["Infraestrutura existente: handoff.py, lifecycle.py, store.py, telemetry.py"]
    Cat["shared/MODEL_CATALOG.json e shared/ROUTING_POLICY.json"]
    Usage["Cache assíncrono de cota (padrão statusline.py) e pressão manual"]
    Ext["ChatGPT externo (export/import sanitizado)"]
    GH["GitHub privado: 6A.1/6A.2 leitura fixa; 6B permanece bloqueado"]
    DB["SQLite WAL local (v0/v1/v2 agora; v3 opt-in em SC-6)"]

    Human --> CLI
    Human --> Ext
    ProjDocs --> CLI
    Cat --> CLI
    Usage --> CLI
    CLI --> Core
    Core --> DB
    CLI --> Ext
    Ext -.->|"Leitura manual de arquivos versionados"| GH
    Core -->|"github verify (somente leitura)"| GH
```

### Reuso, extensão e novos módulos

| Componente | Ação | Motivo |
| :--- | :--- | :--- |
| `orchestrator/handoff.py` e `orchestrator/lifecycle.py` | Reutilizar sem duplicar (leitura separada de encerramento e reparo) | Comandos de contexto reutilizam `lifecycle.local_worktree`, `lifecycle.state_home` e `lifecycle.check_home`. `lifecycle.inspect_session` permanece separado como diagnóstico de encerramento (exige `Status: done` e não expõe `roster` nem linhas de tarefas abertas). `handoff.locked`, `handoff.publish` e `handoff.reconcile` ficam reservados a operações explícitas de escrita ou reparo. |
| `orchestrator/github_live.py` e `scripts/github_app_6a1_issuer.mjs` | Reutilizar como canal de leitura | Já provaram 11 leituras fixas em `https://api.github.com` com escopo de um repositório (6A.1/6A.2). |
| `orchestrator/github_bridge.py` | Reutilizar contrato (sem ativar rede) | Mantém formato fixo de comentários e deduplicação para quando 6B for aprovado separadamente. |
| `shared/personal/statusline.py` | Reutilizar padrão e extrair leitor de cache | Evita chamar `agy usage --json` (~37 a 45 s) de forma síncrona durante roteamento ou bootstrap. |
| `orchestrator/models.py` | Estender com `EXTERNAL_ACTORS` | Adiciona `chatgpt` como participante consultivo sem alterar `ACTORS` nem quebrar `session-event-v1.schema.json`. |
| `orchestrator/router.py` e `orchestrator/cli.py` | Estender | Adiciona subcomandos `context`, `budget` e enriquecimento consultivo `routing` em `task dispatch` (modo `assist`). |
| `scripts/init_project.py` | Estender com flag opt-in | Cria `docs/context/decisions.json` vazio apenas quando solicitado (`--with-context-registry`), preservando projetos existentes. |
| `orchestrator/context_store.py` (novo, SC-1 a SC-3) | Criar | Leitor de contexto somente leitura dedicado (`read_handoff_context` para sessões ativas e `read_runtime_context` imutável via `?mode=ro&immutable=1` para `roster`, `open_tasks_summary` sem `prompt`/`binding` e contagem de `handoff_sync`), validação do `decisions.json`, montagem de bootstrap/snapshot com orçamento em bytes, reconciliação e export/import sanitizado. |
| `orchestrator/budget.py` (novo, SC-4) | Criar | Carregamento de `MODEL_CATALOG.json` + sobrescrita local, leitura de cache `agy usage` e sinalização manual de pressão por pool. |
| `docs/contracts/decision-registry-v1.schema.json` (novo, SC-1) | Criar | Contrato JSON Schema fechado para `<project>/docs/context/decisions.json`. |
| `docs/contracts/external-handoff-v1.schema.json` (novo, SC-3) | Criar | Contrato JSON Schema fechado para envelopes exportados/importados com o ChatGPT. |
| `shared/MODEL_CATALOG.json` e `shared/ROUTING_POLICY.json` (novos, SC-4/SC-5) | Criar | Inventário declarativo de modelos/pools/modos de seleção e regras determinísticas de roteamento e escalonamento. |
| `orchestrator/telemetry_db.py` e `docs/contracts/session-event-v2.schema.json` (SC-6) | Estender de forma opt-in | Migração v2 -> v3 com backup prévio, preservação dos 12 triggers e tabelas `context_snapshots`, `routing_decisions`, `quota_observations`, `budget_pressure`. |

### Contratos de dados propostos

1. `docs/contracts/decision-registry-v1.schema.json` (por projeto em `<project>/docs/context/decisions.json`):
   - Topo: `schema_version` (`1`), `project_id` (opcional, opaco ou nome local do repositório), `updated_at` (UTC) e `decisions` (array).
   - Item: `id` (`^DEC-[0-9]{3,}$`), `title`, `status` (`proposed | approved | superseded | deprecated`), `scope` (`architecture | api | data | ui | infra | process | product`), `decision`, `rationale`, `constraints` (array de strings), `approved_by`, `approved_at` (UTC quando aplicável), `supersedes` (opcional) e `references` (caminhos relativos ou referências de PR/Issue).
   - Validação local com `stdlib` Python (sem PyYAML), seguindo o mesmo padrão de `orchestrator/telemetry.py:validate`.

2. `context-snapshot-v1` (saída de `orchestrator context snapshot`):
   - Campos JSON: `schema_version`, `snapshot_hash` (SHA-256 canônico), `generated_at`, `repository`, `worktree`, `branch`, `head_sha`, `handoff_hash`, `decisions_hash` (`null` quando ausente), `roster`, `active_goal`, `budget_bytes`, `scope_filter`, `approved_decisions` (ordenadas por `id`, filtradas por escopo e orçamento), `open_tasks_summary` (ordenadas por `id`, apenas IDs, papéis e status, sem `prompt` nem `binding`), `omitted_counts` e `warnings`.
   - Cálculo determinístico de `snapshot_hash`: SHA-256 hexadecimal sobre `b"context-snapshot-v1\0"` seguido de `json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")`. `canonical_payload` inclui `schema_version`, `repository`, `worktree`, `branch`, `head_sha`, `handoff_hash`, `decisions_hash`, `roster`, `active_goal`, `budget_bytes`, `scope_filter`, `approved_decisions`, `open_tasks_summary` e `omitted_counts`. Campos voláteis ou diagnósticos ficam excluídos do hash: `generated_at`, `snapshot_hash` e `warnings`.
   - Visão Markdown compacta com teto padrão de 8192 bytes, pronta para colar após compactação ou troca de agente.

3. `docs/contracts/external-handoff-v1.schema.json` (export e import ChatGPT):
   - Exportação: `direction: "export"`, `target: "chatgpt"`, `base_snapshot_hash`, `base_decisions_hash` (`null` quando ausente), `base_head_sha` (SHA de 40/64 hex ou `null` em HEAD `unborn`), `model_recommendation` opcional (omitido ou `null` enquanto SC-4 não existir; preenchido com pool, tier, esforço e instrução manual quando SC-4 estiver disponível) e `snapshot` sanitizado.
   - Importação: `direction: "import"`, `source: "chatgpt"`, `base_snapshot_hash` (obrigatório), `base_head_sha` (obrigatório), `base_decisions_hash` (opcional), `proposed_decisions` (no formato `proposed`), `plan_suggestions`, `open_questions` e `notes`.
   - Divergência entre o envelope importado e o estado local retorna `stale_conflict` com códigos específicos (`head_sha_drift`, `snapshot_hash_drift`, `decisions_hash_drift`) e exige reconciliação humana.

4. `shared/MODEL_CATALOG.json` e `shared/ROUTING_POLICY.json`:
   - `MODEL_CATALOG.json`: define `pools` (`openai-shared` com `protected: true`, `google-agy`, `agy-third-party`, `github-copilot`) e entradas por `(actor, tier, effort)` com `model_hint`, `selection_mode` (`programmatic | manual`), `cli_flag_template` (somente quando verificado) e `manual_instruction`.
   - `ROUTING_POLICY.json`: mapeia `(complexity, risk, capability)` para lista ordenada de candidatos `(actor, pool, tier, effort)`, regras de segregação (`reviewer != implementer`) e gatilhos de escalonamento.
   - Sobrescritas locais opcionais em `<state-home>/.e-ai-accelerator/model-overrides.json` permitem adaptar IDs de modelo ou disponibilidade sem alterar o repositório nem `~/.codex/config.toml` ou `~/.gemini/`.

5. Migração SQLite v3 (somente em SC-6, opt-in):
   - Novas tabelas aditivas: `context_snapshots`, `routing_decisions`, `quota_observations` e `budget_pressure`.
   - Nenhuma alteração nas tabelas legadas `sessions`, `tasks`, `events` e `handoff_sync`.
   - Os 12 triggers de guarda permanecem intactos; `telemetry_db.version(db)` passa a aceitar `(0, 1, 2, 3)` mantendo a verificação estrita do SQL exato em `sqlite_master`.
   - Backup consistente via `telemetry_db.backup(path, "pre-context-v3")` antes da migração.

### Fronteiras de segurança, isolamento de domínio e compatibilidade

- Isolamento de domínio: nenhuma decisão artística, regra de negócio ou vocabulário específico de projetos consumidores (como ANIME-se, Soul de Direita ou Direita e Valores) entra em `shared/`, `docs/adr/` ou `orchestrator/`. Esses dados ficam exclusivamente nos repositórios consumidores.
- Redação e sigilo: snapshots, exportações e decisões de roteamento nunca incluem `tasks.prompt`, `tasks.binding`, `handoff_sync.payload`, conteúdo de `.env`, `*.pem`, `*.key`, `auth.json` ou `oauth_creds.json`.
- Autoridade humana: `release-approver` permanece `human`. `DENY_GIT_PUSH_ORIGIN`, bloqueios de merge/deploy/DB destrutivo em `guardrails/policy.json`, ADR-006 (hooks AGY no Windows) e o bloqueio de 6B não mudam.
- Compatibilidade retroativa: projetos sem `docs/context/decisions.json` e bancos SQLite em v0, v1 ou v2 continuam operando sem migração obrigatória.

## 4. Decisões arquiteturais (ADRs)

- [ADR-009: Contexto compartilhado versionado e orquestração externa consultiva](../adr/009-shared-context-and-external-orchestration.md) (Frentes A e B).
- [ADR-010: Roteamento inteligente de tarefas e consciência de orçamento de modelos](../adr/010-intelligent-routing-and-model-budget-awareness.md) (Frentes C e D).
- Relação com decisões anteriores: preserva integralmente ADR-001 a ADR-008 em `shared/DECISIONS.md` e `docs/adr/` (em especial ADR-003 sobre worktrees e roster dinâmico, ADR-006 sobre hooks AGY no Windows, ADR-007 sobre GitHub Issue privada e encerramento, e ADR-008 sobre leitura fixa em `api.github.com`).

## 5. Roadmap incremental (SC-1 a SC-6)

| Incremento | Objetivo | Arquivos principais | Dependência | Fora de escopo | Reversão |
| :--- | :--- | :--- | :--- | :--- | :--- |
| SC-1 | Decision Registry por projeto + Context Bootstrap e Snapshot estritamente observacionais (sem criar lock, banco ou arquivos padrão) | `docs/contracts/decision-registry-v1.schema.json`, `orchestrator/context_store.py`, `orchestrator/cli.py`, `scripts/init_project.py` (opt-in `--with-context-registry`), `tests/test_context_store.py` | Aprovação humana de ADR-009 (escopo inicial recomendado: apenas SC-1 e seus testes, sem gravações padrão em projetos consumidores) | Export/import externo, alterações em SQLite, criação de `e-ai-handoff.lock`, edição automática de `decisions.json` | Remover subgrupo `context` e schema; projetos sem `decisions.json` seguem intactos |
| SC-2 | Context Reconciliation observacional por padrão (sem lock/mutação) e protocolo de recuperação pós-compactação ou troca de agente | `orchestrator/context_store.py`, `orchestrator/cli.py`, `shared/ROLES_AND_HANDOFFS.md`, `skills/e-ai-session-handoff/SKILL.md`, `tests/test_context_reconcile.py` | SC-1 | Chamada automática a `handoff.reconcile` ou `handoff.locked` no modo padrão; sobrescrita silenciosa de `SESSION-CONTEXT.md` ou `decisions.json` | Reverter subcomando `reconcile` e seções adicionadas nos docs de handoff |
| SC-3 | Orquestração externa com ChatGPT (export/import) e canal GitHub somente leitura | `docs/contracts/external-handoff-v1.schema.json`, `orchestrator/models.py` (`EXTERNAL_ACTORS`), `orchestrator/context_store.py`, `orchestrator/cli.py`, `tests/test_external_handoff.py` | SC-2 (com `model_recommendation` opcional; exigir SC-4 apenas se a recomendação de modelo for obrigatória desde o início) | Escrita no GitHub (6B), leitura automática de comentários como comandos, mudança em `session-event-v1.schema.json` | Remover `export`/`import` e constante `EXTERNAL_ACTORS` |
| SC-4 | Inventário de modelos, pools de franquia, cache de cota e receitas manuais | `shared/MODEL_CATALOG.json`, `orchestrator/budget.py`, `orchestrator/cli.py`, `shared/BUDGET.md`, `tests/test_budget.py` | Aprovação humana de ADR-010 (trilha separada após aprovação) | Leitura de arquivos de credencial, chamada síncrona a `agy usage --json`, alterações em `config.toml` | Remover `budget` e `MODEL_CATALOG.json` |
| SC-5 | Roteamento inteligente de tarefas, segregação de revisão e escalonamento em modo `assist` | `shared/ROUTING_POLICY.json`, `orchestrator/router.py`, `orchestrator/cli.py`, `tests/test_router.py` | SC-4 | Roteamento por LLM, ativação de modo `exec`, alteração de `guardrails/policy.json` | Restaurar `router.py` para retorno simples de `assist` |
| SC-6 | Persistência SQLite v3 (opt-in), telemetria v2 opcional e contratos prontos para futuro 6B | `orchestrator/telemetry_db.py`, `orchestrator/telemetry.py`, `docs/contracts/session-event-v2.schema.json`, `tests/test_telemetry_v3.py` | SC-3 e SC-5 + aprovação humana dedicada | Ativação de transporte de escrita 6B, remoção de worktree, migração forçada | Restaurar backup `pre-context-v3-*.db` ou reverter `user_version` para 2 em cópia testada |

Sequência recomendada após revisão independente: manter `docs/adr/` e `docs/plans/` em uma branch dedicada baseada no `main` atual (`9595016`); adotar `<project>/docs/context/decisions.json` como caminho canônico opcional por projeto; iniciar por SC-1 (limitado a SC-1 e seus testes, sem gravações padrão em projetos consumidores) seguido de SC-2; conduzir SC-4 e SC-5 em trilha separada após aprovação do ADR-010; iniciar SC-3 depois de SC-2 e SC-4, salvo se o operador optar por manter `model_recommendation` opcional na primeira entrega de SC-3.

## 6. Estratégia de testes

- Framework: `unittest` da biblioteca padrão Python, zero rede e zero credenciais reais na suíte padrão.
- Testes de contrato (SC-1, SC-3, SC-6): validar `decision-registry-v1.schema.json`, `external-handoff-v1.schema.json` e `session-event-v2.schema.json` com casos válidos, chaves extras rejeitadas, timestamps inválidos, `id` fora do padrão `DEC-NNN` e payloads acima do limite de bytes.
- Testes de redação e sigilo (SC-1, SC-3): fixtures contendo `tasks.prompt`, `tasks.binding`, `handoff_sync.payload` e strings simuladas de `.env`/`*.pem`/`*.key` devem comprovar ausência total desses dados em snapshots, exports e saídas CLI.
- Testes de snapshot e não-mutação (SC-1): validar que duas execuções em instantes distintos (`generated_at` diferentes) com mesmo estado, `budget_bytes` e `scope_filter` produzem o mesmo `snapshot_hash`; confirmar zero escrita em disco (nenhum `e-ai-handoff.lock`, nenhum banco SQLite ou sidecar WAL criado durante `bootstrap` e `snapshot`). Incluir fixture obrigatória com handoff ativo em `awaiting_review` usando o formato atual de `Branch / HEAD State` (ex.: `` `docs/quickstart-from-project` at `9483eab` (`main` at `9595016`) ``, além de `<branch> at <sha>` e `<branch>`), comprovando extração correta de `roster`, `active_goal` e `open_tasks_summary` (sem `prompt`/`binding`) e ausência de erro ou aviso espúrio de `handoff_not_done`.
- Testes de reconciliação (SC-2, SC-3): cobrir drift de `head_sha`, divergência de roster, `decisions.json` inválido, conflito de ID duplicado, `handoff_sync` pendente, tarefas abertas e degradação graciosa quando `decisions.json` não existe; confirmar que `context reconcile` padrão não cria `e-ai-handoff.lock` nem altera `handoff_sync` ou `SESSION-CONTEXT.md`. Na importação de SC-3, cobrir `head_sha_drift`, `snapshot_hash_drift` e `decisions_hash_drift`, além de exportação válida com `model_recommendation` ausente ou `null` quando SC-4 não estiver presente.
- Testes de orçamento e catálogo (SC-4): cache de `agy usage --json` fresco, expirado, ausente e corrompido (sem disparar subprocesso síncrono em teste unitário); pressão manual válida, expirada (`unknown`) e `exhausted`; sobrescrita local em `<state-home>` sem alterar o arquivo versionado; emissão de instrução manual quando `selection_mode == "manual"`.
- Testes de roteamento (SC-5): matriz cobrindo todas as combinações de `complexity`, `risk` (`release` sempre para `human`), `capability` e `context_scope`; preferência por `economy` e pools não protegidos em tarefas simples; reserva de `openai-shared` para tarefas complexas; segregação `reviewer != implementer` e emissão de `single_actor_review_warning` quando só há um ator; escalonamento em pressão de pool, duas rodadas de retrabalho e risco de segurança.
- Testes de migração e rollback SQLite (SC-6): migração v0 -> v1 -> v2 -> v3 e v2 -> v3 em banco temporário; conferência dos 12 triggers de guarda e rejeição de cliente antigo sem collation `e_ai_writer_v1`; teste de backup consistente e reversão em cópia isolada.
- Compatibilidade CI Linux/Windows: manter os novos testes independentes de DACLs NTFS específicas para que rodem tanto no job Linux quanto no job Windows de `.github/workflows/validate.yml`, sem enfraquecer os testes existentes em `test_archive.py` e `test_eligibility.py`.

## 7. Critérios de aceite

### Por incremento

- SC-1: `orchestrator context bootstrap` e `snapshot` usam o leitor de contexto somente leitura dedicado (separado de `lifecycle.inspect_session`), funcionam em projetos com e sem `docs/context/decisions.json`, aceitam handoff ativo `awaiting_review` no formato atual de `Branch / HEAD State` (extraindo `roster`, `active_goal` e `open_tasks_summary` sem `prompt`/`binding` e sem falhar ou avisar por `handoff_not_done`), respeitam o teto de 8192 bytes no Markdown, devolvem `snapshot_hash` determinístico (invariante a `generated_at`), não criam `e-ai-handoff.lock`, banco SQLite nem arquivos padrão em disco, e passam os testes de redação.
- SC-2: `orchestrator context reconcile` detecta todas as divergências listadas em ADR-009 sem criar lock nem alterar `handoff_sync`, `SESSION-CONTEXT.md` ou `decisions.json` no modo padrão, e a retomada de sessão após compactação simulada reconstrói as decisões `approved` corretamente.
- SC-3: `context export --for chatgpt` gera envelope sanitizado válido (com `base_head_sha`, `base_snapshot_hash`, `base_decisions_hash` e `model_recommendation` opcional quando SC-4 não existir) e `context import --from chatgpt` exige `base_head_sha` e `base_snapshot_hash`, rejeita aplicação automática, sinaliza `stale_conflict` (`head_sha_drift`, `snapshot_hash_drift`, `decisions_hash_drift`) em divergência e preserva `session-event-v1.schema.json` inalterado.
- SC-4: `orchestrator budget status` lê cache assíncrono sem bloquear, combina pressão manual com expiração automática, e exibe receita manual sempre que `selection_mode` for `manual`.
- SC-5: `orchestrator task route` e `task dispatch` (modo `assist`) devolvem justificativa determinística, respeitam `reviewer != implementer`, direcionam tarefas `low` de baixo risco fora de `openai-shared` por padrão e encaminham `risk: release` para `human`.
- SC-6: migração opt-in v2 -> v3 executa com backup verificado, preserva os 12 triggers e reverte sem perda de dados em cópia isolada; 6B continua desabilitado.

### Globais (não-regressão)

- Suíte Python completa verde (`135/135` existentes + novos testes).
- Testes Node de configuração verdes (`4/4` em `scripts/github_app_config.test.mjs`).
- `python -B -m orchestrator github qualify` retorna `local_pass`.
- `tests/test_repo_integrity.py` verde, incluindo limite `< 4 KB` para todos os `AGENTS.md` e templates.
- `git diff --check` sem erros.
- Zero dados, regras de negócio ou decisões artísticas de projetos consumidores em `shared/` ou `docs/adr/`.

## 8. Riscos, limitações e estimativa de esforço

| Risco / limitação | Impacto | Mitigação |
| :--- | :--- | :--- |
| Volatilidade de IDs comerciais de modelos | Catálogo desatualizado sugere modelo removido ou renomeado | Políticas referenciam apenas tiers abstratos (`economy`, `standard`, `premium`); IDs ficam em `MODEL_CATALOG.json` com sobrescrita local. |
| Opacidade da franquia compartilhada ChatGPT/Codex | Impossível ler saldo exato sem API oficial ou acesso a credenciais | Combinar política conservadora (`protected: true`), pressão manual (`budget set-pressure`) e contadores locais em SC-6; nunca ler `auth.json`. |
| Latência de `agy usage --json` (~37 a 45 s) | Travamento se chamado diretamente na CLI de roteamento | Reaproveitar cache assíncrono com lock e TTL de 120 s já usado em `statusline.py`; se cache estiver vencido, sinalizar `stale` sem bloquear. |
| Hooks do AGY desativados no Windows (ADR-006) | Sem interceptação `PreToolUse` nativa no AGY no Windows | Não depender de hooks AGY para bootstrap, snapshot ou roteamento; manter `guardrails/` ativos no Codex e regras explícitas em `AGENTS.md`. |
| Defasagem em handoffs assíncronos com ChatGPT | Sugestões feitas sobre snapshot antigo podem conflitar com commits novos | Incluir `base_snapshot_hash` e `head_sha` em todo export/import; marcar `stale_conflict` e exigir revisão humana. |
| Migração coordenada SQLite v3 | Clientes antigos podem tentar abrir banco migrado | Adiar v3 para SC-6 (opt-in), preservar os 12 triggers e exigir parada de clientes + backup verificado. |
| Diferença entre runner Windows local e CI hospedado | Testes de DACL NTFS falham em hosted runners | Isolar novos testes de arquivos temporários comuns e manter a matriz atual de `.github/workflows/validate.yml`. |

Limitações conhecidas: o roteamento atua apenas em modo `assist` (sem despacho automático para AGY ou Copilot CLI); a leitura exata de saldo em `openai-shared` e `github-copilot` depende de sinalização manual ou futuras APIs oficiais locais; e a publicação ativa de eventos em Issues privadas do GitHub permanece dependente do incremento 6B.

Estimativa de esforço (1 engenheiro, incluindo testes e ciclos de revisão, excluindo tempo de espera por aprovação humana e eventual 6B):

| Incremento | Estimativa |
| :--- | :--- |
| SC-1 (Decision Registry + Bootstrap/Snapshot) | 2 a 3 dias |
| SC-2 (Reconciliation + recuperação de sessão) | 2 a 3 dias |
| SC-3 (Export/import ChatGPT + canal GitHub leitura) | 2 a 3 dias |
| SC-4 (Catálogo de modelos + orçamento/pressão) | 2 a 3 dias |
| SC-5 (Roteador + segregação + escalonamento) | 3 a 4 dias |
| SC-6 (SQLite v3 opt-in + telemetria v2 + testes de rollback) | 4 a 7 dias |
| Total | 15 a 23 dias úteis |

## 9. Proposta de agentes e níveis de modelo por incremento

Para preservar a franquia compartilhada ChatGPT/Codex (`openai-shared`) sem reduzir o rigor técnico nem comprometer a revisão independente (`implementer != reviewer`):

| Incremento | Implementer | Test-Lead | Reviewer | Release-Approver | Justificativa de orçamento e risco |
| :--- | :--- | :--- | :--- | :--- | :--- |
| SC-1 | `agy` (`google-agy`, `standard`) | `copilot` (`github-copilot`, `economy`) | `codex` (`openai-shared`, `standard`) | `human` | Schema JSON e CLI de leitura têm risco baixo; usa `google-agy` e `copilot` na construção e reserva `codex` apenas para revisão independente do contrato. |
| SC-2 | `agy` (`google-agy`, `standard`) | `copilot` (`github-copilot`, `economy`) | `codex` (`openai-shared`, `standard`) | `human` | Reutiliza `lifecycle.py` e `handoff.py`; revisão focada em casos de borda de drift e lock. |
| SC-3 | `agy` (`google-agy`, `standard`) | `agy` (`google-agy`, `standard`) | `codex` (`openai-shared`, `standard`) | `human` | Fronteira de importação/redação exige revisão cuidadosa contra vazamento e injeção de estado obsoleto. |
| SC-4 | `copilot` (`github-copilot`, `economy`) | `copilot` (`github-copilot`, `economy`) | `agy` (`google-agy`, `standard`) | `human` | Catálogo declarativo e leitor de cache seguem padrão já existente em `statusline.py`; evita consumo de `openai-shared` por completo. |
| SC-5 | `agy` (`google-agy`, `standard`) | `copilot` (`github-copilot`, `standard`) | `codex` (`openai-shared`, `high`/`standard`) | `human` | Lógica de segregação `reviewer != implementer` e escalonamento merece revisão independente mais profunda no `codex`. |
| SC-6 | `codex` (`openai-shared`, `premium`/`high`) | `codex` (`openai-shared`, `standard`) | `agy` (`google-agy`, `premium`/`high`) | `human` | Migração SQLite v2 -> v3, triggers de guarda e rollback têm risco alto; justifica uso de tier `premium` com revisão independente pelo `agy`. |

Observação operacional: em SC-1 a SC-5, os níveis `economy` e `standard` fora de `openai-shared` cobrem implementação e testes, deixando `openai-shared` concentrado em revisões cirúrgicas e na migração crítica SC-6. Onde o cliente exigir seleção manual, o operador escolhe o tier indicado na abertura da sessão.
