# Plano de migração strangler

**Resumo.** A migração do que mais dói cabe em cerca de 12 meses, sem big bang. O ano 1 cobre as Fases 0 a 4 e o freeze com hypercare de janeiro e fevereiro. A Fase 5 fica para depois do ano 1. Diário (frequência e notas) e Matrícula vêm primeiro, porque são as maiores dores. Documentos e Relatórios ainda entram no ano 1. Avaliação e Cadastro continuam no legado até a Fase 5. Cada corte tem flag, ensaio comparado ao baseline e volta por indicador medido. O legado .NET 6 permanece a fonte da verdade de cada agregado até o cutover daquele contexto; depois vira consumidor, depois somente leitura, e só então é desligado, junto com o React legado.

O cronograma é baseado no tamanho e na senioridade do time e está sujeito a alterações conforme a composição e a senioridade do time.

**Observabilidade, do primeiro mês ao desligamento.** Ela é obrigatória desde a Fase 0 e cobre o legado e o sistema novo durante toda a migração — a entrada (APISIX) e a plataforma Kubernetes entram no mesmo painel desde que existem. Volumetria (requisições, usuários simultâneos, notas, matrículas, filas) e performance (p95/p99, erros, conexões, lag do CDC, divergência) são o que autoriza go, pausa e rollback. Sem a série medida, o corte não acontece, mesmo que o calendário esteja no mês certo. O desenho é o diagrama **08 Observabilidade da migração**; o detalhe está em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

Diagramas oficiais (Lucid): **07 Plano de migração 12 meses** e **08 Observabilidade da migração**, na [galeria de diagramas](../README.md#diagramas). O Gantt ao final é apoio. Os números de go/no-go estão em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

## 1. Premissas de time

**[Assunção]** O plano cabe em cerca de 8–10 pessoas: um squad de produto (~6–7: tech lead/arquiteto, 3 backend Django, 1–2 frontend React, 1 QA) e 2 de plataforma/SRE/observabilidade, com apoio part-time do DBA e da infraestrutura on-prem da SME. A plataforma Kubernetes (RKE2 + Rancher) é montada pela squad de plataforma com o time de infra da SME na Fase 0, em hardware da SME, com o dimensionamento indicativo do documento 05. **O hardware disponível até o fim da Fase 0 é caminho crítico**: se atrasar, a Fase 1 desliza junto.

Acelera: time sênior em Django, React e Kubernetes, hardware entregue cedo, acesso rápido a DBA e à infra, regras do legado documentadas.

Atrasa: time menor ou júnior, compra de hardware lenta, pouca experiência da infra com Ceph e Kubernetes, regra de negócio escondida no legado, divergência na reconciliação. O efeito de um time menor está na seção 15. Perder a janela de novembro da matrícula desliza um ciclo inteiro.

## 2. Prioridade: Diário e Matrícula primeiro

A ordem antiga (documento e relatório antes do diário) otimizava o risco de escrita e atrasava a dor que derruba a rede. Este plano inverte isso de propósito.

| Ordem | Contexto | Por quê agora |
|---|---|---|
| 1 | Diário — frequência e notas | Maior dor do dia a dia: queda de conexão no lançamento, transação longa, relatório no mesmo OLTP. É o tráfego que o professor sente toda semana |
| 2 | Matrícula | Maior dor de calendário e de exposição institucional. A janela de pré-matrícula é novembro; a matrícula de janeiro já tem de nascer no serviço novo. Quem perde novembro espera o ano seguinte |
| 3 | Documentos | Prazo legal e emissão de fim de ano. Entra no ano 1, depois que o diário já tem caminho de corte |
| 4 | Relatórios | A Fase 0 já tira o relatório pesado do primário (réplica de leitura). O serviço novo entra no ano 1, lendo réplica ou CDC |
| 5 (ano 2) | Avaliação e Cadastro | Boletim e histórico dependem do diário já cortado. Cadastro vira fonte da verdade só quando os outros contextos deixam de consultar o monolito |

Avaliação não fecha bimestre em cima de dois diários. Por isso ela espera a Fase 5, com o diário estável desde o 3º bimestre do ano 1.

## 3. Regras que valem para todas as fases

- **Observabilidade é obrigatória desde a Fase 0 e permanece até o desligamento do .NET.** O legado, o PostgreSQL, a fachada e, depois, os serviços Django e a plataforma entram com OpenTelemetry e ficam no mesmo painel. Cada corte compara legado × novo em volumetria e performance, contra o baseline. Indicador fora da faixa reverte a coorte; ausência de medição é no-go.
- Nenhum corte em janela crítica. Freeze cheio em janeiro e fevereiro. Freeze nas duas últimas semanas de cada bimestre. O que pode ocorrer dentro do freeze está na tabela do mês; corte, schema incompatível e upgrade de plataforma ficam de fora.
- Cada corte tem flag no Unleash (coorte por escola ou por regional), runbook, ensaio k6 em homologação com dado anonimizado comparado ao baseline, e um jeito de voltar o tráfego para o .NET em minutos. O critério numérico é o da seção 14 e do documento 12. Data de cronograma não autoriza corte.
- Sincronização em dual-run: Debezium (CDC) do legado para o novo; outbox do novo para o legado, passando pela camada anticorrupção (ACL), enquanto existir consumidor antigo. Sem escrita dupla síncrona.
- Dado de produção não entra em dev. Homologação usa amostra anonimizada.
- A fase só termina quando o critério de saída é verdadeiro, não quando o mês acaba. Atraso empurra o corte para a próxima janela segura, nunca para dentro do freeze.
- **[Assunção]** T0 = março de 2027, primeira janela segura depois do material do desafio (novembro de 2026) e fora da matrícula. O mês 1 é sempre esse março. Se a secretaria começar em outro mês, as fases deslizam até a janela equivalente. As datas abaixo são esse cenário, não um compromisso de edital.

Fases, no calendário canônico:

| Fase | Meses | Calendário | O que entrega |
|---|---|---|---|
| 0 — Estabilizar, observar e montar a plataforma | M1–M2 | mar–abr | Pool, índice, réplica, cache, APISIX+WAF, observabilidade no legado e baseline; em paralelo, clusters RKE2 + Rancher, Ceph e GitOps |
| 1 — Fundação | M2–M3 | abr–mai | CI/CD e GitOps, Vault, Keycloak, fila, CDC em shadow, flag, autenticação no APISIX, shell React, painéis legado × novo |
| 2 — Diário | M4–M7 | jun–set | `svc-frequencia` e `svc-notas`, mesma coorte, e telas React; piloto em agosto; 100% antes do fechamento do 3º bimestre |
| 3 — Matrícula | M6–M10 | ago–dez | `svc-matricula` e fila virtual; pré-matrícula de novembro no novo; corte até o início de dezembro |
| 4 — Documentos e Relatórios | M8–M10 | out–dez | Emissão assíncrona antes do fim de ano; relatório em réplica/CDC |
| Freeze + hypercare | M11–M12 | jan–fev | Nenhum corte. Matrícula de início de ano no novo, operação assistida |
| 5 — Pós-ano 1 | M13–M18 (est.) | mar–ago do ano 2 | Avaliação, cadastro como fonte da verdade, legado somente leitura, arquivado e desligado |

Ao final do ano 1, Diário, Matrícula, Documentos e Relatórios estão no novo: cerca de 70–80% do tráfego. O legado ainda atende Avaliação e Cadastro.

## 4. Calendário letivo e janelas

**[Assunção]** Calendário municipal típico, a confirmar com a secretaria antes de cravar o dia do corte. Bimestres de referência: 1º de fevereiro a abril, 2º de maio a julho, 3º de agosto a outubro, 4º de novembro a dezembro. O fechamento ocupa as duas últimas semanas do bimestre.

| Janela | Quando | Efeito na migração |
|---|---|---|
| Matrícula e início do ano | Janeiro e fevereiro, o mês inteiro | Freeze. Hypercare no ano 1. A matrícula já roda no novo |
| Fechamento de bimestre | Duas últimas semanas de abril, julho, outubro e dezembro | Freeze. Sem corte e sem upgrade |
| Recesso de julho | Primeira parte de julho, antes do fechamento | Preparar e ensaiar. Sem estreia de escrita |
| Janela segura | O restante: março, maio, junho, agosto, setembro, início de novembro, início de dezembro | Único lugar onde coorte nova entra |

Dentro do freeze é permitido: rollback por flag, correção de incidente, aumento de capacidade já ensaiado e combinado com a infra, pausar um conector, medir e operar o que já foi cortado. Fora isso, a produção não muda de caminho.

## 5. Mês a mês (março a fevereiro)

| Mês | Calendário letivo | Atividade | O que é proibido no freeze |
|---|---|---|---|
| Março (M1) | Meio do 1º bimestre. Janela segura | Fase 0: PgBouncer, índices guiados por `pg_stat_statements`, réplica de leitura para relatório, cache Redis, APISIX com WAF e rate limit na frente do legado, OpenTelemetry no .NET 6, início do baseline; plataforma: nós preparados (Ansible), clusters `gestao` e `nao-prod` | Sem freeze no mês. Corte de domínio continua fora: ainda não há serviço novo |
| Abril (M2) | Fechamento do 1º bimestre nas duas últimas semanas | Primeira quinzena: aceitar o baseline e abrir a Fase 1 (pipeline, Keycloak em paralelo ao login antigo). Últimas duas semanas: só operação | Nas duas últimas semanas: corte, schema incompatível, upgrade de plataforma, índice em tabela quente |
| Maio (M3) | Início do 2º bimestre, depois que o fechamento estabilizou. Janela segura | Fase 1: cluster `prod` com Ceph e CloudNativePG, GitOps, Vault, RabbitMQ, Debezium em shadow, Unleash, autenticação no APISIX, shell React e design system, dashboards legado × novo | Sem freeze. Rota acadêmica continua no legado |
| Junho (M4) | Meio do 2º bimestre. Janela segura | Fase 2: `svc-frequencia`, `svc-notas` e telas React em shadow de leitura. Comparar com o legado. Sem escrita piloto | Sem freeze. Escrita do diário espera o shadow fechar e o ensaio de julho |
| Julho (M5) | Recesso; fechamento do 2º bimestre nas duas últimas semanas | Recesso: preparar, ensaiar k6 contra o baseline, treinar a regional piloto, afinar runbook. Sem estreia | Nas duas últimas semanas: corte, mudança de regra, upgrade. No recesso, escrita nova também fica de fora: o mês é de ensaio |
| Agosto (M6) | Início do 3º bimestre. Janela preferida para piloto | Piloto de escrita do diário em uma regional, por flag. Começa a construção do `svc-matricula` (Fase 3), sem cortar matrícula | Sem freeze no início do mês. Ampliar além da coorte piloto na primeira semana, e cortar matrícula, ficam para depois do piloto segurar |
| Setembro (M7) | Meio do 3º bimestre. Janela segura | Expandir o diário por coortes de escola/regional até 100%, antes do fechamento do 3º bimestre. Matrícula segue em construção e shadow | A ampliação para quando faltarem duas semanas para o fechamento. Setembro ainda é janela, desde que o fechamento não seja antecipado para dentro do mês |
| Outubro (M8) | Fechamento do 3º bimestre nas duas últimas semanas. Início da Fase 4 | Primeira quinzena: diário já em 100%; documentos e relatórios em desenvolvimento; matrícula em ensaio k6. Últimas duas semanas: freeze | Nas duas últimas semanas: corte, schema, upgrade. O diário não pode depender deste freeze para “terminar de virar” |
| Novembro (M9) | 4º bimestre. Pré-matrícula e rematrícula | Se o go/no-go passar no início do mês, a pré-matrícula e a rematrícula rodam no `svc-matricula`. Documentos em shadow, rumo à emissão de fim de ano | Não é freeze de mês inteiro. Estrear matrícula sem os critérios do documento 12 é proibido. Empurrar o corte para a segunda quinzena também: perder o início de novembro desliza a matrícula um ciclo inteiro |
| Dezembro (M10) | Conselho, histórico, certificado, prestação de contas. Fechamento do 4º bimestre nas duas últimas semanas | Até o início do mês: concluir o corte da matrícula. `svc-documentos` e `svc-validacao` no ar antes da emissão de fim de ano. `svc-relatorios` lendo réplica ou CDC | Nas duas últimas semanas: corte novo, mudança de leiaute, upgrade. A emissão usa o caminho já cortado, ou permanece no legado. Não se estreia documento na semana do conselho |
| Janeiro (M11) | Matrícula e rematrícula de início de ano. Freeze o mês inteiro | Hypercare: a matrícula roda no novo, com operação assistida e medição. Planejamento não vira deploy | Corte, schema, upgrade de plataforma, ampliação de coorte, desligamento de módulo, estreia de Avaliação ou de Cadastro |
| Fevereiro (M12) | Início das aulas, enturmação. Freeze o mês inteiro | Hypercare continua. Medição do pico real. Planejamento do ano 2 (Fase 5), em homologação | O mesmo de janeiro. O legado ainda atende cadastro e avaliação; apertar esse resto não autoriza corte dentro do freeze |

## 6. Fase 0 — Estabilizar, observar e montar a plataforma (M1–M2, mar–abr)

**Pré-requisito (antes de T0).** Compra pública de servidores leva meses. A aquisição do hardware da plataforma (dimensionamento indicativo no documento 05) começa **antes** de março, ou a SME aloca capacidade livre que já tenha. Sem hardware no fim de abril, a Fase 1 desliza o mesmo tanto, e a Fase 0 continua entregando o que não depende dele (pool, índice, réplica, cache, APISIX em VM, observabilidade em VM).

**Objetivo.** Parar a sangria do pico — conexão, relatório em cima do OLTP, ausência de limite de taxa — e medir o legado antes de qualquer corte. Sem trocar a linguagem e sem mover regra de negócio.

**Entregas.** OpenTelemetry no .NET 6 (auto-instrumentação), Collector, Prometheus, Loki, Tempo, Grafana e Alertmanager. Baseline de volumetria e de performance de pelo menos uma janela de aula (documento 12). PgBouncer em produção, com queda da ordem de 10–20 vezes nas conexões físicas. Índices a partir do `pg_stat_statements`, com `CREATE INDEX CONCURRENTLY` e backup pgBackRest testado antes (no repositório que a infra já opera; ele passa para o bucket `backups` do Ceph RGW na Fase 1). Réplica de leitura sob os relatórios pesados. Cache Redis das consultas quentes. APISIX na frente do legado (em VM até o cluster `prod` existir; a configuração é a mesma), com rate limit e Coraza em detecção, roteando 100% para o .NET. Runbook de voltar cada peça (pool, relatório no primário, VIP). O monolito permanece nas VMs em que já roda.

**Em paralelo, a plataforma (squad de plataforma + infra da SME).** Hardware instalado e nós preparados com Ansible (Ubuntu 24.04, LUKS, tuning). Cluster `gestao` com Rancher, Argo CD, GitLab CE, Vault e Harbor (com espelho das imagens upstream); cluster `nao-prod`; Terraform com estado no primeiro Ceph. Observabilidade central (Prometheus, Alertmanager, Loki, Tempo, Grafana) sobe no pool `obs` do cluster `gestao` assim que ele existir; até lá, em VM, com o mesmo chart de configuração. Cada cluster novo já nasce com os agentes (OpenTelemetry Collector e Prometheus agent) apontando para ela.

**Rotas migradas.** Nenhuma. Todo prefixo de negócio continua no .NET.

**Tráfego no legado ao fim.** 100%.

**Critério de saída.** Pico de homologação, ou o próximo pico real se o calendário não oferecer outro antes do freeze de abril, sem queda de conexão. Relatório pesado comprovadamente fora do primário. Baseline aceito: p95, erro, req/s por rota, conexões e sessões registrados. Sem isso, a Fase 1 não começa em cima de banco sem pool, e nenhum corte posterior tem com o que se comparar.

## 7. Fase 1 — Fundação (M2–M3, abr–mai)

**Objetivo.** Ter onde os serviços novos nascem: cluster de produção, identidade, fila, flag, pipeline, autenticação na entrada e o molde de um serviço Django. Ainda sem cortar módulo acadêmico. Os dashboards legado × novo passam a existir, mesmo enquanto o “novo” for o serviço de exemplo e a plataforma.

**Entregas.** Cluster `prod` (RKE2 gerido pelo Rancher) com os pools `edge`, `app`, `dados` e `storage`, e os agentes de telemetria enviando para o `gestao`; Cilium com BGP; Istio ambient; Rook-Ceph com RBD e RGW (buckets `backups`, `assets`, `harbor`, `velero`, com Object Lock onde couber); CloudNativePG com o primeiro cluster compartilhado. Pipelines do GitLab CE e GitOps (Terraform, Ansible, Argo CD) apontando para o `prod`; políticas e engines do Vault (já no `gestao`, três réplicas Raft, unseal com custódia) para os serviços de produção. Keycloak federado ao AD/LDAP, em paralelo ao login antigo, sem desligar o login antigo. RabbitMQ em quorum. Debezium instalado, publication restrita a tabelas de baixo risco, em shadow. Unleash. Template de serviço Django (health check, OpenTelemetry, outbox, ACL). Shell React + TypeScript + Vite, design system extraído do React legado, servido por nginx atrás do APISIX. **APISIX migra para o pool `edge`** com autenticação no Keycloak ligada para o grupo piloto; todas as rotas de negócio continuam indo para o legado. Repositório do pgBackRest do legado passa para o bucket `backups` do RGW. Primeiro ensaio de perda de nó (PostgreSQL, Ceph, APISIX) e de restore. Cluster `dr` no sítio B começa a receber réplica, se o sítio B estiver pronto. Painéis do documento 12: visão executiva, legado × novo, entrada, plataforma, banco, filas.

**Rotas migradas.** Nenhuma rota acadêmica. O shell React atende só laboratório e o design system. O APISIX da Fase 0 segue na frente do legado; muda de VM para o pool `edge` do cluster `prod` sem mudar a configuração de rotas.

**Tráfego no legado ao fim.** ~100% das rotas de negócio. Asset estático de laboratório não entra nessa conta.

**Critério de saída.** Um serviço de exemplo percorre dev → homologação → produção canário e volta por rollback em menos de 5 minutos. Keycloak autentica o grupo piloto contra o AD. Debezium publica e o slot não cresce (lag visível no painel). APISIX no cluster carrega 100% do tráfego com autenticação ligada para o grupo piloto, com p95 de overhead medido (meta ≤ 15 ms). Perda de um nó de cada pool (edge, app, dados, storage) ensaiada sem queda. Dashboard legado × novo publicado. Falhou qualquer um desses, não se extrai o diário em cima de plataforma instável.

## 8. Fase 2 — Diário (M4–M7, jun–set)

**Objetivo.** Frequência e nota saem do monolito, escola a escola, com a escrita nivelada e com reconciliação limpa antes do fechamento do 3º bimestre.

**Entregas.** `svc-frequencia` e `svc-notas`, cada um com banco próprio, partição por ano letivo, `Idempotency-Key`, outbox, ACL, API e worker em Deployments separados. Os dois entram na mesma coorte: a escola migra o diário uma vez e, depois do corte, cada serviço escala sozinho. Telas React das rotas de diário (React Router, TanStack Query, React Hook Form + Zod, rascunho em IndexedDB via Dexie) chamam os dois contratos `/v1`. Shadow de leitura em junho: o ingress interno espelha GET idempotente, descarta a resposta sombra e compara fora da requisição. Julho para ensaio k6 contra o baseline (meta de trabalho: 1.500 escritas/s somadas, p95 < 500 ms em cada serviço) e para o runbook. Piloto de escrita em uma regional no início do 3º bimestre (agosto). Expansão por coortes até 100% em setembro, parando duas semanas antes do fechamento. Painel de reconciliação diária de nota e de frequência, cada uma contra o seu serviço. Diretores e professores da coorte treinados na semana do piloto (seção 16).

**Rotas migradas.** `POST /v1/frequencias`, `POST /v1/frequencias:lote`, `POST /v1/notas`, `GET /v1/diarios`, e as telas React correspondentes, por coorte. As demais rotas seguem no React legado e no .NET. Escrita não é espelhada: espelho de POST duplicaria nota.

**Tráfego no legado ao fim.** **[Assunção]** No dia letivo, o diário é cerca de 40–50% do tráfego. Com o diário em 100% no novo, o legado ainda carrega ~50–60% (matrícula, avaliação, cadastro, documentos, relatórios). O número real substitui esta faixa assim que o baseline da Fase 0 existir.

**Critério de saída.** Coorte piloto lança nota e frequência só no serviço novo durante duas semanas, incluindo dia de aula cheia, com os gates da seção 14 verdes: p95 de escrita ≤ baseline e < 500 ms, 5xx < 0,5%, lag de CDC < 30 s, divergência zero em nota fechada, outbox drenada antes de qualquer fechamento. O legado dessas escolas recebe o evento, e o relatório antigo fecha. Ampliação só na janela segura seguinte. Dual-run segue: CDC do legado para as escolas que ainda não viraram; outbox de volta para o legado enquanto o relatório antigo ler o banco antigo.

## 9. Fase 3 — Matrícula (M6–M10, ago–dez)

**Objetivo.** A pré-matrícula de novembro e a matrícula de janeiro–fevereiro nascem no `svc-matricula`, com fila virtual ensaiada. O corte termina no início de dezembro. Janeiro e fevereiro são hypercare, não estreia.

**Entregas.** `svc-matricula` com fila de espera virtual no pico (`POST /v1/intencoes-de-matricula` devolve 202 e a posição). Ensaio k6 contra o baseline, na ordem de 25–40 mil sessões simultâneas de consulta e do pico de inscrição. Shadow de leitura em setembro–outubro. Rematrícula e pré-matrícula de novembro no novo, se o go do início de novembro passar. Corte concluído até o início de dezembro. Runbook do que a escola faz se a fila passar do tempo máximo combinado com a secretaria. Regra de vaga confirmada com a coordenação pedagógica antes do ensaio — é política pública, não refinamento técnico.

**Rotas migradas.** `POST /v1/intencoes-de-matricula`, `POST /v1/matriculas`, `POST /v1/transferencias`, `GET` de consulta dessas rotas, e as telas React de matrícula, por coorte de regional. A flag é por regional de propósito: regra de vaga pode divergir, e a rede inteira não vira no mesmo dia.

**Tráfego no legado ao fim.** Fora do pico, a matrícula é faixa menor do ano. Somada ao diário já cortado, o legado cai em direção aos 20–30% que sobram para Avaliação e Cadastro — o fechamento conjunto com a Fase 4, no início de dezembro, é que crava os 70–80% no novo. Durante o pico de janeiro, o volume de matrícula está no novo; o legado segue respondendo cadastro e avaliação, e a enturmação de fevereiro pode apertar esse resto. O hypercare mede isso. Não se corta cadastro dentro do freeze para aliviar fevereiro.

**Critério de saída.** Go numérico da seção 14 no início de novembro, mais quatro semanas de estabilidade que atravessem a pré-matrícula (o hypercare de janeiro completa a prova de pico, já sem corte novo). Fila ensaiada no volume do pico: quem excedeu recebe posição; quem está na transação permanece dentro do SLO; consulta do resto do sistema segue. Reconciliação de vaga com limiar zero. Se o início de novembro falhar, não há segunda tentativa em dezembro nem em janeiro: a matrícula daquele ciclo permanece no legado e o serviço novo espera o novembro seguinte (seção 15).

## 10. Fase 4 — Documentos e Relatórios (M8–M10, out–dez)

**Objetivo.** Tirar do monolito a emissão com prazo legal e a leitura pesada que a Fase 0 só desviou para a réplica. A emissão de fim de ano usa o serviço novo, ou permanece no legado de propósito: não se estreia na semana do conselho.

**Entregas.** `svc-documentos`: certificado, declaração, assinatura (pyHanko; ICP-Brasil quando o documento exigir), gravação do PDF no bucket `documentos` do Ceph RGW (Object Lock com a retenção que o jurídico cravar), fila Celery prioritária no worker da própria emissão. `svc-validacao`: consulta pública por código, projeção mínima alimentada por `CodigoDeValidacaoPublicado`, sem banco e sem processo da emissão. Os dois sobem na mesma fase, porque o QR nasce com o documento, e escalam separados. O primeiro tipo a cortar é o de menor efeito legal, não o certificado de conclusão. `svc-relatorios` lendo CDC ou réplica, nunca o primário de frequência nem o de notas. Shadow e comparação de saída com o legado em outubro, fora das duas últimas semanas. Corte de documentos na primeira quinzena de dezembro, antes da emissão. Relatório do Educacenso isolado num adaptador de leiaute.

**Rotas migradas.** `POST /v1/documentos` e `GET /v1/documentos/{id}` em `svc-documentos`; `GET /v1/validacao/{codigo}` (pública) em `svc-validacao`; `POST /v1/relatorios` e `GET /v1/relatorios/{id}` em `svc-relatorios`, com as telas React dessas rotas. Validação pública pode ir à frente da emissão de um tipo, porque não escreve vaga nem nota e não abre o banco de documentos.

**Tráfego no legado ao fim.** Junto com o diário e a matrícula: **~20–30%** no legado (Avaliação e Cadastro). **~70–80%** no novo. **[Assunção]** a mistura exata sai do baseline; a meta do ano 1 é esta composição de contextos, não um percentual de marketing.

**Critério de saída.** No conjunto piloto, documentos emitidos pelo serviço novo batem com a regra conferida, divergência zero com o legado, validação pública funcionando, e o legado sem tráfego daquele tipo por duas semanas. 95% dos PDFs do ensaio prontos em menos de 30 segundos, nenhum job prioritário atrás de relatório. Relatórios do piloto saindo da réplica, com lag dentro do limiar. Aceite da secretaria escolar, além do da engenharia. PDF já entregue não é “desemitido” num rollback: permanece verificável pelo hash.

## 11. Freeze e hypercare (M11–M12, jan–fev)

**Objetivo.** Operar a matrícula de início de ano no caminho novo, com gente olhando indicador, sem mudar de caminho no meio do pico.

**Entregas.** Plantão nas duas primeiras semanas de janeiro e de novo na enturmação de fevereiro. Relatório de volumetria do pico real comparado ao ensaio k6 e ao baseline (documento 12). Lista do que a Fase 5 vai herdar: erros conhecidos, lag, regras que o legado ainda esconde, capacidade pedida à infra. Nenhum deploy de corte.

**Rotas migradas.** Nenhuma neste período.

**Tráfego no legado ao fim.** A mesma divisão de rotas do início de dezembro (~20–30% no legado). O volume absoluto de janeiro concentra-se na matrícula nova.

**Critério de saída.** Matrícula de janeiro–fevereiro atendida pelo `svc-matricula` sem acionar rollback. Reconciliação de vaga zerada. Relatório do pico publicado. Plano do ano 2 escrito, com janelas seguras, sem data de corte dentro de fevereiro.

## 12. Fase 5 — Avaliação, cadastro e desligamento (M13–M18, mar–ago do ano 2)

Fora do horizonte de 12 meses. Só começa se o ano 1 tiver saído com os gates verdes. A estimativa é março a agosto do ano seguinte; time menor ou janela perdida empurra esta fase inteira.

**Objetivo.** Boletim, fechamento e histórico nascem no `svc-avaliacao`, consumindo o diário novo. `svc-cadastro` vira a fonte da verdade de escola, turma, aluno e servidor. O .NET vai a somente leitura, depois a arquivo, depois é desligado. O React legado sai.

**Entregas.** Shadow de avaliação a partir de março do ano 2. Corte de avaliação numa janela segura (referência: início do 2º bimestre, maio), com semanas de estabilidade antes do fechamento seguinte — o primeiro fechamento no serviço novo não pode ser o primeiro dia do serviço novo. Corte de cadastro numa janela segura posterior (referência: junho, ou o recesso de julho só para ensaiar, com o corte fora das duas últimas semanas). Legado em somente leitura: usuário de banco sem escrita, POST daquele prefixo retirado do APISIX. Arquivo final com pgBackRest e ensaio de restore de uma tabela. Relatório de tráfego zero. Remoção do React legado, dos adaptadores de convivência, da publication e da outbox de volta.

**Rotas migradas.** `POST /v1/bimestres/{id}:fechar`, `GET /v1/boletins/{alunoId}`, `GET /v1/historicos/{alunoId}`, e as rotas de cadastro (`/v1/escolas`, `/v1/turmas`, `/v1/alunos`). Ao final, nenhuma rota de negócio aponta para o .NET.

**Tráfego no legado ao fim.** 0% de requisição de negócio. Health check e job de reconciliação não contam como tráfego.

**Critério de saída.** Tráfego de negócio zero por quatro semanas seguidas, incluindo dias letivos, com a matrícula do ano já observada no novo e o legado fora do caminho de escrita. Reconciliação limpa. Nenhum consumidor (fila, robô, censo, planilha de outro órgão) apontando para o adaptador — inventário com dono nomeado na entrada da fase. Backup de arquivo restaurado em ensaio. Aceite formal para desligar o processo. O desligamento é decisão separada do corte: antes dele, a flag ainda devolve leitura ao legado; depois, a volta é restaurar VM e banco a partir do arquivo, em horas, e só se justifica diante de defeito grave.

## 13. Cutover por coorte, dual-run e reconciliação

O corte é por escola ou por regional, nunca pela rede inteira no mesmo dia. A flag é do Unleash, carregada na decisão do APISIX (coorte no contexto da requisição). Se o snapshot da flag estiver indisponível, a política é fail-closed para o legado.

1. O contexto já recebe CDC e a reconciliação diária está limpa para leitura, antes de qualquer escrita piloto.
2. A ACL traduz o formato do legado para o modelo novo, e o evento de volta para o que o monolito ainda entende. Serviço novo não lê tabela do .NET. O .NET não lê tabela do serviço novo.
3. Shadow nas leituras: a APISIX espelha GET idempotente (plugin `proxy-mirror`), descarta a resposta sombra e o comparador confere fora da requisição. Escrita não é espelhada.
4. Dark launch de escrita só na coorte piloto, com a flag ligada. O que o novo grava volta ao legado pelo outbox, pela ACL. O restante da rede não vê a tela nova.
5. Comparação publicada para a secretaria (nota, vaga, documento), não só para o squad.
6. Go numérico (seção 14). Duas semanas estáveis. Ampliação de uma coorte por janela segura.
7. Quando a última escola vira, a rota da APISIX deixa de ter alvo .NET para aquele prefixo. A publication Debezium daquelas tabelas sai. A outbox de volta desliga.

Dual-run significa as duas direções ao mesmo tempo, pelo tempo em que os dois lados têm leitor: CDC legado → novo para quem ainda não virou; outbox novo → legado para quem ainda lê o banco antigo. Reconciliação diária fecha o que o evento não provou. Divergência em nota fechada, vaga efetivada ou documento emitido é zero, ou não há go.

## 14. Go/no-go e rollback

Cada corte — piloto e cada ampliação de coorte — passa pela mesma tabela. A fonte do número é o painel legado × novo e o relatório de volumetria descritos em [12-observabilidade-migracao.md](12-observabilidade-migracao.md). Sem a série medida, o voto é no-go, mesmo que o calendário esteja “no mês certo”.

| Indicador | Go | Rollback ou pausa |
|---|---|---|
| p95 da rota cortada | No novo, ≤ p95 do legado no baseline e ≤ meta (leitura < 300 ms; escrita do diário < 500 ms). Overhead da entrada ≤ 15 ms | p99 > 2× o baseline por 5 min reverte a flag da coorte |
| Taxa de 5xx na coorte | < 0,5% nas duas semanas | > 1% por 5 min reverte a flag, com página |
| Lag do CDC | < 30 s | > 5 min pausa a ampliação. Se a coorte já escreve e o legado depende do evento, reverte depois de drenar a outbox |
| Reconciliação | Divergência = 0 em nota fechada, vaga efetivada e documento emitido | Qualquer divergência não explicada em dado crítico bloqueia o go e, se aparecer depois do corte, reverte a coorte |
| Estabilidade | Duas semanas na coorte, com dia letivo cheio, sem página repetida | Página repetida impede a ampliação seguinte |
| Outbox | Idade em alerta se passar de 60 s; zerada antes de fechamento de bimestre | Consumidor parado com idade crescente: não se amplia e não se fecha bimestre da coorte |
| Ensaio k6 | Cenário do domínio dentro do SLO e sem regressão contra o baseline, em dado anonimizado | Ausência de ensaio é no-go |

Rollback é a flag devolvendo a coorte ao .NET. O alvo é minutos (a decisão em cache no APISIX leva até cerca de 60 s para expirar; o runbook cabe em menos de 5 min). Antes de devolver escrita, a outbox daquela coorte é drenada, para o legado não ficar sem a nota ou a vaga que o usuário acabou de gravar no novo. Se a outbox não drenar, a volta espera. Professor com rascunho local reenvia com a mesma `Idempotency-Key`. Documento já entregue ao cidadão permanece verificável. Rollback automático, sem esperar reunião, nos dois gatilhos de cinco minutos: 5xx > 1% e p99 > 2× o baseline. Os demais gatilhos param a ampliação e acordam o plantão; a reversão da coorte é do runbook, com o mesmo botão de flag.

O desligamento da Fase 5 não usa esta volta de minutos. Até lá, a flag ainda existe. Depois que o processo .NET sai, a volta é restore.

## 15. Cenário de time menor

**[Assunção]** Um squad de cerca de 5 pessoas, sem SRE dedicado. Plataforma e observabilidade ficam com quem também entrega feature. DBA e infra continuam part-time.

**Alerta sobre 100% on-prem com time pequeno.** Operar Kubernetes, Ceph, gateway e DR próprios sem ninguém de plataforma dedicado é o maior risco deste cenário. Nele, a proposta recomenda uma de duas mitigações: contratar suporte comercial do mesmo software aberto (Rancher/RKE2, Ceph) por 12 meses, o que não fere R2, ou reduzir a plataforma (Ceph só para objeto; volume em bloco no storage que a infra já opera).

Nesse cenário, o ano 1 faz as Fases 0, 1 e 2 (Diário) e Documentos. Relatórios, Avaliação, Cadastro e o desligamento vão para o ano 2. A Fase 0 já colocou o relatório pesado na réplica: extrair o `svc-relatorios` pode esperar; documento com prazo legal, não.

Matrícula só entra no ano 1 se estiver pronta até o início de novembro, com ensaio k6, shadow e os gates da seção 14. Se perder essa janela, desliza um ciclo inteiro: a próxima matrícula é a do ano seguinte. Não se recupera em dezembro, janeiro ou fevereiro. O legado segura mais um ciclo de matrícula, e isso é preferível a uma matrícula quebrada.

O que devolve o plano-base: gente sênior de Django/React e a função de SRE cobertas antes de agosto, hardware entregue, reconciliação do diário limpa. Sem isso, comprimir Matrícula e Documentos no mesmo quadrimestre de um time de cinco é como perder novembro de propósito.

## 16. Comunicação e treinamento

| Quem | O que precisa decidir ou saber | Quando | Canal |
|---|---|---|---|
| C-level e secretário | Go/no-go de cada fase com os números do documento 12, risco de prazo legal, compra de hardware | Na entrada de cada fase e antes de qualquer corte de escrita | Nota de uma página: o que muda, o que permanece, qual o rollback |
| Coordenação pedagógica | Regra de vaga, boletim e documento; escolha das escolas piloto | Antes da fase correspondente | Oficina curta de regra |
| Diretores das escolas piloto | O que a escola vai ver, em que dia, para quem ligar, como a flag volta | Duas semanas antes do piloto | Roteiro de uma página e um ensaio na homologação |
| Professores do piloto | Lançamento de nota, rascunho que reenvia, o que fazer se a tela mudar no meio do dia | Na semana do piloto | 30–45 minutos no horário de formação da escola, mais um passo a passo |
| Suporte e helpdesk | Sintoma, fila da matrícula, documento que não valida, como saber se a escola está na flag | Antes da Fase 2 e de novo antes da Fase 3 | Plantão nas duas primeiras semanas de cada corte |
| DPO e jurídico | Base legal, amostra anonimizada, guarda de histórico (prazo do Object Lock), telemetria sem PII (documento 12), contrato de suporte com cláusula de proteção de dados se houver | Antes da Fase 1 e antes do primeiro documento oficial (Fase 4) | Parecer registrado. Sem o prazo de guarda, o bucket `documentos` não liga o Object Lock em modo compliance |
| Órgãos de controle e Inep | A prestação de contas não muda de prazo nem de leiaute por causa da troca; a trilha de quem emitiu fica | Antes da Fase 4 e antes do desligamento | Ofício curto |
| Infraestrutura da SME | Hardware, rack, rede (VLANs, BGP), sítio B, link e anti-DDoS; operação conjunta de RKE2, Rancher e Ceph; capacidade quando o relatório de volumetria mostrar saturação | Antes de T0 (compra), Fase 0 (montagem) e sempre que o documento 12 apontar teto | Plano de plataforma conjunto; pedido de capacidade com a série medida |

O plantão de engenharia reforça as duas primeiras semanas de cada corte e as janelas críticas seguintes, com duas pessoas. Incidente em escola piloto tem resposta em horário estendido. Incidente em escola fora da flag continua sendo incidente do legado.

Cada corte treina só quem a flag vai atingir naquela semana.

## 17. Gantt do cenário T0

As barras são a janela de trabalho. O corte efetivo fica nos meses de janela segura da seção 5. Janeiro, fevereiro e as duas últimas semanas de cada bimestre não recebem corte.

```mermaid
gantt
    title Migração strangler — cenário T0 março/2027
    dateFormat YYYY-MM-DD
    axisFormat %b/%Y

    section Pré-T0
    Aquisição de hardware             :2026-11-01, 2027-03-31
    section Ano1
    Fase 0 Estabilizar, observar, plataforma :2027-03-01, 2027-04-30
    Fase 1 Fundação                   :2027-04-01, 2027-05-31
    Fase 2 Diário                     :2027-06-01, 2027-09-30
    Fase 3 Matrícula                  :2027-08-01, 2027-12-10
    Fase 4 Documentos e relatórios    :2027-10-01, 2027-12-15
    Freeze e hypercare                :2028-01-01, 2028-02-29
    section Ano2
    Fase 5 Avaliação, cadastro, desligamento :2028-03-01, 2028-08-31
```

Marcos do cenário: baseline em abril de 2027; cluster `prod` com APISIX e autenticação em maio de 2027; shadow do diário em junho; piloto de escrita do diário em agosto; diário em 100% antes do fechamento do 3º bimestre; pré-matrícula no novo em novembro, se o go passar; matrícula concluída no início de dezembro; documentos antes da emissão de fim de ano; hypercare em janeiro e fevereiro de 2028; Fase 5 de março a agosto de 2028, com o legado desligado ao fim dela.
