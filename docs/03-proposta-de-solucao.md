# Proposta de solução

**Resumo.** Toda a solução roda **on-premise, nos datacenters da SME, sobre uma plataforma Kubernetes própria** e **só com software de código aberto, gratuito e sem licença paga**. A plataforma é **RKE2** com os clusters geridos pelo **Rancher** e os workloads entregues por **Argo CD** (GitOps). A **entrada** é o **Apache APISIX** com WAF **Coraza + OWASP CRS**: ele termina o TLS, filtra ataque, aplica rate limit, **valida o token do Keycloak antes de qualquer serviço** e faz o roteamento do Strangler Fig. Pedido anônimo, expirado ou revogado morre no APISIX com 401/403. Os oito serviços **Django** recebem só tráfego autenticado e fazem apenas a autorização fina do domínio. Os dados ficam em **PostgreSQL** (CloudNativePG), **Redis** (cache), **RabbitMQ** (fila e evento) e **Ceph RGW** (objeto com API S3: documentos oficiais, backups, imagens). Segredos no **Vault**, IaC em **Terraform**, mTLS com **Istio ambient**, rede com **Cilium**. O frontend novo é **React** (TypeScript + Vite), a mesma tecnologia do legado. O monolito .NET 6 sai por Strangler Fig, com o APISIX como fachada desde a Fase 0. As restrições R1 (on-premise) e R2 (software livre) são cumpridas **sem tensão pendente**. As metas: leitura p95 abaixo de 300 ms, escrita do diário abaixo de 500 ms, 99,9% de disponibilidade, deploy sem janela de queda e R$ 0 em licença e em nuvem. Diagramas oficiais: ver a [galeria de diagramas](../README.md#diagramas).

## Princípios

| Princípio                                        | O que significa nesta rede                                                                                                                                                                                                                                                                                                                                                                                                                    |
| ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 100% on-prem, 100% código aberto                 | Tudo roda nos datacenters da SME, em Kubernetes próprio (RKE2 + Rancher), empacotado em container, Helm e GitOps. Nenhum serviço de nuvem pública. Toda peça é gratuita e de código aberto (Terraform e Vault são *source available*, BSL, gratuitos para uso interno); suporte comercial, se um dia for contratado, é serviço opcional, não condição de uso |
| Autenticação antes do serviço                    | Nenhum pedido sem token válido passa do APISIX. Serviço não valida JWT nem busca JWKS: recebe a identidade pronta, por um canal mTLS que só o gateway usa, e decide só a regra de domínio |
| Strangler Fig                                    | A rota nova convive com o monolito atrás da mesma fachada (APISIX desde a Fase 0). Cada corte tem flag de volta. Não há big bang em matrícula nem em fechamento de notas |
| Microsserviço pronto para escalar                | Um microsserviço Django por subdomínio, com banco, pipeline, imagem e HPA próprios. Oito serviços, não dezenas. O time de ~8–10 pessoas opera porque o template, o GitOps, a observabilidade e o contrato de API são os mesmos. Nanosserviço por tela fica de fora                                                                                                                                                                         |
| Assíncrono onde há pico ou prazo                 | Lançamento unitário de nota continua síncrono e curto. Fechamento, PDF, Censo e lote grande respondem 202 e entram em fila                                                                                                                                                                                                                                                                                                                    |
| **Observabilidade obrigatória do início ao fim** | Legado e novo instrumentados com OpenTelemetry desde a Fase 0. Volumetria (requisições, usuários simultâneos, notas, matrículas, filas) e performance (p95/p99, erros, conexões, lag do CDC, divergência) medidas da mesma forma nos dois lados durante toda a migração. Cada corte tem go/no-go e rollback decididos por indicador, contra o baseline do legado. Detalhe em [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |
| Evolução incremental                             | Cerca de 12 meses para Diário, Matrícula, Documentos e Relatórios (Fases 0–4), desligamento do legado na Fase 5 pós-ano 1; corte fora da janela crítica, ensaio de carga e runbook em cada fase. O cronograma depende do tamanho e da senioridade do time e está sujeito a alterações. Plano em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md)                                                                              |

O estilo recusa duas saídas confortáveis e insuficientes. A primeira é só otimizar o monolito (pool, índice, cache): isso é a Fase 0, e estanca a sangria, e deixa escala em bloco, deploy único e runtime sem suporte no lugar. A segunda é reescrever tudo e trocar num recesso: o recesso da rede não existe, porque matrícula e bimestre se alternam. O meio é estrangular. ADR-001 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

## Visão em camadas

```mermaid
flowchart TB
  usuario["Escola, regional, secretaria, responsável"]
  subgraph perimetro [Perímetro da SME]
    fw["Firewall + anti-DDoS do provedor do link"]
  end
  subgraph entrada [Entrada — pool de nós edge, RKE2]
    gw["Apache APISIX + Coraza (WAF) + OWASP CRS"]
    vkb[("Redis da entrada: JWKS, denylist, lotação, rate limit")]
  end
  subgraph experiencia [Experiência]
    fe["SPA React nova (nginx no cluster)"]
    legadoUi["React legado, enquanto o strangler durar"]
    kc["Keycloak"]
  end
  subgraph aplicacao [Aplicação Django — mTLS Istio ambient]
    cad["svc-cadastro"]
    mat["svc-matricula"]
    fre["svc-frequencia"]
    not["svc-notas"]
    ava["svc-avaliacao"]
    doc["svc-documentos"]
    val["svc-validacao"]
    rel["svc-relatorios"]
  end
  subgraph assincrono [Assíncrono]
    mq["RabbitMQ"]
    cel["Workers Celery, um por serviço"]
    cdc["Debezium Server"]
  end
  subgraph dados [Dados]
    pg[("PostgreSQL por serviço (CloudNativePG)")]
    vk[("Redis da aplicação")]
    s3[("Ceph RGW (API S3): documentos, backups, imagens")]
  end
  subgraph plataforma [Plataforma]
    k8s["RKE2 + Rancher, Cilium, Rook-Ceph, Argo CD, Argo Rollouts, Terraform, Vault, Harbor"]
  end
  subgraph obs [Observabilidade]
    otel["Agentes OTel/Prometheus nos clusters → Prometheus, Loki, Tempo, Grafana no cluster gestao"]
  end
  usuario --> fw --> gw
  gw --> vkb
  gw --> fe
  gw --> legadoUi
  gw --> kc
  gw -->|"só autenticado"| aplicacao
  aplicacao --> mq --> cel
  cdc --> mq
  aplicacao --> pg
  aplicacao --> vk
  doc --> s3
  k8s --- aplicacao
  aplicacao --> otel
```

| Camada          | Peças                                                                                                                       | Papel                                                                                                                                                                         |
| --------------- | --------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Perímetro       | Firewall, link de internet e mitigação de DDoS volumétrico do provedor (infra da SME)                                       | Segurar o que satura o link antes de ele chegar ao datacenter. Não é software da solução                                                                                      |
| Entrada         | Apache APISIX (pool de nós `edge`), Coraza + OWASP CRS, Redis da entrada, VIP anunciado por BGP (Cilium)                   | TLS, WAF, rate limit por IP e por token, **autenticação** e escopo por rota, revogação, roteamento do strangler (caminho e coorte), circuit breaker, entrega só do autorizado |
| Experiência     | SPA React nova (TypeScript + Vite, modular por feature) servida por nginx, React legado na convivência, Keycloak             | Um domínio, um login. Tela nova por rota, no mesmo framework do legado. Identidade OIDC emitida pelo Keycloak, federado ao AD/LDAP                                            |
| Aplicação       | Oito microsserviços Django (cadastro, matrícula, frequência, notas, avaliação, documentos, validação, relatórios)            | Regra de negócio, transação do seu agregado e **autorização fina** (lotação, período). Sem join entre serviços, sem validação de JWT. API e worker escalam separados          |
| Assíncrono      | RabbitMQ, Celery, Debezium                                                                                                  | Fila de trabalho, evento de domínio, CDC do legado para o novo                                                                                                                |
| Dados           | PostgreSQL 17 (CloudNativePG, PgBouncer), Redis, Ceph RGW                                                                  | OLTP particionado, pool, cache; PDF oficial com Object Lock, backup e imagem                                                                                                  |
| Plataforma      | RKE2, Rancher, Cilium, Istio ambient, Rook-Ceph, Harbor, Argo CD, Argo Rollouts, KEDA, Terraform, GitLab CE, Vault, Kyverno | Executar, publicar, escalar, guardar segredo, cifrar serviço a serviço, aplicar política                                                                                     |
| Observabilidade | OpenTelemetry (Django, .NET 6 legado, React); agentes (OTel Collector, Prometheus agent) em cada cluster; Prometheus, Alertmanager, Grafana, Loki, Tempo centrais no cluster `gestao`; Hubble                         | Legado × novo × entrada × plataforma no mesmo painel desde a Fase 0; SLO por contexto; go/no-go e rollback por indicador ([12](12-observabilidade-migracao.md))             |

Clusters, pools de nós, rede, storage, DR e deploy estão em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md). O contrato entre os serviços está em [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md).

## Como cada problema do case é resolvido

O diagnóstico problema a problema está em [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md). Aqui fica o mecanismo e o ganho que a banca deve conseguir repetir.

| Problema                          | Mecanismo                                                                                                                                        | Ganho esperado                                                                                                         |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| Picos derrubam o sistema          | HPA do serviço quente; KEDA com cron do calendário letivo; cache Redis; rate limit no APISIX; fila virtual na matrícula; relatório fora do primário | O pico de calendário deixa de derrubar a rede. Escala só quem está em pico                                             |
| Volume cresce sempre              | Partição por `ano_letivo`; banco por serviço; destaque do ano encerrado                                                                          | Crescimento por ano letivo, com índice e vacuum no recorte quente                                                      |
| Cai a conexão no lançamento       | PgBouncer em transaction pooling; transação curta; bulkhead de pool; idempotência                                                                | Da ordem de 10–20 vezes menos conexão física. Meta de trabalho: ~3.000 sessões de aplicação para 150–300 no PostgreSQL |
| Deploy arriscado                  | Canary 5% → 25% → 50% → 100%; blue/green no que for sensível; expand/contract; change freeze                                                     | Deploy fora do freeze sem janela de queda. Rollback < 5 min                                                            |
| Escala em bloco                   | Um deploy e um banco por microsserviço; cluster dedicado para frequência, notas e matrícula                                                       | O serviço sobrecarregado escala sozinho, API e worker à parte                                                           |
| Resposta degradada                | Cache, réplica de leitura, índice, partição, projeção de boletim, 202 para o que é pesado                                                        | p95 < 300 ms leitura; p95 < 500 ms escrita no diário                                                                   |
| Prazo legal e prestação de contas | Fila de documento com prioridade; SLO da emissão; mart para o Censo; saída do .NET 6                                                             | Documento unitário < 30 s e 100% no prazo legal; relatório sem derrubar o diário                                       |

Parte desse ganho chega na Fase 0, sem tela nova: pool, réplica de leitura, cache, APISIX com rate limit e WAF na frente do legado, métrica no legado. A plataforma Kubernetes sobe em paralelo na Fase 0 e recebe o primeiro serviço na Fase 1. O strangler consolida o resto. Quem espera o serviço novo para estancar conexão e relatório perde um ano letivo à toa.

## Posição: 100% on-premise e 100% código aberto

A posição é fechada por decisão do cliente: **nenhum serviço de nuvem pública e nenhum software pago**; código aberto, com a exceção declarada de Terraform e Vault (BSL, uso interno gratuito). ADR-006, ADR-007, ADR-017 a ADR-019, ADR-021 e ADR-022 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

### Kubernetes: RKE2 gerido pelo Rancher

| Pergunta | Resposta | Por quê |
|---|---|---|
| Que distribuição? | **RKE2** (Apache-2.0) | Kubernetes conforme a CNCF, endurecido por padrão (perfil CIS), etcd embutido, instalação em bare metal com um binário, upgrade sem reinstalar, sem dependência de hipervisor nem de assinatura |
| Como controlar e operar? | **Rancher** (Apache-2.0) | Um console e uma API para todos os clusters (`gestao`, `prod`, `nao-prod`, `dr`): criação, upgrade de versão com janela, RBAC com login do Keycloak, projetos por time, catálogo de charts, visão de saúde. O mesmo código do Rancher Prime, sem pagar |
| Como entregar aplicação? | **Argo CD** + **Argo Rollouts** | Git é a fonte da verdade; ninguém aplica `kubectl` em produção; canário com análise automática no Prometheus |
| Como declarar o resto? | **Terraform** + **Ansible** | Terraform declara Rancher, Keycloak, Vault, Harbor e DNS; Ansible prepara o SO dos nós e as VMs do legado |

Alternativas recusadas: **OpenShift** (assinatura), **OKD** (viável e aberto, mas mais pesado de operar e com comunidade menor que RKE2/Rancher), **Kubespray puro** (instala, mas não dá gestão de ciclo de vida nem console), **Talos + Omni** (Omni é BSL). Detalhe no ADR-021.

### A entrada: autenticação antes do serviço

```mermaid
flowchart LR
  u["Navegador / app da escola"] --> fw["Firewall + anti-DDoS do provedor"]
  fw --> vip["VIP (BGP, Cilium)"]
  vip --> gw["APISIX + Coraza (WAF)"]
  gw --> vk[("Redis da entrada: JWKS, denylist, lotação, coorte")]
  gw -->|"401/403"| x["Pedido negado no APISIX"]
  gw -->|"/app, /assets"| fe["nginx: SPA React (cache)"]
  gw -->|"/api + X-SME-*, mTLS"| svc["Serviços Django"]
  gw -->|"rotas não migradas"| leg["Legado .NET 6 (VMs)"]
```

1. **Perímetro**: firewall e mitigação de DDoS volumétrico do provedor do link (infra da SME). É o único jeito de segurar um ataque que satura o link; nenhum software on-prem faz isso sozinho.
2. **VIP por BGP**: o Cilium anuncia o IP de entrada ao roteador do datacenter, apontando para os nós `edge` (três ou mais, dedicados ao gateway).
3. **APISIX + Coraza** termina TLS (certificado público emitido por ACME/Let's Encrypt e renovado pelo cert-manager), aplica WAF (OWASP CRS), limita taxa por IP e por token (contadores no Redis) e **valida o JWT do Keycloak** (assinatura, `iss`, `aud`, `exp`, escopo da rota) com JWKS em cache. Consulta a denylist de sessão e a lotação no Redis, guarda a decisão em cache local de 60 s, **remove qualquer `X-SME-*` vindo de fora** e injeta o contexto (usuário, escolas da lotação, coorte do strangler).
4. **Roteamento do strangler**: rota por prefixo e por coorte (flag do Unleash por escola); rota não migrada segue para o legado nas VMs.
5. **Serviço Django** só aceita `X-SME-*` quando o par mTLS é a identidade do gateway (política do Istio ambient: só a service account do APISIX chama a API pública do serviço). Ele decide a regra de domínio: o professor está lotado nesta turma? o período está aberto?

**Por que isso reduz trabalho e latência no serviço.** Pedido inválido (sessão vencida, bot, retry agressivo) não consome conexão, worker Gunicorn nem banco. O pedido válido chega sem verificação RS256 nem ida ao JWKS em cada um dos oito microsserviços. Como tudo está no mesmo datacenter, o orçamento da entrada é pequeno: APISIX com WAF 3–8 ms, validação de token 0 ms com cache ou 1–3 ms morno, salto até o pod com mTLS 1–2 ms. Meta: **p95 do overhead da entrada ≤ 15 ms**, dentro dos 300 ms de leitura.

**Alta disponibilidade.** APISIX em três ou mais réplicas espalhadas em nós `edge` distintos, configuração no etcd do próprio APISIX (três nós); Redis da entrada em Sentinel (três nós); Keycloak em três réplicas com banco no CloudNativePG; VIP anunciado por BGP a partir de mais de um nó. Perder um nó de entrada não derruba o login nem a API. Perder o datacenter inteiro é DR (sítio B, seção 5 do documento 05).

### O que fica onde

| Uso | Onde | Observação |
|---|---|---|
| Entrada: TLS, WAF, gateway, autenticação, rate limit | APISIX + Coraza no cluster `prod`, pool `edge` | Desde a Fase 0 (primeiro em VM ou no cluster, na frente do legado) |
| Legado .NET 6 + React e seu PostgreSQL | VMs atuais | Coexistem até o desligamento na Fase 5 |
| Serviços Django, workers Celery, Keycloak, RabbitMQ, Unleash, Debezium, Redis | Cluster `prod` (RKE2), datacenter primário | Pools de nós separados para entrada, aplicação, dados e storage; só agentes de telemetria |
| Rancher, Argo CD, Harbor, GitLab CE, Vault, observabilidade central (Prometheus, Alertmanager, Loki, Tempo, Grafana) | Cluster `gestao` (RKE2), datacenter primário; observabilidade no pool `obs` | Quem constrói, publica e dá segredo ao `prod` não roda dentro dele: se o `prod` quebrar, as ferramentas para reconstruí-lo continuam de pé |
| Terraform e Ansible | Executados pelo pipeline do GitLab CE (runners no `gestao`) | Ferramentas de linha de comando, não serviços; estado do Terraform no Ceph RGW |
| PostgreSQL dos serviços novos | CloudNativePG no pool `dados`, disco NVMe local | Réplica síncrona no sítio; réplica assíncrona no sítio B |
| Documentos oficiais (PDF assinado), backups e imagens | Ceph RGW (Rook), API S3 | Object Lock, versionamento, cifra no servidor; replicação multisite para o sítio B |
| DR | Cluster `dr` no sítio B | Mesmos charts pelo Argo CD; corte por DNS (ExternalDNS, TTL 60 s) ou BGP, ensaiado |

### Conformidade

| Restrição | Situação |
|---|---|
| R1 — on-premise | **Atendida integralmente.** Banco, documento, backup, log, trace e o próprio TLS do usuário ficam no datacenter da SME |
| R2 — só código aberto, gratuito | **Atendida.** Todo componente é gratuito, sem licença paga. S3 e a borda AWS saíram; entraram Ceph RGW e APISIX + Coraza. Redis Open Source 8 sob AGPLv3 (OSI). Terraform e Vault ficam sob BSL 1.1: *source available*, não OSI, gratuitos para uso interno — exceção declarada e aceita pelo cliente. Inventário em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md) |
| R3 — Django | Atendida: oito serviços Django |
| R4 — avaliar microfrontend | Atendida: avaliado e recusado com critério ([07](07-avaliacao-microfrontend.md)) |

**O que muda para a SME com isso.** Ganha soberania total do dado e custo zero de licença e de nuvem. Em troca, **assume a operação** do que antes seria serviço gerenciado: storage distribuído (Ceph), gateway e WAF, Kubernetes e DR no sítio B. Isso tem custo de gente e de hardware, e a proposta o declara: a squad de plataforma (2 pessoas) e o time de infra da SME operam essa base, com Rancher, GitOps e observabilidade reduzindo o trabalho manual. Suporte comercial do mesmo software (Rancher/RKE2, Ceph, PostgreSQL) é opcional e pode ser contratado se a operação pedir, sem trocar a licença. Custo em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).

**LGPD.** Aluno desta rede inclui criança e adolescente (art. 14). Com tudo no datacenter da SME, não há transferência a operador de nuvem nem DPA com provedor: o tratamento é da própria SME. Continuam valendo registro da operação de tratamento, avaliação de impacto, minimização na validação pública, cifra em repouso (disco e objeto), mTLS, trilha de auditoria imutável e acesso por papel. Detalhe em [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) e [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md).

## Alinhamento com Django

A instituição migra a stack de aplicação para Python Django. A proposta aceita isso como restrição e como boa escolha para este time, não como consolo.

Django serve bem aqui por sete motivos concretos:

1. **ORM maduro** para um domínio transacional (matrícula, nota, documento), com migração de schema versionada. O diário precisa de SQL explícito e de partição; o ORM não impede isso, e o restante do domínio não merece SQL à mão.
2. **Admin** para backoffice da secretaria e para operação (reprocessar, consultar outbox, retificação), sem esperar frontend de cada ferramenta interna.
3. **Django REST Framework** para o contrato `/v1` que a SPA React e a camada anticorrupção do legado consomem.
4. **Celery**, no mesmo ecossistema, para PDF, fechamento, Censo e aviso. O worker é Deployment do próprio serviço, não uma fila compartilhada entre contextos.
5. **Ecossistema** de autenticação OIDC, health check, OpenTelemetry e driver psycopg 3 já integrado.
6. **O time já está migrando.** Impor outro framework de aplicação dividiria um grupo de ~8–10 pessoas.
7. **Produtividade de time pequeno** em sistema de cadastro, regra e formulário. O domínio da SME é regra de negócio e pico de escrita, não um engine de baixa latência em microssegundo.

Limites, ditos com franqueza, e o contorno de cada um:

| Limite do Django                          | Efeito se ignorado                              | Contorno adotado                                                                                                                 |
| ----------------------------------------- | ----------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Request síncrono e GIL em trabalho de CPU | PDF, Censo e fechamento seguram o worker da API | Esse trabalho vai para Celery, em fila com prioridade, fora do processo do Gunicorn                                              |
| Worker preso em I/O lento                 | Conexão com legado ou com storage segura o pool | View assíncrona com worker Uvicorn só onde o gargalo é I/O. CPU continua no Celery                                               |
| Pool de conexão do app explode no pico    | Recria o P3 do legado                           | Gunicorn com número de workers limitado; PgBouncer em transaction pooling na frente; Django sem estado de sessão                 |
| ORM gera consulta demais (N+1, `OFFSET`)  | p95 estoura com a turma aberta                  | `select_related` / `prefetch_related`, paginação por chave, índice desenhado com `pg_stat_statements`, SQL explícito no diário   |
| Um processo não usa todos os núcleos      | Subuso da máquina                               | Vários workers Gunicorn por pod; HPA aumenta pod, não thread mágica                                                              |
| Admin aberto demais                       | Superfície de retificação sem rastro            | Admin atrás do mesmo OIDC e da mesma autorização; retificação de período fechado é comando de domínio, não edição crua de tabela |

O que não será Django: o APISIX (incluindo o plugin de autenticação, que é código de plataforma, não de domínio), Keycloak, RabbitMQ, PostgreSQL, o armazenamento de objeto (Ceph RGW), a malha e o frontend. São plataformas. A regra de negócio é que migra.

Trade-off aceito: Django não é a runtime mais rápida em CPU pura. Nesta rede o tempo se perde em conexão, lock, tabela gigante e relatório no caminho do usuário. Corrigir isso devolve mais latência do que trocar o framework por uma runtime “mais rápida” e deixar o banco igual. ADR-003 compara DRF com Django Ninja; a escolha de API é DRF, pelo ecossistema e pelo contrato explícito.

## Frontend, em uma frase

SPA **React + TypeScript + Vite**, modular por feature (React Router, TanStack Query), servida por nginx no cluster atrás do APISIX, substituindo as telas do React legado rota a rota. React porque o legado já é React: continuidade, reaproveitamento do conhecimento do time e de componentes, mercado e ecossistema maiores, e convivência rota a rota sem trocar de framework no meio da migração. Microfrontend foi avaliado e não será adotado: o sistema não é grande e os times são pequenos. Avaliação completa em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

## Ganhos esperados

Metas e estimativas, não medição do legado: o case descreve o antes em linguagem qualitativa (“derrubam”, “segundos”, “reclamações”). O número atual entra na Fase 0. Custo em reais e em dólar está só no documento 11, para não haver duas tabelas de preço.

| Dimensão                | Antes                                                               | Depois (meta)                                                                                                                                                                                     |
| ----------------------- | ------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Leitura                 | Degradada, na ordem de segundos nos horários ruins                  | p95 < 300 ms                                                                                                                                                                                      |
| Escrita no diário       | Degradada, com queda de conexão no lançamento simultâneo            | p95 < 500 ms, sem esgotar conexão                                                                                                                                                                 |
| Relatório e documento   | No mesmo OLTP do lançamento; documento sujeito a timeout de request | Relatório na réplica ou no mart; documento assíncrono < 30 s; 100% no prazo legal                                                                                                                 |
| Disponibilidade anual   | Sem SLO; queda em pico                                              | 99,9%                                                                                                                                                                                             |
| Janela crítica          | Queda por sobrecarga                                                | 99,95%                                                                                                                                                                                            |
| Conexões no PostgreSQL  | Diretas, até recusa                                                 | ~10–20 vezes menos conexão física (referência: 3.000 → 150–300)                                                                                                                                   |
| Deploy                  | Sobe a aplicação inteira, com indisponibilidade                     | Canary sem downtime fora do freeze; rollback < 5 min                                                                                                                                              |
| Escala                  | Bloco                                                               | Frequência, notas e matrícula escalam à parte, inclusive com pré-escala no calendário. Validação pública escala sem a emissão                                                                     |
| Licença de software     | Risco de a modernização introduzir suíte paga                       | Nenhuma licença paga (R$ 0); Terraform e Vault sob BSL com uso interno gratuito. Nenhum gasto de nuvem                                                                                                         |
| Tráfego inválido        | Entra no sistema e consome conexão e worker                         | Morre no APISIX com 401/403 ou bloqueio do WAF, antes de qualquer serviço                                                                                                                       |
| Capacidade              | Pressão para dimensionar o ano inteiro pelo pico de quatro semanas  | Plataforma própria com dimensionamento indicativo, corrigido com dado medido (volumetria da Fase 0 e de cada janela) e pré-escala por calendário. Faixa em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) |
| Operação do prazo legal | Fila humana, sem prioridade e sem alarme                            | Fila prioritária de documento e SLO com burn-rate                                                                                                                                                 |
| Segurança do runtime    | .NET 6 sem correção desde 12 de novembro de 2024                    | WAF imediato; stack suportada; Diário, Matrícula e Documentos fora do .NET em ~12 meses; monolito desligado na Fase 5, pós-ano 1                                                                  |
| Trabalho da engenharia  | Medo de deploy, correção grande e rara                              | Deploy pequeno, flag de corte, template de serviço, GitOps e contrato de API. Um squad de produto mais plataforma/SRE em cima de oito repositórios no mesmo formato                              |
| Decisão de corte        | Por opinião e pressão de prazo                                      | Por indicador: legado × novo no mesmo painel, go/no-go e rollback com limiar numérico ([12](12-observabilidade-migracao.md))                                                                      |

Impacto na operação da escola, dito sem número de marketing: o professor lança nota com rascunho local se a rede da unidade oscilar; a família consulta boletim em leitura separada do fechamento; a secretaria emite documento sem esperar a madrugada do bimestre; o órgão de controle recebe extração que não depende do mesmo banco que está recebendo frequência. O time de plataforma deixa de tratar “o sistema” como um interruptor só.

O que este ganho não promete: 100% de disponibilidade, latência de milissegundo, nem redução de headcount. O time continua pequeno. A arquitetura cabe nele porque os microsserviços nascem do mesmo template, com GitOps, observabilidade e contrato iguais, não porque a operação vira automática nem porque são dezenas de nanosserviços.

## O que esta visão não detalha

| Assunto                                                 | Arquivo                                                                                        |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| Causa, evidência e risco institucional                  | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md)                           |
| Requisito, restrição, licença, rastreio do deck         | [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md)                                 |
| Contextos, API, evento, diário, frontend                | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md)                                     |
| Plataforma Kubernetes, entrada, dados, DR, deploy       | [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md)                           |
| Legado, CDC, ACL, strangler no APISIX, autenticação     | [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md)                               |
| Microfrontend e escolha do React                        | [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md)                                 |
| Plano de ~12 meses (Fases 0 a 5)                        | [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md)                               |
| Observabilidade durante a migração                      | [12-observabilidade-migracao.md](12-observabilidade-migracao.md)                               |
| ADRs                                                    | [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md)                                             |
| SLO, falha, segurança, ensaio                           | [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) |
| Faixa de custo                                          | [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md)                           |
