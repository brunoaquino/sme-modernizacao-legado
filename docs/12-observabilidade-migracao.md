# Observabilidade durante a migração

**Resumo.** Observabilidade é obrigatória desde a Fase 0, no legado e no que for nascendo, e permanece até o desligamento. O objetivo é comparar legado e novo com os mesmos indicadores, decidir o go/no-go de cada corte e acionar rollback com dado, não com impressão. A stack é OpenTelemetry até Prometheus, Loki, Tempo e Grafana, toda open source e no datacenter, com a entrada (APISIX) e a plataforma (Kubernetes, Ceph, CloudNativePG) no mesmo Grafana. A série medida também corrige o dimensionamento indicativo da plataforma antes de cada leva de compra de hardware. O desenho Lucid é o diagrama **08 Observabilidade da migração**, na [galeria de diagramas](../README.md#diagramas). O uso desses gates no calendário está em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md). SLOs de produto, que continuam valendo depois da migração, estão em [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md).

## 1. Por que começa na Fase 0

Sem linha de base, “o novo está melhor” não tem com o que se comparar, e o primeiro pico vira o instrumento de medida. A Fase 0 instrumenta o .NET 6, o PostgreSQL, o pool e a fachada APISIX antes de existir serviço Django em produção. Esse baseline é gate de tudo que vem depois: a Fase 1 só abre quando o legado está mensurável; o primeiro corte de rota (Diário, agosto) só ocorre com o painel legado × novo já no ar desde maio.

Durante a convivência, os dois lados recebem tipos diferentes de carga (coorte pequena no novo, rede no legado). O painel mostra taxa, erro e latência por rota e por coorte, senão a média da rede esconde a escola piloto. Rollback automático olha a coorte, não o agregado da secretaria inteira.

## 2. O que medir

Três classes, uma tabela. “Onde” diz se a série nasce no legado, no serviço novo, na entrada, ou nos três.

| Classe | Métrica | Fonte | Onde | Meta / alerta |
|---|---|---|---|---|
| Volumetria | Requisições/s por rota e por sistema | RED do OpenTelemetry; access log do APISIX | Legado, novo, entrada | Desvio sustentado acima de 30% contra o baseline, sem corte programado, vira alerta |
| Volumetria | Usuários simultâneos e sessões ativas | Contagem no APISIX e sessões no Keycloak | Entrada, legado, novo | Sem teto chuteado antes do baseline; o pico medido alimenta o k6 |
| Volumetria | Lançamentos de nota e de frequência por minuto | Métrica de domínio no `svc-notas`, no `svc-frequencia` e no .NET | Legado × novo | Queda no novo com alta no legado, coorte ligada, indica flag ou cliente no caminho errado |
| Volumetria | Matrículas por minuto e profundidade da fila virtual | `svc-matricula` | Novo (legado até o corte) | 429 com posição é sucesso degradado; alerta se a espera passar do teto combinado com a secretaria |
| Volumetria | Documentos emitidos e idade da fila prioritária | Contador de PDF e fila Celery | Novo e legado | Alerta se a idade passar de 15 s; conclusão em menos de 30 s |
| Volumetria | Profundidade e idade das filas RabbitMQ | Exporter do RabbitMQ | Plataforma | Idade crescente = consumidor parado |
| Performance | Latência p50, p95 e p99 por rota | Histograma OTel e latência do APISIX | Legado, novo, entrada | Go: p95 do novo ≤ p95 do legado e ≤ 300 ms (leitura) ou 500 ms (escrita do diário) |
| Performance | Taxa de 5xx e de 4xx | RED | Legado, novo, entrada | Go: 5xx < 0,5%. Rollback: 5xx > 1% por 5 min. 4xx de validação não consome disponibilidade |
| Performance | CPU, memória, conexões no PostgreSQL e no PgBouncer, locks | Exporter do banco, `pg_stat_activity`, pool | Legado e novo | Alerta em saturação do pool ou lock acima do limiar visto no baseline |
| Performance | Overhead da entrada, hit do cache de decisão, bloqueios do WAF | Métricas do APISIX (Prometheus) e log do Coraza (Loki) | Entrada | Overhead p95 ≤ 15 ms; hit ≥ 80% no pico; p95 da validação em miss ≤ 3 ms; falso positivo do WAF investigado antes de cada corte |
| Saturação | Saúde da plataforma: nós, Ceph (OSD, capacidade, latência), CloudNativePG (lag local e entre sítios), Redis, RabbitMQ | Exporters de cada componente no Prometheus | Plataforma | Ceph < 75% de capacidade; lag entre sítios < 5 min; nenhum nó `NotReady` na véspera de corte |
| Integração | Lag do CDC Debezium | Métrica do conector e atraso de slot/WAL | Legado → novo | Go: < 30 s. Pausa ou rollback: > 5 min |
| Integração | Divergência da reconciliação | Job diário, métrica por agregado | Legado × novo | Zero em nota fechada, vaga efetivada e documento emitido. Contagem de rascunho: 0,1% só abre investigação |
| Integração | Idade do outbox | Tabela de outbox | Novo → legado | Alerta acima de 60 s; zerar antes do fechamento de bimestre da coorte |

Saturação de CPU e memória do processo entra no mesmo exporter. Ela informa a infra; não vira, neste documento, uma tabela de máquina.

## 3. Stack

Padrão único: OpenTelemetry. Django usa o SDK e a auto-instrumentação (HTTP, PostgreSQL, Celery). O .NET 6 legado usa OpenTelemetry .NET auto-instrumentation, sem reescrever o monolito para isso. O React usa OpenTelemetry Web / Grafana Faro e Web Vitals (LCP, INP, CLS) por rota, no RUM do navegador da escola. O build é o SPA Vite; o RUM não envia corpo de formulário nem nota.

Dentro de cada cluster (e nas VMs do legado) rodam **só agentes**: OpenTelemetry Collector (recepção OTLP, log dos containers, lote, filtro de atributo proibido, exportação) e Prometheus em modo agent (coleta dos exporters). Eles enviam para a **observabilidade central no cluster `gestao`**: Prometheus guarda métrica, Loki guarda log, Tempo guarda trace, Grafana é a tela, Alertmanager página o plantão. Uma pilha só para todos os clusters, fora do `prod`: o pico do diário não disputa recurso com a telemetria, e a ferramenta que mostra o incidente não cai junto com ele. Um Prometheus pequeno no `dr` vigia o central.

A entrada (APISIX, Coraza) e a plataforma (Kubernetes, Cilium/Hubble, Ceph e o RGW — erros, latência, tamanho dos buckets, atraso de arquivamento de WAL, duração do ensaio de restore —, CloudNativePG, Redis, RabbitMQ, Vault) exportam métrica para o mesmo Prometheus e log para o mesmo Loki. O trace context W3C (`traceparent`) nasce ou é preservado no APISIX e segue pelo serviço Django e, nas rotas não migradas, até o .NET legado. Um 5xx na escola se procura num trace só, da entrada ao banco.

Correlação: o APISIX gera ou preserva o identificador (`X-Request-Id`, alinhado ao `traceparent`). Django, Celery e o legado o carregam. Sem isso, “a nota não gravou” se procura em quatro lugares.

## 4. Baseline do legado na Fase 0

Antes de PgBouncer, índice e APISIX mudarem o comportamento, a primeira semana de março registra o “antes” cru: req/s por rota, p95, 5xx, conexões abertas, sessões, erros de conexão. A segunda leitura, com pool e réplica, é o baseline operacional — a linha contra a qual o serviço novo será cobrado. As duas ficam gravadas. Metas absolutas (300 ms, 500 ms, 99,9%) continuam sendo destino; o go de um corte também exige não piorar o baseline operacional daquela rota.

O baseline cobre, no mínimo, dias de aula cheia. Se março não tiver pico de diário, o relatório diz isso, e o ensaio k6 usa o maior pico que o `pg_stat_statements` e o access log conseguirem sustentar, marcado como extrapolação.

## 5. Dashboards obrigatórios

| Dashboard | Pergunta que responde |
|---|---|
| Visão executiva da migração | Qual percentual de tráfego ainda está no legado, por contexto; coorte atual; último go/no-go; incidentes da quinzena |
| Legado × novo por domínio | p95, erro, req/s e saturação da mesma rota nos dois lados, filtrado por coorte |
| Entrada e plataforma | Overhead do APISIX, 401/403, hit do cache de decisão, bloqueios do WAF, rate limit; nós por pool, Ceph, lag de réplica local e entre sítios, sessão BGP do VIP |
| Banco e PgBouncer | Conexões físicas versus sessões de aplicação, lag de réplica, locks, checkpoints, no legado e em cada serviço |
| Filas, CDC e outbox | Profundidade e idade por fila, lag do Debezium, idade do outbox, slot de WAL |
| Reconciliação | Divergência por agregado (nota fechada, frequência, vaga, documento), idade do último job bem-sucedido |

A secretaria vê, na visão executiva, a profundidade da fila de matrícula e o prazo de documento. O plantão vê o restante. Canary sem esses painéis é percentual cego.

## 6. SLOs e burn-rate

Os SLOs de produto estão no documento 10: 99,9% no ano, 99,95% nas janelas críticas, p95 de leitura < 300 ms, p95 de escrita do diário < 500 ms, overhead da entrada ≤ 15 ms, documento < 30 s, divergência zero no dado crítico. Aqui eles viram recording rules e alerta de queima de orçamento.

- **Página:** a janela de 1 hora e a de 6 horas, juntas, projetam o esgotamento do orçamento mensal em menos de dois dias.
- **Ticket:** a janela de 3 dias projeta esgotamento antes do fim do mês.

A janela crítica (matrícula, início do ano, fechamento de bimestre) tem orçamento próprio. Um fevereiro ruim não é compensado por um abril vazio na conta que o plantão olha. Erro de cliente (4xx de validação) não consome orçamento. 429 da fila virtual, com posição no corpo, conta como sucesso degradado.

## 7. Go/no-go de cada corte e gatilhos de rollback

Vale para o piloto e para cada ampliação de coorte. A mesma tabela está no plano de migração; a implementação do número é esta aqui.

| Indicador | Go | Rollback ou pausa |
|---|---|---|
| p95 da rota no novo | ≤ p95 do legado no baseline e ≤ meta (leitura < 300 ms; escrita do diário < 500 ms) | p99 > 2× o baseline por 5 min reverte a flag da coorte |
| 5xx na coorte | < 0,5% nas duas semanas | > 1% por 5 min reverte a flag e página |
| Lag do CDC | < 30 s | > 5 min pausa a ampliação; reverte a coorte se o legado depender do evento, depois de drenar a outbox |
| Reconciliação | 0 em nota fechada, vaga efetivada e documento emitido | Divergência não explicada em dado crítico bloqueia o go e reverte a coorte se o corte já ocorreu |
| Estabilidade | 2 semanas na coorte, com dia letivo cheio | Página repetida na coorte impede ampliação |
| Outbox | Zerada antes do fechamento; alerta se a idade passar de 60 s | Idade crescente com consumidor parado |
| k6 | Dentro do SLO e sem regressão contra o baseline | Sem ensaio comparado ao baseline, o voto é no-go |
| Entrada e plataforma | Overhead p95 ≤ 15 ms; cache de decisão dentro do hit da seção 2; Ceph saudável; DR com lag < 5 min | Erro sustentado no APISIX, Ceph degradado ou DR atrasado: o corte espera |

Os dois gatilhos de cinco minutos (5xx e p99) são automáticos: a flag da coorte volta para o legado sem esperar reunião. A decisão em cache no APISIX expira em até 60 s; o runbook completo cabe em menos de 5 minutos. Outbox da coorte é drenada antes de devolver escrita. Os outros gatilhos pausam ampliação e acordam o plantão, com o mesmo botão de flag no runbook.

## 8. Ensaio de carga

k6 (AGPL, uso interno) em homologação, dado anonimizado, antes de cada corte e antes de cada janela crítica. O relatório coloca o resultado ao lado do baseline da Fase 0 e ao lado da meta absoluta. Passa se não piorar o baseline e se couber no SLO. Cenários mínimos: leitura na ordem do pico de matrícula (25–40 mil sessões, ~3–5 mil req/s no APISIX); 1.500 escritas/s no diário; fila de documentos de um fechamento; matrícula com fila virtual; overhead da entrada (APISIX) no caminho quente e em miss. Promoção do primário do PostgreSQL entra no ensaio só como prova do HA que o ambiente existente já tem, combinada com a infra, com meta de failover < 1 min e RPO 0. Este case não desenha esse HA.

## 9. Relatório de volumetria antes da janela crítica

Uma página, publicada antes de: pré-matrícula de novembro, emissão de fim de ano, duas últimas semanas de cada bimestre, e matrícula de janeiro. Conteúdo: req/s por rota no legado e no novo, usuários simultâneos, profundidade de fila, 5xx, p95, lag de CDC, idade do outbox, folga de conexões no PgBouncer e de CPU frente ao baseline. Destinatários: squad, SRE e a infra da SME. Se a folga estiver fina, a ação é reduzir coorte, segurar o corte, ou antecipar a segunda leva de nós do pool `app` (planejada com esta mesma série, nunca durante a janela).

## 10. Capacidade do on-prem a partir do medido

O on-prem existe e está em produção: monolito em VM, PostgreSQL do legado, rede das escolas, e a plataforma em que os serviços novos vão rodar. Este documento não traz vCPU, RAM, disco nem quantidade de máquina. Quando a série mostrar saturação (pool, CPU do banco, idade de fila, lag de réplica), a plataforma abre pedido para a infra da SME com o gráfico e o horizonte (próximo bimestre, próximo janeiro). HPA e KEDA escalam até o teto que essa plataforma sustentar. O teto não é inventado aqui.

## 11. LGPD na telemetria

Log, trace, métrica e RUM não carregam PII. Proibido em atributo de span e em linha de log: nome, CPF, e-mail, telefone, valor de nota, valor de frequência, conteúdo de declaração. Identificadores de aluno, responsável e usuário vão pseudonimizados (HMAC com chave no Vault, chave fora do Loki e do Tempo). Identificador de escola e de regional pode permanecer, porque o corte é por coorte e o plantão precisa filtrar. O corpo HTTP não é capturado pela auto-instrumentação; o Collector descarta `db.statement` com literal e qualquer atributo fora da lista permitida. A trilha de negócio (quem lançou a nota, quem emitiu o documento) continua na tabela de auditoria do serviço, com a guarda legal do documento, e não no log de telemetria.

## 12. Retenção

| Sinal | Prazo |
|---|---|
| Prometheus (métrica operacional) | 30 dias |
| Loki (log) | 30 dias |
| Tempo (trace) | 7 dias |
| Recording rules de SLO | 13 meses |

Trace no pico amostra 100% de erro e uma fração do sucesso, para o Tempo não virar o incidente. Trilha de negócio não usa esses prazos.

## 13. Responsabilidades

| Quem | O que sustenta |
|---|---|
| Plataforma / SRE (duas pessoas no plano-base) | Collector, dashboards, Alertmanager, burn-rate, harness do k6, relatório de volumetria, runbook de cada alerta de página |
| Squad de produto | Métrica de domínio (nota por minuto, matrícula por minuto, reconciliação) e o voto de go com esses números |
| DBA, part-time | `pg_stat_statements`, pool, locks, lag de réplica |
| Infra da SME, part-time | Hardware, rede e sítio B; ajuste de capacidade quando o relatório mostrar saturação; operação conjunta da plataforma |

Não há NOC de 24 horas. Alerta de página é queima de orçamento, 5xx da coorte, banco, fila prioritária, lag de CDC e disco de WAL. Alerta sem runbook é ruído e sai. No cenário de time menor do documento 08, sem SRE dedicado, esta lista continua existindo: ela passa a ser parte do mesmo squad, e o primeiro corte espera o painel, não o contrário.

## 14. Fluxo da telemetria

```mermaid
flowchart LR
  react["React: OTel Web / Faro e Web Vitals"]
  django["Django: SDK e auto-instrumentação"]
  dotnet[".NET 6: auto-instrumentação OTel"]
  edge["APISIX, Kubernetes, Ceph, CloudNativePG: exporters"]
  collector["OTel Collector (agente em cada cluster)"]
  pagent["Prometheus agent (em cada cluster)"]
  subgraph central [Cluster gestao — observabilidade central]
    prom["Prometheus"]
    loki["Loki"]
    tempo["Tempo"]
    grafana["Grafana e Alertmanager"]
  end
  react --> collector
  django --> collector
  dotnet --> collector
  collector --> prom
  collector --> loki
  collector --> tempo
  prom --> grafana
  loki --> grafana
  tempo --> grafana
  edge --> pagent
  pagent -->|remote write| prom
```

O diagrama Lucid **08 Observabilidade da migração** é a figura desta seção para a banca. Este mermaid é o apoio no repositório.
