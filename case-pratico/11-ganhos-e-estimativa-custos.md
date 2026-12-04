# Ganhos esperados e estimativa de custos

**Resumo.** Os ganhos abaixo são metas. O edital descreve a queda e a lentidão e não publica percentual atual; inventar o “antes” em número seria falso. A partir da Fase 0 (março–abril) a observabilidade mede legado e sistema novo com os mesmos indicadores, e cada ganho desta página só se considera obtido quando aparecer contra esse baseline ([12-observabilidade-migracao.md](12-observabilidade-migracao.md)). O destino continua sendo disponibilidade de 99,9% (99,95% nas janelas críticas), leitura em p95 abaixo de 300 ms, escrita do diário abaixo de 500 ms, deploy sem derrubar a rede e nenhuma licença paga de software.

O ambiente on-premise já existe. Este case não modela máquina nova nem custo de capital do datacenter. O custo incremental — CPU, memória e disco adicionais para os serviços novos e para os bancos — fica **a levantar** com a infraestrutura da SME, a partir dos dados medidos na Fase 0. Licenças pagas: **R$ 0** (Terraform, Vault e Redis Community são usados sem taxa, sob licenças que não são open source OSI; ver seção 3).

A **borda AWS** da visão alvo (CloudFront + WAF, API Gateway HTTP API, Lambda Authorizer, ElastiCache Redis, ALB, Direct Connect duplo e VPN de backup) custa da ordem de **US$ 2,7–6,7 mil/mês**, cerca de **R$ 0,18–0,44 milhão em 12 meses** e **R$ 0,54–1,32 milhão em 3 anos**, sem o circuito da operadora. Não é licença: é infraestrutura paga por uso. O **Amazon S3** (documentos oficiais, backups do pgBackRest e assets) soma da ordem de **US$ 400–1.100/mês**, cerca de **R$ 0,03–0,07 milhão em 12 meses** e **R$ 0,08–0,22 milhão em 3 anos**. O DR, além da borda e do S3, vai de **US$ 280–990/mês** (pilot light: o backup já está no S3) a **US$ 2.200–4.700/mês** (warm standby). A linha recomendada — borda mais S3 mais pilot light — fica em **R$ 0,23–0,58 milhão em 12 meses** e **R$ 0,68–1,74 milhão em 3 anos**. São ordens de grandeza (câmbio R$ 5,50, sem imposto, sem circuito da operadora, sem salário e sem o incremental on-premise), para validar na AWS Pricing Calculator.

Diagramas oficiais (Lucid): ver a [galeria de diagramas](../README.md#diagramas). A borda e o uso do on-prem existente estão em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md). Não dimensionamos o on-prem em nenhum dos dois arquivos.

## 1. Ganhos esperados (metas, comprovadas contra o baseline)

A coluna “antes” usa só o que o edital afirma. A coluna “depois” é meta do brief. O número que fecha a meta é a comparação legado × novo no mesmo painel, com o baseline medido na Fase 0, antes de mexer no legado. Ensaio k6 e o primeiro ciclo letivo no sistema novo confirmam; declaração sem essa curva não conta.

| Dimensão | Antes (o que o edital descreve) | Depois (meta) |
|---|---|---|
| Picos de matrícula, nota e fechamento | O sistema cai por sobrecarga | `svc-frequencia`, `svc-notas` e `svc-matricula` escalam à parte, com pré-escala no calendário e fila virtual. Meta: atravessar o pico sem queda |
| Conexão com o banco | Quedas frequentes no lançamento simultâneo | PgBouncer reduz a sessão física na ordem de **10–20 vezes** (referência: ~3.000 conexões de aplicação para 150–300 no PostgreSQL, distribuídas entre os clusters) |
| Tempo de resposta | Degradado, a ponto de gerar reclamação; na prática, segundos em vez de fração de segundo | p95 de leitura **< 300 ms**; p95 de escrita do diário **< 500 ms**; relatório fora do OLTP |
| Disponibilidade | Indisponibilidade nos momentos críticos e a cada deploy | **99,9%** no ano (**8 h 46 min** de orçamento); **99,95%** nas janelas críticas |
| Deploy | Qualquer alteração sobe a aplicação inteira e tira o sistema do ar | Canário diário, sem downtime de deploy; rollback de aplicação **< 5 min** |
| Escala | A aplicação inteira escala em bloco | O microsserviço sobrecarregado escala sozinho; relatório não escala frequência nem notas e não roda no primário delas |
| Documento e prestação de contas | Atraso compromete prazo legal e órgão de controle | Fila prioritária, geração **< 30 s**, **100%** dentro do prazo legal, trilha de quem emitiu |
| Licença de software | Stack sem um contrato grande citado, porém .NET 6 fora de suporte desde novembro de 2024 | **R$ 0** de licença paga em todo software instalado (a borda AWS e o S3 são serviço pago por uso, contados nas seções 5.1 e 5.2). Terraform, Vault e Redis entram sem taxa, mas sob licenças que não são open source OSI (tensão com R2, com fallback sem custo). Nada de OpenShift, Linkerd enterprise, Aurora, edições pagas de Vault e Terraform |
| Operação do pico | Equipe reage à queda | Pré-escala, ensaio k6 contra o baseline, degradação em fila visível em vez de timeout opaco |
| Tráfego inválido | Todo pedido, inclusive bot e sessão vencida, chega ao servidor da aplicação | Token inválido, bot e excesso de taxa param no CloudFront/WAF/authorizer, sem consumir enlace, conexão ou worker do datacenter |
| Medição | A dor é relatada; o percentual e a latência atuais não estão publicados | Baseline na Fase 0 e painel legado × novo dali em diante. Go/no-go e rollback saem desse painel |
| Custo de capacidade | O jeito antigo de “não cair” é manter folga ociosa o ano inteiro, sem número | A escrita de 1.500/s permanece no on-prem o ano inteiro (não se aluga por seis semanas). A computação sem estado sobe por pré-escala, dentro da folga que a infra alocou a partir do medido. Bursting de pod só com parecer do DPO |

Impacto na operação, em uma frase: a secretaria deixa de escolher entre “não mexer no sistema” e “arriscar a matrícula”, porque mudança pequena deixa de ser deploy do monolito, o fechamento deixa de ser uma transação síncrona de toda a rede, e a decisão de corte passa a ter indicador.

## 2. Quando cada ganho aparece

O calendário de referência está em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md). Mês 1 é março, logo após o congelamento de matrícula. Premissa de time, declarada de uma vez: **~8–10 pessoas** — um squad de produto (~6–7: tech lead/arquiteto, 3 backend Django, 1–2 frontend React, 1 QA) e 2 de plataforma, SRE e observabilidade — com apoio part-time do DBA e da infraestrutura on-prem da SME. O cronograma cabe nesse tamanho e nessa senioridade e está sujeito a alteração se a composição mudar. Time menor (por exemplo um squad de ~5 sem SRE dedicado): o ano 1 cobre Fases 0, 1 e 2 (Diário) mais Documentos; a matrícula só permanece no ano 1 se estiver pronta até o início de novembro. Perdida a janela, ela desliza um ciclo letivo inteiro.

| Ganho | Janela em que passa a valer |
|---|---|
| Baseline, painel legado × novo, critérios de corte | Fase 0, março–abril. É o gate do resto |
| Menos queda de conexão (PgBouncer, réplica de leitura, cache Redis, APISIX na frente do legado) | Fase 0, março–abril, ainda no monolito |
| Tráfego inválido parado na borda; shell React no ar | Fase 1, abril–maio, se DPA e parecer do DPO estiverem aprovados. Sem isso, a entrada segue no APISIX |
| Deploy sem derrubar a rede | A partir da Fase 1, no primeiro serviço que sobe por canário |
| Diário no pico de notas (p95, pré-escala, frequência e nota) | 3º bimestre: sombra de leitura em junho, piloto de escrita em uma regional em agosto, expansão por coortes até o fechamento do bimestre |
| Documento dentro do prazo legal | Emissão de fim de ano, Fase 4 (outubro–dezembro) |
| Relatório fora do primário | Fase 4, outubro–dezembro, lendo réplica ou CDC |
| Matrícula sem queda, com fila virtual | Ciclo de janeiro–fevereiro, em operação assistida, se o corte fechar até o início de dezembro |
| Disponibilidade de 99,9% medida num ano cheio | Depois de um ciclo letivo no sistema novo. No fim do ano 1 o legado ainda atende Avaliação e Cadastro (cerca de 20–30% do tráfego) |
| Legado desligado | Fase 5, ano 2 (estimativa março–agosto): Avaliação, Cadastro como fonte da verdade, React legado removido |

Acelera: time sênior em Django e React, acesso rápido a DBA e infra, Direct Connect e DPA aprovados cedo, regras do legado documentadas. Atrasa: time menor ou júnior, contratação AWS ou DPA lenta, regra de negócio escondida no monolito, divergência na reconciliação. O go/no-go de cada corte é numérico e está em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

## 3. Licenças

**R$ 0 de licença paga.** PostgreSQL, PgBouncer, RabbitMQ, Debezium Server, APISIX, Coraza, Keycloak, Argo CD, Argo Rollouts, KEDA, Linkerd (artefatos Apache-2.0), Harbor, Trivy, OpenTelemetry Collector, Prometheus, Alertmanager, Grafana, Loki, Tempo, Unleash OSS, GitLab CE, Django, React, k6. O HA de banco que a infra já opera ou vier a ajustar (Patroni, CloudNativePG ou equivalente comunitário) entra na mesma frase: sem subscrição para a solução existir. Onde a licença é AGPL (Grafana, Loki, Tempo, k6), o uso é interno e sem taxa; o jurídico confirma se o edital, ao dizer “livres de licença”, inclui copyleft forte.

**Também R$ 0, mas com ressalva de licença (tensão declarada com R2):**

| Software | Licença | Custo | Fallback sem custo |
|---|---|---|---|
| Terraform (CLI Community) | BSL 1.1, não OSI | R$ 0 para uso interno. HCP Terraform e edições pagas ficam de fora | OpenTofu (MPL-2.0) |
| HashiCorp Vault (Community) | BSL 1.1, não OSI | R$ 0 para uso interno. Vault Enterprise fica de fora | OpenBao (MPL-2.0) |
| Redis (Community / Open Source) | RSALv2 ou SSPLv1 (7.4–7.8); AGPL-3.0 como opção (8+) | R$ 0 para uso interno. Redis Enterprise e Redis Cloud ficam de fora | Valkey (BSD-3-Clause) |

A borda AWS e o S3 da visão alvo **não são licença**: são consumo de serviço gerenciado (por requisição, GB e hora), contado nas seções 5.1 e 5.2. Se a governança exigir 100% on-prem e 100% software livre, a borda volta a ser APISIX + Coraza + Keycloak on-prem, o objeto volta a ser storage S3-compatível on-prem, e as linhas 5.1 e 5.2 saem do TCO — com o trade-off de perder a filtragem antes do datacenter (ADR-006, ADR-017) e de a infra assumir a operação do storage (capacidade a levantar, ADR-013).

## 4. On-premise existente: custo incremental a levantar

O legado .NET, o React atual e o PostgreSQL do monolito **já estão pagos**. Contá-los de novo inflaria o TCO. A modernização acrescenta carga no ambiente que já existe: serviços Django, bancos novos, fila, cache da aplicação, observabilidade e o lado do prédio do Direct Connect.

Não dimensionamos o on-prem. CPU, memória e disco adicionais saem da medição da Fase 0 e de uma conversa com a infraestrutura da SME. Este case não converte essa medição em máquinas nem em reais. Energia, refrigeração e manutenção, se a folga exigir capacidade a mais, seguem o mesmo caminho.

| O que precisa existir para a conta fechar | Quem fecha o número |
|---|---|
| Baseline de CPU, memória, disco, conexões e filas do legado | Observabilidade, Fase 0 ([12-observabilidade-migracao.md](12-observabilidade-migracao.md)) |
| Folga dos serviços novos e dos bancos (PgBouncer, réplica, PITR, filas) | Infra da SME, depois do ensaio k6 comparado ao baseline |
| Energia e manutenção, se a folga não couber no que já está ligado | Infra da SME |
| Circuito da operadora até o ponto de presença do Direct Connect | Cotação à parte. A porta AWS já está na borda (seção 5.1) |

**[Assunção]** Câmbio, quando a nuvem aparecer nas seções seguintes: **R$ 5,50 por US$ 1**. A cada R$ 0,50 no dólar, a parcela em real da AWS se move cerca de 9%.

## 5. AWS (`sa-east-1`): borda da visão alvo e extensões opcionais

Preços públicos usados como âncora, consultados para esta estimativa em dezembro de 2026, sempre em São Paulo, sempre on-demand, sem imposto:

| Âncora | Valor público usado | Conta de padaria |
|---|---|---|
| Site-to-Site VPN | US$ 0,05 por conexão-hora | 2 conexões ≈ US$ 73/mês, faixa **US$ 70–150** com IPv4 e folga |
| RDS PostgreSQL `db.m7g.large` Multi-AZ | US$ 0,442/h | ≈ **US$ 323/mês** só a instância |
| EC2 `m7g.xlarge` | US$ 0,2601/h | ≈ **US$ 190/mês** on-demand |
| S3 Standard | US$ 0,0405/GB-mês | 10 TB ≈ US$ 405/mês |
| EKS | US$ 0,10 por cluster-hora | ≈ **US$ 73/mês**, mesmo com zero nó |
| Direct Connect, porta dedicada 1 Gbps | US$ 0,30/h | ≈ **US$ 220/mês** por porta, **sem** o circuito da operadora |
| API Gateway HTTP API | US$ 1,59 por milhão (primeiros 300 milhões/mês; US$ 1,43 depois) | 200–500 milhões/mês ≈ **US$ 320–800/mês** |
| API Gateway REST API (comparação) | US$ 4,25 por milhão (primeiro bilhão) | 200–500 milhões/mês ≈ US$ 850–2.125/mês |
| ElastiCache `cache.m7g.large` | ~US$ 0,18/h por nó | 2–3 nós ≈ **US$ 260–400/mês** |

O que não foi cravado no centavo, e por isso vai em faixa com **[Assunção]**: gp3 em São Paulo a US$ 0,15–0,22/GB-mês; `db.m7g.xlarge` Multi-AZ como cerca do dobro do large; Spot a 40–60% do on-demand (o preço de Spot de um instantâneo estava bem abaixo disso e não entra na conta, porque não se sustenta o semestre inteiro); ElastiCache Redis pequeno a US$ 120–300/mês **[Assunção: o nó Redis OSS tende a custar um pouco mais que o Valkey; validar na calculadora]**; Lambda (requisição + GB-s + provisioned concurrency nas janelas) a US$ 30–150/mês **[Assunção: preço de Lambda em São Paulo não consultado nesta estimativa]**; Amazon MQ RabbitMQ pequeno a US$ 250–600/mês; NAT Gateway a US$ 40–100/mês cada, mais GB; CloudFront na América do Sul a US$ 0,09–0,14/GB; AWS WAF a US$ 30–150/mês no volume da rede. **Validar tudo na calculadora antes de orçar.** Imposto e suporte AWS não estão incluídos.

Os serviços e os bancos on-prem não consomem esta seção, mas a borda (5.1) e o S3 (5.2) fazem parte do caminho recomendado. Se a governança recusar a nuvem, o custo dela é zero, a borda volta a ser APISIX on-prem e o objeto volta a ser storage S3-compatível on-prem. O SLO das janelas críticas se apoia na folga que a infra alocou a partir do medido e, para desastre de prédio, no segundo datacenter se ele já existir, ou na aceitação do risco de sítio único.

### 5.1 Borda AWS da visão alvo (recomendada)

**[Assunção]** Volume de API de 200–500 milhões de requisições por mês (média de ~80–190 req/s, picos de 3–5 mil req/s nas janelas), 5–15 TB/mês de saída somando API e o build estático do React, ~80% de hit no cache de decisão do authorizer.

| Peça | US$/mês | Observação |
|---|---|---|
| CloudFront (requisições HTTPS + saída na América do Sul, API e build estático) | 1.200–3.200 | Maior linha da borda; sobe com o volume de requisição |
| AWS WAF (web ACL, regras gerenciadas, por requisição) | 200–450 | Bot Control fora da faixa |
| API Gateway HTTP API | 320–800 | REST custaria 850–2.125 |
| Lambda Authorizer (invocações em miss, provisioned concurrency agendada) | 30–150 | Validar na calculadora |
| ElastiCache Redis da borda (1 primário + 2 réplicas, Multi-AZ) | 260–400 | Separado do cache da aplicação |
| ALB interno + VPC Link | 60–200 | LCU depende do volume |
| Direct Connect: 2 portas dedicadas + transferência | 450–800 | **Sem** o circuito da operadora até o PoP |
| Site-to-Site VPN (backup) | 70–150 | |
| CloudWatch (logs e métricas), Secrets Manager, KMS, Route 53 | 150–500 | Log de acesso com retenção curta; lido no Grafana |
| **Total da borda** | **≈ 2.700–6.700** | **≈ R$ 0,18–0,44 mi em 12 meses; R$ 0,54–1,32 mi em 3 anos** |

**HTTP API versus REST, em dinheiro.** No volume assumido, REST custaria **US$ 530–1.325/mês a mais** (cerca de **R$ 35–87 mil em 12 meses** e **R$ 0,10–0,26 milhão em 3 anos**), para comprar WAF direto no stage (já temos no CloudFront), usage plans e chaves de API (sem caso de uso hoje), cache de resposta (feito no CloudFront e no Redis) e mapeamento de payload mais rico. A escolha é HTTP API; o REST é reaberto se surgir API de parceiro com cota por chave (ADR-017).

**O que a borda economiza e não aparece na tabela:** banda do enlace da instituição (o build estático e o tráfego inválido não sobem para o datacenter), CPU de gateway e WAF on-prem na visão alvo, e o trabalho de patch e capacidade da borda. Não se coloca número nisso sem a medição da Fase 0.

A faixa de 12 meses assume borda ligada o ano inteiro. No plano, ela entra na Fase 1 (abril–maio), então o primeiro ano-calendário fica um pouco abaixo. A incerteza do volume é maior do que esse desconto; a faixa não foi “otimizada” por causa dele.

### 5.2 Amazon S3: documentos oficiais, backups e assets (visão alvo)

O S3 substitui o storage de objeto on-prem (ADR-013). **[Assunção]** Documentos: histórico migrado do legado mais emissões novas (certificado, declaração, histórico e boletim em PDF assinado, ~100–300 KB cada), somando **1–5 TB** nos primeiros anos. Backups: **8–20 TB** de base e WAL do pgBackRest dentro da janela de PITR de 14–30 dias. Assets do SPA: menos de 1 GB. Preço âncora: S3 Standard a US$ 0,0405/GB-mês em São Paulo (tabela da seção 5).

| Peça | US$/mês | Observação |
|---|---|---|
| Documentos oficiais, 1–5 TB, Standard com Object Lock e versionamento | 40–200 | Lifecycle para Glacier depois do período de consulta frequente reduz a linha ao longo dos anos |
| Backups pgBackRest, 8–20 TB (base + WAL), com lifecycle além da janela de PITR | 320–810 | Mesma linha do pilot light do cenário 1: conta-se **uma vez só** |
| Assets do SPA | 0–5 | O volume está no CloudFront, contado na seção 5.1 |
| Requisições, KMS, CloudTrail de dados, VPC endpoint de interface | 30–100 | **[Assunção]** |
| Restore e egress (ensaio mensal de restore de uma base e leitura em massa; saída pelo Direct Connect) | 20–100 | **[Assunção: preço de transferência de saída não consultado nesta estimativa]**; restore real de um desastre é pontual e maior |
| **Total do S3** | **≈ 400–1.100** | **≈ R$ 0,03–0,07 mi em 12 meses; R$ 0,08–0,22 mi em 3 anos** |

Por que o egress importa: ler objeto da AWS para o datacenter custa por GB e consome o enlace; o ensaio de restore mensal (ADR-013) e o desastre real passam por aqui. A conta continua pequena frente ao que se economiza em disco, em rede de storage e em horas de infra para operar Ceph. O que não entra: disco e pessoa de infra que o storage on-prem exigiria (a levantar com a infra, e é o custo do fallback).

### Cenário 1 — DR pilot light

WAL e base já estão no S3 (seção 5.2, repositório do pgBackRest), cifrados; EKS no máximo com o control plane e zero nó de trabalho; VPN redundante. Sem pod atendendo escola.

| Peça | US$/mês |
|---|---|
| VPN, 2 conexões | 70–150 |
| S3, 8–20 TB de backup e WAL, com lifecycle (**já contado na seção 5.2**) | 320–810 |
| KMS e encargos menores (chave, requisição) | 10–40 |
| EKS parado (control plane, zero worker) | 0–73 |
| **Só backup, sem banco ligado** | **600–1.100** |
| Acréscimo se houver réplica pequena o tempo todo (`db.m7g.large` Multi-AZ + ~200 GB) | +380–500 |
| **Pilot light com réplica pequena** | **1.000–1.600** |

Faixa única que cobre as duas variantes (só S3, ou réplica pequena, com EKS no mínimo): **US$ 600–1.800/mês** com o S3 de backup dentro. Como o S3 de backup agora é parte do caminho recomendado (seção 5.2), o **acréscimo do pilot light** além da borda e do S3 é de **US$ 280–990/mês**, na ordem de **R$ 0,02–0,07 milhão em 12 meses** e **R$ 0,06–0,20 milhão em 3 anos**. A linha cheia (**R$ 0,04–0,12 milhão em 12 meses** e **R$ 0,12–0,36 milhão em 3 anos**) vale para o fallback em que só o backup cifrado vai para a AWS. A VPN desta linha pode coincidir com a VPN de backup já contada na borda; a largura da faixa absorve essa sobreposição.

RPO de 5 minutos é atingível se o arquivamento estiver em dia. RTO de 4 horas **só** se o ensaio de restore couber nela. Com vários TB, o ensaio manda: se estourar, este cenário é barato demais para o requisito e o caminho é o cenário 2.

### Cenário 2 — Warm standby

RDS Multi-AZ já aplicado, recebendo WAL; um conjunto mínimo de nós; cache e fila pequenos para o runbook não incluir “criar tudo”. A escola continua no datacenter no dia a dia. Isto é espera morna de desastre, não o sistema primário.

| Peça | US$/mês |
|---|---|
| RDS PostgreSQL Multi-AZ (classe large a 2xlarge) + disco + backup | 900–1.800 |
| EKS + 3 a 6 `m7g.xlarge` on-demand | 650–1.400 |
| ElastiCache Redis | 120–300 |
| Amazon MQ RabbitMQ, broker pequeno | 250–600 |
| ALB | 30–80 |
| NAT (um par) | 80–200 |
| VPN | 70–150 |
| S3 de backup (já contado na seção 5.2) | 320–810 |
| **Total, com o S3 de backup** | **2.500–5.500** |

Sem o S3 de backup (contado na 5.2), o acréscimo é de **US$ 2.200–4.700/mês**: em 12 meses, cerca de **R$ 0,14–0,31 milhão**; em três anos, cerca de **R$ 0,43–0,93 milhão** no câmbio de referência. Paga-se a folga do RTO. Não se paga Aurora, de propósito (ADR-016): a engine tem de ser a mesma do PostgreSQL on-prem. VPN e ALB desta tabela sobrepõem peças da borda, e o S3 de backup sobrepõe a seção 5.2; na soma da seção 7 a sobreposição cabe na largura da faixa.

### Cenário 3 — Bursting sazonal (6–8 semanas/ano)

O build estático do React (Vite) já está na borda da seção 5.1 o ano inteiro, em S3 + CloudFront. Não há linha separada de asset na visão alvo.

Computação de pico só nas semanas de matrícula e de fechamento, Graviton, Spot no que pode morrer, on-demand num mínimo. **No desenho inicial o bursting de pod que processa dado de aluno fica desligado até o DPO autorizar.** Enquanto isso, o cenário 3 real é a borda (seção 5.1) e, se autorizado mais tarde, o mesmo chart na nuvem. A faixa de computação abaixo é o teto **se** o parecer sair.

| Peça | Conta |
|---|---|
| 8 `m7g.xlarge` Spot (web) + 4 Spot (Celery), por ~2 meses, mais NAT/ALB/saída do período | **US$ 2.200–4.500 no período**, não por mês o ano inteiro |

Cerca de **R$ 12–25 mil por ano** (cerca de **R$ 36–74 mil em 3 anos**), somados à borda da seção 5.1, e só com parecer. Worker de PDF nominativo permanece no datacenter mesmo com parecer favorável ao bursting de leitura, até o DPO dizer o contrário por escrito. Dado de menor em memória de Spot é outra conversa, não um default do Karpenter.

A faixa antiga de borda mínima só de asset (**US$ 300–1.400/mês**, cerca de **R$ 0,02–0,09 milhão em 12 meses** e **R$ 0,06–0,28 milhão em 3 anos**) descreve o modo em que a API não passa pela AWS. Não entra na linha recomendada. Nesse modo a API continua no APISIX e a conta de nuvem deixa de ser a seção 5.1.

## 6. Alavancas de custo

| Alavanca | Onde dói | Efeito |
|---|---|---|
| Graviton (ARM) | Nó EKS, se o passo 2 ou o bursting existirem | A âncora do `m7g` já é a família mais barata de propósito geral usada aqui; a imagem nasce multi-arch no Harbor, senão a alavanca não existe |
| Savings Plan de 1 ano | Só o que ficar ligado o ano todo (control plane EKS, RDS do warm, NAT) | Faz sentido no cenário 2, não no bursting de 8 semanas. Spot não se mistura com o banco |
| Spot | Worker Celery stateless e web que o Karpenter pode interromper | É o que torna o cenário 3 barato. Não se usa no primário de nada |
| Lifecycle do S3, e Glacier para backup velho e documento antigo | Backup além da janela de PITR (14–30 dias) e documento fora do período de consulta frequente | O TB antigo não precisa ficar em Standard a US$ 0,0405. O objeto de certificado segue no prazo legal com Object Lock; só a classe de armazenamento muda, nunca a retenção |
| CloudFront | Saída do datacenter | O build estático deixa de sair pelo enlace da instituição a cada refresh de laboratório de informática. É alívio de banda local, não só conta da AWS |
| Fonte primária no on-prem | RDS do tamanho do diário | A nuvem não vira segundo banco do dia a dia. O warm standby, quando existir, é réplica de recuperação |
| Direct Connect | Caminho principal da borda | As duas portas (~US$ 440/mês de porta, faixa 450–800 com transferência) estão na seção 5.1. O circuito da operadora é cotação à parte e pode ser a maior parcela. Não entra no TCO até existir cotação. VPN de backup permanece |
| Cache de decisão do authorizer | Lambda e latência | Cada ponto de hit ratio reduz invocação; TTL de 60 s é o equilíbrio entre custo e revogação |
| HTTP API em vez de REST | API Gateway | US$ 530–1.325/mês a menos no volume assumido |
| Medir antes de pedir folga | Conversa com a infra da SME | O incremental on-prem só se pede com a curva da Fase 0 e com o k6. Sem baseline, qualquer compra é chute |

## 7. TCO de 12 e de 36 meses (ordem de grandeza)

Sem imposto, sem suporte pago, sem o circuito de Direct Connect, sem o salário do time e sem o incremental on-prem (esse último fica a levantar, seção 4). Câmbio R$ 5,50. As somas usam as faixas já arredondadas; o S3 de backup é contado uma vez (seção 5.2) e a sobreposição de VPN — e, no warm standby, de ALB — cabe na largura da faixa.

| Cenário | 12 meses | 36 meses |
|---|---|---|
| Borda AWS da visão alvo | R$ 0,18–0,44 mi | R$ 0,54–1,32 mi |
| S3: documentos, backups e assets | R$ 0,03–0,07 mi | R$ 0,08–0,22 mi |
| DR pilot light, além da borda e do S3 | R$ 0,02–0,07 mi | R$ 0,06–0,20 mi |
| **Recomendado: borda + S3 + pilot light** | **R$ 0,23–0,58 mi** | **R$ 0,68–1,74 mi** |
| DR warm standby, além da borda e do S3 | R$ 0,14–0,31 mi | R$ 0,43–0,93 mi |
| Borda + S3 + warm standby | R$ 0,35–0,82 mi | R$ 1,0–2,5 mi |
| Fallback 100% on-prem e OSS (sem borda, sem S3; OpenTofu, OpenBao, Valkey) | R$ 0 de nuvem | R$ 0 de nuvem |
| Fallback com cópia cifrada na AWS (borda recusada, S3 de backup aceito, pilot light) | R$ 0,04–0,12 mi | R$ 0,12–0,36 mi |
| Bursting de pod, se o DPO autorizar | R$ 12–25 mil no ano | R$ 36–74 mil |
| On-prem incremental (CPU, memória, disco; no fallback, também o storage de objeto) | a levantar | a levantar |

Leitura da tabela: o caminho recomendado é a borda mais o S3 mais o pilot light, **R$ 0,68–1,74 milhão em 3 anos**, contra **R$ 0 de nuvem** no fallback 100% on-prem, em que a conta migra para disco e gente da infra (a levantar). O delta compra autenticação e WAF antes do datacenter, CDN da API e do build estático, borda sem patch nem capacidade a operar, objeto durável com WORM sem storage distribuído para operar, e um sítio de recuperação ensaiável. Warm standby o ano inteiro só se justifica se o restore do pilot light não couber em 4 horas. O bursting de pod não é do primeiro ano enquanto não houver parecer de dado de menor.

**Pessoas.** O time de ~8–10 descrito na seção 2 não entra como custo novo: ou o quadro já existe, ou a contratação é decisão de RH fora desta estimativa. Se faltar a função de plataforma, o reforço de uma pessoa fica na casa de **R$ 22–35 mil/mês** (**R$ 0,26–0,42 milhão em 12 meses**, **R$ 0,8–1,3 milhão em 3 anos**), **fora** do TCO técnico. Quadro estatutário pode ser outro número. A linha existe para não esconder que plataforma sem dono sai mais cara em incidente do que em salário.

## 8. O que esta estimativa não é

Não é cotação, não é invoice e não é compromisso de preço AWS. A calculadora oficial, com a major exata do RDS, o tamanho real do backup depois do primeiro `pgBackRest` e o tráfego medido em homologação, substitui estas faixas. O incremental on-prem, de propósito, não está em real: ele muda o total e só a Fase 0 dá o insumo para a infra da SME fechá-lo.

O sinal de arquitetura permanece estável dentro da faixa da nuvem, mesmo se o dólar oscilar 20%. O sinal muda se o segundo prédio já existir (a recuperação geográfica deixa de depender da AWS) ou se o jurídico vetar qualquer cópia cifrada fora da casa ou o trânsito pela borda (a coluna AWS vai a zero, a entrada volta a ser APISIX on-prem e o DR volta a ser o prédio existente ou risco aceito). O passo 2 da visão alvo (serviços em EKS e banco em RDS como caminho do dia a dia) não está precificado aqui além do warm standby: depende de parecer do DPO e vira estimativa própria quando for decidido.
