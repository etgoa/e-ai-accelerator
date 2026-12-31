# ADR-010: Roteamento inteligente de tarefas e consciência de orçamento de modelos

Data: 2026-12-31
Autor: agy (architect / planner)
Revisão: 2 (alinhamento com revisão independente do copilot)
Status: Proposto, aguardando revisão independente e aprovação humana

## Contexto e problema

No estado atual (`9483eab`), `orchestrator/router.py` tem 20 linhas e apenas devolve modo `assist` com a tarefa e o roster. Não há classificação de complexidade ou risco, nem recomendação de cliente ou modelo. Já `shared/BUDGET.md` cobre apenas limites de bytes e tokens de arquivos de instrução (24 KB / 20 mil tokens no AGY e 32.768 bytes no Codex), sem modelar franquias de uso dos provedores.

Essa lacuna causa consumo acelerado da franquia compartilhada entre ChatGPT e Codex, inclusive em tarefas simples de documentação, boilerplate ou checagens locais que poderiam rodar em modelos econômicos ou em pools separados. Além disso, sem regras explícitas no roteador, o mesmo cliente pode acabar acumulando implementação e revisão em situações em que há outro agente disponível.

## Decisões propostas

### 1. Classificação determinística de tarefas

Introduzir um classificador baseado em regras declarativas (`shared/ROUTING_POLICY.json`), sem chamadas a LLM para decidir quem executa cada tarefa. Cada tarefa recebe quatro eixos explícitos (informados pelo operador ou sugeridos por metadados opcionais):

- `complexity`: `low`, `medium` ou `high`.
- `risk`: `low`, `medium`, `high` ou `release`.
- `capability`: `docs-prose`, `boilerplate-crud`, `bugfix-localized`, `refactor-multi-file`, `test-authoring`, `architecture-design`, `security-audit`, `pr-review` ou `strategic-discovery`.
- `context_scope`: `localized`, `cross-module` ou `repo-wide`.

Tarefas com `risk == "release"` (push para `origin`, merge, deploy, rotação de credenciais, remoção de worktree) sempre roteiam para `human` no papel `release-approver`. Nenhuma regra de roteamento altera `guardrails/policy.json` ou libera modo `exec` não assistido.

### 2. Separação explícita de pools de franquia

Manter um catálogo declarativo de modelos e pools em `shared/MODEL_CATALOG.json`, com sobrescrita local opcional em `<state-home>/.e-ai-accelerator/model-overrides.json`. O installer e o orchestrator nunca editam `~/.codex/config.toml` ou arquivos em `~/.gemini/`.

Os pools reconhecidos no catálogo são:

- `openai-shared`: franquia compartilhada entre ChatGPT e Codex. Marcada como recurso protegido (`protected: true`) para preservar uso em atividades de maior complexidade, arquitetura, revisão independente ou depuração difícil.
- `google-agy`: pool de modelos Gemini no Antigravity (`agy`).
- `agy-third-party`: pool separado de modelos Claude e GPT dentro do Antigravity, conforme já identificado em `shared/personal/statusline.py`.
- `github-copilot`: franquia do GitHub Copilot CLI.

### 3. Níveis abstratos de modelo e alternativas manuais

Para evitar que mudanças de nomes comerciais quebrem o código Python, as políticas de roteamento referenciam apenas níveis abstratos (`tier`): `economy`, `standard` e `premium`, além do esforço de raciocínio (`low`, `medium`, `high`). O catálogo `shared/MODEL_CATALOG.json` traduz cada `(actor, tier)` para o identificador configurável atual e declara o modo de seleção:

- `selection_mode: "programmatic"`: cliente aceita flag de linha de comando (por exemplo, flag de modelo na CLI quando confirmada na versão instalada).
- `selection_mode: "manual"`: cliente não expõe seleção programática estável na invocação assistida (por exemplo, ChatGPT web/app ou sessão interativa já aberta).

Sempre que `selection_mode` for `manual` ou a seleção automática não estiver verificada, o roteador imprime uma instrução manual curta com o pool alvo, o tier, o esforço recomendado e o comando ou seletor correspondente (como `/model` na sessão interativa ou o nível a escolher no ChatGPT). No `context export` (SC-3), esse campo `model_recommendation` é preenchido quando o catálogo de SC-4 estiver disponível e permanece opcional no contrato de exportação. O código nunca assume que uma flag existe sem que ela conste como verificada no catálogo ou na sobrescrita local.

### 4. Consciência de limites e disponibilidade sem acesso a credenciais

O coletor de disponibilidade opera em regime fail-safe e respeita integralmente as regras de sigilo: nunca lê `~/.codex/auth.json`, `~/.gemini/oauth_creds.json` ou tokens, e nunca consulta endpoints não documentados.

As fontes suportadas são:

- Telemetria local comprovada do AGY: reutilizar o padrão assíncrono com cache em arquivo e TTL mínimo de 120 segundos já implementado em `shared/personal/statusline.py` para `agy usage --json` (que leva cerca de 37 a 45 segundos e não pode bloquear o roteador de forma síncrona). Extrair as frações restantes `5h` e `weekly` de cada pool (`Gemini Models` -> `google-agy`, `Claude and GPT models` -> `agy-third-party`).
- Sinalização manual de pressão de cota para pools sem leitura local confiável (`openai-shared` e `github-copilot`): comando `orchestrator budget set-pressure --pool <id> --level low|medium|high|exhausted --until <UTC>`. Quando expirar o prazo, a pressão volta para `unknown` e o roteador aplica postura conservadora no pool protegido.
- Contadores locais de tarefas e tentativas por pool em janela móvel (armazenados localmente apenas a partir da migração opt-in SQLite v3 prevista em SC-6).

### 5. Segregação de revisão independente e escalonamento

O roteador aplica três regras fixas antes de devolver a recomendação:

1. Segregação de funções: ao rotear uma tarefa de papel `reviewer` para uma fatia cujo `implementer` é conhecido, o roteador exclui o mesmo ator sempre que houver outro cliente local disponível e fora de `exhausted`. Se restar apenas um ator disponível, devolve o alerta `single_actor_review_warning` e recomenda revisão humana reforçada.
2. Preservação de franquia compartilhada: para tarefas `low` ou `medium` com risco `low`, prioriza tier `economy` em pools não protegidos (`google-agy` ou `github-copilot`). Reserva `openai-shared` em tier `standard` ou `premium` para complexidade `high`, risco `high`, revisão independente de código produzido por outro agente, ou quando os demais pools estiverem indisponíveis.
3. Escalonamento determinístico em três gatilhos:
   - Pressão ou esgotamento de pool (`high` ou `exhausted`): deslocamento lateral para outro pool no mesmo tier.
   - Incompatibilidade de capacidade ou duas ou mais rodadas de retrabalho (`changes_requested` ou falha de teste na mesma tarefa): subida de um tier de modelo ou troca de ator dentro do limite de orçamento.
   - Risco de segurança ou release, ou ausência de alternativas saudáveis: escalonamento para `human` com estado `blocked` ou `awaiting_human`.

### 6. Persistência aditiva e compatibilidade com SQLite v0/v1/v2

`orchestrator/telemetry_db.py` valida exatamente `PRAGMA user_version` em `(0, 1, 2)` e compara o SQL exato dos 12 triggers de guarda nas tabelas legadas. Por isso:

- Nos incrementos iniciais (SC-4 e SC-5), catálogo, leitura de pressão e roteamento operam sem alterar o schema do SQLite (`orchestrator.db` permanece em v0, v1 ou v2). O comando `task dispatch` apenas enriquece a saída JSON em modo `assist` com o bloco consultivo `routing`.
- A persistência de snapshots de contexto, decisões de roteamento, observações de cota e pressão de orçamento fica isolada em um incremento posterior e opt-in (SC-6), com migração explícita para `user_version = 3`, backup consistente prévio, preservação integral dos 12 triggers e procedimento de rollback testado em cópia isolada.

## Alternativas consideradas e rejeitadas

- Usar um LLM como roteador central: consumiria tokens em toda decisão, adicionaria latência e perderia determinismo auditável.
- Embutir nomes fixos de modelos comerciais diretamente no código Python: exigiria manutenção de código a cada atualização de cliente ou modelo.
- Habilitar execução autônoma headless para AGY ou Copilot CLI: contraria a qualificação atual (`docs/release-status.md`) e o ADR-006 no Windows.
- Alterar as tabelas legadas `sessions` ou `tasks` diretamente sem subir `user_version`: quebraria a verificação de integridade de `telemetry_db.version(db)` em clientes já adotados.

## Consequências e compatibilidade

- O modo padrão continua `assist`. A decisão final sobre cliente e modelo continua visível e substituível pelo operador humano.
- O consumo de `openai-shared` em tarefas rotineiras cai à medida que o catálogo e o roteador direcionam documentação, scaffolding e testes simples para pools separados e níveis `economy`.
- Projetos e bancos existentes continuam compatíveis até que o operador opte pela migração v3 em SC-6.
