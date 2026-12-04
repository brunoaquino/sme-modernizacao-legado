# Arquitetura de infraestrutura

**Resumo.** O ambiente on-premise da SME já existe, está em produção e **não é modelado** neste case. O núcleo — legado, serviços, filas, cache da aplicação e bancos — continua lá, sem custo de licença paga. O que este documento desenha é a **borda AWS** em `sa-east-1`, o **Amazon S3** que guarda documentos oficiais, backups e assets, e a integração com esse ambiente: CloudFront + AWS WAF, API Gateway (HTTP API), Lambda Authorizer, ElastiCache for Redis e VPC Link + ALB interno autenticam cada requisição antes de ela atravessar o Direct Connect. A Fase 0 e o fallback de compliance usam o APISIX on-prem como entrada, sem nenhum serviço da AWS. Os mesmos charts sobem no EKS se o passo 2 for aprovado.

Diagramas oficiais (Lucid): **05 Infraestrutura AWS (borda + on-prem existente)** e **06 Integração híbrida**, na [galeria de diagramas](../README.md#diagramas).

## 1. Posição: serviços e banco on-prem existentes + borda AWS e S3

O edital fixa duas restrições duras: o sistema é on-premise (R1), e a solução só pode usar software de código aberto, livre de licença (R2). A proposta mantém **serviços e banco transacional** on-premise e recomenda uma **borda AWS gerenciada** na frente deles e o **Amazon S3** para objeto. **Isso tensiona as duas restrições, e a tensão é decisão de governança explícita** (ADR-006, ADR-011, ADR-012, ADR-013):

- **R1:** a borda AWS (trânsito do dado) e o S3 (documentos oficiais e backups cifrados armazenados na AWS `sa-east-1`).
- **R2:** Terraform e Vault (BSL 1.1, não OSI) e Redis (RSAL/SSPL ou AGPL, conforme a versão), além de serviços proprietários gerenciados.
- **Fallbacks:** APISIX + Coraza + Keycloak (borda), storage S3-compatível on-prem (objeto), OpenTofu e OpenBao (IaC e cofre), Valkey (cache).

- O núcleo — matrícula, diário, avaliação, documentos, cadastro, identidade, filas, cache da aplicação e bancos — permanece no datacenter que a instituição já opera.
- A Fase 0 não depende de serviço proprietário. Na visão alvo, a borda AWS fica no caminho de entrada. Se ela for desligada ou a região cair, o runbook de contingência aponta o DNS para o APISIX on-prem validando o JWT, e o núcleo segue o mesmo. O fallback de compliance 100% on-prem e OSS é **APISIX + Coraza + Keycloak** na entrada, com o objeto em storage S3-compatível on-prem.
- A aplicação nova vai em container, com manifesto no Git, no cluster Kubernetes on-prem existente ou no que o time de infraestrutura da SME provisionar. O que muda entre o datacenter e a nuvem é a infraestrutura de baixo, não o código.
- A AWS entra por decisão de governança em quatro usos: **borda de entrada** (CDN, WAF, gateway, autenticação e cache da borda), **armazenamento de objeto** (S3: documentos oficiais, backups e assets), recuperação de desastre fora do prédio e, no passo 2 com parecer do DPO, carga stateless e banco. Na camada de dados e de execução só entram serviços cuja engine tem protocolo aberto e saída on-prem (Kubernetes, PostgreSQL comunitário, Redis, RabbitMQ, API S3). Aurora e SQS ficam de fora. Os serviços de borda (CloudFront, API Gateway, Lambda) são proprietários por natureza; o equivalente OSS é o APISIX + Coraza do fallback.

**[Assunção]** O datacenter atual continua sendo o sítio primário. Este desenho não exige um segundo prédio. Segundo sítio só entra na recuperação se já existir (seção 5).

## 2. O ambiente on-premise existente — como é usado

O ambiente on-premise da SME já existe e continua sendo a casa do sistema. Lá estão o monolito .NET 6 e o React legado, em VMs, o PostgreSQL do legado, o AD/LDAP, a rede das escolas e o link com a internet. A proposta convive com esse ambiente enquanto migra. Não há, neste documento, desenho de datacenter: a escolha de plataforma e a quantidade de máquinas são do time de infraestrutura da SME.

No on-prem ficam:

1. O legado e o banco dele, até o desligamento.
2. Os bancos PostgreSQL dos serviços novos, fonte primária transacional dos dados de alunos (restrição on-premise e LGPD). Documentos oficiais e backups **não** ficam aqui: ficam no S3 (seção 2.2).
3. Os serviços Django em containers, sobre a plataforma de virtualização e containers que a SME já opera — Kubernetes on-prem existente ou provisionado pela infraestrutura da SME.
4. Keycloak, RabbitMQ, Debezium, o Redis da aplicação, o Vault e a stack de observabilidade de código aberto.
5. A conectividade com a AWS por Direct Connect, com VPN de backup.

A capacidade é ajustada com os dados medidos pela observabilidade (CPU, memória, disco, conexões, filas), não por conta teórica de máquinas. Baseline, painel legado × novo e critérios de go/no-go estão em [12-observabilidade-migracao.md](12-observabilidade-migracao.md). Não dimensionamos o on-prem. Fora de escopo: planta física do datacenter, domínios de falha, hipervisor, balanceador físico de entrada e qualquer tabela de CPU, memória ou disco.

| Componente | Onde roda | Observação |
|---|---|---|
| Legado .NET 6 e React | VMs atuais | Permanece até o desligamento. Containerizar o monolito só para mudar o deploy não entra no plano |
| PostgreSQL do legado | Onde já está | PgBouncer e réplica de leitura na Fase 0, antes de qualquer reescrita. O HA é o que a infra já opera ou vier a ajustar |
| PostgreSQL dos serviços novos | On-premise | Fonte primária transacional de aluno. Um banco por microsserviço. Cluster dedicado para frequência, notas e matrícula; os de menor volume (cadastro, avaliação, documentos, validação) podem compartilhar cluster, com database e role isolados, até a medição mostrar contenção. Validação não usa o database de documentos. PgBouncer, réplica de leitura, PITR |
| Serviços Django e workers Celery | Containers no Kubernetes on-prem existente, ou no que a infra provisionar | Oito microsserviços: Cadastro, Matrícula, Frequência, Notas, Avaliação, Documentos, Validação, Relatórios. API e worker são Deployments separados da mesma imagem. Manifesto no Git |
| Keycloak | On-premise | OIDC/OAuth2, federado ao AD/LDAP. Emite o JWT e publica o JWKS que o Lambda Authorizer lê |
| RabbitMQ | On-premise | Quorum queues, evento de domínio, fila do Celery, DLQ e fila de espera da matrícula |
| Debezium | On-premise | CDC com o legado durante a convivência. Kafka não é o barramento desta fase (ADR-008) |
| Redis da aplicação | On-premise | Sessão, cache de leitura, rate limit, lock e idempotência. Distinto do ElastiCache da borda (ADR-012) |
| Objeto (Amazon S3) | **AWS `sa-east-1`**, acessado do on-prem pelo Direct Connect e VPC endpoint | PDF oficial assinado, anexo, repositório do pgBackRest e assets. Nada de storage distribuído no prédio (ADR-013) |
| APISIX + Coraza | On-premise | Fachada da Fase 0, ingress interno, shadow de leitura, circuit breaker e entrada de contingência. WAF no fallback |
| HashiCorp Vault + External Secrets | On-premise | Cofre primário, rotação, PKI do mTLS e credencial de curta duração para o S3. O KMS da AWS não faz o unseal (ADR-011) |
| Harbor, Argo CD, Unleash, GitLab CE, KEDA | On-premise | Imagem e varredura, GitOps e canário, flag por escola, CI, pré-escala por fila e por cron |
| Observabilidade OSS | On-premise; borda lida no mesmo Grafana | OpenTelemetry Collector, Prometheus, Loki, Tempo, Grafana, Alertmanager. Diagrama **08 Observabilidade da migração** e o documento [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |
| Direct Connect + VPN de backup | Enlace com a AWS | Dois locais de Direct Connect, BGP; VPN com menor preferência (ADR-015). Diagrama **06 Integração híbrida** |
| AD/LDAP e rede das escolas | Já existentes | O Keycloak federa. A proposta não redesenha a rede escolar |

### 2.1 PostgreSQL, pool e backup

Dois usos da mesma engine comunitária (versão **16 ou 17**, a mesma linha que a extensão RDS usaria):

- O legado permanece no PostgreSQL atual, fora do agendamento dos serviços novos. Na Fase 0 entram PgBouncer e uma réplica de leitura para relatório, antes de qualquer reescrita. Patroni, se for o HA que já está em produção, continua com a infra.
- Cada serviço novo tem o seu banco. Diário e matrícula ficam isolados por causa do pico. Cadastro, avaliação, documentos, Keycloak, Unleash e Harbor podem compartilhar um cluster, com database e role separados, e se separam de novo quando o ensaio mostrar contenção. CloudNativePG é um caminho compatível com a licença quando a plataforma for Kubernetes; operador ou VM é escolha da infra.

PgBouncer na frente de cada cluster, em modo transação. Alvo de ordem de grandeza, herdado do brief e a confirmar no ensaio: **cerca de 3.000 conexões de aplicação para 150–300 conexões físicas** no PostgreSQL, na faixa de 10–20 vezes menos sessões no banco. O número se distribui entre os clusters.

Quando a infra opera standby síncrono, o commit espera uma réplica saudável. Sem nenhuma réplica síncrona de pé, a escrita para. Retomar em modo assíncrono é decisão de plantão, registrada, porque nessa janela o RPO deixa de ser zero. A réplica de leitura atende relatório e não o lançamento de nota. Particionamento, índice e pool estão em [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md).

Backup: **pgBackRest** com PITR. Na Fase 0, o repositório é o que a infra já opera (sem AWS). Depois do DPA e do parecer do DPO (Fase 1), o repositório passa para o **bucket S3 `backups`** (cifra do pgBackRest, SSE-KMS, Object Lock, lifecycle para Glacier além da janela), acessado pelo Direct Connect e VPC endpoint. **[Assunção]** janela de PITR de 14 a 30 dias. O PDF oficial de certificado não depende dessa janela: ele vive no bucket `documentos`, com prazo de guarda legal. Restore de um banco de vários TB depende da banda do enlace: é ensaiado todo mês (seção 5).

Não há acesso cruzado de banco entre serviços novos. O legado não é lido por SQL a partir do Django; a convivência é por API e por CDC ([06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md)).

### 2.2 Fila, cache da aplicação e objeto

**RabbitMQ** com **somente quorum queues** (a fila espelhada clássica está superada). Topic exchange para evento de domínio, fila de trabalho do Celery separada por prioridade (documento com prazo legal na frente de relatório), DLQ e fila de espera da matrícula. O Debezium Server publica aqui durante a convivência com o legado.

**Redis** (Community / Open Source; licença RSAL/SSPL no 7.4–7.8 ou AGPL a partir do 8, ver ADR-012) é o cache da aplicação: sessão, estrutura escolar, boletim já fechado, rate limit, lock e chave de idempotência, em Sentinel com três nós. Modo cluster só se a medição pedir. O cache de decisão da borda é outro Redis, o ElastiCache, e não guarda token bruto (ADR-018). Valkey é o fallback compatível por protocolo.

**Amazon S3 `sa-east-1`** guarda o PDF oficial assinado, o anexo, o repositório do pgBackRest e os assets do SPA, com versionamento, **Object Lock (WORM)**, SSE-KMS, Block Public Access e lifecycle para Glacier (ADR-013). O acesso do on-prem vai pelo Direct Connect até um VPC endpoint de interface (PrivateLink), com credencial de curta duração emitida pelo Vault, nunca chave estática. A imagem do Harbor pode usar o mesmo S3 como backend, se a infra preferir; senão fica no armazenamento que ela já tem. **Documentos de alunos e backups ficam, portanto, armazenados na AWS**: é a tensão com R1, condicionada a DPA e parecer do DPO. Fallback: storage S3-compatível on-prem (Ceph via Rook), sem mudar o código, porque os clientes falam API S3.

### 2.3 Segredo, observabilidade e licença

O Vault (edição Community, BSL 1.1) usa armazenamento integrado (Raft), em três nós. Além de segredo de aplicação, emite credencial dinâmica de PostgreSQL, a autoridade intermediária da PKI do mTLS e credencial de curta duração para o S3. O Secrets Manager da AWS fica só com o que a AWS consome na borda (chave da asserção, `x-origin-verify`, senha mestre do RDS), sem duplicar o Vault. O selo de unseal é local (Shamir, com custódia da secretaria, ou transit on-premises). **O KMS da AWS não abre o cofre primário**: se abrisse, o datacenter não subiria sem a nuvem, e a restrição on-premise estaria furada.

A observabilidade do núcleo fica no datacenter e existe desde a Fase 0, no legado e no sistema novo, antes de qualquer corte. Padrão OpenTelemetry: SDK e auto-instrumentação no Django, auto-instrumentação no .NET 6 legado, e OpenTelemetry Web / Grafana Faro no React. O Collector on-prem entrega métrica ao Prometheus, log ao Loki e trace ao Tempo; Grafana e Alertmanager fecham o painel e o SLO. A borda (CloudFront, WAF, API Gateway, Lambda Authorizer, ElastiCache) publica métrica e log no CloudWatch e trace no X-Ray; o mesmo Grafana lê isso pelo data source CloudWatch, num painel único legado × novo × borda. O contexto de trace W3C segue da borda ao serviço e ao legado. Retenção inicial: Prometheus 30 dias, Loki 30 dias, Tempo 7 dias, com recording rules de SLO guardadas por 13 meses. Thanos ou Mimir ficam para quando a retenção curta deixar de responder auditoria. O plantão olha o Grafana, não o console da AWS.

mTLS entre serviços é o Linkerd (ADR-014). A malha não substitui a autorização da borda.

Componentes AGPL (Grafana, Loki, Tempo, k6) não têm custo de licença e rodam para uso interno da instituição. A obrigação de copyleft apareceria se a instituição distribuísse uma versão modificada desses produtos como serviço a terceiros, o que este desenho não faz. Vale o jurídico confirmar que “livre de licença” no edital inclui copyleft forte e não apenas MIT/Apache. O mesmo parecer cobre **Terraform e Vault (BSL 1.1)** e **Redis (RSAL/SSPL/AGPL)**: uso interno e sem taxa é permitido, mas essas licenças não são open source OSI; o fallback OpenTofu, OpenBao e Valkey está registrado nos ADR-011 e ADR-012.

Escala de workload, dentro da capacidade que a infra alocou: **KEDA + HPA**, por fila e por cron do calendário letivo (seção 4). A API escala por HPA; o worker do mesmo serviço escala por KEDA, sem levar a API junto. Prioridade de agendamento: `svc-frequencia`, `svc-notas` e `svc-matricula` acima de `svc-relatorios`. Relatório espera; chamada e nota, não.

## 3. Borda AWS (visão alvo)

Região única: **`sa-east-1` (São Paulo)**, três zonas de disponibilidade. CloudFront é global. O orçamento de latência da borda é de no máximo 40 ms, no documento de requisitos não funcionais. Diagramas: **05 Infraestrutura AWS (borda + on-prem existente)** e **06 Integração híbrida**, na [galeria de diagramas](../README.md#diagramas).

### 3.1 Cadeia de entrada

| Ordem | Peça | O que faz | Configuração-chave |
|---|---|---|---|
| 1 | CloudFront + ACM | TLS, HTTP/2 e HTTP/3, cache do build estático do React (Vite) | `/app/*` e `/assets/*` → S3 (OAC, cache longo com hash no nome); `/api/*`, `/auth/*` → API Gateway (sem cache); `/validar/*` → página pré-renderizada + API com cache curto; default → rotas legadas via API Gateway. Cabeçalho secreto `x-origin-verify` em toda requisição à origem |
| 2 | AWS WAF + Shield Standard | Filtra antes de qualquer custo de origem | Managed rules (Core, Known Bad Inputs, IP reputation), rate-based por IP e por cabeçalho `Authorization`, regra geográfica opcional |
| 3 | API Gateway (HTTP API) | Rotas por prefixo do strangler, throttling por rota, parameter mapping | Rotas privadas com Lambda Authorizer; `/auth` e `/validar` com authorizer leve que só confere a origem; sobrescreve `X-SME-*` a partir do contexto do authorizer |
| 4 | Lambda Authorizer | Autentica antes da VPC | REQUEST, payload 2.0, cache 60 s por token + rota + origem; Python 3.12 arm64 na VPC; provisioned concurrency agendada nas janelas do calendário; concorrência reservada; alias ponderado para canário |
| 5 | ElastiCache for Redis (borda) | JWKS, denylist, lotação, coorte | 1 primário + 2 réplicas em 3 AZs, TLS, RBAC/IAM, KMS; nunca token bruto (ADR-018) |
| 6 | VPC Link + ALB interno | Só tráfego autorizado entra na VPC | Regras por caminho e por `x-sme-coorte`; alvos IP on-prem via Direct Connect (passo 1) ou pods EKS (passo 2) |
| 7 | Direct Connect x2 + VPN backup | Leva a requisição autorizada ao núcleo on-prem | Dois locais distintos, BGP; VPN com menor preferência (ADR-015) |

O build do front é estático (React + TypeScript + Vite), publicado em S3 e servido pelo CloudFront com OAC. Code splitting por rota e cache longo no nome com hash seguram o tamanho do bundle. No modo fallback, o mesmo artefato é servido on-prem.

### 3.2 Rede

| Camada | Sub-redes | O que entra |
|---|---|---|
| Privada de borda | uma `/24` por AZ | ENIs do VPC Link, ENIs do Lambda Authorizer, ALB interno |
| Privada de aplicação | uma `/20` por AZ | Nós EKS (passo 2) |
| Privada de dados | uma `/24` por AZ | ElastiCache da borda, endpoint de interface do S3, RDS e Amazon MQ (passo 2/DR); sem rota para internet |

Não há sub-rede pública com entrada: CloudFront e API Gateway são serviços gerenciados fora da VPC. NAT Gateway só se o authorizer precisar de saída (não precisa: JWKS vem do Keycloak on-prem pelo Direct Connect e fica em cache; segredos via interface endpoint do Secrets Manager). Uma VPC, sem Transit Gateway enquanto houver uma VPC e uma conta.

### 3.3 Serviços

| Serviço | Uso | Engine / equivalente on-prem |
|---|---|---|
| CloudFront + S3 | Entrada global e build estático do React (Vite) | O mesmo artefato servido on-prem no modo fallback |
| Amazon S3 (documentos, backups) | PDF oficial, repositório do pgBackRest, trilha de auditoria (Object Lock) | Storage S3-compatível on-prem (Ceph via Rook) no modo fallback |
| AWS WAF + Shield | WAF e anti-DDoS da borda | Coraza no modo fallback |
| API Gateway (HTTP API) | Gateway e roteamento do strangler | APISIX no modo fallback |
| Lambda (Authorizer) | Autenticação e enriquecimento de contexto | Plugin `openid-connect`/`jwt-auth` do APISIX no modo fallback |
| ElastiCache for Redis | Cache da borda; cache da aplicação no passo 2 | Redis on-prem (Valkey no fallback de licença) |
| ALB + VPC Link | Integração privada com o núcleo | Entrada on-prem já publicada para o Direct Connect |
| Direct Connect + Site-to-Site VPN | Enlace com o núcleo | — |
| Secrets Manager e KMS | Chave privada da asserção, segredo de origem, chaves dos recursos AWS (inclusive as do S3) | O cofre primário continua sendo o Vault |
| CloudWatch + X-Ray | Métrica, log e trace da borda, lidos no Grafana on-prem | O plantão olha Grafana no datacenter |
| EKS | Passo 2: carga stateless, Graviton/ARM, Karpenter, Spot nos workers | Kubernetes on-prem; imagens `linux/amd64` e `linux/arm64` |
| RDS for PostgreSQL Multi-AZ | DR e passo 2 | PostgreSQL comunitário, mesma major |
| Amazon MQ for RabbitMQ | Fila se houver worker na AWS | RabbitMQ |
| Route 53 | DNS com health check; failover para a entrada de contingência | DNS interno |

EKS tem control plane gerenciado pela AWS: é o passo 2 opcional, não o Kubernetes que atende o edital. O núcleo roda no cluster Kubernetes on-prem existente, ou no que a infra da SME provisionar. Karpenter existe só na nuvem; on-premises a escala é HPA/KEDA dentro da capacidade que a infra alocou a partir dos dados medidos.

**Aurora não é usada.** A engine de armazenamento é proprietária. Voltar para o PostgreSQL do datacenter deixa de ser restauração da mesma engine e passa a ser migração. RDS for PostgreSQL aceita a mesma major, o mesmo pgBackRest lógico/restore e o mesmo cliente. O custo de I/O do Aurora e o ganho de failover dele não pagam o lock-in numa solução que tem de viver sem AWS (ADR-016).

Spot é para worker Celery e pod web que o Karpenter pode matar. O baseline mínimo do bursting, se um dia ligar, é on-demand ou Savings Plan. Graviton entra porque a imagem já nasce multi-arquitetura no Harbor; não se mantém um build paralelo “só para a nuvem”.

### O que vai para a AWS e o que fica no datacenter

| Vai, se a governança aprovar | Fica no datacenter, sempre |
|---|---|
| Borda de entrada: TLS, WAF, gateway, autenticação; tráfego de aluno **em trânsito** e cache de identidade (ids, lotação, denylist), sem registro acadêmico | Fonte primária transacional de aluno, responsável, professor, nota, frequência, matrícula (PostgreSQL) |
| JS, CSS e imagem do build estático do React (CloudFront + S3), sem JSON de aluno | Escrita do diário e da matrícula |
| **Documentos oficiais assinados (PDF) e backups cifrados no S3 `sa-east-1`** (SSE-KMS, bucket privado, Object Lock): **dado de aluno armazenado na AWS** | Keycloak primário, Vault primário e as chaves de unseal |
| Réplica RDS no modo warm e, no passo 2, pod stateless que processa dado somente após parecer do DPO | Prestação de contas identificada (Educacenso e órgãos de controle) como processamento do dia a dia |

Há duas tensões reais, e elas ficam explícitas. **Primeira, o S3:** documentos oficiais (que contêm nome, filiação, notas e frequência de crianças e adolescentes) e backups do banco, ainda que cifrados, passam a ficar na AWS; a mitigação é técnica (SSE-KMS com chave da SME, bucket privado, VPC endpoint, Object Lock, região Brasil), mas a decisão é do DPO e do jurídico, e o fallback é o storage S3-compatível on-prem. **Segunda, o pod na nuvem:** um pod Django na AWS que atende leitura de boletim processa dado pessoal de menor na memória, mesmo com o disco primário no datacenter. O brief permite bursting da camada stateless e, ao mesmo tempo, manda a fonte primária permanecer on-premise. A reconciliação é: **a arquitetura técnica está pronta (o chart é o mesmo); o passo 2 que processa dado de aluno em pod na nuvem fica desligado até o DPO e o jurídico aceitarem o DPA.** A borda tem a mesma natureza em escala menor: ela termina TLS e vê o pedido em trânsito. Por isso o DPA e o parecer do DPO sobre a borda e o S3 são pré-requisito da Fase 1; sem eles, a entrada continua no APISIX on-prem, o objeto vai para o storage on-prem e o sistema inteiro fica de pé sem a nuvem. Detalhe de LGPD em [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md).

## 4. Picos do calendário

Os picos são de calendário, não de surpresa: matrícula e início do ano (janeiro–fevereiro), lançamento de notas, fechamento de cada bimestre. O plano de cerca de 12 meses está em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md): o Diário entra em piloto no 3º bimestre e a matrícula de janeiro–fevereiro roda no sistema novo, em operação assistida, se o corte fechar até o início de dezembro. Três mecanismos, usados juntos:

1. **Capacidade combinada com a infra, a partir do medido.** Antes de cada janela crítica, o relatório de volumetria (desde a Fase 0; ver [12-observabilidade-migracao.md](12-observabilidade-migracao.md)) mostra CPU, memória, conexões e profundidade de fila. A infraestrutura da SME ajusta a folga do ambiente que já existe. O SLO das janelas críticas não depende de crédito na AWS: a escrita do diário e da matrícula continua no on-prem.
2. **Pré-escala por cron.** O KEDA sobe os workloads de web e de fila horas antes da janela, não depois do alerta de CPU. Exemplo ilustrativo (o horário real sai do calendário da secretaria):

```yaml
# Ilustrativo — pré-escala de notas antes do fechamento de bimestre.
# Frequência tem o mesmo mecanismo no horário de aula, com outro ScaledObject.
# O worker de cada serviço tem o seu, por profundidade de fila, e não escala a API.
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: svc-notas-web
spec:
  scaleTargetRef:
    name: svc-notas
  minReplicaCount: 4
  maxReplicaCount: 24
  triggers:
    - type: cron
      metadata:
        timezone: America/Sao_Paulo
        start: 0 6 * * 1-5
        end: 0 22 * * 1-5
        desiredReplicas: "12"
    - type: prometheus
      metadata:
        query: sum(rate(http_requests_total{job="svc-notas"}[1m]))
        threshold: "80"
```

3. **Ensaio k6** em homologação, com dado anonimizado, antes de cada corte e antes de cada janela crítica, comparado ao baseline da Fase 0. Cenários mínimos: rampa até 40 mil sessões na borda, 1.500 escritas/s no diário e fila de documentos no volume de um fechamento.

Se a AWS tiver sido aprovada, o build estático do React já sai pelo CloudFront o ano inteiro. Pod de leitura na nuvem só com parecer do DPO, no EKS. A matrícula de janeiro–fevereiro no sistema novo acontece com a capacidade que a medição e o ensaio justificaram junto à infra, tenha esse passo 2 sido aprovado ou não. A borda tira asset e tráfego inválido do enlace; não substitui a escrita no on-prem. Depois de um ciclo letivo medido, a folga pedida à infra se revisa com número.

Fila virtual de matrícula e geração assíncrona de documento estão no documento de requisitos não funcionais. A infraestrutura garante que o worker escala dentro da capacidade alocada e que a fila não disputa I/O com o primário de frequência nem com o de notas.

## 5. Recuperação de desastre

Meta do brief para desastre de sítio: **RTO ≤ 4 h** e **RPO ≤ 5 min**. Falha de uma máquina dentro do sítio é outro problema, tratado pelo HA de banco que já existe ou que a infra ajustar (réplica, failover, PgBouncer), e não é desenhada aqui.

O backup contínuo é pgBackRest, com WAL e PITR (janela assumida de 14 a 30 dias). Na Fase 0, o repositório é o que a infra já opera; **a partir da Fase 1, o repositório é o S3 `sa-east-1`** (cifrado, Object Lock), de modo que a cópia fora do prédio já existe por construção. Se o DPO ou o jurídico vetar, o repositório volta para o storage S3-compatível on-prem e o DR geográfico depende do segundo prédio.

**Opção — AWS `sa-east-1` como pilot light ou warm standby.** Pilot light: WAL e base já estão no S3 (repositório do pgBackRest), cifrados com KMS; cluster EKS inexistente ou em zero nó; runbook de subida ensaiado. Warm standby: RDS for PostgreSQL já aplicado e recebendo WAL, mais um conjunto mínimo de nós. O pilot light só cumpre RTO de 4 h se o ensaio de restore de um banco de vários TB terminar dentro dessa janela. Se o ensaio estourar, o patamar sobe para warm standby. Custo em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md). Rede na seção 3 e em [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md).

**Segundo datacenter:** só se a SME já tiver outro prédio com energia e rede. Este case não orça nem desenha um sítio novo. Nesse prédio existente cabem réplica assíncrona ou restore contínuo via pgBackRest, storage S3-compatível próprio (cópia de backup e PDF) e um conjunto mínimo capaz de receber os mesmos charts, com corte por DNS interno ensaiado, sem AWS. Também é o caminho se o jurídico vetar dado de aluno fora do datacenter próprio, ainda que cifrado: nesse caso o S3 sai e o objeto volta para o prédio. Se o segundo prédio não existir e a nuvem for vetada, o risco de sítio único fica aceito por escrito.

Pagar segundo prédio e AWS ao mesmo tempo, no primeiro ano, é desperdício. **Recomendação:** um sítio bem operado agora; DR geográfico no prédio que já existir, ou pilot light na AWS (com gatilho objetivo para warm standby) se a governança autorizar a nuvem. Ensaio de desastre pelo menos uma vez por semestre, fora de janela crítica.

## 6. GitOps, IaC e ambientes

Duas ferramentas, duas camadas: Terraform para a nuvem e para a configuração do cofre, Argo CD para os workloads. Terraform e Vault estão sob BSL 1.1 (não OSI): uso interno sem taxa, tensão declarada com R2, fallback OpenTofu e OpenBao (ADR-011). O bootstrap do cluster, o sistema operacional e a entrada física do datacenter são do time de infraestrutura da SME e não são detalhados aqui.

| Ferramenta | Camada | Licença |
|---|---|---|
| Terraform (CLI Community) | Módulo AWS (borda, S3, passo 2), aplicado só com aprovação de governança; configuração declarativa do Vault (políticas, secrets engines) | BSL 1.1 (fallback OpenTofu, MPL 2.0) |
| Argo CD | Workloads no cluster Kubernetes on-prem e, se o passo 2 existir, no EKS | Apache 2.0 |

O módulo Terraform da AWS (borda: CloudFront, WAF, API Gateway, authorizer, Redis, buckets S3 com Object Lock e KMS, VPC endpoint, VPC Link, ALB, Direct Connect; e passo 2) fica no mesmo repositório, num diretório e num pipeline próprios, com credencial própria (OIDC do GitLab para IAM, sem chave estática) e estado remoto cifrado em bucket S3 com versionamento e lock. O pipeline on-prem não o executa e o datacenter não herda credencial da nuvem. O código do authorizer é versionado no mesmo repositório da plataforma, com teste de contrato dos cabeçalhos `X-SME-*` contra o middleware Django.

Ambientes:

| Ambiente | Topologia | Dado |
|---|---|---|
| `dev` | Namespace ou cluster pequeno, ou k3s local do squad | Sintético. Zero dado de aluno |
| `homolog` | Mesmo datacenter, separado pela infra (VLAN ou cluster), HA reduzida | Amostra anonimizada. Aqui roda o k6 |
| `prod` | O ambiente on-prem existente | Dado real |

Promoção por merge: `dev` → `homolog` → `prod`. Ninguém edita produção na mão. GitLab CE executa o pipeline: teste, Semgrep CE, gitleaks, build multi-arch, Trivy, push ao Harbor, commit do tag no repositório GitOps.

## 7. Deploy e congelamento

Canário com Argo Rollouts: **5% → 25% → 50% → 100%**, cada passo condicionado a um `AnalysisTemplate` lendo Prometheus (taxa de 5xx e latência p95 da rota). Falhou a análise, o rollout volta sozinho. Blue/green para o que não cabe em fatia de tráfego: upgrade do Keycloak, fluxo de assinatura de documento, mudança de contrato que já passou por expand/contract.

Migration de banco segue expand/contract: o deploy nunca carrega uma mudança quebrada junto com o código que já não entende o formato antigo. Rollback de aplicação em menos de 5 minutos é meta operacional; rollback de schema destrutivo não existe, porque o schema destrutivo não entra no mesmo release.

O congelamento de mudança segue o plano de cerca de 12 meses em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md): **janeiro–fevereiro** (matrícula e início do ano letivo) e **as duas últimas semanas de cada bimestre** (fechamento de notas). Dentro do congelamento ainda cabem incidente, ajuste de capacidade combinado com a infra e flag de rollback. Ficam de fora corte de rota, schema e upgrade de plataforma. O go/no-go de cada corte usa os indicadores de [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

```mermaid
flowchart LR
  git[GitLab CE] --> ci[CI: teste, SAST, Trivy]
  ci --> harbor[Harbor]
  ci --> gitops[Repositório GitOps]
  gitops --> argo[Argo CD]
  argo --> homolog[Homologação]
  homolog --> prod[Produção]
  prod --> roll[Argo Rollouts]
  prom[Prometheus] --> roll
```

## 8. O que esta infraestrutura resolve, e o limite

Ela acaba com escala em bloco, com a conexão direta e ilimitada no PostgreSQL, com deploy da aplicação inteira e com um único sítio sem plano de recuperação. Ela não multiplica o primário de frequência nem o de notas: 1.500 escritas/s no diário são um problema de disco, pool, partição e fila, tratados no documento de requisitos não funcionais, com a folga pedida à infra a partir da medição. E ela não cumpre LGPD sozinha: dado de menor fora do prédio, mesmo cifrado ou só em trânsito pela borda, continua sendo decisão do encarregado, não do chart.
