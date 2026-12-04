# Proposta de solução

**Resumo.** Os serviços Django e os bancos PostgreSQL ficam no ambiente on-premise que a SME já opera; a proposta não redesenha esse ambiente, convive com ele e migra gradualmente. Os objetos (documentos oficiais, PDFs, backups, assets) ficam no **Amazon S3 `sa-east-1`**; a infraestrutura como código é **Terraform** e os segredos ficam no **HashiCorp Vault**; o cache é **Redis**. O frontend novo é **React** (TypeScript + Vite), a mesma tecnologia do legado. A **entrada** passa a ser uma borda AWS gerenciada em `sa-east-1`: CloudFront + AWS WAF na frente, Amazon API Gateway (HTTP API) atrás, e um **Lambda Authorizer** com cache em **ElastiCache for Redis** que valida o token **antes** de o pedido entrar na VPC, no Direct Connect ou no cluster. Pedido anônimo, expirado ou revogado morre na borda com 401/403. Os serviços Django recebem só tráfego autenticado e fazem apenas a autorização fina do domínio. O monolito .NET 6 sai por Strangler Fig, com a borda como fachada. A Fase 0 continua on-prem, com APISIX na frente do legado e sem contrato de nuvem. Há **tensões declaradas com R1 (on-prem) e R2 (software livre)**: borda AWS, S3 com documentos e backups de alunos (inclusive menores), Terraform e Vault sob BSL 1.1 e Redis com licença alterada. Se a instituição exigir 100% on-prem e 100% software livre, o fallback é APISIX + Keycloak on-prem no papel da borda, storage S3-compatível on-prem, OpenTofu e OpenBao, e Valkey, sem mudar os serviços. As metas: leitura p95 abaixo de 300 ms, escrita do diário abaixo de 500 ms, 99,9% de disponibilidade, deploy sem janela de queda e nenhuma licença paga de software. Diagramas oficiais: ver a [galeria de diagramas](../README.md#diagramas).

## Princípios

| Princípio                                        | O que significa nesta rede                                                                                                                                                                                                                                                                                                                                                                                                                    |
| ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Serviços e banco on-prem, borda e objeto gerenciados | Serviços e bancos no datacenter que já existe (não modelado neste case), sem licença paga, empacotados em container, Helm e Terraform. A entrada (CDN, WAF, gateway, autenticação) e o armazenamento de objeto (S3) são gerenciados na AWS, onde absorver pico e ataque e guardar documento por décadas custa pouco                                                                                                                                                                                                 |
| Autenticação antes do cluster                    | Nenhum pedido sem token válido atravessa o VPC Link. Serviço não valida JWT nem busca JWKS: recebe a identidade pronta e decide só a regra de domínio                                                                                                                                                                                                                                                                                         |
| Strangler Fig                                    | A rota nova convive com o monolito atrás da mesma fachada (APISIX na Fase 0, borda AWS depois). Cada corte tem flag de volta. Não há big bang em matrícula nem em fechamento de notas                                                                                                                                                                                                                                                         |
| Microsserviço pronto para escalar                | Um microsserviço Django por subdomínio, com banco, pipeline, imagem e HPA próprios. Oito serviços, não dezenas. O time de ~8–10 pessoas opera porque o template, o GitOps, a observabilidade e o contrato de API são os mesmos. Nanosserviço por tela fica de fora                                                                                                                                                                         |
| Assíncrono onde há pico ou prazo                 | Lançamento unitário de nota continua síncrono e curto. Fechamento, PDF, Censo e lote grande respondem 202 e entram em fila                                                                                                                                                                                                                                                                                                                    |
| **Observabilidade obrigatória do início ao fim** | Legado e novo instrumentados com OpenTelemetry desde a Fase 0. Volumetria (requisições, usuários simultâneos, notas, matrículas, filas) e performance (p95/p99, erros, conexões, lag do CDC, divergência) medidas da mesma forma nos dois lados durante toda a migração. Cada corte tem go/no-go e rollback decididos por indicador, contra o baseline do legado. Detalhe em [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |
| Evolução incremental                             | Cerca de 12 meses para Diário, Matrícula, Documentos e Relatórios (Fases 0–4), desligamento do legado na Fase 5 pós-ano 1; corte fora da janela crítica, ensaio de carga e runbook em cada fase. O cronograma depende do tamanho e da senioridade do time e está sujeito a alterações. Plano em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md)                                                                              |

O estilo recusa duas saídas confortáveis e insuficientes. A primeira é só otimizar o monolito (pool, índice, cache): isso é a Fase 0, e estanca a sangria, e deixa escala em bloco, deploy único e runtime sem suporte no lugar. A segunda é reescrever tudo e trocar num recesso: o recesso da rede não existe, porque matrícula e bimestre se alternam. O meio é estrangular. ADR-001 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

## Visão em camadas

```mermaid
flowchart TB
  usuario["Escola, regional, secretaria, responsável"]
  subgraph borda [Borda AWS sa-east-1]
    cf["CloudFront + AWS WAF"]
    gw["API Gateway HTTP API"]
    authz["Lambda Authorizer"]
    vkb[("ElastiCache Redis")]
    alb["VPC Link + ALB interno"]
  end
  subgraph experiencia [Experiência]
    fe["SPA React nova (S3 via CloudFront)"]
    legadoUi["React legado, enquanto o strangler durar"]
    kc["Keycloak (on-prem)"]
  end
  ing["Ingress interno: APISIX (Kubernetes on-prem existente) ou AWS LB Controller (EKS)"]
  subgraph aplicacao [Aplicação Django]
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
    pg[("PostgreSQL por serviço")]
    vk[("Redis")]
  end
  subgraph objetos [Objetos, AWS sa-east-1]
    s3docs[("Amazon S3: documentos oficiais e backups")]
  end
  subgraph plataforma [Plataforma]
    k8s["Kubernetes on-prem existente, Argo CD, Argo Rollouts, Terraform, Vault"]
  end
  subgraph obs [Observabilidade]
    otel["OpenTelemetry, Prometheus, Grafana, Loki, Tempo"]
  end
  usuario --> cf
  cf --> fe
  cf --> gw
  gw --> authz
  authz --> vkb
  gw -->|"só autorizado"| alb
  alb -->|"Direct Connect"| ing
  ing --> legadoUi
  ing --> kc
  ing --> aplicacao
  aplicacao --> mq --> cel
  cdc --> mq
  aplicacao --> pg
  aplicacao --> vk
  doc --> s3docs
  k8s --- aplicacao
  aplicacao --> otel
```

| Camada          | Peças                                                                                                                                       | Papel                                                                                                                                                                                |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Borda (AWS)     | CloudFront, AWS WAF + Shield, API Gateway HTTP API, Lambda Authorizer, ElastiCache Redis, VPC Link + ALB                                    | TLS, cache de asset, WAF, rate limit por IP e por token, **autenticação** e escopo por rota, revogação, roteamento do strangler (caminho e coorte), entrega só do tráfego autorizado |
| Ingress interno | APISIX no Kubernetes on-prem existente (ou AWS LB Controller no EKS)                                                                        | Rota até o serviço, shadow de leitura, circuit breaker e mTLS até o legado. Não autentica no caminho normal                                                                          |
| Experiência     | SPA React nova (TypeScript + Vite, modular por feature), React legado na convivência, Keycloak                                              | Um domínio, um login. Tela nova por rota, no mesmo framework do legado. Identidade OIDC emitida pelo Keycloak on-prem                                                                |
| Aplicação       | Oito microsserviços Django (cadastro, matrícula, frequência, notas, avaliação, documentos, validação, relatórios)                            | Regra de negócio, transação do seu agregado e **autorização fina** (lotação, período). Sem join entre serviços, sem validação de JWT. API e worker escalam separados                 |
| Assíncrono      | RabbitMQ, Celery, Debezium                                                                                                                  | Fila de trabalho, evento de domínio, CDC do legado para o novo                                                                                                                       |
| Dados           | PostgreSQL, PgBouncer, Redis (on-prem); Amazon S3 `sa-east-1` (objeto)                                                                      | OLTP particionado, pool, cache; PDF oficial, backup e asset                                                                                                                                         |
| Plataforma      | Kubernetes on-prem existente, Harbor, Argo CD, Argo Rollouts, KEDA, Terraform, GitLab CE, Vault, Linkerd                                       | Executar, publicar, escalar, guardar segredo, cifrar serviço a serviço                                                                                                               |
| Observabilidade | OpenTelemetry (Django, .NET 6 legado, React), Prometheus, Alertmanager, Grafana, Loki, Tempo; CloudWatch + X-Ray na borda, lidos no Grafana | Legado × novo × borda no mesmo painel desde a Fase 0; SLO por contexto; go/no-go e rollback por indicador ([12](12-observabilidade-migracao.md))                                     |

O uso do on-prem existente, a borda AWS, o DR e o deploy estão em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md). O contrato entre os serviços está em [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md).

## Como cada problema do case é resolvido

O diagnóstico problema a problema está em [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md). Aqui fica o mecanismo e o ganho que a banca deve conseguir repetir.

| Problema                          | Mecanismo                                                                                                                                        | Ganho esperado                                                                                                         |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| Picos derrubam o sistema          | HPA do serviço quente; KEDA com cron do calendário letivo; cache Redis; rate limit; fila virtual na matrícula; relatório fora do primário | O pico de calendário deixa de derrubar a rede. Escala só quem está em pico                                             |
| Volume cresce sempre              | Partição por `ano_letivo`; banco por serviço; destaque do ano encerrado                                                                          | Crescimento por ano letivo, com índice e vacuum no recorte quente                                                      |
| Cai a conexão no lançamento       | PgBouncer em transaction pooling; transação curta; bulkhead de pool; idempotência                                                                | Da ordem de 10–20 vezes menos conexão física. Meta de trabalho: ~3.000 sessões de aplicação para 150–300 no PostgreSQL |
| Deploy arriscado                  | Canary 5% → 25% → 50% → 100%; blue/green no que for sensível; expand/contract; change freeze                                                     | Deploy fora do freeze sem janela de queda. Rollback < 5 min                                                            |
| Escala em bloco                   | Um deploy e um banco por microsserviço; cluster dedicado para frequência, notas e matrícula                                                       | O serviço sobrecarregado escala sozinho, API e worker à parte                                                           |
| Resposta degradada                | Cache, réplica de leitura, índice, partição, projeção de boletim, 202 para o que é pesado                                                        | p95 < 300 ms leitura; p95 < 500 ms escrita no diário                                                                   |
| Prazo legal e prestação de contas | Fila de documento com prioridade; SLO da emissão; mart para o Censo; saída do .NET 6                                                             | Documento unitário < 30 s e 100% no prazo legal; relatório sem derrubar o diário                                       |

Parte desse ganho chega na Fase 0, sem tela nova e sem contrato de nuvem: pool, réplica de leitura, cache, APISIX com rate limit e WAF na frente do legado, métrica no legado. A borda AWS entra na Fase 1, primeiro em pass-through. O strangler consolida o resto. Quem espera o serviço novo para estancar conexão e relatório perde um ano letivo à toa.

## Posição sobre AWS

A posição é fechada: **visão alvo recomendada = borda AWS gerenciada + S3 para objeto + serviços e banco on-prem**, com EKS como passo 2 opcional. ADR-006 e ADR-017 a ADR-019 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

### A borda: autenticação antes do cluster

```mermaid
flowchart LR
  u["Navegador / app da escola"] --> cf["CloudFront + AWS WAF"]
  cf -->|"/app, /assets"| s3[("S3 (SPA React)")]
  cf -->|"/api, /auth, legado"| gw["API Gateway HTTP API"]
  gw --> la["Lambda Authorizer"]
  la --> vk[("ElastiCache Redis: JWKS, denylist, lotação, coorte")]
  la -->|"Deny"| x["401/403 na borda"]
  gw -->|"Allow + X-SME-*"| vl["VPC Link"] --> alb["ALB interno (caminho + coorte)"]
  alb -->|"passo 1: Direct Connect"| onp["On-prem existente: ingress → Django | legado"]
  alb -.->|"passo 2"| eks["Pods EKS"]
```

1. **CloudFront** termina TLS, serve a SPA React do S3 com cache e aplica o **AWS WAF** (OWASP, reputação de IP, taxa por IP e por token).
2. **API Gateway (HTTP API)** recebe `/api`, `/auth` e as rotas legadas. HTTP API em vez de REST: ~1/3 do preço por requisição e menos latência; REST só se aparecer API para parceiros com cota por cliente (trade-off completo no ADR-017).
3. **Lambda Authorizer** valida o JWT do Keycloak (assinatura, `iss`, `aud`, `exp`, escopo da rota), consulta a denylist de sessão e devolve o contexto (usuário, escolas da lotação, coorte do strangler) e uma asserção de identidade curta assinada. A decisão fica em **cache de 60 s** no próprio API Gateway, então no caminho quente a Lambda nem é chamada.
4. **ElastiCache for Redis** guarda JWKS, denylist, lotação e coorte, com TTLs curtos (ADR-018). JWKS também fica em memória na Lambda.
5. **VPC Link → ALB interno** entrega só o que foi autorizado. No passo 1, o ALB tem como alvo o ingress dos serviços novos e a entrada do legado no datacenter existente, via **Direct Connect redundante** (VPN de backup). No passo 2, pods no EKS.
6. **Serviço Django** verifica a asserção localmente (sem rede) e decide só a regra do domínio: o professor está lotado nesta turma? o período está aberto?

**Por que isso reduz trabalho e latência no serviço.** Pedido inválido (sessão vencida, bot, retry agressivo) deixa de consumir banda do datacenter, conexão e worker Gunicorn. O pedido válido chega sem precisar de verificação RS256 nem ida ao JWKS em cada um dos oito microsserviços. O orçamento de latência da borda (ordens de grandeza) é: CloudFront → API Gateway 2–5 ms, API Gateway 5–10 ms, authorizer 0 ms com cache ou 5–15 ms morno, VPC Link + ALB 1–3 ms, Direct Connect 2–15 ms **[Assunção: datacenter na Grande São Paulo]**. Meta: **p95 do overhead da borda ≤ 40 ms**, dentro dos 300 ms de leitura. O ganho maior não é o milissegundo por requisição; é o tráfego inválido que nunca chega.

**Alta disponibilidade.** CloudFront é global; API Gateway e Lambda são Multi-AZ por construção; Redis em 3 AZs (1 primário + 2 réplicas); ALB e VPC Link em 3 AZs; dois Direct Connect em locais distintos e VPN de backup. Cold start do authorizer: provisioned concurrency agendada nas janelas do calendário letivo. A composição dos SLAs contratuais dá ~99,8%: por isso há runbook de contingência (Route 53 aponta para o APISIX on-prem validando o JWT) — detalhe em [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md).

### O que fica on-prem e o que vai para a AWS

| Uso                                                             | Onde                                                           | Observação                                                                                                  |
| --------------------------------------------------------------- | -------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| CDN, WAF, gateway, autenticação, cache da borda                 | AWS (CloudFront, WAF, API Gateway, Lambda, ElastiCache Redis)  | Visão alvo, a partir da Fase 1                                                                              |
| Legado .NET 6 + React e seu PostgreSQL                          | On-prem existente                                              | Coexistem até o desligamento na Fase 5                                                                      |
| Serviços Django, PostgreSQL, RabbitMQ, Keycloak, Redis da aplicação, Vault | On-prem existente (passo 1)                                    | Fonte primária do banco transacional no prédio; capacidade ajustada com a infra da SME a partir dos dados medidos |
| Documentos oficiais (PDF assinado), backups pgBackRest e assets do SPA | **Amazon S3 `sa-east-1`**                                      | Object Lock, versionamento, SSE-KMS, VPC endpoint. **Dado de aluno armazenado na AWS** (ADR-013); só depois do DPA e do parecer do DPO |
| Carga sem estado e banco                                        | EKS e RDS for PostgreSQL (passo 2, opcional)                   | Só com parecer do DPO; Aurora fica de fora                                                                  |
| DR                                                              | RDS for PostgreSQL + S3                                        | O backup já está no S3; pilot light ou warm standby sobem a partir dele                                     |
| Fila na nuvem, se um dia houver worker lá                       | Amazon MQ for RabbitMQ                                         | Mesma API do on-prem                                                                                        |

Fase 0 continua igual e continua valendo: APISIX na frente do legado, no datacenter, sem nenhuma dependência de nuvem. Ela estabiliza o sistema enquanto contrato, DPA e Direct Connect andam. A borda AWS entra com a arquitetura alvo, na Fase 1, primeiro em pass-through.

### Compliance, dito com honestidade

O edital pede on-premise (R1) e só software livre (R2). Esta proposta **tensiona as duas restrições em quatro pontos**, e a banca precisa ouvir isso de nós:

| Tensão | Com | O que muda | Fallback OSS/on-prem |
|---|---|---|---|
| **Borda AWS** (CloudFront, API Gateway, Lambda, ElastiCache): serviços proprietários gerenciados; o TLS do usuário termina na AWS | R1, R2 | O dado de aluno **transita** pela nuvem | APISIX + Coraza + Keycloak on-prem fazendo o papel da borda, com o mesmo contrato de cabeçalhos (ADR-010) |
| **S3 com documentos oficiais e backups cifrados** | R1 | Documentos de alunos, inclusive menores, e cópias do banco ficam **armazenados** na AWS `sa-east-1`. Vale “banco transacional on-prem”, não “tudo on-prem” | Storage S3-compatível on-prem (Ceph via Rook); mesma API, outro endpoint (ADR-013) |
| **Terraform e Vault** sob BSL 1.1 | R2 | Não são open source OSI; uso interno sem taxa | OpenTofu e OpenBao (ADR-011) |
| **Redis** (RSAL/SSPL no 7.4; AGPL a partir do 8) | R2 | Licença mudou; AGPL tem copyleft de rede | Valkey, compatível por protocolo (ADR-012) |

A proposta recomenda a borda AWS porque ela entrega o que o datacenter não consegue entregar barato (absorver pico e ataque, autenticar antes de consumir recurso local), recomenda o S3 porque tira do time pequeno a operação de um storage distribuído e entrega WORM e durabilidade, e trata as quatro tensões como decisão de governança da instituição. **Se for exigido 100% on-prem e 100% OSS, cada uma volta para o desenho anterior sem mudar os serviços**: muda a configuração da entrada, o endpoint de objeto, a ferramenta de IaC e de cofre e a engine de cache.

**LGPD.** Aluno desta rede inclui criança e adolescente (art. 14). O **banco transacional** permanece on-prem. A borda processa token, identificadores e dado em trânsito; o **S3 passa a guardar documentos oficiais (nome, filiação, notas, frequência) e backups cifrados do banco**. Por isso DPA com a AWS, região `sa-east-1`, registro da operação de tratamento, avaliação de impacto e parecer do DPO são **pré-requisitos** da Fase 1. As mitigações são SSE-KMS com chave da SME, bucket privado com Block Public Access, acesso só por VPC endpoint e credencial de curta duração, Object Lock, versionamento e nenhuma réplica fora do Brasil. O passo 2 (EKS/RDS) exige um segundo parecer. Sem esses pareceres, a operação segue no modo on-prem (Fase 0 / fallback).

Por que AWS, e não Azure ou GCP: região em São Paulo, API Gateway com Lambda Authorizer e cache de decisão nativos, ElastiCache com Redis gerenciado Multi-AZ e S3 com Object Lock na mesma região, Direct Connect maduro na região. Um segundo provedor não ganha desenho paralelo: abrir duas variantes operacionais para um time pequeno é custo, não resiliência.

O detalhe de rede, conta e faixa de custo está em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md), [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) e [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).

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

O que não será Django: a borda AWS (incluindo o Lambda Authorizer, que é código de plataforma, não de domínio), Keycloak, APISIX, RabbitMQ, PostgreSQL, o armazenamento de objeto (S3), a malha e o frontend. São plataformas. A regra de negócio é que migra.

Trade-off aceito: Django não é a runtime mais rápida em CPU pura. Nesta rede o tempo se perde em conexão, lock, tabela gigante e relatório no caminho do usuário. Corrigir isso devolve mais latência do que trocar o framework por uma runtime “mais rápida” e deixar o banco igual. ADR-003 compara DRF com Django Ninja; a escolha de API é DRF, pelo ecossistema e pelo contrato explícito.

## Frontend, em uma frase

SPA **React + TypeScript + Vite**, modular por feature (React Router, TanStack Query), servida por S3 + CloudFront, substituindo as telas do React legado rota a rota. React porque o legado já é React: continuidade, reaproveitamento do conhecimento do time e de componentes, mercado e ecossistema maiores, e convivência rota a rota sem trocar de framework no meio da migração. Microfrontend foi avaliado e não será adotado: o sistema não é grande e os times são pequenos. Avaliação completa em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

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
| Licença de software     | Risco de a modernização introduzir suíte paga                       | Nenhuma licença paga (R$ 0). Terraform, Vault e Redis são usados sem taxa, mas sob licenças não OSI (tensão com R2, com fallback). Borda AWS e S3 são serviço pago por uso (faixa no documento 11), não licença |
| Tráfego inválido        | Entra no datacenter e consome conexão e worker                      | Morre na borda com 401/403 ou bloqueio do WAF                                                                                                                                                     |
| Capacidade              | Pressão para dimensionar o ano inteiro pelo pico de quatro semanas  | Ambiente on-prem existente ajustado com dado medido (volumetria da Fase 0 e de cada janela); bursting AWS opcional. Faixa em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) |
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
| Uso do on-prem existente, borda AWS, DR, deploy         | [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md)                           |
| Legado, CDC, ACL, Direct Connect, fluxo de autenticação | [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md)                               |
| Microfrontend e escolha do React                        | [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md)                                 |
| Plano de ~12 meses (Fases 0 a 5)                        | [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md)                               |
| Observabilidade durante a migração                      | [12-observabilidade-migracao.md](12-observabilidade-migracao.md)                               |
| ADRs                                                    | [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md)                                             |
| SLO, falha, segurança, ensaio                           | [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) |
| Faixa de custo                                          | [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md)                           |
