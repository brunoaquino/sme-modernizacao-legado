# Trade-offs e registros de decisão

**Resumo.** As decisões abaixo estão aceitas. O conjunto troca um monolito .NET 6, que só escala em bloco, por microsserviços Django prontos para escalar, **100% on-premise, nos datacenters da SME, e 100% com software de código aberto e gratuito**. A plataforma é Kubernetes próprio (**RKE2** gerido pelo **Rancher**, entrega por **Argo CD**), com rede **Cilium**, mTLS **Istio ambient**, storage **Rook-Ceph** e PostgreSQL com **CloudNativePG**. A entrada é **Apache APISIX + Coraza**, que autentica toda requisição antes de ela chegar a um serviço. Cache **Redis Open Source 8** (AGPLv3), objeto **Ceph RGW** (API S3), segredos **HashiCorp Vault**, IaC **Terraform** (BSL, gratuitos para uso interno). O que se ganha é escala por serviço, deploy sem derrubar a rede, autenticação fora dos serviços, descarte de tráfego inválido na entrada, soberania total do dado e R$ 0 de licença e de nuvem. O que se paga é convivência longa com o legado, mais pipelines e consistência eventual entre serviços, e **a operação própria de Kubernetes, Ceph, gateway e DR**, que antes seria serviço gerenciado: isso exige hardware, sítio B e as duas pessoas de plataforma. Cada ADR registra a alternativa recusada e a conta que a escolha deixa aberta. São vinte e dois registros, do ADR-001 ao ADR-022. *Revisão de 2026-12: a borda AWS, o Amazon S3 e o Linkerd saíram por decisão do cliente (100% on-prem e software gratuito de código aberto); Terraform e Vault ficam (BSL, uso interno gratuito) e o Redis passa à versão 8 sob AGPLv3; os ADR-006, 007 e 010 a 019 foram reescritos e os ADR-021 e 022 são novos.*

Diagramas oficiais (Lucid): ver a [galeria de diagramas](../README.md#diagramas).

## Tabela-resumo

| Decisão | O que se ganha | O que se paga |
|---|---|---|
| Strangler, não big bang | A matrícula não para para a troca; rollback por flag e por indicador | Convivência no ano 1 (cerca de 70–80% do tráfego no novo) e Fase 5 no ano 2 para avaliação, cadastro e desligamento; CDC, outbox e reconciliação nesse intervalo |
| Microsserviços por bounded context, prontos para escalar | Frequência, notas e matrícula escalam sem escalar boletim, PDF ou validação pública; banco isolado no que dói | Mais pipelines, mais clusters e consistência eventual; observabilidade distribuída e teste de contrato viram obrigação. Nanosserviço por tela continua fora |
| Django + DRF | Atende a migração de stack da instituição; ecossistema maduro | Mais verboso que Django Ninja; performance do ORM exige cuidado |
| React + Vite, SPA modular, sem microfrontend | Continuidade com o React legado, um pipeline, componentes reaproveitáveis, convivência rota a rota | Bundle maior no caminho crítico; mitigado com code splitting, orçamento no CI e cache longo de arquivos com hash |
| 100% on-prem e 100% open source | R1 e R2 cumpridas na leitura estrita; dado de aluno nunca sai do prédio; R$ 0 de licença e de nuvem | A SME opera tudo: Kubernetes, storage, gateway, DR; hardware e sítio B entram no plano |
| Kubernetes próprio: RKE2 + Rancher (ADR-007, ADR-021) | Distribuição endurecida, gestão multi-cluster com console e RBAC, upgrade controlado, sem assinatura | Ciclo de vida da plataforma é trabalho do projeto (2 pessoas de plataforma + infra) |
| Cilium como CNI e anúncio BGP (ADR-022) | NetworkPolicy e observabilidade de rede (Hubble), VIP sem balanceador físico | Exige BGP no roteador do datacenter (MetalLB como alternativa) |
| RabbitMQ + Debezium Server | Assíncrono com poucas peças; Kafka fica adiado com critério | Sem replay longo; ordem é por partição, não global |
| PostgreSQL com CloudNativePG, pool, HA e partição | Continua o banco que a casa já sabe; RPO 0 no sítio; failover automático; réplica no sítio B | O primário de frequência (e o de notas) é vertical; 1.500 escritas/s não se resolvem com mais um pod web |
| APISIX + Coraza como entrada única (ADR-010, ADR-017) | Token inválido morre antes do serviço; WAF, rate limit e strangler num lugar só; tudo na edição aberta | Ponto crítico a operar em HA (pool `edge`, três réplicas, etcd próprio) |
| Redis na entrada e na aplicação (ADR-012, ADR-018) | Redis 8 sob AGPLv3, gratuito, sem obrigação no uso interno; revogação em segundos; sem ida ao Keycloak no caminho quente | TTL curto obrigatório; duas instâncias Sentinel para operar; AGPL pede aval do jurídico |
| Autenticação fora dos serviços, confiança por mTLS (ADR-019) | Serviço Django faz só autorização de domínio, sem rede para validar identidade | Contrato de cabeçalho e política de mTLS viram interface crítica |
| Terraform e Vault (ADR-011) | Ferramentas padrão de mercado, gratuitas para uso interno, maior ecossistema de providers e de gente que sabe operar | BSL 1.1 não é OSI; licença depende da HashiCorp/IBM; versão fixada e saída por OpenTofu/OpenBao |
| Ceph RGW via Rook (ADR-013) | API S3, Object Lock, replicação multisite, sem nuvem | Storage distribuído para operar: a peça de maior custo operacional |
| Istio ambient (ADR-014) | mTLS e identidade sem sidecar, release estável aberta | Mais um plano de controle para atualizar |
| DR no sítio B (ADR-015) | RTO 4 h / RPO 5 min sem nuvem | Hardware e enlace do sítio B; ensaio semestral |
| Sem Aurora nem banco gerenciado (ADR-016) | Mesma engine em todo lugar; zero lock-in | Failover e backup são responsabilidade nossa (CloudNativePG automatiza) |
| Observabilidade como gate (OpenTelemetry, Grafana), central no `gestao` com agentes nos clusters | Legado e novo comparáveis desde a Fase 0; go/no-go e rollback por número; todos os clusters no mesmo painel; telemetria não disputa recurso com o diário e não cai junto com o `prod` | Stack para duas pessoas de plataforma sustentarem; sem baseline o calendário não anda |

## ADR-001 — Strangler Fig, em vez de reescrever de uma vez ou só otimizar o monolito

**Status.** Aceito.

**Contexto.** O sistema cai em matrícula, lançamento de notas e fechamento de bimestre. Qualquer alteração pequena exige subir a aplicação inteira. Um big bang que interrompesse esses períodos é exatamente o que o edital manda evitar. Ao mesmo tempo, otimizar o .NET 6 esbarra no fim de suporte (novembro de 2024) e na decisão da instituição de ir para Django.

**Decisão.** Estrangular o monolito no calendário letivo, num plano de cerca de 12 meses para o grosso do tráfego. A Fase 0 (mar–abr) estabiliza, instrumenta e mede. A Fase 1 (abr–mai) funda CI/CD, Keycloak, mensageria, CDC em sombra, o cluster de produção e a autenticação no APISIX. A Fase 2 (jun–set) extrai o diário, com sombra de leitura em junho, ensaio no recesso de julho e piloto de escrita em agosto. A Fase 3 (ago–dez) extrai a matrícula a tempo de a janela de janeiro rodar no novo. A Fase 4 (out–dez) extrai documentos e relatórios antes da emissão de fim de ano. Avaliação e cadastro ficam no legado ao fim do ano 1 e saem na Fase 5, no ano 2 (estimado M13–M18). O legado permanece em produção, atrás da mesma fachada (APISIX, desde a Fase 0), até cada rota zerar. Go/no-go e rollback de cada corte usam os indicadores da observabilidade (ADR-020).

**Alternativas consideradas.**

- Big bang: reescrever e cortar num recesso. O recesso de julho e o de fim de ano coincidem com fechamento, histórico e certificado. Não existe “semana vazia” numa secretaria. Uma falha de regra de vaga atinge ~800 mil alunos de uma vez.
- Só otimizar o monolito (pool, índice, cache) e parar. É a fase 0, e ela fica. Ela não devolve deploy independente nem tira a instituição de uma runtime fora de suporte. Parar na fase 0 deixa o risco institucional de prazo legal do mesmo tamanho no ano seguinte.

**Consequências positivas.** Rollback por escola. Ganho de estabilidade já na fase 0, antes da reescrita. Cada corte cabe numa janela segura.

**Consequências negativas.** Dois sistemas durante o ano 1 e, para avaliação e cadastro, até a Fase 5 (estimado mês 18). Custo de CDC, outbox, flag e reconciliação enquanto o legado tiver consumidor. Risco de a convivência virar estado final se o critério de desligamento for relaxado. O plano de migração trata esse risco com data e com limiar, não com intenção. O cronograma assume um time de cerca de 8–10 pessoas e muda se o tamanho ou a senioridade mudarem: um time menor que perca a janela de novembro empurra a matrícula um ciclo letivo.

## ADR-002 — Microsserviços por bounded context, prontos para escalar

**Status.** Aceito (revisado: deixa de ser macrosserviço com monólito modular interno).

**Contexto.** O edital pede domínios claros e a possibilidade de escalar o módulo sobrecarregado sem escalar o bloco. O time tem cerca de 8–10 pessoas: um squad de produto (~6–7) e duas pessoas de plataforma/SRE/observabilidade, com DBA e infra em apoio part-time. **[Assunção]** O cronograma usa esse tamanho e essa senioridade. A decisão anterior agrupava subdomínios como apps Django dentro de poucos processos, para esse time não operar trinta serviços. Isso mantinha frequência e nota no mesmo deploy, no mesmo pool e no mesmo incidente, e mantinha a página pública de validação no mesmo processo que gera PDF. Um monólito modular, mesmo pequeno e por contexto, ainda escala o processo inteiro. O tamanho do time não mudou. O que muda é a mitigação: plataforma padronizada, não menos deployables onde o pico já é diferente.

**Decisão.** Nove contextos. Oito microsserviços Django, um subdomínio por serviço, mais Keycloak para identidade: `svc-cadastro`, `svc-matricula`, `svc-frequencia`, `svc-notas`, `svc-avaliacao`, `svc-documentos`, `svc-validacao`, `svc-relatorios`. Cada um tem repositório próprio (ou pasta de monorepo com pipeline isolado), CI/CD próprio, imagem própria, banco próprio (database-per-service), deploy próprio e escala horizontal própria (HPA da API por CPU e latência; KEDA do worker por fila e por cron). O processo é stateless e doze fatores, com liveness e readiness. A comunicação de saída é só API REST `/v1` e evento (outbox → RabbitMQ). Nenhum serviço abre o banco de outro.

A árvore interna é a mesma em todos, gerada por template de serviço (cookiecutter ou equivalente no GitLab): `api/` → `application/` (casos de uso) → `domain/` → `infrastructure/` (adaptadores), mais `consumers/` e `outbox/`. Isso é padronização para o squad achar as coisas no mesmo lugar. Não é monólito modular e não há app Django de outro subdomínio no mesmo processo. API e worker são dois Deployments da mesma imagem. Não há worker Celery compartilhado: o aviso de matrícula mora no worker de `svc-matricula`; o aviso de documento mora no worker de `svc-documentos`.

O corte fino para onde o pico, a escala ou a ameaça divergem, e para só aí:

- Frequência e notas são dois serviços. A chamada é diária e carrega o volume (ordem de 800 milhões de linhas por ano). A nota concentra nas janelas de avaliação, com outra chave natural. Um deploy de nota não pode tirar a chamada do ar. A Fase 2 corta os dois na mesma coorte: a escola vê um diário; a escala, depois, é independente. Clusters PostgreSQL dedicados, separados entre si e da matrícula.
- Emissão e validação pública são dois serviços. A emissão é CPU, fila e dado completo. A validação é leitura pública, payload mínimo, cacheável no APISIX. Rajada de QR não abre conexão no banco que assina PDF.
- Cadastro (rede, escola, turma, aluno, servidor), matrícula (vaga, matrícula, transferência), avaliação (boletim, fechamento, histórico) e relatórios (mart, Censo, gerencial) permanecem um serviço cada. Separá-los ou quebraria a transação local (fechamento grava boletim e histórico juntos), ou criaria salto síncrono no caminho quente (cadastro), ou duplicaria o mesmo pipeline (certificado e declaração; o mart). O que escala à parte nesses quatro é o worker, não um nono domínio.

Se um subdomínio desses quatro crescer, ele vira outro microsserviço a partir do mesmo template. O gatilho é medição: pico, SLO ou fronteira de segurança que o HPA do worker não isola. Não se abre serviço por tela.

**Alternativas consideradas.**

- Monólito modular único, um Django com apps para todos os contextos. Preserva a transação e a simplicidade, e devolve a escala em bloco: o relatório pesado e a matrícula voltariam a derrubar a frequência, que é o problema 5 do edital. Recusado.
- Macrosserviço com apps internos (a decisão anterior: `svc-diario` com apps `frequencia` e `notas`, `svc-documentos` com apps `emissao` e `validacao`). Menos pipelines, e o incidente continua compartilhado: pool, deploy e CPU. A nota e a frequência não precisam da mesma transação. Cada lançamento commita no seu banco e publica o seu evento; a avaliação junta os dois na projeção. Recusado.
- Nanosserviço por caso de uso (dezenas: “lançar frequência”, “calcular média”, “abrir turma”). O time de ~8–10 pessoas não opera trinta contratos, trinta on-calls e trinta bancos mesmo com plataforma boa, e o custo de consistência não se paga onde não há pico nem fronteira de segurança diferente. Recusado. Oito não é trinta.

**Consequências positivas.** Frequência escala e falha sem levar nota, cadastro, boletim ou PDF. O banco de frequência tem partição e disco à altura do volume, sem impor isso ao Keycloak nem à nota. A página pública de validação absorve rajada sem o processo do WeasyPrint. Dá para explicar a fronteira a um PM: um subdomínio, um serviço, um banco.

**Consequências negativas.** O custo operacional sobe de verdade. São oito pipelines, oito imagens, oito HPAs, oito bancos, e três clusters PostgreSQL dedicados (frequência, notas, matrícula) onde antes bastavam dois (diário e matrícula). Consistência entre frequência, notas e avaliação é eventual: boletim atrasa segundos, e isso é métrica, não join. Observabilidade distribuída deixa de ser opcional: um 5xx da escola atravessa entrada, API e banco, e sem trace o plantão não acha o serviço. Teste de contrato entra no CI de cada serviço; sem ele, um campo removido quebra o consumidor em silêncio. O squad pequeno pode se perder em plataforma em vez de regra de negócio.

**Como se mitiga.** Template único, com a mesma árvore, as mesmas probes, a mesma outbox, o mesmo OpenTelemetry e o mesmo chart Helm. GitOps (Argo CD) com um Application por serviço, gerado desse chart, canário incluso. Observabilidade obrigatória desde a Fase 0 no legado e desde o primeiro serviço no novo (ADR-020): RED por serviço, trace W3C, idade da outbox, lag de CDC. Contratos OpenAPI `/v1` e teste de contrato no pipeline. Biblioteca interna só de plumbing, versionada, sem agregado de domínio. Plataforma padronizada (HPA, KEDA, NetworkPolicy, mTLS) para as duas pessoas de plataforma não inventarem um jeito por serviço. O corte de produto do diário continua um só no calendário, ainda que sejam dois deploys. Novo serviço só com o gatilho de medição desta ADR.

## ADR-003 — Django 5.2 LTS e Django REST Framework

**Status.** Aceito.

**Contexto.** A instituição está migrando a stack para Python Django (restrição do edital). A versão e o framework de API ainda precisavam ser cravados. O serviço é majoritariamente CRUD transacional, com fila ao lado, não um gateway de alta frequência escrito à mão.

**Decisão.** Python 3.12+, Django 5.2 LTS, Django REST Framework, Gunicorn (Uvicorn workers onde o endpoint for de fato I/O puro), psycopg 3, Celery, `django-health-check`, OpenTelemetry. ORM com `select_related` / `prefetch_related` como regra de revisão, não como conselho.

**Alternativas consideradas.**

- Outra linguagem de backend. Recusada: contraria a restrição da instituição.
- Django Ninja. Ganha em tipagem e em menos boilerplate, e perde em ecossistema de autenticação, paginação, permissão e em gente que já viu o problema. Para um time pequeno substituindo um legado, a peça mais usada do mercado Django reduz risco de contratação e de biblioteca. O custo é endpoint mais verboso e a disciplina de não deixar o serializer esconder consulta N+1.
- FastAPI ao lado do Django “só nas rotas rápidas”. Dois estilos de API no mesmo produto, para um ganho que o ensaio ainda não mediu. Fica recusado.

**Consequências positivas.** LTS alinhada à duração da migração. DRF cobre OAuth2/OIDC, paginação e permissão sem framework caseiro. O template de serviço da fase 1 tem um jeito só.

**Consequências negativas.** DRF não é o caminho mais rápido em microbenchmark. Se o p95 do diário estourar por causa do framework e não do banco, a rota quente pode ser reescrita pontualmente — decisão futura, com número, não agora. Django admin não é a tela da escola; ele no máximo apoia suporte, atrás do mesmo SSO, sem virar produto paralelo.

## ADR-004 — React, TypeScript e Vite (SPA modular)

**Status.** Aceito (revisado: o frontend novo permanece no framework do legado).

**Contexto.** O frontend atual é React e sofre nas mesmas máquinas fracas e nas mesmas redes ruins das escolas. A migração de backend troca o dono da rota no strangler, e a tela acompanha essa troca. O time de frontend é de uma a duas pessoas dentro do squad de produto. Manter duas tecnologias de UI ao longo do ano 1 custa mais do que o bundle que se economizaria com outro framework.

**Decisão.** Um SPA em React, TypeScript e Vite, modular por feature (`src/features/diario`, `src/features/matricula`, `src/shared/ui`, rotas lazy). React Router, TanStack Query, React Hook Form com Zod, `oidc-client-ts` (Authorization Code + PKCE no Keycloak), Dexie/IndexedDB para o rascunho offline do diário. Teste com Vitest, Testing Library e Playwright. Design system próprio, com componentes extraídos e evoluídos do React legado. Build estático em imagem nginx, atrás do APISIX, com cache longo dos arquivos com hash. Code splitting por rota e orçamento de bundle no CI. Substituição rota a rota, no mesmo domínio: a rota do APISIX escolhe o SPA novo ou o SPA legado. Licenças permissivas (MIT e Apache-2.0), sem royalty. Instrumentação de navegador (OpenTelemetry Web, Grafana Faro, Web Vitals) no mesmo caminho do ADR-020.

**Alternativas consideradas.**

- SvelteKit. Bundle menor e boa pegada em máquina fraca. Descartado: trocar de framework no strangler obriga o time a operar duas UIs, joga fora componente e conhecimento do React legado, e reduz o mercado de contratação. O bundle do React se mitiga com code splitting, orçamento no CI e cache longo de arquivos com hash.
- Angular. Estrutura opinativa e pesada para um time pequeno cuja tela é, na maior parte, formulário e tabela.
- Next.js com SSR. Pediria um farm Node para uma área logada cujo valor está no rascunho offline e no artefato estático. O nginx atrás do APISIX já entrega o SPA e a página pública de validação.

**Consequências positivas.** Um framework só, do legado ao novo. Componente e vocabulário reaproveitáveis. Um pipeline de frontend, um design system, code splitting do Vite. A escola troca de página no APISIX sem carregar dois runtimes. Contratação no maior mercado de UI.

**Consequências negativas.** O bundle é maior do que o de um framework que compila sem runtime. Mitigação: chunk por rota, orçamento no CI, cache longo de arquivos com hash, e o diário não baixa o restante do sistema. A disciplina de modularização é regra de ESLint, senão o SPA repete o monolito em pasta. Reavaliar microfrontend se o front passar de ~150 mil linhas, se mais de três squads de frontend tiverem o deploy independente bloqueado, ou se uma rota exigir tecnologia heterogênea na mesma sessão — critérios em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

## ADR-005 — Não adotar microfrontend

**Status.** Aceito.

**Contexto.** O edital pede avaliar ganhos e riscos de microfrontend. A avaliação completa, com o que seria ganho real e por que ele não aparece aqui, está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md). Este registro só crava a decisão para o resto da arquitetura não divergir.

**Decisão.** Não adotar microfrontend. Um único SPA React modular, com pastas por feature (`src/features/matricula`, `src/features/diario`, …) e lazy loading por rota. A convivência com o SPA React legado é por link e por rota no APISIX, com o mesmo SSO e o mesmo cabeçalho. Isso é mecanismo temporário de strangler, não composição em runtime. Module Federation seria tecnicamente fácil, porque os dois lados são React, e continua recusada: o time não tem squads de frontend, e a composição em runtime piora TTI, pipeline e sessão na rede da escola.

**Alternativas consideradas.** Module federation ou web components por contexto, para “times autônomos”. O programa tem um squad de produto e 1–2 pessoas de frontend, não vários frontends independentes. Microfrontend adicionaria pipeline, contrato de design e falha de carregamento parcial em rede escolar ruim, para um paralelismo que o organograma não tem. O mesmo framework não muda essa conta.

**Consequências positivas.** Um build, um deploy de front, uma versão de design system, um lugar para corrigir acessibilidade. A escola não fica com metade da tela nova e metade antiga por falha de um remote.

**Consequências negativas.** O frontend é um artefato só: quem altera o diário publica o mesmo app que contém a matrícula. A mitigação é a modularização por rota, o orçamento de bundle e o canário, não um segundo app. Se os critérios de reavaliação do documento 07 se tornarem verdade, esta ADR se reabre.

## ADR-006 — 100% on-premise e 100% software de código aberto

**Status.** Aceito (revisão de 2026-12, por decisão do cliente; substitui a versão “serviços on-prem com borda AWS e S3”).

**Contexto.** O edital diz que o sistema é on-premise e que a solução só pode usar software de código aberto, livre de licença. A versão anterior da proposta recomendava uma borda AWS, Amazon S3, Terraform, Vault e Redis, com tensões declaradas e fallback. O cliente decidiu: **nada de nuvem pública e nada fora de licença aberta e gratuita**. Os fallbacks viram a solução.

**Decisão.** Toda a solução roda nos datacenters da SME (sítio A primário, sítio B para DR), em Kubernetes próprio (ADR-007, ADR-021). Todo software instalado é gratuito e de código aberto, com a exceção declarada de Terraform e Vault (BSL 1.1, uso interno gratuito). A entrada é APISIX + Coraza (ADR-017), o objeto é Ceph RGW (ADR-013), o cache é Redis (ADR-012), IaC e cofre são Terraform e Vault (ADR-011). Suporte comercial do mesmo software aberto pode ser contratado como serviço, se a operação pedir; ele não é requisito e não muda a licença.

**Alternativas consideradas.**

- Manter a borda AWS e o S3 com fallback (versão anterior). Recusado pelo cliente: tensiona R1 e R2 e coloca documento de menor e backup fora do prédio.
- Nuvem soberana ou privada de terceiro (provedor nacional com Kubernetes gerenciado). Não é on-premise na leitura do cliente; mantém dependência contratual.
- Híbrido só para DR na nuvem. Recusado: o DR vai para o sítio B (ADR-015).

**Consequências positivas.** R1 e R2 cumpridas sem asterisco. LGPD mais simples: não há operador de nuvem nem transferência. R$ 0 de licença e de consumo de nuvem. Sem dependência de enlace com provedor no caminho da requisição. O desenho continua portátil (Kubernetes, PostgreSQL, API S3, protocolo Redis, AMQP): uma decisão futura de nuvem não exige reescrita.

**Consequências negativas.** A SME passa a operar o que seria gerenciado: storage distribuído, gateway e WAF, Kubernetes, DR. Isso custa hardware, sítio B e gente (as duas pessoas de plataforma e o time de infra). Absorver DDoS volumétrico depende do provedor do link, não de software. Compra pública de hardware entra no caminho crítico (pré-T0 no plano).

## ADR-007 — Kubernetes on-prem próprio do projeto

**Status.** Aceito (revisão de 2026-12: a proposta passa a desenhar a plataforma; antes ela usava “o cluster que a infra já opera”).

**Contexto.** Com tudo on-prem, a plataforma deixa de ser “a que existir” e vira parte da entrega: o canário, o GitOps, a escala por calendário e o DR dependem dela. O time é pequeno, então a plataforma precisa ser padronizada e operável por duas pessoas com apoio da infra.

**Decisão.** Kubernetes em **bare metal**, distribuição **RKE2**, clusters geridos pelo **Rancher** (ADR-021): `gestao`, `prod`, `nao-prod` e `dr`. Pools de nós separados no `prod` (`edge`, `app`, `dados`, `storage`) com taint e anti-afinidade. A observabilidade central (Prometheus, Alertmanager, Loki, Tempo, Grafana) fica no pool `obs` do cluster `gestao`; nos clusters de workload rodam só os agentes que coletam e enviam. Entrega por Argo CD e Argo Rollouts. HPA na API e KEDA no worker, com o cron do calendário letivo. O dimensionamento inicial é indicativo ([05](05-arquitetura-infraestrutura.md)) e se corrige com a medição da Fase 0.

**Alternativas consideradas.**

- VMs com Docker Compose por serviço. Devolve escala manual e deploy sem canário; para oito serviços com API, worker e autoscaler de calendário, vira o monolito operacional de volta.
- Kubernetes sobre hipervisor. Possível com KVM/Proxmox (abertos); recusado como padrão porque banco e Ceph pedem disco local e latência previsível, e o hipervisor proprietário atual estaria fora de R2. O legado continua nas VMs onde já está.
- OpenShift. Bom produto, com assinatura: fora de R2.

**Consequências positivas.** Canário, orçamento de disrupção e quota por namespace viram prática. Isolamento real entre pico do diário, storage e telemetria. Nenhuma licença.

**Consequências negativas.** Upgrade de Kubernetes, de Rancher e de Ceph é trabalho recorrente do projeto (calendário fora das janelas críticas). Sem as duas pessoas de plataforma, o risco operacional sobe muito (ver cenário de time menor no plano).

## ADR-008 — RabbitMQ e Debezium Server; Kafka adiado; SQS fora do núcleo

**Status.** Aceito.

**Contexto.** Há pico sazonal, não um rio contínuo de evento. O assíncrono necessário é fila de trabalho (Celery), evento de domínio entre poucos contextos, e CDC durante a convivência. O brief fixa o limiar para reabrir Kafka: acima de ~10 mil eventos por segundo sustentados, ou necessidade de replay longo.

**Decisão.** RabbitMQ (MPL 2.0), quorum queues, três nós. Debezium Server (Apache 2.0) com sink RabbitMQ para o CDC do legado. Outbox nos serviços Django. SQS não é barramento do produto.

**Alternativas consideradas.**

- Kafka. Replay e retenção longa são melhores, e o custo de operar cluster, partição e Kafka Connect não cabe no time antes de o volume exigir. Adiar é a decisão; o critério de reabertura está num número, não num humor.
- SQS (e SNS). Serviço proprietário de nuvem: fora de R1 e R2.
- Outbox poluindo o banco sem broker, com os serviços lendo a tabela uns dos outros. Acopla o schema e derruba o isolamento que o ADR-002 acabou de conquistar.

**Consequências positivas.** Uma tecnologia de fila para trabalho e para evento. CDC sem Kafka. DLQ e prioridade de documento legal são nativos do modelo de fila.

**Consequências negativas.** Entrega ao menos uma vez: idempotência é obrigatória, não opcional. Não há log infinito para “reprocessar o ano”. Reprocessamento é pela outbox e pelo banco, ou por republicação controlada. Quorum queue em disco lento vira gargalo: os nós do RabbitMQ não dividem NVMe com o primário de frequência.

## ADR-009 — PostgreSQL com alta disponibilidade, pool e partição

**Status.** Aceito.

**Contexto.** O banco já é PostgreSQL, e é ele que cai quando todos lançam nota. O volume de frequência (~800 milhões de linhas por ano) não cabe em tabela única com índice ingênuo. Trocar de engine no meio da troca de aplicação é um segundo projeto.

**Decisão.** Permanecer em PostgreSQL 16/17. CloudNativePG nos serviços novos; Patroni + etcd dedicado no legado. PgBouncer em modo transação. Réplica síncrona para RPO 0 dentro do sítio e réplica de leitura para relatório. Partição declarativa de frequência e de notas por `ano_letivo`, cada uma no cluster do seu serviço. Subpartição, mensal ou por regional, só se a medição mostrar que o índice do ano corrente não cabe na janela operacional. Índices compostos, parciais e BRIN conforme o padrão de cada tabela. `pg_stat_statements` ligado desde a fase 0.

**Alternativas consideradas.**

- Sharding com Citus. Empurra a complexidade de distribuição para dentro do banco antes de o primário vertical, o pool e a partição terem sido medidos. Citus também tem edição que não é “livre de licença” no mesmo sentido; a extensão aberta ainda assim operaria um dado distribuído que o time não precisa no dia 1. Reabrir só se o primário do ambiente existente, com pool e partição, não sustentar 1.500 escritas/s no k6.
- Trocar para MySQL, MongoDB ou outro. Perde o que a casa já opera, perde o Debezium já centrado no WAL, e não resolve pool nem desenho de escrita. Recusado.
- Um cluster só para todos os serviços novos. Recusado para frequência, notas e matrícula: o pico deles não pode esperar atrás do autovacuum do cadastro, e frequência e notas não dividem disco entre si. Aceito para os contextos menores (cadastro, avaliação, documentos, validação), com database e role separados, até a contenção aparecer. Validação não usa o database de documentos.

**Consequências positivas.** Corrige a queda de conexão sem magia. Relatório sai do OLTP. Failover automático abaixo de um minuto. A mesma engine e o mesmo operador (CloudNativePG, ADR-016) em produção, homologação e DR.

**Consequências negativas.** Réplica síncrona aumenta latência de commit. Se o p95 de escrita estourar 500 ms por causa do sync, o ajuste é disco e rede do ambiente existente, a cargo da infra, não desligar o sync — o RPO 0 é requisito. Partição por ano letivo exige cuidado de índice e de retenção; subpartição, se a medição a pedir, multiplica esse cuidado. PgBouncer em modo transação exige que a aplicação não dependa de estado de sessão: isso entra no template Django e num teste do legado na fase 0.

## ADR-010 — Apache APISIX como gateway único: fachada da Fase 0, entrada de produção e ingress

**Status.** Aceito (revisão de 2026-12: deixa de ser fallback e vira a entrada de produção).

**Contexto.** A fachada do strangler precisa existir na Fase 0, na frente do legado, e continuar até o desligamento. Com 100% on-prem, ela também faz o que a borda AWS fazia: TLS, WAF, rate limit, autenticação e roteamento por coorte.

**Decisão.** **Apache APISIX** (Apache-2.0) com APISIX Ingress Controller (Gateway API), em três ou mais réplicas no pool `edge`, configuração no etcd próprio. Plugins: Coraza + OWASP CRS (WAF), `openid-connect`/`jwt-auth` (autenticação), `limit-req`/`limit-count` com Redis (rate limit), `traffic-split` (strangler e canário), `api-breaker` (proteção do legado), `proxy-cache`, `request-id` e `opentelemetry`. Um plugin de contexto próprio injeta `X-SME-*` (ADR-019). O mesmo APISIX é o ingress dos serviços: não há segundo ponto de rota.

**Alternativas consideradas.**

- Kong OSS: maduro, mas recursos de produção relevantes ficam na edição Enterprise.
- ingress-nginx: aposentado em março de 2026.
- Envoy Gateway: tecnicamente forte e aberto; exigiria mais código próprio para OIDC com denylist e para o strangler por coorte.
- Traefik: bom ingress, mais fraco em WAF e em rate limit distribuído na edição aberta.

**Consequências positivas.** Um ponto só para rota, autenticação, WAF e canário (Argo Rollouts tem roteador de tráfego para APISIX). Governança da Apache Software Foundation, sem edição paga que esconda recurso.

**Consequências negativas.** O APISIX é caminho crítico: HA, upgrade com canário e ensaio de perda de nó são obrigatórios. O plugin de contexto é código nosso, com teste de contrato.

## ADR-011 — Terraform e HashiCorp Vault

**Status.** Aceito (revisão de 2026-12: confirmado por decisão do cliente; a versão anterior desta revisão os trocava por OpenTofu e OpenBao).

**Contexto.** Terraform e Vault eram MPL-2.0 até agosto de 2023. As versões novas saem sob **Business Source License 1.1**: *source available*, não aprovada pela OSI. A BSL **não restringe uso interno**: rodar Terraform no CI/CD para provisionar a infraestrutura da própria SME e hospedar um Vault interno são usos permitidos e gratuitos. A restrição vale só para quem hospeda ou embarca o produto para concorrer com a HashiCorp/IBM. Providers do Terraform e plugins do Vault continuam MPL-2.0. O cliente aceitou a exceção a R2 por serem gratuitos e de uso interno.

**Decisão.** **Terraform** (CLI, versão mais recente, sem Terraform Cloud/HCP) para IaC declarativa: Rancher (clusters, projetos, RBAC), Keycloak (realms, clients), Vault (políticas, engines), Harbor e as zonas DNS (delegação e registros fixos; registros que nascem do cluster ficam com o ExternalDNS). Estado remoto no Ceph RGW (backend S3) com cifra e lock. **HashiCorp Vault Community** (versão mais recente, sem Enterprise) no cluster `gestao`, fora do `prod` que ele atende, em três réplicas com Raft: segredo de aplicação, credencial dinâmica do PostgreSQL, PKI intermediária interna (mTLS via istio-csr e certificados internos; o certificado público da entrada vem do ACME), credencial do RGW. External Secrets Operator entrega ao pod. Unseal por Shamir com custódia, ou *transit* a partir do Vault do sítio B. Versão fixada e espelhada no Harbor.

**Alternativas consideradas.** OpenTofu e OpenBao (MPL-2.0, Linux Foundation, forks compatíveis): ficam registrados como **saída** se a licença endurecer ou se o uso interno deixar de ser gratuito; o HCL e a API são os mesmos. Pulumi (muda o modelo para código imperativo; o time não o conhece). Crossplane (bom para recurso de nuvem; aqui quase tudo é Helm e API on-prem). Sealed Secrets ou SOPS sozinhos (não dão credencial dinâmica nem PKI).

**Consequências positivas.** Ferramentas padrão de mercado, maior ecossistema de providers e de documentação, mais gente contratável que já as opera. R$ 0 de licença.

**Consequências negativas.** Não é OSI: a licença depende da política futura da HashiCorp/IBM (RI-09). Recursos da edição Enterprise (replicação de performance, namespaces) ficam fora; o DR do Vault usa snapshot Raft. Revisão de licença a cada upgrade.

## ADR-012 — Redis Open Source 8 (AGPLv3)

**Status.** Aceito (revisão de 2026-12: confirmado por decisão do cliente; a versão anterior desta revisão usava Valkey).

**Contexto.** O Redis teve três fases de licença: BSD-3-Clause até a 7.2.x; RSALv2/SSPLv1 (não open source) da 7.4 à 7.8; a partir do **Redis 8**, tri-licença RSALv2 / SSPLv1 / **AGPLv3**, sendo a AGPLv3 aprovada pela OSI e gratuita. A AGPL é copyleft de rede: quem **modifica** e oferece o software como serviço precisa publicar o código dessa modificação. Usar sem modificar, como cache interno, não gera obrigação.

**Decisão.** **Redis Open Source 8** (última versão estável), sob a opção **AGPLv3**, imagem oficial e **sem modificação**, Sentinel com três nós, em duas instâncias: aplicação (sessão de backoffice, cache de leitura, rate limit por escola, lock, idempotência com TTL 24 h) e entrada (JWKS, denylist, lotação, coorte, contadores do APISIX). Clientes sem mudança: django-redis, Celery, APISIX. **O jurídico da SME confirma** que AGPL é aceitável (a mesma licença já está em Grafana, Loki e Tempo).

**Alternativas consideradas.** Valkey 8 (BSD-3-Clause, Linux Foundation, compatível por protocolo): fica como **saída** se a política da SME vetar AGPL; a troca é de imagem, não de código. Redis 7.2 (BSD, mas fora de manutenção); Redis 7.4–7.8 (RSAL/SSPL, não open source); Redis Enterprise (pago); Dragonfly (BSL); KeyDB (manutenção irregular); Memcached (sem estrutura nem persistência para lock e idempotência).

**Consequências positivas.** O produto original, na versão mais nova, com licença OSI e gratuita; documentação e ferramentas do ecossistema sem ressalva.

**Consequências negativas.** AGPL é copyleft: qualquer modificação no Redis oferecida a terceiros obriga a publicar o código, por isso a regra é **não modificar**. Algumas organizações vetam AGPL por política. Duas instâncias Sentinel para operar e monitorar; modo cluster só se a medição pedir.

## ADR-013 — Ceph RGW via Rook para objeto

**Status.** Aceito (revisão de 2026-12: substitui “Amazon S3, com fallback Ceph”).

**Contexto.** Documento oficial (PDF assinado) precisa de guarda legal longa e imutável; backup do PostgreSQL precisa de cópia fora do servidor e fora do prédio. Com 100% on-prem, o objeto fica no datacenter.

**Decisão.** **Ceph** (LGPL) operado pelo **Rook** (Apache-2.0), cinco nós dedicados no pool `storage`, replicação 3×. **RGW** com API S3: buckets `documentos` (versionamento, **Object Lock em modo compliance** com o prazo legal, cifra no servidor), `backups` (Object Lock governance na janela de PITR), `auditoria`, `harbor`, `velero`, `tofu-state`, `loki`, `tempo`. **Replicação multisite** do RGW para o sítio B. O mesmo Ceph entrega RBD para volumes gerais. PostgreSQL **não** usa Ceph: usa NVMe local.

**Alternativas consideradas.**

- MinIO: era a escolha óbvia; o projeto comunitário deixou de publicar binário e console em 2025 e entrou em modo de manutenção. Não serve para guarda legal de décadas.
- SeaweedFS ou Garage: abertos e leves; menos maduros em Object Lock, multisite e ecossistema de operação.
- NAS/NFS que a SME já tenha: sem API S3, sem Object Lock, sem replicação nativa.

**Consequências positivas.** API S3 (o código não muda se o backend mudar), WORM real, replicação entre sítios, bloco e objeto numa plataforma.

**Consequências negativas.** É a peça de maior custo operacional da proposta. Exige gente que aprenda Ceph, nós dedicados, rede de replicação, runbooks de OSD e de nó perdido. Se a SME não puder operar, contratar suporte comercial de Ceph (opcional pela R2) ou reduzir o Ceph a objeto.

## ADR-014 — Istio em modo ambient para mTLS

**Status.** Aceito (revisão de 2026-12: substitui Linkerd).

**Contexto.** O mTLS entre serviços é requisito (zero trust) e a base da confiança nos cabeçalhos `X-SME-*` (ADR-019). O Linkerd tem código Apache-2.0, mas desde 2024 o projeto só publica artefato *edge*; o *stable* é da distribuição paga para organização com 50 ou mais empregados. Rodar edge em produção de secretaria de educação é risco desnecessário.

**Decisão.** **Istio** (Apache-2.0, CNCF graduado) em **modo ambient**: ztunnel por nó faz mTLS L4 com identidade SPIFFE por service account, sem sidecar. Waypoint (L7) só onde precisar de política por rota. `AuthorizationPolicy` default-deny: só o APISIX chama a API pública dos serviços; serviço-a-serviço só nos pares declarados. A CA do mTLS não é a autoassinada do istiod: o **istio-csr** repassa os pedidos ao cert-manager, que assina pela intermediária do Vault (TTL curto do certificado de workload; intermediária com validade longa e renovação automática). Assim o ambiente tem uma raiz só e a rotação fica no mesmo lugar dos demais certificados.

**Alternativas consideradas.** Linkerd edge (sem release estável aberta); Cilium mutual authentication (ainda não maduro para ser a base da confiança); sem malha, só NetworkPolicy (não prova identidade); Istio com sidecar (mais memória e latência por pod); CA do istiod via *plugged CA* montada como secret (mais simples, mas a rotação da intermediária vira tarefa manual).

**Consequências positivas.** Release estável aberta, sem sidecar, identidade forte que o middleware Django usa para confiar no gateway.

**Consequências negativas.** Um plano de controle a mais para atualizar; o modo ambient com Cilium exige configuração documentada e ensaiada em `nao-prod`; com o Vault selado, nenhum certificado novo é assinado, por isso a intermediária e os certificados internos renovam com 2/3 da vida e o selo do Vault é alerta crítico.

## ADR-015 — Recuperação de desastre no segundo datacenter (sítio B)

**Status.** Aceito (revisão de 2026-12: substitui “Direct Connect redundante” e o DR na AWS).

**Contexto.** Meta de desastre de sítio: RTO ≤ 4 h, RPO ≤ 5 min. Sem nuvem, o DR é outro prédio.

**Decisão.** Cluster `dr` RKE2 no sítio B, gerido pelo mesmo Rancher, com réplicas reduzidas. Réplica de cluster CloudNativePG assíncrona, replicação multisite do Ceph RGW, Vault do sítio B, Argo CD aplicando os mesmos charts. Enlace dedicado e cifrado entre os sítios. Corte por runbook (promover réplicas, escalar, trocar BGP ou DNS; no DNS, o runbook desliga o ExternalDNS do `prod` e liga o do `dr`, com TTL de 60 s), decisão humana, ensaio semestral.

**Alternativas consideradas.** DR na nuvem (fora de R1). Cluster estendido entre sítios (etcd e Ceph entre prédios sofrem com latência e partição de rede). Só backup offline (RTO de dias; aceitável apenas se não houver sítio B, com risco aceito por escrito).

**Consequências positivas.** DR sem dependência externa; o mesmo GitOps nos dois sítios.

**Consequências negativas.** Hardware e enlace do sítio B; capacidade reduzida no DR significa operar degradado num desastre; ensaio custa tempo de time.

## ADR-016 — PostgreSQL com CloudNativePG; nada de banco gerenciado nem engine proprietária

**Status.** Aceito (revisão de 2026-12: substitui “RDS for PostgreSQL, e não Aurora”).

**Contexto.** Sem nuvem, o HA, o backup e o PITR do PostgreSQL ficam com o projeto. O time precisa de automação, não de runbook manual de failover.

**Decisão.** **CloudNativePG** (Apache-2.0) para todos os clusters novos: primário + 2 réplicas (uma síncrona), failover automático, Pooler PgBouncer, backup contínuo pelo plugin Barman Cloud no Ceph RGW, réplica de cluster no sítio B, disco NVMe local via TopoLVM. O legado segue em VM com PgBouncer, réplica e Patroni (se já for o HA da infra) até o desligamento.

**Alternativas consideradas.** Patroni em VM para os novos (maduro, mas duplica a forma de operar e não aproveita o GitOps); Zalando Postgres Operator e Crunchy PGO (abertos; o CloudNativePG tem comunidade CNCF ativa e backup nativo para API S3); Postgres em Ceph RBD (latência pior no diário).

**Consequências positivas.** Mesma engine em todo lugar, zero lock-in, failover em segundos, declarativo no Git.

**Consequências negativas.** O operador vira componente crítico (upgrade com cuidado); NVMe local amarra o pod ao nó, e perda de nó exige reconstrução de réplica a partir do primário.

## ADR-017 — Entrada on-prem: APISIX + Coraza, com autenticação antes do serviço

**Status.** Aceito (revisão de 2026-12: substitui “CloudFront + API Gateway + Lambda Authorizer”).

**Contexto.** O ganho que justificava a borda AWS era tirar autenticação, WAF e tráfego inválido de dentro dos serviços. Esse ganho continua desejável sem nuvem.

**Decisão.** Firewall e mitigação de DDoS volumétrico do provedor do link no perímetro (infra da SME). VIP anunciado por BGP (Cilium) para o pool `edge`. **APISIX + Coraza + OWASP CRS** termina TLS, filtra, limita taxa e **valida o JWT do Keycloak** antes de qualquer serviço; o SPA React é servido por nginx atrás do APISIX com cache. Orçamento de latência da entrada: **p95 ≤ 15 ms**.

**Alternativas consideradas.** Autenticação em cada serviço Django (oito lugares para errar e oito idas ao JWKS); oauth2-proxy na frente de cada rota (mais um salto e menos controle de coorte); HAProxy no perímetro + APISIX (possível se a infra preferir L4 separado; não é necessário no início).

**Consequências positivas.** Pedido anônimo, expirado ou revogado morre antes de consumir worker e banco; uma configuração para rota, WAF e canário.

**Consequências negativas.** Sem CDN, todo asset sai do datacenter: o cache longo com hash e a compressão seguram a banda, e o link da SME precisa comportar o pico (medido na Fase 0). DDoS volumétrico é contrato com o provedor, não software.

## ADR-018 — Cache de decisão e denylist no Redis da entrada

**Status.** Aceito (revisão de 2026-12: substitui “ElastiCache for Redis na borda”).

**Contexto.** Validar assinatura de JWT é barato; consultar denylist, lotação e coorte a cada requisição não é, se for ao Keycloak ou ao banco.

**Decisão.** Cache em camadas: (1) decisão em memória do APISIX por 60 s, chaveada por hash do token + rota; (2) Redis da entrada com JWKS, denylist de sessão (TTL igual à vida do token), lotação e snapshot da coorte do Unleash; (3) Keycloak e serviço de cadastro como fonte. **Nunca guarda token bruto**: só `sub`, `jti` com hash e identificadores.

**Alternativas consideradas.** Sem cache (latência e carga no Keycloak no pico); cache só local em cada réplica do APISIX (revogação demora e diverge entre réplicas).

**Consequências positivas.** Revogação em segundos, caminho quente sem rede externa ao gateway.

**Consequências negativas.** TTL curto é obrigatório; um token revogado vale no máximo até o fim do cache de decisão (60 s), o que está aceito e documentado.

## ADR-019 — Autenticação fora dos serviços; confiança por mTLS e autorização fina no domínio

**Status.** Aceito (revisão de 2026-12: a asserção JWS assinada pela borda sai; a confiança passa a ser a identidade mTLS do gateway).

**Contexto.** O serviço precisa saber quem é o usuário sem validar JWT e sem ir à rede, e não pode aceitar cabeçalho forjado.

**Decisão.** O APISIX remove qualquer `X-SME-*` vindo do cliente e injeta `X-SME-Sub`, `X-SME-Escolas`, `X-SME-Escopos`, `X-SME-Coorte` e `X-Request-Id`. O middleware Django **só aceita esses cabeçalhos quando a conexão vem da identidade mTLS do APISIX** (política do Istio ambient; a service account do gateway é a única autorizada a chamar a API pública). Qualquer outra origem recebe 401. O serviço decide só o domínio: lotação na turma, período aberto, escola do aluno. Serviço-a-serviço usa client credentials do Keycloak, com audience do destino.

**Alternativas consideradas.** Manter asserção JWS assinada pelo gateway (funciona, mas acrescenta rotação de chave e verificação em cada serviço sem ganho, já que o mTLS prova a origem); repassar o JWT para o serviço validar (volta a autenticação para oito lugares).

**Consequências positivas.** Menos criptografia por requisição, nenhuma chave extra a rotacionar, falha fechada se a malha não provar a origem.

**Consequências negativas.** A política de mTLS vira parte do contrato de segurança: mudança nela passa por revisão e teste de contrato. Sem a malha ativa, o serviço recusa tudo (comportamento desejado, mas precisa de alerta).

## ADR-020 — Observabilidade obrigatória durante toda a migração, como gate de go/no-go e rollback

**Status.** Aceito.

**Contexto.** O legado não tem métrica confiável de volumetria nem de latência por rota. Sem esses números não há como provar que o serviço novo é igual ou melhor que o legado, nem decidir com critério se um corte avança ou volta. Num strangler de cerca de 12 meses, com coorte e CDC, a decisão de corte é a decisão mais arriscada do projeto.

**Decisão.**

- Instrumentar **legado e novo desde a Fase 0**, antes de qualquer extração: OpenTelemetry .NET (auto-instrumentação) no monolito, OpenTelemetry SDK no Django, OpenTelemetry Web/Grafana Faro no SPA React.
- Em cada cluster, só agentes: OpenTelemetry Collector (DaemonSet + gateway) e Prometheus em modo agent. Eles enviam para a observabilidade central no cluster `gestao`: Prometheus (métricas, por *remote write*), Loki (logs), Tempo (traces), Grafana (painéis) e Alertmanager. Entrada (APISIX), rede (Hubble), Ceph, CloudNativePG, RabbitMQ e Kubernetes de todos os clusters caem no mesmo Prometheus central. Um Prometheus pequeno no cluster `dr` vigia o central (*dead man's switch*). Trace context W3C do APISIX ao legado.
- Medir **volumetria** (req/s por rota, escola e janela do calendário, escritas/s no banco, mensagens/s, lag do CDC) e **performance** (p50/p95/p99, erro, saturação de pool e banco, Web Vitals).
- Baseline de 4–6 semanas do legado na Fase 0, incluindo uma janela de pico.
- **Go/no-go por número:** p95 do novo ≤ p95 do legado e ≤ meta; erro < 0,5%; lag do CDC < 30 s; divergência de reconciliação = 0; 2 semanas estáveis na coorte.
- **Rollback por flag em < 5 min:** 5xx > 1% por 5 min, p99 > 2× baseline ou lag do CDC > 5 min.
- Detalhe em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

**Alternativas consideradas.** Instrumentar só o novo (sem baseline não há comparação); APM proprietário (fere R2 e cria custo por host); APM SaaS (dado de telemetria fora do prédio, fere R1).

**Consequências positivas.** Corte e rollback deixam de ser opinião. O dimensionamento da plataforma on-prem sai de dado medido. O mesmo painel serve à operação depois da migração.

**Consequências negativas.** A stack exige retenção, custo de armazenamento e duas pessoas de plataforma para sustentá-la. Sem baseline, o calendário não anda: a Fase 0 é pré-requisito, não opcional. Log e trace têm de ser filtrados para não carregar dado pessoal (LGPD).

## ADR-021 — Rancher para controlar os clusters e RKE2 como distribuição

**Status.** Aceito (novo em 2026-12).

**Contexto.** Com Kubernetes próprio, alguém precisa criar, atualizar, dar acesso e enxergar quatro clusters (`gestao`, `prod`, `nao-prod`, `dr`) com duas pessoas de plataforma. A ferramenta precisa ser aberta e gratuita.

**Decisão.** **RKE2** (Apache-2.0) como distribuição em todos os clusters: conforme a CNCF, perfil CIS por padrão, etcd embutido, containerd, upgrade por versão. **Rancher** (Apache-2.0) como plano de controle da plataforma: provisiona e registra os clusters RKE2, orquestra upgrade com drenagem, centraliza RBAC com login pelo Keycloak, separa times em projetos, mostra saúde e eventos, e expõe API que o Terraform declara. Argo CD (no cluster `gestao`) entrega os workloads; o time de produto não precisa de acesso administrativo.

**Alternativas consideradas.**

- **OKD** (upstream aberto do OpenShift): completo e gratuito, mas mais pesado, acoplado ao Fedora CoreOS e com comunidade menor; o OpenShift pago está fora de R2.
- **Kubespray** ou **kubeadm** puro: instalam bem, mas não dão gestão de ciclo de vida, console nem RBAC central.
- **Talos Linux + Omni**: Talos é aberto e excelente; o Omni, que faz a gestão, é BSL.
- **Cluster API + Metal3**: poderoso e aberto, complexo demais para o tamanho do time.
- **k0s/k3s**: ótimos para borda e laboratório; RKE2 é a linha endurecida para produção do mesmo ecossistema.

**Consequências positivas.** Um console para todos os clusters, upgrade previsível, mesmo código do Rancher Prime sem pagar, comunidade grande. Suporte comercial existe se um dia for preciso, sem trocar o software.

**Consequências negativas.** O Rancher é ponto de gestão (não de dados): se o cluster `gestao` cair, os clusters de workload continuam rodando, mas upgrade, acesso centralizado, deploy e emissão de segredo novo esperam (o `gestao` também hospeda Argo CD, Harbor, GitLab CE e Vault, de propósito fora do `prod`). O Rancher precisa do próprio backup e de upgrade cuidadoso.

## ADR-022 — Cilium como CNI, com anúncio BGP do VIP de entrada

**Status.** Aceito (novo em 2026-12).

**Contexto.** Sem balanceador de nuvem, o IP de entrada e os serviços internos expostos (RabbitMQ, por exemplo) precisam de um mecanismo de VIP. A rede do cluster também precisa de política default-deny e de visibilidade.

**Decisão.** **Cilium** (Apache-2.0, eBPF) como CNI em todos os clusters: NetworkPolicy, Hubble para observar o fluxo, **LB-IPAM + BGP Control Plane** para anunciar VIPs ao roteador do datacenter (com ECMP entre nós). Compatível com o Istio em modo ambient (configuração documentada).

**Alternativas consideradas.** Canal/Calico (padrão do RKE2, bons; menos visibilidade nativa e exigiria MetalLB à parte); MetalLB em modo BGP ou L2 (alternativa se a rede não aceitar BGP com o Cilium); balanceador físico do datacenter (se existir, pode ficar na frente do VIP; não é necessário).

**Consequências positivas.** Rede, política, observabilidade e VIP num componente só.

**Consequências negativas.** Exige BGP configurado nos roteadores do datacenter (trabalho conjunto com a infra); upgrade do Cilium é sensível e vai primeiro para `nao-prod`.
