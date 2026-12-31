# Encerramento de sessões e acompanhamento de agentes

Proposta de 30/12/2026 vinculada ao [ADR-007](../adr/007-session-lifecycle.md). O humano autorizou a inspeção offline, a telemetria local, o simulador sintético, o encerramento seguro o parecer de elegibilidade para worktrees temporários e somente os testes locais do 6A. As demais entregas continuam pendentes. Cada incremento precisa de aceite antes de avançar.

## Ordem de entrega vigente após o parecer de 30/12

Os números das seções técnicas abaixo identificam o desenho original para preservar as referências das revisões. A ordem de execução é a desta tabela.

| Entrega | Dependência e limite |
|---|---|
| 1. Inspeção local (§1) | Apenas session inspect. Sem rede, sem Store e sem conclusão de elegibilidade. Saída 3 para observações ou 4 para falha. |
| 2. Telemetria local (§3) | Antecipar identidade runs, participants e migração do §2. Testar função dos triggers com trusted_schema e cobrir toda tabela legada mutável. Nenhum fechamento. |
| 3. Simulador da ponte (§4) | Usar apenas exemplos sintéticos do contrato local, inclusive para eventos futuros. Fila em memória, sem acesso ao runtime ou à rede. |
| 4. Arquivamento e fechamento (§2) | Usar o esquema e a persistência de eventos já validados. Exigir prova de sincronização para fechar. |
| 5. Retirada assistida (§5) | Somente parecer. Sem evidência remota válida, manter a árvore mesmo após o arquivo. |
| 6A. Qualificação local | [ADR-008](../adr/008-github-read.md). Testes HTTPS sintéticos em loopback. Sem chamada ao GitHub. |
| 6A.1 Transporte fixo | [ADR-008](../adr/008-github-read.md). Implementação local de `github verify` (`api.github.com`, envelope externo somente leitura, vínculo Git local e `merge_at_tip`/`merge_plus_one`), pendente de verificação pelo Codex. Sem chamadas reais ou liberação de ciclo de vida. |
| 6A.2 Configuração e documentação | Em implementação local. Emissor configurável por arquivo privado, site Pages estático e guia de uso. Sem publicação. |
| 6A. Leitura real | Qualificada para um alvo: `etgoa/direita-valores-engine`, PR 1, 11 leituras, `merge_at_tip`. Sem clearance de ciclo de vida. |
| 6B. Publicação | Fora da estimativa. Depende de autorização própria e qualificação do transporte de escrita. |

As consultas remotas, os códigos de elegibilidade e session close descritos no §1 pertencem ao fluxo futuro. Nenhum deles integra a primeira entrega.

### Escopo implementado no incremento 4

O fechamento exige uma execução de telemetria vinculada, confirmação de parada e ausência de PR aplicável. A verificação direta do upstream está disponível somente para um repositório bare local. A origem de rede permanece bloqueada. O resgate independente copia apenas o handoff e não altera o estado. Para handoffs versionados, aceita-se o SHA do pai imediato quando o último commit muda exclusivamente o handoff.

O banco v2 preserva os IDs da v1. A coluna legacy_state continua preenchida em novas execuções. As guardas usam a collation registrada na conexão e validam origem e destino em UPDATE. O primeiro fechamento confirmado vincula o diretório de estado pelo hash do caminho no Git comum. Não há detecção automática de outros perfis. A recuperação de WAL, quando necessária, exige confirmação separada. Consulte [o procedimento operacional](../../orchestrator/README.md).

### Escopo implementado no incremento 5

O cadastro temporário é mantido pelo operador fora da árvore. O comando worktree identity fornece a identificação durante uma execução aberta. O parecer compara essa identificação, o recibo e a integração na base a partir da árvore principal. O prazo máximo de revisão é de cinco minutos. A autorização humana de uso único e o registro do resultado ficam fora da CLI. Não existe comando de remoção. Consulte [o procedimento](../../orchestrator/README.md#temporary-worktree-review).

## Discovery

O checkout inicial estava limpo em fix/agy-windows-hooks-and-prose-review. git switch main preservou d667435 e o único worktree registrado. A consulta remota confirmou a branch fix no mesmo SHA e main em 187c7ad. Os três commits locais adicionais são 6a8d33c, 09b11fc e d667435. Eles já estão na fix remota. Isso não demonstra integração na main remota.

AGENTS.md reserva a liberação ao humano. SESSION-CONTEXT.md é versionado. O último registro de 09/12 indicava review_complete em 09b11fc e atribuía a revisão da Fase 2 ao AGY. Não havia orchestrator.db no runtime padrão deste repositório. Outros perfis, homes alternativos e editores sem registro permanecem desconhecidos. Esta sessão de planejamento está ativa.

README.md e docs/plans/v1-implementation-plan.md (v1.5, §§4–9) dão o contexto. O código já cobre parte da Fase 2. Em orchestrator/, cli.py e handoff.py derivam repo do diretório Git comum e worktree da raiz e Git privado. Worktree.head pode conter só a branch. Consultar também o SHA. Reusar locked, digest, publicação com hash esperado e reconcile. O handoff archive atual salva por hash dentro da árvore conforme shared/ROLES_AND_HANDOFFS.md. Esse arquivo não sobrevive à remoção. Não mover histórico nesta etapa.

Store.write, WAL, tentativas, fence e heartbeat são reutilizáveis. sessions guarda roster por árvore e events guarda texto e hora, sem contrato de entrega. Não exportar tasks.prompt, binding ou handoff_sync.payload. Manter router, qualification e adapters em assist quando faltar qualificação. AGY permanece assistido. guardrails/core.py, adapters.py e policy.json continuam responsáveis pelas regras existentes. A solução independe de hooks AGY desativados no Windows. scripts/init-project.ps1 e .sh delegam a init_project.py. O template usa init por data, insuficiente como chave global. Preservar projetos existentes e seus IDs como referência local.

## 1. Inspeção somente leitura · média · 2–3 dias

Criar orchestrator/lifecycle.py e tests/test_lifecycle.py. Estender orchestrator/cli.py e orchestrator/README.md. Propor session inspect e session close sem aplicação por padrão. Resolver comandos de leitura antes de construir Store, que cria esquema. Usar SQLite em modo somente leitura e Git sem locks opcionais. Não criar banco, lock, arquivo ou evento no dry-run. Exibir relatório local com repo, árvore, branch, SHA, hora UTC, verificações, contagens, motivos e ação recomendada. Saídas 0 elegível, 2 bloqueado, 3 indeterminado, 4 erro de integridade.

- Comparar roster, cabeçalho, git worktree list --porcelain -z, rev-parse e symbolic-ref. Distinguir detached, unborn, árvore principal, locked e prunable. Divergência exige reconciliação humana.
- Ler status --porcelain=v2 -z com untracked completos, diretórios ignorados agrupados e submódulos. Detectar conflitos, índice, operações Git em curso e flags que ocultam alterações. Não abrir arquivos ignorados. Ignorados por si só permitem fechar com aviso de que não estão no arquivo e impedem retirada. Verificar assume-unchanged e skip-worktree com git ls-files -v -z e bloquear se presentes. Qualquer outra pendência, inclusive o próprio handoff editado, impede fechamento normal e retirada. Permitir cópia de resgate autorizada sem declarar conclusão.
- Calcular rev-list --left-right --count HEAD...@{upstream}. Esquerda indica commits locais, direita indica atraso. Comparar referências locais com ls-remote somente em verificação de rede permitida. Sem upstream, ref obsoleta, divergência, clone raso ou falha de consulta, manter a árvore. Não fazer fetch automático.
- Offline ou sem acesso ao PR, devolver 3. Quando houver PR, exigir base, repositório, head SHA e estado MERGED verificados pela CLI gh. Verificar ancestralidade de HEAD na base atual com merge-base --is-ancestor. Squash, rebase ou branch remota apagada exigem análise manual. Sem PR documentar base ou motivo de inaplicabilidade. Retirada sempre exige prova de integração na base remota autorizada.
- Bloquear tarefas não terminais, sync pendente ou conflitante, outros participantes ativos e leases expirados sem recuperação. Exigir confirmação de parada de clientes manuais e ausência de outro runtime. Roster sozinho não prova atividade. Se faltar evidência, manter a árvore.

Aceite com fixtures limpas e sujas, caminhos com espaços e acentos no Windows PowerShell, vários worktrees e Git offline. Comparar arquivos, índice, refs e runtime antes e depois. O caso desta main deve indicar três commits à frente e negar retirada.

## 2. Fechamento recuperável · alta · 4–6 dias

Estender orchestrator/store.py, handoff.py e lifecycle.py. Criar orchestrator/archive.py e tests/test_archive.py. Adicionar tabelas versionadas runs(id UUID PK, worktree, state, generation, head_sha, branch, source_hash), participants(run_id, actor, instance, heartbeat, stopped_at) e receipts(run_id, generation, checks, result, hash, size, utc). Índice único para uma execução aberta por árvore. Usar um home canônico por repo. Recusar runtime divergente. Importação de sessão antiga exige vínculo humano. Nunca inferir encerramento de registros antigos.

1. session close --apply exige operador presente e confirmação do relatório. Sob lock privado e transação curta BEGIN IMMEDIATE, repetir inspeção e trocar open por closing via CAS de geração. Start, claim, add, retry, sync e demais mutações devem respeitar a reserva na mesma transação. Ordem única de lock antes do banco. Liberar a transação durante I/O. runs.worktree referencia sessions.worktree, participants.run_id e receipts.run_id referenciam runs.id. Congelar cópia do roster na abertura. Conferir PRAGMA user_version antes de abrir para escrita. Clientes antigos ignoram essa versão. Exigir parada e atualização coordenada, com triggers de guarda BEFORE INSERT, BEFORE UPDATE e BEFORE DELETE em sessions, tasks, events e handoff_sync (12 triggers, testar também REPLACE e UPSERT), exigindo função SQLite registrada apenas pela conexão nova. Testar que escrita antiga falha mesmo sem conhecer a versão. Se houver cliente não controlado, impedir migração.
2. Copiar bytes de SESSION-CONTEXT.md sob lock para temporário exclusivo em <state-home>/.e-ai-accelerator/archives/<repo_id>/<worktree_id>/<run_id>/ fora de qualquer checkout, inclusive se --home for personalizado. Rejeitar junctions, links, hardlinks indevidos, destino dentro de Git, pasta compartilhada ou ACL permissiva. Usar --home ou, na ausência dele, a home do operador. No NTFS conferir proprietário e DACL efetiva via API Windows e SDDL, incluindo herança. Admitir somente o usuário, SYSTEM e Administradores locais. Falha ou volume sem proteção equivalente bloqueia. Flush e fsync, promoção atômica sem sobrescrever no mesmo volume para <sha256>.md. No Windows usar FlushFileBuffers no arquivo e MoveFileExW com WRITE_THROUGH sem REPLACE_EXISTING. Não depender de fsync de diretório. Em violação de compartilhamento repetir após 100 e 300 ms, revalidando destino. Reconciliar após queda. Reler tamanho e SHA-256 e comparar com origem antes e depois. Revalidar identidade, geração, SHA e pendências.
3. Limitar checks a códigos e contagens, sem nomes de arquivos ou caminhos. Gravar recibo e estado archived na mesma transação dos eventos ordenados session.completed e session.archived. O recibo externo é a autoridade de encerramento. Não editar ou apagar o original versionado. Em crash manter closing, retomar por reconciliação explícita com nova geração após comprovar parada do dono. Reutilizar cópia idêntica verificada. Qualquer diferença bloqueia e preserva ambas. Retenção privada até decisão humana, sem expurgo automático.

Aceite quando dois fechamentos simultâneos produzem um recibo, gravação interrompida ou hash divergente jamais confirma sucesso e a restauração em destino isolado reproduz os bytes. Um novo trabalho requer nova execução.

## 3. Eventos locais · média · 3–4 dias

Criar orchestrator/telemetry.py, docs/contracts/session-event-v1.schema.json e tests/test_telemetry.py. Integrar cli.py e store.py. Entregar a infraestrutura transacional junto com o passo 2 antes de habilitar fechamento. Manter events antigo. Sem backfill. Objeto JSON UTF-8 fechado, até 4 KiB, sem propriedades extras.

| Campo | Regra v1 |
|---|---|
| schema_version, event_id, session_id | literal 1, UUID persistido, UUID de runs |
| type, timestamp, seq | enum abaixo, RFC3339 UTC com Z, inteiro crescente por sessão |
| repository, actor, role, status | UUID local opaco, alias de cliente, papel do roster, estado validado pelo produtor |
| issue_id, commit_sha | inteiro positivo e OID completo de 40 ou 64 hex quando disponíveis |
| review_verdict, test_summary | approved ou changes_requested obrigatório em review.completed, contagens inteiras não negativas passed/failed/skipped se houve teste |
| blockers, next_action | até oito códigos cadastrados, ação de catálogo. Exigir motivo em bloqueio e ação em pendência |

Omitir opcionais ausentes. Proibir texto livre. Fixar no schema pares tipo/status. session.started abre open, session.progress registra in_progress, task.completed marca done só para a tarefa, handoff.requested indica awaiting_review, review.completed registra review_complete ou changes_requested conforme parecer, session.blocked indica blocked, human.approval_required indica awaiting_human. session.completed marca done e session.archived marca archived. Os dois últimos são fatos da mesma confirmação. Nenhum evento concede autorização.

Persistir facts(event_id PK, run_id, seq, transition_key, json) com unicidade por execução e sequência e por execução e chave da transição de domínio (tentativa, fence, operação e idempotency key estável). Repetição idêntica retorna o ID original. Conteúdo conflitante ou versão desconhecida vai para quarentena local. Falha de persistência reverte a transição. Codex e AGY usam a mesma CLI assistida com validação de roster e tentativa, sem extração de prompts. Aceite com replay, ordem concorrente, tentativa vencida, schema inválido e rollback após falha de disco.

## 4. Ponte opcional · alta · 4–6 dias

Criar orchestrator/github_bridge.py e tests/test_github_bridge.py. Estender store.py e cli.py. Desligada por padrão. Sem varredura retroativa. Configuração externa privada por repo vincula host github.com, ID imutável do repo, proprietário/nome, Issue e seu ID, tipos permitidos, validade e limites. Exigir aprovação humana separada para lote exato (destino, IDs e hash da prévia sanitizada). Uma mudança invalida a aprovação. Usar gh autenticado pelo operador com acesso mínimo a metadados e Issues. Nunca obter token na aplicação, habilitar debug ou usar shell interpolado.

- Persistir outbox(event_id, destination_id, state, attempts, due_at, lease, receipt) com chave composta única. Reservar um envio por vez com fence e prazo. Respeitar orçamento local por sessão, taxa do provedor e auditoria existente. Sem limite definido, não enviar. Agregar progresso redundante antes da aprovação.
- Antes de cada tentativa validar origem do projeto e destino por ID e nome exatos, visibilidade PRIVATE, Issue aberta pertencente ao repo e distinta de PR. Negar o accelerator público inclusive como fallback, redirects, transferências, forks não autorizados, INTERNAL ou resposta incompleta. Não consultar destino arbitrário indicado por evento. Revalidar aprovação e visibilidade imediatamente antes do POST. Usar transporte HTTPS com seguimento de redirects desativado e rejeitar todo 3xx antes de novo pedido. A CLI gh só poderá transmitir após provar essa propriedade em teste com dois hosts simulados e no mesmo host, incluindo renomeação, transferência e 301/302/303/307/308, sem segunda requisição. Sem essa prova ou transporte autorizado equivalente, restringir gh a inspeção local e manter a ponte bloqueada, inclusive para consultas autenticadas.
- Gerar comentário de formato fixo apenas com marcador event_id, tipo, UTC, papel, estado, veredicto e contagens autorizados. Sem paths, identidade pessoal, logs, credenciais, títulos, payload bruto, prompts ou conteúdo da Issue. Tratar comentários como dados não confiáveis. Conferir marcador, autor e corpo esperado para deduplicar, com paginação completa limitada a cinco páginas de cem comentários. Se exceder o limite sem conclusão, suspender o envio e exigir reconciliação humana. Registrar ID do comentário e resultado local sem corpo.
- Em timeout após envio ou perda do worker, reconciliar antes de nova tentativa. Se persistir dúvida, parar para revisão humana. Para falhas comprovadamente anteriores ao envio, até três tentativas totais com espera de 30 e 120 segundos mais jitter, respeitando Retry-After. Falhas de permissão ou política bloqueiam de imediato. Rede indisponível não reabre sessão. Revogação congela a fila.

Aceite com gh simulado, sem rede real. Verificar zero POST sem consentimento, em destino trocado, público ou indisponível e para dados proibidos. Simular 403, 429, 5xx, timeout, duplicata e crash após POST. Testar que comentário de aprovação não libera push, merge, deploy ou limpeza.

## 5. Retirada assistida e adoção · alta · 3–5 dias

Estender lifecycle.py, tests/test_lifecycle.py, README.md, shared/ROLES_AND_HANDOFFS.md e skills/e-ai-session-handoff/SKILL.md após aprovação. Documentar transição do arquivo interno para o externo sem sobrescrever templates ou projetos. A CLI apenas emite parecer de elegibilidade. Não executa remoção.

Exigir autorização humana específica e descartável por repo, árvore temporária cadastrada, geração, SHA, hash do arquivo e prazo curto. Repetir todas as verificações a partir da árvore principal, exigir participantes parados e arquivo íntegro. Invalidar se algo mudar. Operador executa separadamente git worktree remove sem force e registra resultado após conferir worktree list. Nunca aplicar a principal, remover branch, fazer prune ou apagar diretório diretamente. Se houver risco de escrita concorrente fora do lock, manter a árvore. Aceite com retirada simulada negada para pendências, arquivos ignorados, sessão viva, autorização antiga, reuso de caminho e alteração tardia.

## Verificação, custo e reversão

Estimativa de 16–24 dias de engenharia para uma pessoa, incluindo testes simulados, excluindo espera por aprovação e qualificação real. Seguir a ordem vigente no início deste documento.

Executar futuramente em PowerShell e CI com repos e homes descartáveis, relógio controlado e transporte falso.

- python -m unittest discover -s tests -v
- python -m unittest discover -s tests -p 'test_lifecycle.py' -v
- python -m orchestrator --project ".\fixture com espaço" --home ".\estado" session close

Exigir suíte anterior verde, incluindo DENY_GIT_PUSH_ORIGIN em ambos os adaptadores aplicáveis, e nenhum efeito externo. Antes da migração parar clientes, fazer backup consistente pela API SQLite e testar restauração. Aplicar esquema aditivo transacional com versão. Em reversão desligar ponte e novos comandos, preservar fila, recibos e arquivos, reconciliar reservas, parar escritores, remover os 12 triggers e restaurar user_version anterior em transação verificada, testar escrita legada em cópia isolada e só então retomar cliente legado. Restaurar backup isoladamente se necessário, sem descartar transições posteriores. Comentários já enviados exigem tratamento humano.

Decisões humanas pendentes incluem adoção do arquivo externo, política de retenção, orçamento e destino por projeto. Nenhuma publicação ou limpeza está autorizada.


## Revisão independente de 30/12/2026

AGY, reviewer da Fase 2, avaliou o ADR, o plano inicial e o README do orchestrator em modo assistido. Parecer original **changes_requested**. Síntese por área e resposta do planner na revisão 2.

| Área | Parecer do AGY | Resposta proposta |
|---|---|---|
| Arquitetura | Aprovou a divisão local e pediu vínculo de sessões e isolamento do estado | Passo 2 vincula tabelas, congela roster e respeita --home |
| Segurança | Faltava controle efetivo de redirects e permissões NTFS | Passos 2 e 4 exigem DACL e teste do transporte antes de habilitar rede |
| Compatibilidade | Codex e AGY assistidos compatíveis. Faltavam detalhes Windows, Git e gh | Promoção sem sobrescrita, espera limitada, flags do índice, limite de páginas e saída 3 offline |
| Perda de trabalho | Ignorados impediriam fechar projetos comuns | Avisar no fechamento e bloquear retirada |
| Exposição | Nomes de arquivos poderiam vazar nos recibos | Somente códigos e contagens nas verificações |
| Fase 2 | Reuso adequado, faltava transição do arquivo e do banco | Arquivo legado preservado, versão e bloqueio de escritas legadas |

Na revisão 2, AGY manteve changes_requested. Considerou resolvidas arquitetura, compatibilidade, perda de trabalho e exposição. Pediu cobertura de redirects no mesmo host, separação do transporte autenticado e detalhamento dos triggers e da reversão.

A revisão 3 incorpora esses pontos nos passos 2 e 4 e na reversão. O aceite local exclui o transporte real do passo 4. Só a prévia e o simulador da ponte entram na estimativa. A ativação exige decisão posterior sobre autenticação sem acesso direto ao token e prova de recusa de redirects inclusive no mesmo host. AGY emitiu approved para ADR-007 e revisão 3 local em 30/12. Considerou atendidos os dois pareceres anteriores, incluindo reversão dos triggers e isolamento do transporte. Confirmou compatibilidade com a Fase 2, preservação dos guardrails e controles de perda e exposição. Recomendou a nova ordem. A aprovação técnica do desenho não autoriza executar as etapas seguintes.
