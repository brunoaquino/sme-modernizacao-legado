# Plataforma Acadêmica SME — Modernização de Sistema Legado

Proposta de arquitetura e plano de modernização para o case **"Modernização de Sistema Legado Monolítico"**, parte do processo seletivo para **Arquiteto de Soluções** (Spassu, cliente SME). O repositório reúne o diagnóstico, a arquitetura-alvo, os trade-offs com 20 ADRs, o plano de migração incremental de ~12 meses, a estratégia de observabilidade, os ganhos e custos estimados e 12 diagramas de arquitetura.

> Não há código de aplicação aqui. O entregável é documentação, decisões e desenho arquitetural. O único código é o gerador dos PDFs, em [`tools/pdf/`](tools/pdf/).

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
- [Como gerar os PDFs](#como-gerar-os-pdfs)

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
| A instituição está migrando a stack para **Python Django** | Oito microsserviços Django 5.2 + DRF, um por subdomínio ([04](case-pratico/04-arquitetura-aplicacao.md)) |
| **Avaliar ganhos e riscos de microfrontend** | Avaliado com matriz ponderada e **rejeitado** para este contexto, com gatilhos para reavaliar ([07](case-pratico/07-avaliacao-microfrontend.md)) |
| On-premise e software livre | Serviços e bancos ficam on-prem. As tensões com nuvem e licenças estão declaradas, cada uma com fallback ([02](case-pratico/02-requisitos-e-restricoes.md), [09](case-pratico/09-trade-offs-e-adrs.md)) |
| Migração sem big bang | Strangler Fig por domínio, com go/no-go e rollback medidos ([08](case-pratico/08-plano-migracao-strangler.md)) |

O enunciado original está em [`Material para apresentação do Arquiteto de soluções.pdf`](<Material para apresentação do Arquiteto de soluções.pdf>).

## A proposta em uma página

**Estabilizar primeiro, depois estrangular o monolito por domínio, com uma borda AWS na frente e observabilidade decidindo cada passo.**

1. **Fase 0 — estabilizar e observar (~60 dias, sem reescrever).** O legado recebe instrumentação OpenTelemetry e uma baseline de volumetria e performance, além de PgBouncer, índices, réplica de leitura para relatórios, cache Redis e APISIX com WAF e rate limiting na frente.
2. **Microsserviços Django por subdomínio.** São oito serviços: Cadastro, Matrícula, Frequência, Notas, Avaliação, Documentos, Validação pública e Relatórios. Cada um tem PostgreSQL, pipeline, imagem e escala próprios (HPA na API, KEDA nos workers). A integração usa Transactional Outbox → RabbitMQ, e o sincronismo com o legado usa CDC (Debezium) com camada anticorrupção e reconciliação diária.
3. **Borda AWS.** O caminho é CloudFront + AWS WAF → API Gateway (HTTP API) → Lambda Authorizer → VPC Link → ALB → Direct Connect duplo até o datacenter, com VPN de backup. O token é validado **antes de entrar no cluster**, com JWKS e denylist em ElastiCache for Redis e decisão em cache por 60 s. Os serviços recebem uma asserção de identidade assinada e cuidam só da autorização fina de domínio.
4. **Frontend React + TypeScript + Vite.** É uma SPA modular por feature, servida por S3 + CloudFront, que substitui o React legado rota a rota. **Sem microfrontend.**
5. **Objetos no Amazon S3 `sa-east-1`.** Documentos oficiais, backups e assets ficam com Object Lock, SSE-KMS e acesso privado.
6. **Observabilidade como gate (ADR-020).** O pipeline é OTel → Prometheus, Loki, Tempo e Grafana, junto com CloudWatch e X-Ray da borda. Os números de legado × novo decidem cada corte e cada rollback.

**Metas:** 99,9% de disponibilidade anual e 99,95% nas janelas críticas. O p95 deve ficar abaixo de 300 ms na leitura e de 500 ms na escrita do diário, com overhead da borda de até 40 ms no p95. Deploy diário sem indisponibilidade e nenhuma licença paga de software.

### Plano de migração (~12 meses)

| Fase | Meses | O que entrega |
|---|---|---|
| 0 — Estabilizar e observar | M1–M2 | Pool, índices, réplica, cache, APISIX + WAF, observabilidade no legado e baseline |
| 1 — Fundação | M2–M3 | CI/CD e GitOps, Keycloak, mensageria, CDC em shadow, feature flags, borda em pass-through, shell React |
| 2 — Diário | M4–M7 | Frequência e Notas na mesma coorte; piloto em agosto; 100% antes do fechamento do 3º bimestre |
| 3 — Matrícula | M6–M10 | `svc-matricula` com fila virtual; pré-matrícula de novembro já no novo |
| 4 — Documentos e Relatórios | M8–M10 | Emissão assíncrona antes do fim de ano; relatórios em réplica/CDC |
| Freeze + hypercare | M11–M12 | Nenhum corte; matrícula de início de ano no novo, com operação assistida |
| 5 — Pós-ano 1 | M13–M18 | Avaliação, Cadastro como fonte da verdade, legado somente leitura e depois desligado |

O cronograma supõe um time de **~8–10 pessoas** (1 squad de produto + 2 de plataforma/SRE). Ele depende do tamanho e da senioridade do time e está sujeito a alterações. Ao fim do ano 1, cerca de 70–80% do tráfego já está no novo.

**Critérios de go/no-go:** p95 do novo menor ou igual ao do legado e dentro da meta, taxa de 5xx abaixo de 0,5%, lag de CDC abaixo de 30 s, divergência zero na reconciliação e 2 semanas estáveis.
**Gatilhos de rollback:** 5xx acima de 1% por 5 minutos, p99 acima de 2× a baseline ou lag acima de 5 minutos.

## Entregáveis em PDF

Os PDFs ficam em [`case-pratico/entregaveis/`](case-pratico/entregaveis/) e são gerados a partir dos `.md` deste repositório.

| Arquivo | Conteúdo |
|---|---|
| [`SME-Proposta-de-Arquitetura-Completa.pdf`](case-pratico/entregaveis/SME-Proposta-de-Arquitetura-Completa.pdf) | Documento único com capa, sumário, todos os capítulos com as figuras no ponto em que são discutidas e o caderno de diagramas como anexo |
| [`SME-Caderno-de-Diagramas.pdf`](case-pratico/entregaveis/SME-Caderno-de-Diagramas.pdf) | Os 12 diagramas em página inteira (paisagem), com título e descrição, para projetar ou imprimir |
| [`documentos/`](case-pratico/entregaveis/documentos/) | Cada capítulo (00 a 12) em PDF separado, com capa própria |

## Documentos (leitura recomendada)

Os capítulos estão em [`case-pratico/`](case-pratico/) e podem ser lidos direto no GitHub. Os diagramas Mermaid são renderizados na própria página.

| # | Documento | Conteúdo | Pergunta do case que responde |
|---|---|---|---|
| 00 | [Sumário executivo](case-pratico/00-sumario-executivo.md) | Resumo da proposta, tensões declaradas, decisões, custo e assunções | Visão geral |
| 01 | [Entendimento e diagnóstico](case-pratico/01-entendimento-e-diagnostico.md) | Contexto, os 7 problemas, causas-raiz, mapa de calor dos módulos, riscos institucionais | Diagnóstico do problema |
| 02 | [Requisitos e restrições](case-pratico/02-requisitos-e-restricoes.md) | Requisitos funcionais e não funcionais, restrições R1–R4, assunções, inventário de licenças | Restrições tecnológicas |
| 03 | [Proposta de solução](case-pratico/03-proposta-de-solucao.md) | Princípios, visão em camadas, problema → mecanismo → ganho, borda AWS e compliance | Proposta de arquitetura |
| 04 | [Arquitetura de aplicação](case-pratico/04-arquitetura-aplicacao.md) | Bounded contexts, serviços Django, APIs, eventos, outbox, dados por serviço, frontend React | Proposta de arquitetura |
| 05 | [Arquitetura de infraestrutura](case-pratico/05-arquitetura-infraestrutura.md) | Uso do on-prem existente, borda AWS, DR, GitOps/IaC, estratégias de deploy | Arquitetura e disponibilidade |
| 06 | [Integração com o legado e híbrido](case-pratico/06-integracao-legado-hybrid.md) | Coexistência (ACL, CDC, reconciliação), strangler pela borda, Direct Connect + VPN, zero trust, LGPD | Integração com legado e on-premise |
| 07 | [Avaliação de microfrontend](case-pratico/07-avaliacao-microfrontend.md) | Ganhos e riscos, matriz ponderada, decisão de não adotar, SPA React modular | "Avaliar microfrontend" |
| 08 | [Plano de migração](case-pratico/08-plano-migracao-strangler.md) | ~12 meses no calendário letivo, premissa de time, go/no-go, rollback, pós-ano 1 | Migração incremental sem big bang |
| 09 | [Trade-offs e ADRs](case-pratico/09-trade-offs-e-adrs.md) | Tabela de trade-offs e 20 registros de decisão | Trade-offs da solução |
| 10 | [Desempenho, disponibilidade e segurança](case-pratico/10-nao-funcionais-performance-ha-seguranca.md) | SLOs, cenários de falha, orçamento de latência, segurança | Performance e alta disponibilidade |
| 11 | [Ganhos e estimativa de custos](case-pratico/11-ganhos-e-estimativa-custos.md) | Antes → depois, custo da borda AWS, HTTP API × REST, cenários de DR, TCO | Ganhos e custo |
| 12 | [Observabilidade da migração](case-pratico/12-observabilidade-migracao.md) | O que medir no legado e no novo, stack, baseline, painéis, critérios de go/no-go e rollback | Disponibilidade e migração segura |

## Diagramas

Os 12 diagramas foram feitos no Lucidchart e exportados em PNG para [`case-pratico/diagrams/`](case-pratico/diagrams/). Ordem sugerida para apresentação: 01 → 04 → 02 → 05 → 06 → 09 → 10 → 07 → 08. Os diagramas 03, 11 e 12 servem de apoio para perguntas.

### 01 — C4 Contexto
Pessoas, sistema Django + React, borda AWS, banco transacional on-premise, objetos no S3 e as tensões com as restrições do edital.

![C4 Contexto](case-pratico/diagrams/01-c4-contexto.png)

### 02 — C4 Containers
Borda AWS com ElastiCache for Redis e Amazon S3 `sa-east-1`. No datacenter ficam os oito microsserviços Django com banco próprio, RabbitMQ, Keycloak, OTel Collector, o legado e os workers Celery de cada serviço.

![C4 Containers](case-pratico/diagrams/02-c4-containers.png)

### 03 — C4 Componentes: Diário (React + Django)
Módulo `diario` da SPA React (oidc-client-ts, React Router, Dexie, TanStack Query) chamando Frequência e Notas. API e worker são implantações separadas, com fila RabbitMQ própria e idempotência no Redis.

![C4 Componentes do Diário](case-pratico/diagrams/03-c4-componentes-diario.png)

### 04 — Mapa de contextos (DDD)
Nove bounded contexts (identidade no Keycloak e oito microsserviços), relações upstream/downstream, eventos e camada anticorrupção com o legado.

![Mapa de contextos DDD](case-pratico/diagrams/04-mapa-de-contextos-ddd.png)

### 05 — Infraestrutura AWS (borda + on-premise existente)
Borda Multi-AZ com ElastiCache for Redis e S3 `sa-east-1` com buckets privados, Object Lock, SSE-KMS e endpoint VPC. A ligação com o datacenter existente usa Direct Connect + VPN.

![Infraestrutura AWS](case-pratico/diagrams/05-infraestrutura-aws.png)

### 06 — Integração híbrida
Direct Connect com VPN de contingência, JWKS do Keycloak para o Authorizer, acesso privado ao S3, Vault para aplicação e PKI e AWS Secrets Manager para a borda.

![Integração híbrida](case-pratico/diagrams/06-integracao-hibrida.png)

### 07 — Plano de migração (~12 meses)
Fases e critérios de avanço, da estabilização do legado à visão-alvo.

![Plano de migração](case-pratico/diagrams/07-plano-de-migracao.png)

### 08 — Observabilidade da migração
Fontes (borda, navegador, Django, legado .NET, banco, filas/CDC, reconciliação) → OTel Collector e CloudWatch/X-Ray → Prometheus, Loki, Tempo → Grafana, com go/no-go e gatilhos de rollback.

![Observabilidade da migração](case-pratico/diagrams/08-observabilidade-da-migracao.png)

### 09 — Fluxo: autenticação na borda AWS
Login com PKCE no Keycloak, decisão em cache no API Gateway, Lambda Authorizer com ElastiCache for Redis, 401/403 respondidos na borda e asserção verificada no serviço.

![Fluxo de autenticação na borda](case-pratico/diagrams/09-fluxo-autenticacao-borda.png)

### 10 — Fluxo: lançamento de notas no pico
A borda autentica; `svc-notas` usa Redis para idempotência, transação curta, outbox e nova tentativa.

![Fluxo de lançamento de notas](case-pratico/diagrams/10-fluxo-lancamento-de-notas.png)

### 11 — Fluxo: sincronização com o legado
CDC com Debezium, camada anticorrupção, prevenção de loop, adapter reverso e reconciliação.

![Fluxo de sincronização com o legado](case-pratico/diagrams/11-fluxo-sincronizacao-legado.png)

### 12 — Fluxo: emissão de documento oficial
`202 Accepted` em `svc-documentos`, fila prioritária e assinatura PAdES; S3 com Object Lock; `svc-validacao` atende a consulta pública com cache no CloudFront.

![Fluxo de emissão de documento oficial](case-pratico/diagrams/12-fluxo-emissao-documento.png)

## Decisões principais

O registro completo, com contexto, alternativas e consequências, está nos [20 ADRs](case-pratico/09-trade-offs-e-adrs.md).

| Decisão | Por quê |
|---|---|
| Strangler Fig, não big bang | O sistema não pode parar em matrícula nem em fechamento de bimestre; cada corte é reversível por feature flag |
| Observabilidade como gate | Sem baseline do legado não há como provar que o novo é melhor; go/no-go e rollback por número |
| Microsserviços Django, sem monólito modular | Um subdomínio por serviço, com banco e escala próprios. O template, o GitOps e a observabilidade são os mesmos para todos, o que mantém o custo operacional ao alcance do time |
| React + Vite, SPA modular, **sem microfrontend** | O legado já é React, então time e componentes continuam. Microfrontend custaria mais do que entrega para um sistema deste porte e times pequenos |
| PostgreSQL + PgBouncer + particionamento por ano letivo | Ataca direto a causa das quedas de conexão e o crescimento dos dados, com o banco que o time já conhece |
| RabbitMQ + outbox + Debezium | Absorve picos e sincroniza com o legado sem dual-write; Kafka fica adiado com gatilho objetivo |
| Borda AWS com autenticação no gateway | Filtra e autentica antes do datacenter; HTTP API custa ~1/3 do REST. Há fallback APISIX + Keycloak on-prem se a governança exigir 100% on-prem |
| Terraform e HashiCorp Vault | Maturidade e conhecimento de mercado. A licença BSL tensiona a restrição de software livre; o fallback é OpenTofu e OpenBao |
| Redis | Padrão de mercado e compatível com django-redis e Celery. O fallback de licença é Valkey |
| Amazon S3 para objetos | Durabilidade, Object Lock (WORM) e nenhum storage distribuído para operar. O fallback é storage S3-compatível on-prem |

**Custo em ordem de grandeza:** R$ 0 em licenças de software. A borda AWS fica em US$ 2,7–6,7 mil/mês e o S3 em US$ 0,4–1,1 mil/mês. O caminho recomendado (borda + S3 + DR pilot light) custa R$ 0,23–0,58 milhão em 12 meses. Os detalhes e premissas estão em [11](case-pratico/11-ganhos-e-estimativa-custos.md).

## Estrutura do repositório

```text
.
├── README.md                                   # este arquivo
├── Material para apresentação do Arquiteto de soluções.pdf   # enunciado do desafio
├── Apresentacao_Arquiteto_Solucoes.pdf / .pptx # apresentação do perfil profissional
├── case-pratico/
│   ├── 00-sumario-executivo.md
│   ├── 01-entendimento-e-diagnostico.md
│   ├── …                                       # capítulos 02 a 11
│   ├── 12-observabilidade-migracao.md
│   ├── diagrams/                               # 12 diagramas exportados do Lucidchart (PNG)
│   └── entregaveis/                            # PDFs gerados
│       ├── SME-Proposta-de-Arquitetura-Completa.pdf
│       ├── SME-Caderno-de-Diagramas.pdf
│       └── documentos/                         # um PDF por capítulo
└── tools/
    └── pdf/                                    # gerador dos PDFs (build.py + style.css)
```

## Como gerar os PDFs

Os PDFs são gerados a partir dos `.md` e dos PNGs. Depois de editar qualquer capítulo, rode o gerador de novo.

Pré-requisitos:

- Python 3.10+
- [pandoc](https://pandoc.org/) (`brew install pandoc`)
- [mermaid-cli](https://github.com/mermaid-js/mermaid-cli) (`npm install -g @mermaid-js/mermaid-cli`)
- Google Chrome ou Chromium. Em caminho diferente do padrão do macOS, defina `CHROME_PATH`

```bash
python3 tools/pdf/build.py
```

O script converte o Markdown em HTML com pandoc, renderiza os blocos Mermaid em imagem e imprime em A4 com o Chrome headless. As páginas de figura saem em paisagem. A pasta `case-pratico/entregaveis/` é recriada a cada execução.
