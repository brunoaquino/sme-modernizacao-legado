# Sumário executivo

Proposta de solução para o case "Modernização de Sistema Legado Monolítico" do material **Spassu — Apresentação SME: Arquiteto de Soluções**. Este pacote contém diagnóstico, arquitetura, trade-offs (ADRs), plano de migração incremental de ~12 meses, observabilidade da migração e ganhos esperados, além de 12 diagramas de arquitetura. Não há código: apenas proposta e desenho.

O sistema acadêmico da rede (matrículas, diário de frequência e notas, boletins, histórico, certificados, declarações e relatórios) é um monolito .NET 6 + React + PostgreSQL, on-premise, que cai nos picos do calendário letivo, perde conexão com o banco no lançamento simultâneo de notas, exige deploy completo para qualquer mudança e coloca em risco prazos legais de documentos e prestação de contas.

A proposta é **serviços e bancos no ambiente on-premise que a SME já opera, com uma borda AWS na frente e objetos (documentos oficiais, backups, assets) no Amazon S3** (visão alvo). A stack é majoritariamente de código aberto; **Terraform e HashiCorp Vault (BSL 1.1) e Redis (RSAL/SSPL ou AGPL, conforme a versão) são escolhas de mercado que tensionam a restrição de software livre** e têm fallback compatível (OpenTofu e OpenBao; Valkey). O on-prem existente não é redesenhado nem dimensionado aqui: o case diz só onde e como ele é usado (legado em VMs, bancos novos e serviços Django na plataforma Kubernetes que a infra já oferece e stack de observabilidade). A capacidade se ajusta pela medição da Fase 0.

1. **Estabilizar e observar em ~60 dias, sem reescrever (Fase 0, toda on-prem):** instrumentação OpenTelemetry do legado e baseline de volumetria e performance, PgBouncer, índices e réplica de leitura para relatórios, cache Redis, APISIX com WAF e rate limiting na frente do legado.
2. **Estrangular o monolito por domínio em ~12 meses:** oito microsserviços **Django**, um subdomínio por serviço (Cadastro, Matrícula, Frequência, Notas, Avaliação, Documentos, Validação pública, Relatórios), cada um com PostgreSQL, pipeline, imagem e escala próprios; integração por eventos (Transactional Outbox → RabbitMQ) e CDC (Debezium) com o legado; frontend **React + TypeScript + Vite** (SPA modular por feature, servido por S3 + CloudFront) substituindo o React legado rota a rota; GitOps, canário e rollback por feature flag. No ano 1 saem **Diário** (frequência e notas, no mesmo corte) **e Matrícula** (prioridade), Documentos (emissão e validação) e Relatórios; Avaliação, Cadastro e o desligamento do legado ficam para a Fase 5, no ano 2.

**O cronograma de ~12 meses é baseado num time de ~8–10 pessoas (1 squad + 2 de plataforma/SRE), depende do tamanho e da senioridade do time e está sujeito a alterações.** Com time menor, o ano 1 entrega Fases 0–2 e Documentos; se a Matrícula perder a janela de novembro, ela desliza um ciclo inteiro ([08](08-plano-migracao-strangler.md)).

**Observabilidade obrigatória do início ao fim:** legado, novo e borda são instrumentados desde a Fase 0 (OpenTelemetry → Prometheus, Loki, Tempo, Grafana; CloudWatch e X-Ray da borda no mesmo Grafana). Os números comparam legado × novo e decidem cada go/no-go e cada rollback ([12](12-observabilidade-migracao.md), ADR-020).

**Borda AWS (visão alvo, a partir da Fase 1):** toda requisição entra por **CloudFront + AWS WAF → Amazon API Gateway (HTTP API) → Lambda Authorizer → VPC Link → ALB interno**, e daí ao datacenter por **Direct Connect duplo** (VPN de backup). O Lambda Authorizer valida o JWT do Keycloak **antes do cluster**, com JWKS, denylist e cache em **ElastiCache for Redis** e decisão em cache por 60 s no API Gateway. Os serviços Django recebem uma asserção de identidade assinada e fazem **só a autorização fina de domínio**. O strangler roda nos **behaviors do CloudFront e nas rotas do API Gateway**, com coorte via Unleash.

**Restrições do PDF, com honestidade.** O banco transacional de alunos, os serviços Django, a identidade e a mensageria ficam on-premise. Isso **não cobre mais tudo**: há quatro tensões declaradas com R1 (on-premise) e R2 (somente software livre), todas sujeitas a DPA, parecer do DPO e parecer do jurídico, cada uma com fallback pronto:

| Tensão | R | O que muda | Fallback |
|---|---|---|---|
| Borda AWS (CloudFront, WAF, API Gateway, Lambda, ElastiCache): serviço proprietário, pago por uso; o TLS do usuário termina na AWS | R1, R2 | Dado de aluno **transita** pela nuvem | APISIX + Coraza + Keycloak on-prem, sem mudar os serviços (ADR-006, ADR-010) |
| **Amazon S3 `sa-east-1` com documentos oficiais e backups cifrados** | R1 | **Documentos de alunos (inclusive menores) e backups passam a ficar armazenados na AWS.** Deixa de valer “dado de aluno só on-prem”; vale “banco transacional on-prem” | Storage S3-compatível on-prem (Ceph via Rook); os clientes falam API S3 (ADR-013) |
| **Terraform e HashiCorp Vault** sob BSL 1.1 (não OSI) | R2 | Uso interno sem custo permitido; licença não é open source | OpenTofu e OpenBao, compatíveis (ADR-011) |
| **Redis** (RSAL/SSPL no 7.4; AGPL a partir do 8) | R2 | Licença mudou; AGPL tem copyleft de rede | Valkey (BSD), compatível por protocolo (ADR-012) |

**Microfrontend foi avaliado e rejeitado** com critérios objetivos e gatilhos para reavaliar.

**Metas:** 99,9% de disponibilidade anual e 99,95% nas janelas críticas; p95 < 300 ms em leitura e < 500 ms na escrita do diário; overhead da borda ≤ 40 ms no p95; deploy diário sem indisponibilidade; nenhuma licença paga de software (R$ 0; nuvem é consumo, não licença).

## Índice

| Arquivo | Conteúdo | Pergunta do PDF que responde |
|---|---|---|
| [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) | Contexto, os 7 problemas, causas-raiz, mapa de calor dos módulos, riscos institucionais | Diagnóstico do problema |
| [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md) | Requisitos funcionais e não funcionais, restrições R1–R4, assunções, inventário OSS e licenças | Restrições tecnológicas |
| [03-proposta-de-solucao.md](03-proposta-de-solucao.md) | Princípios, visão em camadas, problema → mecanismo → ganho, borda AWS e compliance | Proposta de arquitetura |
| [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) | Bounded contexts, serviços Django, APIs, eventos, outbox, dados por serviço, frontend React | Proposta de arquitetura |
| [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) | Uso do on-prem existente (sem redesenhá-lo), borda AWS, DR, GitOps/IaC, estratégias de deploy | Proposta de arquitetura, disponibilidade |
| [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) | Coexistência com o legado (ACL, CDC, reconciliação), strangler pela borda, Direct Connect + VPN, zero trust, LGPD | Integração legado e híbrido |
| [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md) | Ganhos e riscos de microfrontend, matriz ponderada, decisão de não adotar, SPA React modular | Restrição "avaliar microfrontend" |
| [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) | Plano de ~12 meses no calendário letivo, premissa de time, prioridade Diário e Matrícula, go/no-go, rollback, pós-ano 1 | Plano de migração incremental sem big bang |
| [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md) | Tabela de trade-offs e 20 ADRs (011: Terraform e Vault; 012: Redis; 013: Amazon S3; 017–019: borda AWS; 020: observabilidade como gate) | Trade-offs da solução |
| [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) | SLOs, cenários de falha, orçamento de latência da borda, performance, observabilidade como requisito, segurança | Performance e disponibilidade |
| [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) | Ganhos antes → depois, custo da borda AWS, HTTP API vs REST, cenários de DR, TCO (ordens de grandeza) | Ganhos: performance, disponibilidade, custo, operação |
| [12-observabilidade-migracao.md](12-observabilidade-migracao.md) | O que medir no legado e no novo, stack, baseline, painéis, critérios de go/no-go e rollback | Disponibilidade, migração sem big bang |
| [Galeria de diagramas](../README.md#diagramas) | Os 12 diagramas finais (C4, DDD, infraestrutura, integração, migração, observabilidade e fluxos) | — |

## Decisões que sustentam a proposta

| Decisão | Por quê, em uma linha |
|---|---|
| Strangler Fig, não big bang | O sistema não pode parar em matrícula nem em fechamento de bimestre; cada corte é reversível por flag. |
| Observabilidade como gate (ADR-020) | Sem baseline do legado não há como provar que o novo é melhor; go/no-go e rollback por número, não por opinião. |
| Microsserviços Django prontos para escalar | Um subdomínio por serviço, com banco e HPA próprios (Frequência, Notas, Matrícula escalam à parte). O custo operacional cabe no time porque o template, o GitOps, a observabilidade e o contrato de API são os mesmos. Não é monólito modular e não são dezenas de nanosserviços. |
| React + Vite, SPA modular, sem microfrontend | O legado já é React: o time e os componentes continuam; MFE custaria mais do que entrega neste contexto. |
| On-prem existente, sem redesenho | A proposta usa o que a SME já opera; capacidade se ajusta pela medição, não por estimativa de hardware. |
| PostgreSQL + PgBouncer + particionamento | Ataca direto a causa das quedas de conexão e o crescimento de dados, mantendo o banco que o time já conhece. |
| RabbitMQ + outbox + Debezium | Desacopla picos e sincroniza com o legado sem dual-write; Kafka adiado com gatilho objetivo. |
| Serviços e banco on-prem + borda AWS | A borda filtra e autentica antes do datacenter, com fallback APISIX + Keycloak on-prem se a governança exigir 100% on-prem e OSS (ADR-006). |
| Terraform e HashiCorp Vault | Maturidade, ecossistema e conhecimento do time; segredo dinâmico e PKI do mTLS. BSL tensiona R2; fallback OpenTofu e OpenBao (ADR-011). |
| Redis | Padrão de mercado e compatível com django-redis e Celery; ElastiCache gerenciado na borda. Licença tensiona R2; fallback Valkey (ADR-012). |
| Amazon S3 para objeto | Durabilidade, Object Lock (WORM) e nenhum storage distribuído para operar; documentos e backups ficam na AWS (LGPD, DPO); fallback S3-compatível on-prem (ADR-013). |
| CloudFront + WAF + API Gateway HTTP API + Lambda Authorizer | Autenticação antes do cluster, cache de decisão de 60 s, HTTP API ~1/3 do preço do REST (ADR-017). |
| Autenticação fora dos serviços | Um ponto para validar e revogar token; o Django só decide a autorização fina de domínio (ADR-019). |

## Custo em ordem de grandeza

Licenças pagas: **R$ 0** (Terraform, Vault e Redis Community são usados sem taxa). O on-prem é o existente: não há compra de hardware no escopo deste case, e o custo incremental de capacidade fica a levantar com a infra a partir da medição da Fase 0. Borda AWS da visão alvo: **US$ 2,7–6,7 mil/mês** (sem o circuito do Direct Connect); S3 de documentos, backups e assets: **US$ 0,4–1,1 mil/mês**; HTTP API economiza US$ 530–1.325/mês frente ao REST. Caminho recomendado (borda + S3 + DR pilot light): **R$ 0,23–0,58 mi em 12 meses** e **R$ 0,68–1,74 mi em 36 meses**; borda + S3 + warm standby: R$ 0,35–0,82 mi em 12 meses; fallback 100% on-prem e OSS: R$ 0 de nuvem (com capacidade de storage a levantar). Faixas a validar na AWS Pricing Calculator — ver [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).

## Assunções principais

Números de escala são assunções a confirmar com a instituição: ~1.500 escolas, ~800 mil alunos, ~40 mil servidores, pico de 25–40 mil usuários simultâneos, time de ~8–10 pessoas de engenharia. O detalhamento está em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md).
