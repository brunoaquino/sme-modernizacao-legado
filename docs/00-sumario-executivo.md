# Sumário executivo

Proposta de solução para o case "Modernização de Sistema Legado Monolítico" do material **Spassu — Apresentação SME: Arquiteto de Soluções**. Este pacote contém diagnóstico, arquitetura, trade-offs (ADRs), plano de migração incremental de ~12 meses, observabilidade da migração e ganhos esperados, além de 12 diagramas de arquitetura. Não há código: apenas proposta e desenho.

O sistema acadêmico da rede (matrículas, diário de frequência e notas, boletins, histórico, certificados, declarações e relatórios) é um monolito .NET 6 + React + PostgreSQL, on-premise, que cai nos picos do calendário letivo, perde conexão com o banco no lançamento simultâneo de notas, exige deploy completo para qualquer mudança e coloca em risco prazos legais de documentos e prestação de contas.

A proposta é **100% on-premise, nos datacenters da SME, e 100% com software de código aberto, gratuito e sem licença paga**. Não há nuvem pública em nenhuma camada. A plataforma é **Kubernetes próprio**: distribuição **RKE2**, clusters controlados pelo **Rancher**, entrega por **Argo CD**. A entrada é o **Apache APISIX** com WAF **Coraza**, que autentica o usuário antes de qualquer serviço. As restrições R1 (on-premise) e R2 (software livre) são cumpridas **na leitura estrita, sem tensão pendente**.

1. **Estabilizar, observar e montar a plataforma em ~60 dias (Fase 0):** instrumentação OpenTelemetry do legado e baseline de volumetria e performance, PgBouncer, índices e réplica de leitura para relatórios, cache Redis, APISIX com WAF e rate limiting na frente do legado. Em paralelo, os clusters RKE2 + Rancher, o Ceph e o GitOps sobem no hardware da SME (compra iniciada antes de T0).
2. **Estrangular o monolito por domínio em ~12 meses:** oito microsserviços **Django**, um subdomínio por serviço (Cadastro, Matrícula, Frequência, Notas, Avaliação, Documentos, Validação pública, Relatórios), cada um com PostgreSQL (CloudNativePG), pipeline, imagem e escala próprios; integração por eventos (Transactional Outbox → RabbitMQ) e CDC (Debezium) com o legado; frontend **React + TypeScript + Vite** (SPA modular por feature, servido por nginx atrás do APISIX) substituindo o React legado rota a rota; GitOps, canário e rollback por feature flag. No ano 1 saem **Diário** (frequência e notas, no mesmo corte) **e Matrícula** (prioridade), Documentos (emissão e validação) e Relatórios; Avaliação, Cadastro e o desligamento do legado ficam para a Fase 5, no ano 2.

**O cronograma de ~12 meses é baseado num time de ~8–10 pessoas (1 squad + 2 de plataforma/SRE), depende do tamanho e da senioridade do time, da chegada do hardware, e está sujeito a alterações.** Com time menor, o ano 1 entrega Fases 0–2 e Documentos; se a Matrícula perder a janela de novembro, ela desliza um ciclo inteiro ([08](08-plano-migracao-strangler.md)).

**Observabilidade obrigatória do início ao fim:** legado, novo, entrada e plataforma são instrumentados desde a Fase 0 (OpenTelemetry → Prometheus, Loki, Tempo, Grafana). Os números comparam legado × novo e decidem cada go/no-go e cada rollback ([12](12-observabilidade-migracao.md), ADR-020).

## Respostas diretas

| Pergunta | Resposta |
|---|---|
| Que ferramenta controla o Kubernetes? | **Rancher** (Apache-2.0) sobre **RKE2** (Apache-2.0). O Rancher cria, atualiza e dá acesso a todos os clusters (`gestao`, `prod`, `nao-prod`, `dr`) num console só, com login pelo Keycloak. O Argo CD entrega as aplicações por GitOps. É o mesmo código do Rancher Prime, sem pagar (ADR-021) |
| Qual API gateway? | **Apache APISIX** (Apache-2.0) com **Coraza + OWASP CRS** como WAF. Ele faz TLS, WAF, rate limit, autenticação do JWT do Keycloak, roteamento do strangler por rota e por escola, canário e circuit breaker, tudo na edição aberta (ADR-010, ADR-017) |
| Tudo é open source? | Tudo é **gratuito**, sem licença paga, e quase tudo é OSI. **Redis Open Source 8** (última versão) sob **AGPLv3**: open source, sem obrigação no uso interno sem modificação. **Terraform** e **Vault** são *source available* (BSL 1.1): não OSI, mas gratuitos para uso interno — a restrição só vale para quem os oferece concorrendo com a HashiCorp/IBM. Amazon S3 → **Ceph RGW**, borda AWS → **APISIX + Coraza**, Linkerd → **Istio ambient**. Inventário em [02](02-requisitos-e-restricoes.md) |
| E o DR sem nuvem? | Segundo datacenter da SME (sítio B): réplica do PostgreSQL, replicação do objeto, mesmos charts. RTO ≤ 4 h, RPO ≤ 5 min (ADR-015) |
| Qual o custo? | R$ 0 de licença e de nuvem. O custo é hardware (~40–48 servidores nos dois sítios, ordem de R$ 3–6 mi se tudo for novo, a cotar), datacenter e pessoas ([11](11-ganhos-e-estimativa-custos.md)) |

**Microfrontend foi avaliado e rejeitado** com critérios objetivos e gatilhos para reavaliar.

**Metas:** 99,9% de disponibilidade anual e 99,95% nas janelas críticas; p95 < 300 ms em leitura e < 500 ms na escrita do diário; overhead da entrada ≤ 15 ms no p95; deploy diário sem indisponibilidade; R$ 0 de licença de software e de nuvem.

## Índice

| Arquivo | Conteúdo | Pergunta do PDF que responde |
|---|---|---|
| [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) | Contexto, os 7 problemas, causas-raiz, mapa de calor dos módulos, riscos institucionais | Diagnóstico do problema |
| [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md) | Requisitos funcionais e não funcionais, restrições R1–R4, assunções, inventário OSS e licenças | Restrições tecnológicas |
| [03-proposta-de-solucao.md](03-proposta-de-solucao.md) | Princípios, visão em camadas, problema → mecanismo → ganho, Kubernetes e entrada on-prem, conformidade | Proposta de arquitetura |
| [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) | Bounded contexts, serviços Django, APIs, eventos, outbox, dados por serviço, frontend React | Proposta de arquitetura |
| [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) | RKE2 + Rancher, clusters e pools de nós, Cilium, Rook-Ceph, APISIX, dados, DR no sítio B, GitOps/IaC, deploy | Proposta de arquitetura, disponibilidade |
| [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) | Coexistência com o legado (ACL, CDC, reconciliação), strangler no APISIX, conectividade entre sítios, zero trust, LGPD | Integração com o legado |
| [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md) | Ganhos e riscos de microfrontend, matriz ponderada, decisão de não adotar, SPA React modular | Restrição "avaliar microfrontend" |
| [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) | Plano de ~12 meses no calendário letivo, premissa de time e de hardware, prioridade Diário e Matrícula, go/no-go, rollback, pós-ano 1 | Plano de migração incremental sem big bang |
| [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md) | Tabela de trade-offs e 22 ADRs (006: 100% on-prem e open source; 010/017: APISIX; 011: Terraform e Vault; 012: Redis; 013: Ceph; 014: Istio; 015: DR no sítio B; 021: Rancher + RKE2; 022: Cilium) | Trade-offs da solução |
| [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) | SLOs, cenários de falha, orçamento de latência da entrada, performance, observabilidade como requisito, segurança | Performance e disponibilidade |
| [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) | Ganhos antes → depois, licenças (R$ 0), hardware indicativo, pessoas, TCO (ordens de grandeza) | Ganhos: performance, disponibilidade, custo, operação |
| [12-observabilidade-migracao.md](12-observabilidade-migracao.md) | O que medir no legado, no novo e na plataforma, stack, baseline, painéis, critérios de go/no-go e rollback | Disponibilidade, migração sem big bang |
| [Galeria de diagramas](../README.md#diagramas) | Os 12 diagramas (C4, DDD, infraestrutura, integração, migração, observabilidade e fluxos) | — |

## Decisões que sustentam a proposta

| Decisão | Por quê, em uma linha |
|---|---|
| Strangler Fig, não big bang | O sistema não pode parar em matrícula nem em fechamento de bimestre; cada corte é reversível por flag. |
| Observabilidade como gate (ADR-020) | Sem baseline do legado não há como provar que o novo é melhor; go/no-go e rollback por número, não por opinião. |
| Microsserviços Django prontos para escalar | Um subdomínio por serviço, com banco e HPA próprios (Frequência, Notas, Matrícula escalam à parte). O custo operacional cabe no time porque o template, o GitOps, a observabilidade e o contrato de API são os mesmos. |
| React + Vite, SPA modular, sem microfrontend | O legado já é React: o time e os componentes continuam; MFE custaria mais do que entrega neste contexto. |
| 100% on-prem e 100% open source (ADR-006) | Decisão do cliente; cumpre R1 e R2 sem asterisco; dado de aluno nunca sai do prédio. Em troca, a SME opera a plataforma. |
| RKE2 + Rancher + Argo CD (ADR-007, ADR-021) | Kubernetes endurecido, gestão multi-cluster aberta, GitOps; duas pessoas de plataforma dão conta. |
| APISIX + Coraza na entrada (ADR-010, ADR-017) | Autenticação, WAF, rate limit e strangler num ponto só, antes dos serviços; tudo na edição aberta. |
| Autenticação fora dos serviços, confiança por mTLS (ADR-019) | Um ponto para validar e revogar token; o Django só decide a autorização fina de domínio. |
| PostgreSQL com CloudNativePG + PgBouncer + particionamento | Ataca direto a causa das quedas de conexão e o crescimento de dados; failover automático e réplica no sítio B. |
| RabbitMQ + outbox + Debezium | Desacopla picos e sincroniza com o legado sem dual-write; Kafka adiado com gatilho objetivo. |
| Ceph RGW (API S3) para objeto (ADR-013) | Documento oficial imutável (Object Lock), backup replicado para o sítio B, sem nuvem. É a peça de maior custo operacional. |
| Terraform, Vault, Redis 8, Istio ambient | Ferramentas que o mercado conhece, gratuitas para o uso da SME: Terraform e Vault sob BSL (uso interno livre), Redis 8 sob AGPLv3. Istio substitui o Linkerd, cujo artefato estável é pago. OpenTofu, OpenBao e Valkey ficam como saída compatível se alguma licença mudar. |

## Custo em ordem de grandeza

Licenças pagas: **R$ 0**. Nuvem: **R$ 0**. Hardware indicativo para os dois sítios: **~40–48 servidores**, na ordem de **R$ 3–6 milhões** se tudo for comprado novo (amortizado em 5 anos, R$ 0,6–1,2 mi/ano) **[Assunção: a cotar]**. Reaproveitar servidores existentes, rodar control planes em VMs e comprar o sítio B só na Fase 3–4 reduzem e escalonam o valor. Energia, espaço, enlace entre sítios e link ficam a fechar com a infra; suporte comercial do mesmo software aberto é opcional. Ver [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).

## Assunções principais

Números de escala são assunções a confirmar com a instituição: ~1.500 escolas, ~800 mil alunos, ~40 mil servidores, pico de 25–40 mil usuários simultâneos, time de ~8–10 pessoas de engenharia. A SME tem (ou terá) um segundo datacenter para DR e fornece o hardware da plataforma até o fim da Fase 0. O detalhamento está em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md).
