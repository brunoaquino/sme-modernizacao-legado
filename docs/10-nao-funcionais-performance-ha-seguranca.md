# Requisitos não funcionais: desempenho, disponibilidade e segurança

**Resumo.** A meta de disponibilidade é 99,9% no ano e 99,95% nas janelas críticas; a de latência é p95 abaixo de 300 ms na leitura e de 500 ms na escrita do diário; documento oficial sai em fila, em menos de 30 segundos, e 100% dentro do prazo legal. Tudo roda nos datacenters da SME, em Kubernetes próprio (RKE2 + Rancher). A perda de um nó ou do primário do banco se recupera em menos de um minuto, com RPO zero graças à réplica síncrona do CloudNativePG. A perda do prédio inteiro cabe em RTO de 4 horas e RPO de 5 minutos, no sítio B. A entrada (APISIX + Coraza) autentica e filtra antes de qualquer serviço, com orçamento de latência de até 15 ms no p95 e três réplicas em nós dedicados. O caminho crítico continua sendo PostgreSQL com pool e partição, fila, pré-escala e um conjunto curto de práticas de resiliência que um time de ~8–10 pessoas consegue operar. Nenhum destes números vale sem medição: **a observabilidade é requisito da migração inteira** (seção 7 e [12-observabilidade-migracao.md](12-observabilidade-migracao.md)), com legado e novo instrumentados desde a Fase 0.

Diagramas oficiais (Lucid): ver a [galeria de diagramas](../README.md#diagramas) — em especial **05 Infraestrutura on-prem (Kubernetes)**, **08 Observabilidade da migração** e **09 Fluxo: autenticação na entrada**. Clusters, entrada, storage e DR estão em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md).

## 1. SLI e SLO

O SLI mede. O SLO é o contrato interno com a secretaria. Não há, no edital, o número atual de disponibilidade: a linha de base nasce na fase 0, e as metas abaixo são destino, não medição já feita.

| Classe | SLI | SLO |
|---|---|---|
| Disponibilidade anual | Proporção de requisições válidas (autenticadas no APISIX) com resposta que não é 5xx, medida no access log do APISIX, excluindo health check. 401/403 da entrada não entram no denominador | **99,9%** |
| Disponibilidade nas janelas críticas (matrícula, início do ano, fechamento de bimestre) | O mesmo SLI, só nas janelas | **99,95%** |
| Leitura | p95 da latência, no APISIX, das rotas de consulta (inclui a entrada) | **< 300 ms** |
| Escrita do diário | p95 da latência das rotas de lançamento de nota e frequência | **< 500 ms** |
| Overhead da entrada | p95 de (latência total no APISIX − latência do upstream): TLS, WAF, autenticação, rate limit | **≤ 15 ms** |
| Autenticação | Hit ratio do cache de decisão do APISIX; p95 da validação em miss | ≥ 80% de hit no pico; p95 ≤ 3 ms em miss |
| Documento | Tempo até o PDF pronto (assíncrono) e cumprimento do prazo legal | **< 30 s** para a geração; **100%** no prazo legal |
| Frescor da fila prioritária | Idade da mensagem mais antiga na fila de documento com prazo | Alerta se passar de 15 s; SLO de conclusão em 30 s |
| Correção | Divergência da reconciliação diária | Zero em nota fechada, vaga efetivada e documento emitido |

Erro de cliente (4xx de validação, nota fora da escala, usuário sem lotação) não consome orçamento de disponibilidade. Timeout e 5xx consomem. 429 da fila virtual de matrícula, quando a requisição foi aceita na fila e a posição é devolvida de propósito, conta como sucesso degradado, não como queda — desde que o corpo da resposta diga a posição e o tempo. 429 opaco, sem fila, conta como erro.

**[Assunção]** As janelas críticas somam cerca de 8 semanas por ano (matrícula e início do ano, mais o fechamento dos quatro bimestres). Se a secretaria contar janeiro e fevereiro inteiros mais uma semana cheia por fechamento, o total vai para ~12 semanas e o orçamento em minutos cresce na mesma proporção. O percentual não muda.

Orçamento de erro, para tornar o percentual operável:

| SLO | Orçamento |
|---|---|
| 99,9% no ano (8.760 h) | **8 h 46 min** de indisponibilidade por ano, cerca de **44 min** por mês se o consumo for parelho — e ele não será: o freeze existe para não gastar esse orçamento em fevereiro |
| 99,95% nas janelas críticas (~1.344 h, na assunção de 8 semanas) | Cerca de **40 min** no total dessas janelas, no ano inteiro |

Alerta em duas velocidades, no estilo de taxa de consumo (burn rate), lido pelo Alertmanager a partir de recording rules:

- **Página:** a janela de 1 hora e a de 6 horas, juntas, projetam o esgotamento do orçamento mensal em menos de dois dias. Acorda gente.
- **Ticket:** a janela de 3 dias projeta esgotamento antes do fim do mês. Vira trabalho de horário comercial, não página.

A janela crítica tem orçamento próprio, separado do anual, para um fevereiro ruim não ser “compensado” por um abril vazio na estatística que o plantão olha.

## 2. RTO e RPO

| Camada / cenário | RTO | RPO | O que garante |
|---|---|---|---|
| Pod ou processo | < 30 s para voltar a receber tráfego | 0 | ReplicaSet, readiness, mais de uma réplica |
| Nó de computação | < 2 min para o pod stateless; < 1 min se o nó tinha o primário do PostgreSQL | 0 no sítio | Reagendamento, PDB, failover CloudNativePG ou Patroni |
| Primário do PostgreSQL | **< 1 min** (o brief também cita failover típico abaixo de 30 s como alvo de configuração) | **0** | Réplica síncrona (`ANY 1`) no CloudNativePG (no legado, no HA que a infra já opera) |
| Sítio inteiro (incêndio, perda do datacenter) | **≤ 4 h** | **≤ 5 min** | Cluster `dr` no sítio B: réplica CloudNativePG assíncrona, replicação multisite do Ceph RGW, mesmos charts pelo Argo CD. O RPO depende do enlace entre sítios |
| Pool `edge` inteiro (APISIX) | **< 5 min** | 0 | Três ou mais nós `edge`; perder todos é improvável. Runbook: remover o taint e agendar o APISIX no pool `app`, com o mesmo VIP por BGP |
| Cluster `gestao` (Rancher, Argo CD, Harbor, GitLab CE, Vault, observabilidade central) | Horas, sem impacto no usuário | 0 de dado de negócio; telemetria segura em buffer nos agentes por algumas horas | Os clusters de workload continuam rodando. Painel e alerta central ficam fora: o vigia no `dr` página o plantão, e os agentes reenviam o buffer quando o central volta. Além disso: segredos já entregues pelo External Secrets ficam no pod, credencial dinâmica de banco tem TTL de 24 h e certificado tem validade de dias. Deploy, segredo novo e emissão de certificado esperam. Restauração pelo backup do etcd, do Rancher e do snapshot Raft do Vault; o Vault do sítio B cobre segredo crítico |
| Enlace entre sítios | 0 para o usuário | Cresce enquanto o enlace estiver fora | Produção segue no sítio A; WAL e objeto acumulam; alerta de página quando o atraso ameaça os 5 min |

O RPO de 5 minutos do desastre de sítio é do enlace de replicação entre os prédios, não do PostgreSQL local. Com o enlace no chão, o sítio A segue com RPO 0 interno e o sítio B fica para trás até o enlace voltar. Por isso o atraso de réplica entre sítios é alerta de página, não gráfico decorativo.

**Disponibilidade composta, dita com honestidade.** Sem SLA de provedor para multiplicar, a disponibilidade depende de engenharia própria: três réplicas de cada componente crítico em nós distintos, energia e rede redundantes no datacenter (infra da SME), link de internet (de preferência dois, de operadoras distintas) e a mitigação de DDoS do provedor. **O ponto único mais provável é o link de internet**: se a SME tiver uma só saída, ela limita o SLO mais do que qualquer componente do cluster. Isso é levantado na Fase 0 e vira pedido à infra se for o caso.

O número do brief não se cumpre no papel: cumpre-se no ensaio semestral de DR. Se a promoção das réplicas e a subida no sítio B passarem de 4 horas no ensaio, o cluster `dr` passa a rodar com mais réplicas quentes.

## 3. Cenário de falha, comportamento, tempo

| Falha | Comportamento esperado | Tempo de recuperação |
|---|---|---|
| Pod da API de `svc-frequencia` ou de `svc-notas` morre | Readiness tira do APISIX; outra réplica daquele serviço atende; o ReplicaSet recria. O outro serviço de diário não entra nesse failover | Segundos para o tráfego; < 30 s para a contagem de réplicas |
| Nó de computação morre | Pods são reagendados nos outros nós do mesmo pool; PDB impede esvaziar réplicas demais num upgrade | < 2 min |
| Primário do PostgreSQL trava | CloudNativePG ou Patroni promove a síncrona. PgBouncer reconecta. Escrita que estava no meio retorna erro retryable; o cliente com `Idempotency-Key` reenvia | < 1 min |
| Réplica síncrona cai, primário fica | `ANY 1` passa a usar a outra standby. Escrita não trava. Se as duas standbys caem, a escrita **para** até o plantão decidir, por escrito no incidente, degradar para assíncrono | Detecção em segundos; escrita segue se ainda houver uma standby |
| Sítio inteiro | Runbook de DR: declarar desastre, promover as réplicas CloudNativePG no sítio B, escalar o cluster `dr`, trocar o anúncio BGP ou o DNS da entrada (ExternalDNS do `dr` assume a zona pública; TTL 60 s), comunicar secretaria. Modo somente leitura se a promoção ainda não terminou e a consulta for possível | ≤ 4 h para serviço essencial; RPO ≤ 5 min |
| Nó `edge` (APISIX) morre | O VIP deixa de ser anunciado por aquele nó; o roteador manda o tráfego para os outros (ECMP). Conexões em curso naquele nó caem e o cliente refaz | Segundos |
| Redis da entrada indisponível | APISIX em fail-soft: valida assinatura e claims com o JWKS em cache, pula a denylist, emite métrica e alerta. Token revogado pode valer até 5 min (vida do access token); rate limit cai para o contador local de cada réplica | Failover do Sentinel em segundos |
| Keycloak indisponível | Tokens já emitidos seguem válidos no APISIX (JWKS em cache); login novo e refresh falham. Prioridade de página | Failover do Keycloak (três réplicas) em segundos; banco no CloudNativePG |
| RabbitMQ perde um nó | Quorum queue continua com os outros dois. Publicação e consumo seguem | Sem downtime de fila |
| Vault perde um nó | Raft continua. Emissão de segredo segue | Sem downtime |
| Slot do Debezium para e o WAL cresce | Alerta antes do disco encher. Runbook: corrigir o conector ou derrubar o slot com decisão. O legado não pode morrer por causa do CDC | Minutos para conter; o dado que não passou entra na reconciliação |
| Ceph perde um nó de storage | Os dados seguem disponíveis (replicação 3×); o Ceph rebalanceia em segundo plano, com limite de banda para não roubar I/O. O PostgreSQL não usa Ceph e não sente | Sem downtime; rebalanceamento em horas |
| Ceph RGW indisponível | Emissão de PDF entra em fila e espera; validação pública serve o que está em cache no APISIX; arquivamento de WAL acumula em disco local, com alerta antes de ameaçar o RPO. PostgreSQL não depende do RGW para atender | Minutos (RGW roda em várias réplicas); sem perda de documento já gravado (versionamento e Object Lock) |
| Link de internet cai | Escolas e famílias perdem acesso; a rede interna da secretaria segue. Se houver segundo link, o BGP com as operadoras desvia | Depende do provedor; é o ponto único mais provável |
| Ataque volumétrico (DDoS) | Mitigação do provedor do link limpa o tráfego antes do datacenter; o Coraza e o rate limit tratam o que chega na camada de aplicação | Conforme contrato do provedor |

Upgrade planejado respeita PodDisruptionBudget e não coincide com freeze. O runbook de upgrade recusa drenar um nó se o cluster já estiver degradado: manutenção em cima de falha é o jeito mais comum de criar incidente.

## 4. Desempenho por camada

O pico de 3–5 mil requisições por segundo na entrada e o de 1.500 escritas por segundo no diário não se resolvem com a mesma técnica. Leitura se aproxima de cache; escrita se aproxima de disco, pool e fila.

| Camada | Técnica | Efeito esperado |
|---|---|---|
| Estático | Build Vite da SPA React em imagem nginx, atrás do APISIX, com cache longo (nome com hash), compressão Brotli/gzip e HTTP/2; code splitting por rota e orçamento de bundle no CI | A escola baixa só o JavaScript da rota que usa e o navegador guarda o resto; o link da SME carrega o asset uma vez por versão por navegador |
| Autenticação | Cache de decisão do APISIX (60 s), JWKS em memória e no Redis da entrada | No caminho quente não há ida à rede; pedido inválido morre antes do serviço |
| HTTP de leitura | Cache-Control em consulta que muda devagar (estrutura da escola, calendário). ETag. O `proxy-cache` do APISIX guarda a resposta pública de validação de documento (`/validar`) por segundos a minutos | Tira repetição do Django |
| Redis | Boletim já fechado, estrutura escolar, sessão, rate limit, chave de idempotência. TTL curto em dado que ainda muda no bimestre; longo no que já fechou | A leitura quente não chega ao primário |
| PgBouncer | Modo transação, um pool por cluster, teto de conexões físicas | Da ordem de 10–20 vezes menos sessão no PostgreSQL (referência do brief: ~3.000 conexões de aplicação para 150–300 físicas, distribuídas entre clusters) |
| Réplica de leitura | Relatório e listagem pesada vão para a assíncrona, com teto de lag. Passou do lag, a consulta espera ou é recusada com mensagem, em vez de ler número atrasado como se fosse oficial | O OLTP deixa de dividir CPU com o Educacenso |
| Partição | Diário: `ano_letivo` e subpartição mensal. Índice composto por turma e data, por aluno e ano. BRIN no que é append-only e ordenado no tempo. Índice parcial onde a consulta é “só o ano aberto” | Vacuum e índice cabem na janela; a consulta do bimestre não varre os anos anteriores |
| Consulta | Proibido N+1 no ORM: lista de turma usa `select_related` e `prefetch_related` (ou equivalente explícito). Paginação por keyset (a página seguinte parte da última chave, sem `OFFSET`). `pg_stat_statements` na fase 0 e de novo a cada corte | p95 de leitura < 300 ms deixa de ser chute |
| Escrita | Lote de frequência quando o professor salva a chamada inteira, não uma transação por aluno se a UX permitir um salvamento. Idempotência para o reenvio | Menos commit por clique, mesmo RPO |
| Relatório e documento | Assíncrono: `202 Accepted` mais consulta de status. Celery em fila separada | A geração < 30 s não segura a conexão do banco de nota |
| Fechamento de bimestre | Nivelamento por fila: o fechamento entra em trabalho, não em request síncrono de todas as turmas da rede | O pico vira profundidade de fila, que o KEDA enxerga |

Paginação por keyset é a regra em listagem de aluno e de lançamento. `OFFSET` alto em 800 mil linhas é carga disfarçada de “página seguinte”.

### 4.1 Entrada: latência e cache

Orçamento de latência adicionado pela entrada (ordens de grandeza; medir no k6 da Fase 1):

| Trecho | Caminho quente (decisão em cache) | Miss |
|---|---|---|
| TLS + roteamento no APISIX | 1–3 ms | 1–3 ms |
| Coraza (OWASP CRS, paranoia 1) | 1–4 ms | 1–4 ms |
| Autenticação | **0** | 1–3 ms (RS256 ~1 ms, Redis ~1 ms) |
| Salto ao pod com mTLS (Istio ambient) | 1–2 ms | 1–2 ms |
| **Total da entrada** | **~3–9 ms** | **~4–12 ms** |

- **Cache de decisão:** TTL de 60 s, chave = hash do token + rota. Com access token de 5 minutos, um professor ativo gera no máximo ~5 validações por rota por token. Nuance aceita e documentada: a decisão em cache pode valer até 60 s depois do `exp` ou da revogação.
- **JWKS:** em memória por 10 min; cópia compartilhada no Redis da entrada; `kid` desconhecido dispara um refresh único limitado a 1 por minuto.
- **Rate limit de rota:** acima do pico medido + 30%, para proteger contra loop de cliente sem cortar o pico legítimo.
- **Ganho principal:** o milissegundo da entrada é pequeno perto dos 300 ms; o ganho é que sessão vencida, bot e retry de token inválido deixam de consumir conexão, worker Gunicorn e banco.
- **Banda do link:** sem CDN, asset estático sai do datacenter. Com hash no nome e cache longo, cada navegador baixa uma vez por versão; o volume por versão é medido no piloto e entra no pedido de banda à infra.

O p95 de 500 ms na escrita inclui o commit síncrono para a réplica. Se o ensaio mostrar que a rede entre os nós do banco come a maior parte desses 500 ms, o ajuste é a rede e o disco, e o sync permanece. Desligar o sync para ganhar o gráfico fura o RPO 0, que é o requisito que justifica o desenho.

## 5. Fila, escala e ensaio

**Nivelamento.** Fechamento de bimestre, geração em massa de boletim e de documento, e prestação de contas entram por fila. A API devolve aceite e um identificador de trabalho. O usuário vê progresso. A prioridade é fixa: documento com prazo legal na frente de relatório analítico. Relatório não “fura” a fila de certificado na semana do conselho.

**Fila virtual de matrícula.** No pico, o `svc-matricula` (com o rate limit da rota no APISIX como teto bruto) limita quem está de fato na transação de vaga e põe o excedente numa espera com posição. Isso é load shedding com justiça, não erro. A profundidade dessa fila é métrica de negócio, visível para a secretaria, não só para o plantão.

**Escala.**

| Mecanismo | Onde | Gatilho |
|---|---|---|
| HPA | `stateless-web` | CPU e, de preferência, requisições por segundo |
| KEDA | `workers-celery` | Profundidade da fila, por fila (documentos escala sem esperar relatórios) |
| KEDA cron | Web e worker de matrícula, de frequência e de notas, cada um com o seu ScaledObject | Horas antes da janela do calendário, com fuso `America/Sao_Paulo` |
| Capacidade do pool `app` | Nós do cluster `prod` | Folga para o pico medido + 30%; o teto do HPA/KEDA não pode ser maior do que a capacidade que existe. Falta de nó vira compra antes da janela, não durante |

Escalar pod web não aumenta 1.500 escritas/s se o primário já está no limite. O teto de conexões do PgBouncer e o teto de workers do Gunicorn são anteparos: a escala para de pedir conexão quando o pool acabou, e a requisição vira fila ou 429, não uma abertura de conexão que derruba o PostgreSQL — que é o incidente descrito no edital.

**k6** (AGPL, uso interno, sem custo de licença) em homologação, com dado anonimizado, antes de cada corte e antes de cada janela crítica. Cenários mínimos:

| Cenário | Alvo | Passa se |
|---|---|---|
| Leitura de véspera de matrícula | Rampa até a ordem de 25–40 mil sessões simultâneas, ~3–5 mil req/s no APISIX | p95 de leitura < 300 ms, erro 5xx dentro do orçamento da janela |
| Escrita de fechamento | 1.500 escritas/s sustentadas no diário, repartidas entre `svc-frequencia` e `svc-notas`, cada um com o seu pool | p95 < 500 ms em cada serviço, conexões físicas dentro do teto do pool daquele cluster, réplica síncrona sem fila de espera crescente |
| Documentos | Volume de um fechamento de bimestre na fila prioritária | 95% dos PDFs prontos em < 30 s; nenhum job prioritário atrás de relatório |
| Perda do primário | Repetir o cenário de escrita derrubando o primário do banco | Failover de banco < 1 min, RPO 0, sem erro em massa depois da promoção |
| Comparação com o legado | Mesmo cenário contra o baseline do legado medido na Fase 0 | p95 e erro do novo iguais ou melhores que o legado; resultado anexado ao go/no-go ([12](12-observabilidade-migracao.md)) |
| Matrícula com fila | Pico acima da capacidade de transação de vaga | Quem excedeu recebe posição; quem está na transação não vê p95 de erro; o resto do sistema (consulta de histórico) segue |

Ensaio que só existe em produção, no dia da matrícula, não é ensaio.

## 6. Resiliência

| Prática | Regra |
|---|---|
| Timeout | Curto em toda chamada síncrona (APISIX → upstream, legado, Keycloak, banco, Redis). Sem timeout “infinito” herdado de cliente |
| Retry | Só em operação idempotente, com backoff exponencial e jitter. Quantidade pequena. POST de nota só repete com a mesma `Idempotency-Key` |
| Circuit breaker | `api-breaker` do APISIX na frente do legado e de cada serviço; health check do upstream tira alvo doente; `pybreaker` no cliente Python que ainda chama o .NET. Circuito aberto devolve erro rápido ou resposta degradada, não uma pilha de thread esperando |
| Anteparo (bulkhead) | Pool de conexão e worker separados por serviço. Fila Celery separada por prioridade. O relatório não empresta worker do certificado |
| Rate limit | Por IP, por token e por rota no APISIX (Redis da entrada), por escola no serviço (Redis da aplicação). Protege o diário de um script de escola e protege a escola de um bug de front que dispara em loop |
| Fila virtual | Matrícula online no pico, como acima |
| Degradação graciosa | Se o caminho de escrita saturar: consulta segue em somente leitura; lançamento de nota cai no rascunho local (IndexedDB) e reenvia. Documento deixa de ser síncrono — já é assíncrono por decisão. O que não se degrada em silêncio é a efetivação de vaga: ou entra na fila visível, ou recusa |
| Idempotência | Obrigatória em nota, frequência e matrícula. A chave vive o bastante para cobrir o retry do cliente e o da fila |

Retry sem idempotência, em nota, duplica lançamento ou cria conflito falso. Por isso a ordem é: primeiro a chave, depois o retry. Operação que não é idempotente (emitir um documento com efeito externo, por exemplo) não leva retry automático; leva status consultável.

## 7. Observabilidade como requisito da migração

**Não há corte sem medição.** Legado e novo são instrumentados desde a Fase 0, antes de qualquer tela nova, e permanecem instrumentados durante toda a migração, até o desligamento do .NET. O objetivo é triplo: (1) conhecer o **baseline** do legado antes de mexer; (2) comparar **legado × novo** com os mesmos indicadores, rota a rota e coorte a coorte; (3) decidir o **go/no-go** de cada corte e acionar o **rollback** por limiar numérico, não por impressão. O detalhe está em [12-observabilidade-migracao.md](12-observabilidade-migracao.md) e no diagrama **08 Observabilidade da migração**.

| O que se acompanha durante toda a migração | Exemplos |
|---|---|
| Volumetria | Requisições/s por rota (legado × novo), usuários simultâneos e sessões, lançamentos de nota e frequência por minuto, matrículas por minuto e fila virtual, documentos emitidos, profundidade e idade das filas |
| Performance e saúde | Latência p50/p95/p99 por rota, erros 4xx/5xx, saturação (CPU, memória, conexões e locks no PostgreSQL/PgBouncer), overhead e cache hit da entrada, saúde do Ceph e dos nós |
| Integração | Lag do CDC Debezium, idade do outbox, divergência da reconciliação legado × novo |
| Decisão | Go: p95 do novo ≤ p95 do legado e ≤ meta, erro < 0,5%, lag do CDC < 30 s, divergência = 0 em dado crítico, 2 semanas estáveis na coorte. Rollback por flag (< 5 min): 5xx > 1% por 5 min, p99 > 2× baseline, lag do CDC > 5 min |

Stack: OpenTelemetry (SDK e auto-instrumentação no Django, OpenTelemetry .NET auto-instrumentação no legado, OpenTelemetry Web / Grafana Faro na SPA React e no React legado), Collector e Prometheus em modo agent em cada cluster (só coletam e enviam); Prometheus central, Alertmanager, Grafana, Loki e Tempo no pool `obs` do cluster `gestao`. APISIX, Cilium/Hubble, Ceph, CloudNativePG, RabbitMQ, Redis, Vault e o próprio Kubernetes de todos os clusters chegam ao mesmo Prometheus central. Um Prometheus pequeno no `dr` vigia o central e página se ele sumir. O trace context W3C nasce no APISIX e segue até o serviço e o legado.

| Sinal | Padrão |
|---|---|
| Métrica de serviço | RED: taxa, erro, duração, por rota e por serviço |
| Métrica de recurso | USE: utilização, saturação, erro, em nó, pool de conexão, réplica, fila |
| Log | Estruturado, com `correlation_id` gerado no APISIX (`X-Request-Id`) e propagado até o worker. Sem nota de aluno no log de debug. Nível info no caminho feliz de auditoria de negócio (quem, o quê, qual turma), não o valor em claro se o evento de auditoria já está na tabela própria |
| Trace | Amostragem. No pico, amostrar 100% de erro e uma fração do sucesso, para o Tempo não virar o incidente |
| Dashboard | Visão executiva da migração, legado × novo por domínio (matrícula, diário, documentos, relatórios), entrada (APISIX), plataforma (nós, Ceph, Kubernetes), banco e PgBouncer, filas/CDC/outbox e reconciliação. A secretaria vê profundidade da fila de matrícula e documentos no prazo; o plantão vê o resto |
| Alerta | Burn rate de SLO, lag de réplica (local e entre sítios), lag de slot CDC, lag de outbox, disco de WAL, fila prioritária antiga, certificado (cert-manager: vencimento em menos de 15 dias e `Certificate` com `Ready=False`, que avisa a renovação falha antes do vencimento), selo do Vault, erro de sincronização do ExternalDNS, saúde do Ceph (OSD fora, capacidade > 75%), salto anormal de 401/403 no APISIX, sessão BGP do VIP, saúde do Redis da entrada, nó `NotReady` |
| Runbook | Cada alerta de página aponta para um runbook no repositório: o que é, como confirmar, qual o rollback, quem acordar na secretaria |

Correlação: o APISIX gera ou preserva o `correlation_id`, o Django o coloca no log e no trace, o Celery o carrega na mensagem. Sem isso, “a nota não gravou” não se procura em quatro ferramentas.

Retenção: 30 dias de métrica operacional, 30 dias de log, 7 dias de trace, 13 meses de recording rule de SLO. Trilha de negócio (emissão, lançamento fechado) não usa esse prazo: ela segue a guarda legal do documento, no banco e no objeto.

## 8. Segurança

Barra de construção: **OWASP ASVS nível 2**. Nível 3 não cabe no time nem no tipo de sistema; nível 1 é pouco para dado de menor e documento com efeito legal. A LGPD detalhada, o Keycloak e o mTLS estão em [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md). Aqui fica o que o pipeline e a operação têm de garantir sempre.

| Controle | Ferramenta (todas open source e gratuitas) | Onde |
|---|---|---|
| Segredo no Git | gitleaks | CI e, se o time adotar, pre-commit |
| SAST | Opengrep, com regras abertas da comunidade e um conjunto curto próprio (autorização de turma, SQL cru, `except` nu) | Pull request |
| Dependência | Trivy (fs e imagem) e auditoria de pacote Python/JS no CI | Pull request e Harbor |
| DAST | ZAP: baseline contínuo em homologação, varredura cheia antes de cada corte | Homologação |
| Imagem | Harbor recusa critical não aceito; imagem assinada; tag é o digest, não `latest` | Antes do Argo sincronizar produção |
| Admissão | Kyverno: proibir privileged e root, exigir request/limit, exigir NetworkPolicy no namespace, proibir hostPath fora da plataforma, só imagem assinada do Harbor | Cluster |
| Runtime | Falco: shell em pod de produção, leitura de segredo fora do padrão, binário inesperado | Cluster, alerta no Alertmanager |
| WAF | Coraza + OWASP CRS no APISIX, em todas as rotas | Já na Fase 0, primeiro em detecção |
| Autenticação | APISIX (JWT, escopo, revogação) + confiança por mTLS no middleware Django; teste de contrato dos cabeçalhos `X-SME-*` | Pipeline da plataforma e de cada serviço |
| Backup imutável | CloudNativePG (Barman Cloud) e pgBackRest do legado para o bucket `backups` do Ceph RGW, com Object Lock, versionamento e cifra; replicado para o sítio B; ensaio de restore | Mensal o ensaio de uma base; semestral o de desastre |
| Trilha | Append-only de negócio + cópia WORM no bucket `auditoria` (Object Lock); audit device do Vault; audit log do Kubernetes e do Rancher | Contínuo |
| Objeto | Buckets privados, acesso só por TLS e de dentro do cluster, usuário RGW por serviço com credencial de curta duração (Vault), cifra no servidor, nome de objeto sem dado pessoal | Terraform e revisão trimestral de política |

Gestão de vulnerabilidade e de débito é contínua, não um mutirão antes da apresentação. Imagem com CVE critical sem contorno tem prazo de dias, não de “próximo semestre”. Débito de arquitetura (adaptador de convivência, flag antiga, publication Debezium que já deveria ter morrido) entra no mesmo quadro, com dono, e o critério da fase 5 fecha o que for de legado. Débito sem data é folclore.

Hardening dos clusters: RKE2 com perfil CIS habilitado, etcd só na rede do control plane, API do Kubernetes sem endereço público, acesso administrativo só pelo Rancher com login do Keycloak e MFA, kubeconfig de curta duração. Nós com Ubuntu endurecido via Ansible (SSH só por bastião, disco cifrado com LUKS nos pools de dados e storage). O .NET em VM entra no mesmo endurecimento de SO (usuário de serviço, disco cifrado, sem RDP ou SSH aberto para a rede das escolas).

Segredo de produção não aparece em variável de CI em claro. O pipeline pede ao Vault um papel de curta duração. Rotação de senha de banco e de client secret do Keycloak tem calendário.

## 9. Operar com time pequeno

**[Assunção]** ~8–10 pessoas: um squad de produto (~6–7) e 2 de plataforma/SRE/observabilidade, com apoio part-time do DBA e da infra on-prem da SME (premissa do [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md)). Não há NOC de 24 horas. Há plantão leve.

O que torna isso possível é recusar variedade:

- Um template de serviço Django e um chart. Serviço que não nasce do template não entra em produção.
- GitOps como único jeito de mudar produção. Console do cluster não é ferramenta de deploy.
- Poucos produtos, os desta arquitetura. Ferramenta nova paga um ADR. A lista de ADRs é também uma lista de coisas que não se soma a cada semestre. Sem serviço gerenciado, a plataforma (Kubernetes, Ceph, APISIX, DR) é responsabilidade da casa: o Rancher, o GitOps e os runbooks existem para que duas pessoas de plataforma deem conta, e o suporte comercial do mesmo software aberto fica como opção se a operação provar que não dá.
- On-call de duas pessoas nas duas primeiras semanas de cada corte e nas janelas críticas. Fora disso, horário comercial, com alerta de página só para queima de orçamento, banco, fila prioritária e disco de WAL. Alerta que não acorda ninguém é dashboard.
- Runbook ao lado do alerta. Incidente sem runbook vira runbook no dia seguinte, ou o alerta era ruído e é desligado.
- Homologação parecida com produção o bastante para o k6 valer (réplica, pool, failover do primário), pequena o bastante para caber no mesmo prédio.
- Toil de certificado, de índice e de slot lógico automatizado ou explicitamente no calendário da plataforma. O que depender de memória de uma pessoa está errado.

SRE aqui é leve: orçamento de erro, ensaio, capacidade do calendário letivo e a recusa de snowflake. Não é uma equipe paralela de plataforma do tamanho do produto. Se a operação começar a pedir mais gente do que o reforço de uma pessoa de plataforma, a primeira pergunta é qual componente extra entrou, não qual concurso abrir.

## 10. O que fica de fora, de propósito

Não há multi-site ativo-ativo: o sítio B é DR, não segundo ponto de atendimento. Não há CDN: o asset sai do datacenter com cache longo no navegador. Não há sharding no dia 1. Não há 24×7 com escala de cinco pessoas. Não há SLO de p99.9 para toda rota: a rota de relatório assíncrono responde 202 rápido e trabalha na fila, e o SLO dela é o de frescor, não o de um GET síncrono. Prometer o mesmo p95 para o Educacenso e para a chamada do professor é o jeito de fracassar nos dois.
