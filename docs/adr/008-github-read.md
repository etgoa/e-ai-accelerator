# ADR-008 — Qualificação local de leitura GitHub (6A)

O humano autorizou somente testes locais. O único comando novo será github qualify. Ele não recebe URL, projeto de destino, segredo ou política de TLS. Os comandos de fechamento, elegibilidade e publicação continuam sem acesso ao GitHub. A qualificação real de um projeto privado exige outra autorização.

## Decisões para a bancada local

- Dois servidores HTTPS escutam apenas em 127.0.0.1. Usar endereços IP literais de loopback e localhost para o segundo destino dos redirects. A primeira URL sempre usa IP literal e porta dinâmica do servidor de teste. Não há cliente de produção, troca de host por ambiente, proxy, configuração de usuário ou opção para desativar TLS. Gerar certificado efêmero de teste via OpenSSL em diretório temporário, sem instalação no sistema. Confiar nele apenas no processo de teste via --cacert.
- Usar curl do sistema >= 8.3.0, -q primeiro, GET fixo, --proto =https, --no-location, --max-redirs 0, --noproxy *, sem retry. Exigir 200, JSON e limites de tempo e tamanho. Combinar --max-filesize com leitura limitada do pipe em Python e prazo para matar processo bloqueado. Não exibir corpo, headers ou stderr.
- Criar ambiente mínimo exclusivo para o processo filho. Excluir configurações TLS, netrc, proxy, debug e credenciais do usuário. Usar --variable %E_AI_FIXTURE_AUTH e --expand-header para um valor fictício constante da bancada. Ausente ou vazio bloqueia antes da requisição. Nunca consultar autenticação do gh nem definir variável global. O teste demonstra a expansão nativa. A injeção real por provedor independente permanece pendente.
- Validar nome e ID imutável de repositório, visibility igual a private e private booleano true no REST. Proibir fork, repositório arquivado ou desativado. Verificar referência de origem, commit exato e referência da base. Selecionar somente o PR indicado pelo número exato do cenário. Exigir state closed, merged true, merged_at UTC, head e base com IDs, nomes, refs e SHAs esperados. A comparação de commits deve provar ancestralidade da origem na base. Revalidar referências e visibilidade. Somente códigos e contagens saem da bancada.
- A prova usa exclusivamente dados sintéticos. Mudança de destino, 3xx no mesmo ou outro host, falha de transporte, metadado ausente e erro de autenticação devem falhar sem segunda requisição ao destino redirecionado. Nunca usar o resultado como autorização ou prova de um projeto real.

## Entrega e reversão

Adicionar o verificador, a bancada de loopback, a CLI, testes e documentação. Sem migração, mudança de perfil, publicação ou ativação de rede externa. Para reverter basta deixar de chamar o comando. Antes de qualquer uso real devem ser qualificados o transporte fixo https://api.github.com, a autenticação externa, as permissões mínimas e a associação ao Git local.


## Aceite da bancada

O cenário separa o SHA da base anterior, o SHA da origem, o commit de merge e a ponta posterior da base. Conferir os pais do merge, a ponta da comparação e a contagem total. Comparações incompletas falham. O exemplo cobre um único histórico sintético. Outros tipos de merge, paginação e branches removidas exigem qualificação futura.

O certificado de teste inclui o IP de loopback e localhost. Cada um dos cinco códigos de redirect é exercitado no mesmo servidor e no segundo servidor por nome e por IP. Os 15 casos devem terminar sem segunda requisição. A saída local_pass não permite ativar consultas reais.

Referências de contrato e opções do cliente incluem o [manual do curl](https://curl.se/docs/manpage.html), a [CLI do GitHub](https://cli.github.com/manual/gh_api), [referências Git](https://docs.github.com/en/rest/git/refs#get-a-reference), [pull requests](https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request) e [comparação de commits](https://docs.github.com/en/rest/commits/commits#compare-two-commits).
