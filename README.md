# Plataforma Acadêmica SME — Modernização de Sistema Legado

Proposta de arquitetura e plano de modernização para o case **"Modernização de Sistema Legado Monolítico"**, parte do processo seletivo para **Arquiteto de Soluções** (Spassu, cliente SME). O repositório reúne o diagnóstico, a arquitetura-alvo, os trade-offs com 22 ADRs, o plano de migração incremental de ~12 meses, a estratégia de observabilidade, os ganhos e custos estimados e 12 diagramas de arquitetura.

> Não há código aqui. O entregável é documentação, decisões e desenho arquitetural.

**Autor:** Bruno Aquino, Arquiteto de Soluções · Dezembro de 2026

---

## Sumário

- [O desafio](#o-desafio)
- [A proposta em uma página](#a-proposta-em-uma-página)
- [Entregáveis em PDF](#entregáveis-em-pdf)
- [Documentos (leitura recomendada)](#documentos-leitura-recomendada)
- [Diagramas](#diagramas)
- [Decisões principais](#decisões-principais)
- [Estrutura do repositório](#estrutura-do-repositório)

---

## O desafio

O sistema acadêmico da rede municipal cobre matrículas, diário de frequência e notas, boletins, histórico, certificados, declarações e relatórios. Hoje ele é um **monolito .NET 6 + React + PostgreSQL on-premise** com estes problemas:

- fica indisponível nos picos do calendário letivo (matrícula, fechamento de bimestre);
- perde conexão com o banco no lançamento simultâneo de notas;
- exige deploy completo para qualquer mudança;
- coloca em risco prazos legais de documentos e de prestação de contas.

Restrições do edital que a proposta responde explicitamente:

| Restrição | Como é tratada |
|---|---|
| A instituição está migrando a stack para **Python Django** | Oito microsserviços Django 5.2 + DRF, um por subdomínio ([04](docs/04-arquitetura-aplicacao.md)) |
| **Avaliar ganhos e riscos de microfrontend** | Avaliado com matriz ponderada e **rejeitado** para este contexto, com gatilhos para reavaliar ([07](docs/07-avaliacao-microfrontend.md)) |
| On-premise e software livre | **100% on-premise**, nos datacenters da SME, em Kubernetes próprio, e **100% software gratuito**, sem licença paga e sem nuvem pública ([02](docs/02-requisitos-e-restricoes.md), [09](docs/09-trade-offs-e-adrs.md)) |
| Migração sem big bang | Strangler Fig por domínio, com go/no-go e rollback medidos ([08](docs/08-plano-migracao-strangler.md)) |

## A proposta em uma página

**Estabilizar primeiro, depois estrangular o monolito por domínio, tudo no datacenter da SME, com a APISIX na entrada e observabilidade decidindo cada passo.**

1. **Fase 0 — estabilizar e observar (~60 dias, sem reescrever).** O legado recebe instrumentação OpenTelemetry e uma baseline de volumetria e performance, além de PgBouncer, índices, réplica de leitura para relatórios, cache Redis e APISIX com WAF e rate limiting na frente. Em paralelo, a plataforma Kubernetes sobe no hardware da SME.
2. **Microsserviços Django por subdomínio.** São oito serviços: Cadastro, Matrícula, Frequência, Notas, Avaliação, Documentos, Validação pública e Relatórios. Cada um tem PostgreSQL (CloudNativePG), pipeline, imagem e escala próprios (HPA na API, KEDA nos workers). A integração usa Transactional Outbox → RabbitMQ, e o sincronismo com o legado usa CDC (Debezium) com camada anticorrupção e reconciliação diária.
3. **Plataforma 100% on-premise.** Kubernetes **RKE2** gerido pelo **Rancher**, com entrega por **Argo CD**. Quatro clusters: `prod`, `nao-prod`, `dr` (sítio B) e `gestao`, que concentra Rancher, Argo CD, GitLab CE, Harbor, Vault e a observabilidade central. A entrada é a **APISIX + Coraza** (WAF OWASP CRS) num IP anunciado por BGP pelo Cilium. Ela valida o JWT do Keycloak **antes de qualquer serviço**, com JWKS, denylist e lotação no Redis 8 da entrada e decisão em cache por 60 s, e injeta os cabeçalhos `X-SME-*`. Entre serviços, mTLS do **Istio ambient**: o Django só confia nos cabeçalhos quando quem chama é a APISIX, e cuida só da autorização fina de domínio. Certificados pelo cert-manager (Let's Encrypt no domínio público, PKI do Vault no interno) e DNS pelo ExternalDNS.
4. **Frontend React + TypeScript + Vite.** É uma SPA modular por feature, servida por nginx atrás da APISIX, que substitui o React legado rota a rota. **Sem microfrontend.**
5. **Objetos no Ceph RGW (Rook), API S3.** Documentos oficiais, backups e imagens ficam no datacenter, com Object Lock, cifra no servidor e replicação para o sítio B (DR com RTO ≤ 4 h e RPO ≤ 5 min).
6. **Observabilidade como gate (ADR-020).** Agentes OpenTelemetry e Prometheus agent em cada cluster enviam a Prometheus, Loki, Tempo e Grafana no cluster `gestao`. Os números de legado × novo decidem cada corte e cada rollback.

**Metas:** 99,9% de disponibilidade anual e 99,95% nas janelas críticas. O p95 deve ficar abaixo de 300 ms na leitura e de 500 ms na escrita do diário, com overhead da entrada de até 15 ms no p95. Deploy diário sem indisponibilidade, nenhuma licença paga de software e nenhum custo de nuvem.

### Plano de migração (~12 meses)

| Fase | Meses | O que entrega |
|---|---|---|
| 0 — Estabilizar e observar | M1–M2 | Pool, índices, réplica, cache, APISIX + WAF, observabilidade no legado e baseline; clusters `gestao` e `nao-prod` |
| 1 — Fundação | M2–M3 | Cluster `prod` com Ceph e CloudNativePG, GitOps, Vault, Keycloak, RabbitMQ, CDC em shadow, feature flags, autenticação na APISIX, shell React |
| 2 — Diário | M4–M7 | Frequência e Notas na mesma coorte; piloto em agosto; 100% antes do fechamento do 3º bimestre |
| 3 — Matrícula | M6–M10 | `svc-matricula` com fila virtual; pré-matrícula de novembro já no novo |
| 4 — Documentos e Relatórios | M8–M10 | Emissão assíncrona antes do fim de ano; relatórios em réplica/CDC |
| Freeze + hypercare | M11–M12 | Nenhum corte; matrícula de início de ano no novo, com operação assistida |
| 5 — Pós-ano 1 | M13–M18 | Avaliação, Cadastro como fonte da verdade, legado somente leitura e depois desligado |

O cronograma supõe um time de **~8–10 pessoas** (1 squad de produto + 2 de plataforma/SRE). Ele depende do tamanho e da senioridade do time e da chegada do hardware, e está sujeito a alterações. Ao fim do ano 1, cerca de 70–80% do tráfego já está no novo.

**Critérios de go/no-go:** p95 do novo menor ou igual ao do legado e dentro da meta, taxa de 5xx abaixo de 0,5%, lag de CDC abaixo de 30 s, divergência zero na reconciliação e 2 semanas estáveis.
**Gatilhos de rollback:** 5xx acima de 1% por 5 minutos, p99 acima de 2× a baseline ou lag acima de 5 minutos.

## Entregáveis em PDF

Os PDFs ficam na raiz do repositório e têm o mesmo conteúdo dos capítulos em `docs/`, com capa, sumário e as figuras em página inteira.

| Arquivo | Conteúdo |
|---|---|
| [`SME-Proposta-de-Arquitetura-Completa.pdf`](SME-Proposta-de-Arquitetura-Completa.pdf) | Documento único com capa, sumário, todos os capítulos e cada figura no ponto em que é discutida |
| [`SME-Caderno-de-Diagramas.pdf`](SME-Caderno-de-Diagramas.pdf) | Os 12 diagramas em página inteira (paisagem), com título e descrição, para projetar ou imprimir |
| [`documentos/`](documentos/) | Cada capítulo (00 a 12) em PDF separado, com capa própria |

## Documentos (leitura recomendada)

Os capítulos estão em [`docs/`](docs/) e podem ser lidos direto no GitHub. Os diagramas Mermaid são renderizados na própria página.

| # | Documento | Conteúdo | Pergunta do case que responde |
|---|---|---|---|
| 00 | [Sumário executivo](docs/00-sumario-executivo.md) | Resumo da proposta, respostas diretas, decisões, custo e assunções | Visão geral |
| 01 | [Entendimento e diagnóstico](docs/01-entendimento-e-diagnostico.md) | Contexto, os 7 problemas, causas-raiz, mapa de calor dos módulos, riscos institucionais | Diagnóstico do problema |
| 02 | [Requisitos e restrições](docs/02-requisitos-e-restricoes.md) | Requisitos funcionais e não funcionais, restrições R1–R4, assunções, inventário de software e licenças | Restrições tecnológicas |
| 03 | [Proposta de solução](docs/03-proposta-de-solucao.md) | Princípios, visão em camadas, problema → mecanismo → ganho, Kubernetes e entrada on-prem, conformidade | Proposta de arquitetura |
| 04 | [Arquitetura de aplicação](docs/04-arquitetura-aplicacao.md) | Bounded contexts, serviços Django, APIs, eventos, outbox, dados por serviço, frontend React | Proposta de arquitetura |
| 05 | [Arquitetura de infraestrutura](docs/05-arquitetura-infraestrutura.md) | RKE2 + Rancher, clusters e pools de nós, Cilium, Rook-Ceph, APISIX, certificados e DNS, DR no sítio B, GitOps/IaC, deploy | Arquitetura e disponibilidade |
| 06 | [Integração com o legado e híbrido](docs/06-integracao-legado-hybrid.md) | Coexistência (ACL, CDC, reconciliação), strangler na APISIX, conectividade entre sítios, zero trust, LGPD | Integração com legado e on-premise |
| 07 | [Avaliação de microfrontend](docs/07-avaliacao-microfrontend.md) | Ganhos e riscos, matriz ponderada, decisão de não adotar, SPA React modular | "Avaliar microfrontend" |
| 08 | [Plano de migração](docs/08-plano-migracao-strangler.md) | ~12 meses no calendário letivo, premissa de time, go/no-go, rollback, pós-ano 1 | Migração incremental sem big bang |
| 09 | [Trade-offs e ADRs](docs/09-trade-offs-e-adrs.md) | Tabela de trade-offs e 22 registros de decisão | Trade-offs da solução |
| 10 | [Desempenho, disponibilidade e segurança](docs/10-nao-funcionais-performance-ha-seguranca.md) | SLOs, cenários de falha, orçamento de latência, segurança | Performance e alta disponibilidade |
| 11 | [Ganhos e estimativa de custos](docs/11-ganhos-e-estimativa-custos.md) | Antes → depois, licenças (R$ 0), hardware indicativo, pessoas, TCO | Ganhos e custo |
| 12 | [Observabilidade da migração](docs/12-observabilidade-migracao.md) | O que medir no legado e no novo, stack, baseline, painéis, critérios de go/no-go e rollback | Disponibilidade e migração segura |

## Diagramas

Os 12 diagramas foram feitos no Lucidchart e exportados em PNG para [`diagrams/`](diagrams/). Ordem sugerida para apresentação: 01 → 04 → 02 → 05 → 06 → 09 → 10 → 07 → 08. Os diagramas 03, 11 e 12 servem de apoio para perguntas.

### 01 — C4 Contexto
Pessoas, plataforma Django + React em Kubernetes (RKE2) no datacenter da SME, entrada APISIX + Coraza validando o JWT do Keycloak, sistemas externos e o legado coexistindo pelo Strangler Fig.

![C4 Contexto](diagrams/01-c4-contexto.png)

### 02 — C4 Containers
Pool edge com APISIX + Coraza e Redis 8 da entrada; Istio ambient (mTLS) na frente dos oito microsserviços Django, cada um com seu PostgreSQL (CloudNativePG); RabbitMQ, Debezium, Keycloak, Ceph RGW, o legado em VMs e o cluster `gestao`.

![C4 Containers](diagrams/02-c4-containers.png)

### 03 — C4 Componentes: Diário (React + Django)
Módulo `diario` da SPA React (oidc-client-ts, React Router, Dexie, TanStack Query) chamando Frequência e Notas. API e worker são implantações separadas, com fila RabbitMQ própria e idempotência no Redis.

![C4 Componentes do Diário](diagrams/03-c4-componentes-diario.png)

### 04 — Mapa de contextos (DDD)
Nove bounded contexts (identidade no Keycloak e oito microsserviços), relações upstream/downstream, eventos e camada anticorrupção com o legado.

![Mapa de contextos DDD](diagrams/04-mapa-de-contextos-ddd.png)

### 05 — Infraestrutura on-premise (Kubernetes)
Sítio A com os clusters `prod` (pools edge, app, dados e storage), `nao-prod` e `gestao` (Rancher, Argo CD, GitLab CE, Harbor, Vault e observabilidade central), legado em VMs e sítio B de DR. Certificados pelo cert-manager (Let's Encrypt no público, Vault PKI no interno, istio-csr no mTLS) e DNS pelo ExternalDNS.

![Infraestrutura on-premise](diagrams/05-infraestrutura-on-premise.png)

### 06 — Integração híbrida
Legado em VMs, caminhos de integração (traffic-split da APISIX, Debezium, consumidores anticorrupção, enlace com o sítio B) e a plataforma nova no cluster `prod`, com os controles de segurança de cada camada.

![Integração híbrida](diagrams/06-integracao-hibrida.png)

### 07 — Plano de migração (~12 meses)
Fases e critérios de avanço, da estabilização do legado à visão-alvo.

![Plano de migração](diagrams/07-plano-de-migracao.png)

### 08 — Observabilidade da migração
Fontes (entrada APISIX, navegador, Django, legado .NET, banco, filas/CDC, reconciliação) → agentes OTel e Prometheus agent em cada cluster → Prometheus, Loki, Tempo e Grafana no cluster `gestao`, com go/no-go e gatilhos de rollback.

![Observabilidade da migração](diagrams/08-observabilidade-da-migracao.png)

### 09 — Fluxo: autenticação na entrada
Login com PKCE no Keycloak, APISIX valida o JWT com JWKS em cache e consulta denylist e lotação no Redis 8 da entrada, injeta `X-SME-*`; 401/403 respondidos na entrada e o serviço confere o par mTLS do Istio.

![Fluxo de autenticação na entrada](diagrams/09-fluxo-autenticacao-entrada.png)

### 10 — Fluxo: lançamento de notas no pico
A APISIX autentica na entrada; `svc-notas` usa Redis para idempotência, transação curta, outbox e nova tentativa.

![Fluxo de lançamento de notas](diagrams/10-fluxo-lancamento-de-notas.png)

### 11 — Fluxo: sincronização com o legado
CDC com Debezium, camada anticorrupção, prevenção de loop, adapter reverso e reconciliação.

![Fluxo de sincronização com o legado](diagrams/11-fluxo-sincronizacao-legado.png)

### 12 — Fluxo: emissão de documento oficial
`202 Accepted` em `svc-documentos`, fila prioritária e assinatura PAdES; PDF no Ceph RGW com Object Lock; `svc-validacao` atende a consulta pública com proxy-cache na APISIX.

![Fluxo de emissão de documento oficial](diagrams/12-fluxo-emissao-documento.png)

## Decisões principais

O registro completo, com contexto, alternativas e consequências, está nos [22 ADRs](docs/09-trade-offs-e-adrs.md).

| Decisão | Por quê |
|---|---|
| Strangler Fig, não big bang | O sistema não pode parar em matrícula nem em fechamento de bimestre; cada corte é reversível por feature flag |
| Observabilidade como gate | Sem baseline do legado não há como provar que o novo é melhor; go/no-go e rollback por número |
| Microsserviços Django, sem monólito modular | Um subdomínio por serviço, com banco e escala próprios. O template, o GitOps e a observabilidade são os mesmos para todos, o que mantém o custo operacional ao alcance do time |
| React + Vite, SPA modular, **sem microfrontend** | O legado já é React, então time e componentes continuam. Microfrontend custaria mais do que entrega para um sistema deste porte e times pequenos |
| PostgreSQL + PgBouncer + particionamento por ano letivo | Ataca direto a causa das quedas de conexão e o crescimento dos dados, com o banco que o time já conhece |
| RabbitMQ + outbox + Debezium | Absorve picos e sincroniza com o legado sem dual-write; Kafka fica adiado com gatilho objetivo |
| 100% on-prem e 100% software gratuito | Decisão do cliente: cumpre as restrições de on-premise e software livre sem asterisco, e dado de aluno nunca sai do prédio. Em troca, a SME opera a plataforma |
| RKE2 + Rancher + Argo CD | Kubernetes endurecido, gestão multi-cluster aberta e GitOps; duas pessoas de plataforma dão conta |
| APISIX + Coraza na entrada, confiança por mTLS do Istio | Autenticação, WAF, rate limit e strangler num ponto só, antes dos serviços, tudo na edição aberta. O Django só decide a autorização fina |
| Terraform e HashiCorp Vault | Maturidade e conhecimento de mercado; BSL 1.1, gratuitos para uso interno. OpenTofu e OpenBao ficam como saída compatível se a licença mudar |
| Redis Open Source 8 | Padrão de mercado e compatível com django-redis e Celery; AGPLv3, sem obrigação no uso interno sem modificação. Valkey fica como saída |
| Ceph RGW (Rook) para objetos | API S3, Object Lock (WORM) e replicação para o sítio B, sem nuvem. É a peça de maior custo operacional |

**Custo em ordem de grandeza:** R$ 0 em licenças de software e R$ 0 de nuvem. O custo é hardware: ~40–48 servidores nos dois sítios, na ordem de R$ 3–6 milhões se tudo for comprado novo (R$ 0,6–1,2 milhão/ano amortizado em 5 anos, a cotar), mais datacenter e pessoas. Os detalhes e premissas estão em [11](docs/11-ganhos-e-estimativa-custos.md).

## Estrutura do repositório

```text
.
├── README.md                                   # este arquivo
├── Apresentacao_Arquiteto_Solucoes.pdf / .pptx # apresentação do perfil profissional
├── SME-Proposta-de-Arquitetura-Completa.pdf    # documento completo para o cliente
├── SME-Caderno-de-Diagramas.pdf                # os 12 diagramas em página inteira
├── documentos/                                 # um PDF por capítulo
├── docs/                                       # capítulos em Markdown
│   ├── 00-sumario-executivo.md
│   ├── 01-entendimento-e-diagnostico.md
│   ├── …                                       # capítulos 02 a 11
│   └── 12-observabilidade-migracao.md
└── diagrams/                                   # 12 diagramas exportados do Lucidchart (PNG)
```
