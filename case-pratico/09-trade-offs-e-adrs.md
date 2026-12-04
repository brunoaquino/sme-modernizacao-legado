# Trade-offs e registros de decisão

**Resumo.** As decisões abaixo estão aceitas. O conjunto troca um monolito .NET 6, que só escala em bloco, por microsserviços Django prontos para escalar, com os serviços e o banco transacional no ambiente on-premises que a SME já opera e uma **borda AWS gerenciada** (CloudFront + AWS WAF, Amazon API Gateway, Lambda Authorizer, ElastiCache for Redis) que autentica toda requisição antes de ela entrar na rede do datacenter ou do cluster. Os objetos (documentos oficiais, PDFs, backups, assets) ficam em **Amazon S3 `sa-east-1`**; a infraestrutura como código é **Terraform** e os segredos ficam no **HashiCorp Vault**; o cache é **Redis**. O que se ganha é escala por serviço, deploy sem derrubar a rede, autenticação fora dos serviços, descarte de tráfego inválido na borda e nenhum storage distribuído para operar no prédio. O que se paga é convivência longa com o legado, mais pipelines e consistência eventual entre serviços, dependência de um contrato AWS e do Direct Connect no caminho crítico, documentos de alunos (inclusive menores) e backups cifrados na AWS (parecer do DPO e DPA obrigatórios), licenças BSL (Terraform, Vault) e RSAL/SSPL/AGPL (Redis) que tensionam a restrição “somente software livre”, observabilidade distribuída, e a disciplina de não cortar em semana de matrícula. Para cada tensão há fallback documentado: APISIX + Keycloak on-prem no papel da borda (ADR-010), OpenTofu e OpenBao no lugar de Terraform e Vault (ADR-011), Valkey no lugar de Redis (ADR-012) e storage S3-compatível on-prem no lugar do S3 (ADR-013). Cada ADR registra a alternativa recusada e a conta que a escolha deixa aberta. São vinte registros, do ADR-001 ao ADR-020.

Diagramas oficiais (Lucid): ver a [galeria de diagramas](../README.md#diagramas).

## Tabela-resumo

| Decisão | O que se ganha | O que se paga |
|---|---|---|
| Strangler, não big bang | A matrícula não para para a troca; rollback por flag e por indicador | Convivência no ano 1 (cerca de 70–80% do tráfego no novo) e Fase 5 no ano 2 para avaliação, cadastro e desligamento; CDC, outbox e reconciliação nesse intervalo |
| Microsserviços por bounded context, prontos para escalar | Frequência, notas e matrícula escalam sem escalar boletim, PDF ou validação pública; banco isolado no que dói | Mais pipelines, mais clusters e consistência eventual; observabilidade distribuída e teste de contrato viram obrigação. Nanosserviço por tela continua fora |
| Django + DRF | Atende a migração de stack da instituição; ecossistema maduro | Mais verboso que Django Ninja; performance do ORM exige cuidado |
| React + Vite, SPA modular, sem microfrontend | Continuidade com o React legado, um pipeline, componentes reaproveitáveis, convivência rota a rota | Bundle maior no caminho crítico; mitigado com code splitting, orçamento no CI e cache no CloudFront |
| Serviços e banco on-prem + borda AWS e S3 gerenciados (visão alvo) | Autenticação e WAF antes do datacenter; banco transacional de aluno continua no prédio; objeto sem storage distribuído para operar | Contrato AWS, DPA e parecer do DPO (borda e S3 com documentos); tensão declarada com R1 e R2; fallback 100% on-prem e OSS precisa ficar ensaiado |
| Kubernetes on-prem existente | A proposta usa a plataforma que a SME já opera, com GitOps e canário, e não abre outro projeto de cluster | Distribuição e capacidade ficam com a infra; este case não dimensiona o on-prem |
| RabbitMQ + Debezium Server | Assíncrono com poucas peças; Kafka fica adiado com critério | Sem replay longo; ordem é por partição, não global |
| PostgreSQL com pool, HA e partição | Continua o banco que a casa já sabe; RPO 0 no sítio | O primário de frequência (e o de notas) é vertical; 1.500 escritas/s no diário não se resolvem com mais um pod web |
| API Gateway (HTTP API) + Lambda Authorizer, no lugar do APISIX como gateway principal | Token inválido morre na borda; serviço não valida JWT; borda gerenciada e Multi-AZ | Serviço proprietário; cold start a mitigar; WAF tem de ficar no CloudFront (HTTP API não associa WAF) |
| ElastiCache Redis na borda + cache de decisão do API Gateway | Authorizer sem ida ao Keycloak no caminho quente; revogação em segundos | Um cluster gerenciado a mais; TTL curto é obrigatório para não aceitar token revogado |
| Autenticação fora dos serviços (asserção de identidade da borda) | Serviço Django faz só autorização de domínio, sem rede para validar identidade | Contrato de cabeçalho vira interface crítica; rotação de chave da asserção é processo |
| APISIX como ingress interno e fallback OSS | Fase 0 sem contrato AWS; shadow e mTLS ao legado; contingência se a região cair | Dois pontos de rota para manter coerentes (borda e ingress) |
| Terraform e HashiCorp Vault | Maturidade, ecossistema de providers e módulos, conhecimento do mercado e do time; Vault para segredo dinâmico, PKI do mTLS e integração com Kubernetes | Licença BSL 1.1 (não OSI) tensiona R2; fallback OpenTofu e OpenBao, compatível |
| Redis (ElastiCache for Redis e Redis on-prem) | Padrão de mercado, compatível com django-redis e Celery, gerenciado Multi-AZ na borda | Licença do Redis mudou (RSAL/SSPL no 7.4; AGPL a partir do 8) e tensiona R2; fallback Valkey, compatível por protocolo |
| Amazon S3 (`sa-east-1`) | 11 noves de durabilidade, versionamento, Object Lock (WORM), lifecycle para Glacier, nada de storage distribuído on-prem | Documento de aluno e backup passam a ficar na AWS: LGPD, DPA, parecer do DPO, egress, dependência do enlace; tensiona R1 |
| Linkerd | mTLS sem o peso do Istio | Mais um componente para atualizar |
| Direct Connect redundante como caminho principal, VPN de backup | A borda alcança o núcleo com latência previsível e SLA | Prazo de operadora (a VPN cobre a Fase 1); circuito custa além da porta |
| RDS for PostgreSQL, se houver AWS | Mesma engine do datacenter | Mais lento de failover do que Aurora, de propósito |
| Observabilidade como gate (OpenTelemetry, Grafana) | Legado e novo comparáveis desde a Fase 0; go/no-go e rollback por número; borda AWS no mesmo painel | Stack para duas pessoas de plataforma sustentarem; sem baseline o calendário não anda |

## ADR-001 — Strangler Fig, em vez de reescrever de uma vez ou só otimizar o monolito

**Status.** Aceito.

**Contexto.** O sistema cai em matrícula, lançamento de notas e fechamento de bimestre. Qualquer alteração pequena exige subir a aplicação inteira. Um big bang que interrompesse esses períodos é exatamente o que o edital manda evitar. Ao mesmo tempo, otimizar o .NET 6 esbarra no fim de suporte (novembro de 2024) e na decisão da instituição de ir para Django.

**Decisão.** Estrangular o monolito no calendário letivo, num plano de cerca de 12 meses para o grosso do tráfego. A Fase 0 (mar–abr) estabiliza, instrumenta e mede. A Fase 1 (abr–mai) funda CI/CD, Keycloak, mensageria, CDC em sombra e a borda em pass-through. A Fase 2 (jun–set) extrai o diário, com sombra de leitura em junho, ensaio no recesso de julho e piloto de escrita em agosto. A Fase 3 (ago–dez) extrai a matrícula a tempo de a janela de janeiro rodar no novo. A Fase 4 (out–dez) extrai documentos e relatórios antes da emissão de fim de ano. Avaliação e cadastro ficam no legado ao fim do ano 1 e saem na Fase 5, no ano 2 (estimado M13–M18). O legado permanece em produção, atrás da mesma fachada (APISIX na Fase 0; borda AWS a partir da Fase 1), até cada rota zerar. Go/no-go e rollback de cada corte usam os indicadores da observabilidade (ADR-020).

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
- Emissão e validação pública são dois serviços. A emissão é CPU, fila e dado completo. A validação é leitura pública, payload mínimo, cacheável no CloudFront. Rajada de QR não abre conexão no banco que assina PDF.
- Cadastro (rede, escola, turma, aluno, servidor), matrícula (vaga, matrícula, transferência), avaliação (boletim, fechamento, histórico) e relatórios (mart, Censo, gerencial) permanecem um serviço cada. Separá-los ou quebraria a transação local (fechamento grava boletim e histórico juntos), ou criaria salto síncrono no caminho quente (cadastro), ou duplicaria o mesmo pipeline (certificado e declaração; o mart). O que escala à parte nesses quatro é o worker, não um nono domínio.

Se um subdomínio desses quatro crescer, ele vira outro microsserviço a partir do mesmo template. O gatilho é medição: pico, SLO ou fronteira de segurança que o HPA do worker não isola. Não se abre serviço por tela.

**Alternativas consideradas.**

- Monólito modular único, um Django com apps para todos os contextos. Preserva a transação e a simplicidade, e devolve a escala em bloco: o relatório pesado e a matrícula voltariam a derrubar a frequência, que é o problema 5 do edital. Recusado.
- Macrosserviço com apps internos (a decisão anterior: `svc-diario` com apps `frequencia` e `notas`, `svc-documentos` com apps `emissao` e `validacao`). Menos pipelines, e o incidente continua compartilhado: pool, deploy e CPU. A nota e a frequência não precisam da mesma transação. Cada lançamento commita no seu banco e publica o seu evento; a avaliação junta os dois na projeção. Recusado.
- Nanosserviço por caso de uso (dezenas: “lançar frequência”, “calcular média”, “abrir turma”). O time de ~8–10 pessoas não opera trinta contratos, trinta on-calls e trinta bancos mesmo com plataforma boa, e o custo de consistência não se paga onde não há pico nem fronteira de segurança diferente. Recusado. Oito não é trinta.

**Consequências positivas.** Frequência escala e falha sem levar nota, cadastro, boletim ou PDF. O banco de frequência tem partição e disco à altura do volume, sem impor isso ao Keycloak nem à nota. A página pública de validação absorve rajada sem o processo do WeasyPrint. Dá para explicar a fronteira a um PM: um subdomínio, um serviço, um banco.

**Consequências negativas.** O custo operacional sobe de verdade. São oito pipelines, oito imagens, oito HPAs, oito bancos, e três clusters PostgreSQL dedicados (frequência, notas, matrícula) onde antes bastavam dois (diário e matrícula). Consistência entre frequência, notas e avaliação é eventual: boletim atrasa segundos, e isso é métrica, não join. Observabilidade distribuída deixa de ser opcional: um 5xx da escola atravessa borda, API e banco, e sem trace o plantão não acha o serviço. Teste de contrato entra no CI de cada serviço; sem ele, um campo removido quebra o consumidor em silêncio. O squad pequeno pode se perder em plataforma em vez de regra de negócio.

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

**Decisão.** Um SPA em React, TypeScript e Vite, modular por feature (`src/features/diario`, `src/features/matricula`, `src/shared/ui`, rotas lazy). React Router, TanStack Query, React Hook Form com Zod, `oidc-client-ts` (Authorization Code + PKCE no Keycloak), Dexie/IndexedDB para o rascunho offline do diário. Teste com Vitest, Testing Library e Playwright. Design system próprio, com componentes extraídos e evoluídos do React legado. Build estático servido por S3 + CloudFront (OAC). Code splitting por rota e orçamento de bundle no CI. Substituição rota a rota, no mesmo domínio: o behavior do CloudFront escolhe o SPA novo ou o SPA legado. Licenças permissivas (MIT e Apache-2.0), sem royalty. Instrumentação de navegador (OpenTelemetry Web, Grafana Faro, Web Vitals) no mesmo caminho do ADR-020.

**Alternativas consideradas.**

- SvelteKit. Bundle menor e boa pegada em máquina fraca. Descartado: trocar de framework no strangler obriga o time a operar duas UIs, joga fora componente e conhecimento do React legado, e reduz o mercado de contratação. O bundle do React se mitiga com code splitting, orçamento no CI e cache longo no CloudFront.
- Angular. Estrutura opinativa e pesada para um time pequeno cuja tela é, na maior parte, formulário e tabela.
- Next.js com SSR. Pediria um farm Node para uma área logada cujo valor está no rascunho offline e no artefato estático. O S3 + CloudFront já entregam o SPA e a página pública de validação.

**Consequências positivas.** Um framework só, do legado ao novo. Componente e vocabulário reaproveitáveis. Um pipeline de frontend, um design system, code splitting do Vite. A escola troca de página na borda sem carregar dois runtimes. Contratação no maior mercado de UI.

**Consequências negativas.** O bundle é maior do que o de um framework que compila sem runtime. Mitigação: chunk por rota, orçamento no CI, cache longo no CloudFront, e o diário não baixa o restante do sistema. A disciplina de modularização é regra de ESLint, senão o SPA repete o monolito em pasta. Reavaliar microfrontend se o front passar de ~150 mil linhas, se mais de três squads de frontend tiverem o deploy independente bloqueado, ou se uma rota exigir tecnologia heterogênea na mesma sessão — critérios em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

## ADR-005 — Não adotar microfrontend

**Status.** Aceito.

**Contexto.** O edital pede avaliar ganhos e riscos de microfrontend. A avaliação completa, com o que seria ganho real e por que ele não aparece aqui, está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md). Este registro só crava a decisão para o resto da arquitetura não divergir.

**Decisão.** Não adotar microfrontend. Um único SPA React modular, com pastas por feature (`src/features/matricula`, `src/features/diario`, …) e lazy loading por rota. A convivência com o SPA React legado é por link e por rota na borda (CloudFront/API Gateway; APISIX na Fase 0), com o mesmo SSO e o mesmo cabeçalho. Isso é mecanismo temporário de strangler, não composição em runtime. Module Federation seria tecnicamente fácil, porque os dois lados são React, e continua recusada: o time não tem squads de frontend, e a composição em runtime piora TTI, pipeline e sessão na rede da escola.

**Alternativas consideradas.** Module federation ou web components por contexto, para “times autônomos”. O programa tem um squad de produto e 1–2 pessoas de frontend, não vários frontends independentes. Microfrontend adicionaria pipeline, contrato de design e falha de carregamento parcial em rede escolar ruim, para um paralelismo que o organograma não tem. O mesmo framework não muda essa conta.

**Consequências positivas.** Um build, um deploy de front, uma versão de design system, um lugar para corrigir acessibilidade. A escola não fica com metade da tela nova e metade antiga por falha de um remote.

**Consequências negativas.** O frontend é um artefato só: quem altera o diário publica o mesmo app que contém a matrícula. A mitigação é a modularização por rota, o orçamento de bundle e o canário, não um segundo app. Se os critérios de reavaliação do documento 07 se tornarem verdade, esta ADR se reabre.

## ADR-006 — Serviços e banco on-premises, com borda AWS e S3 na visão alvo

**Status.** Aceito (revisado: a AWS deixou de ser só extensão opcional e passou a ser a borda de entrada recomendada; ver ADR-017 a ADR-019).

**Contexto.** O edital diz que o sistema é on-premise e que qualquer solução só pode possuir software de código aberto, livre de licença. A apresentação também pede integração entre on-premises e nuvem. A revisão da proposta concluiu que o maior ganho da nuvem não é DR nem bursting, e sim tirar autenticação, WAF e absorção de tráfego inválido de dentro do datacenter e dos serviços, e deixar de operar um storage de objetos distribuído no prédio. Isso tensiona a leitura literal do edital (R1 e R2) e precisa ser dito à banca. As tensões são quatro: borda AWS, S3 com documentos de alunos (ADR-013), Terraform e Vault sob BSL (ADR-011) e Redis com licença alterada (ADR-012).

**Decisão.** Serviços Django, workers e bancos PostgreSQL no datacenter, empacotados de forma que o mesmo chart caiba em Kubernetes de nuvem; o software de aplicação e de plataforma continua sem custo de licença, com as exceções de licença declaradas nos ADR-011 e ADR-012. Na visão alvo, a entrada é uma borda AWS `sa-east-1` gerenciada (CloudFront + WAF, API Gateway, Lambda Authorizer, ElastiCache Redis, VPC Link + ALB) ligada ao datacenter por Direct Connect redundante (passo 1). Os objetos (PDF oficial, backup, asset) ficam em Amazon S3 `sa-east-1` (ADR-013). Mover serviços para EKS e dados para RDS é um passo 2 opcional, com parecer do DPO. DR na AWS continua como antes. Na AWS, só engine compatível com o que já roda localmente (PostgreSQL comunitário no RDS, Redis no ElastiCache, API S3).

**Parágrafo de compliance (honesto).** CloudFront, API Gateway, Lambda, ElastiCache e S3 são serviços proprietários e gerenciados. O TLS do usuário termina na AWS, então dado de aluno **transita** pela nuvem. Além disso, com o S3 (ADR-013), **documentos oficiais emitidos e backups cifrados passam a ficar armazenados na AWS `sa-east-1`**: o banco transacional continua no prédio, mas “dado de aluno só on-prem” deixou de ser verdadeiro. Terraform e Vault (BSL 1.1) e Redis (RSAL/SSPL no 7.4; AGPL a partir do 8) não cabem na leitura estrita de “software livre” (ADR-011 e ADR-012). Se a instituição exigir 100% on-prem e 100% software livre, o fallback é o desenho anterior, mantido documentado e ensaiado: APISIX + Coraza on-prem validando o JWT do Keycloak, com o mesmo contrato de cabeçalhos `X-SME-*` (ADR-010); storage S3-compatível on-prem no lugar do S3 (ADR-013); OpenTofu e OpenBao (ADR-011); Valkey (ADR-012). Os serviços Django não mudam entre os dois modos, porque falam API S3, protocolo Redis e HCL compatíveis.

**Alternativas consideradas.**

- Cloud-native só na AWS (EKS, Aurora, SQS, serviços gerenciados de ponta a ponta). Descarta o edital no primeiro dia e coloca o banco de dado de menor como processamento primário fora da casa. Também prende a engine (Aurora, SQS) a um fornecedor. O S3 e o ElastiCache entram porque o protocolo é aberto (API S3, protocolo Redis) e a saída é trocar o endpoint.
- Só on-premises, recusando até DR na nuvem. Atende o edital e é o modo padrão deste desenho. Perde a opção de um sítio de recuperação quando a instituição não tem segundo prédio. Por isso a nuvem fica desenhada e desligada, não ignorada: ligar é decisão de risco e de DPA, não um retrabalho de arquitetura.

**Consequências positivas.** Nenhuma licença paga de software (R$ 0; a nuvem é consumo, não licença). Portabilidade real (as imagens são multi-arch desde o início, para Graviton não virar projeto paralelo). Residência primária do banco transacional no prédio da rede (os objetos ficam no S3 da região Brasil, com as mitigações do ADR-013). Se, no ano 2, o bursting for autorizado, ele usa a mesma imagem. A capacidade do ambiente existente se ajusta pela medição (ADR-020); este case não dimensiona o on-prem.

**Consequências negativas.** A SME já opera o ambiente on-prem (plataforma e banco; o objeto passa para o S3, ADR-013). Este case usa esse ambiente e não redesenha control plane nem sítio. O time pequeno paga a padronização (GitOps, template de serviço) com as duas pessoas de plataforma, não com um SRE por ferramenta. DR geográfico não existe até a opção A (segundo prédio) ou B (AWS) ser aprovada: o RPO 0 cobre falha de nó no sítio, não incêndio no prédio. A borda AWS e o S3 exigem DPA, parecer do DPO e Direct Connect antes de carregar o tráfego de pico e de receber documentos e backups; até lá, a Fase 0 e o fallback on-prem seguram a operação.

## ADR-007 — Kubernetes on-prem existente

**Status.** Aceito (revisado: a proposta não escolhe distribuição nem modela o cluster).

**Contexto.** O canário, o GitOps e a infraestrutura como código fazem parte do que a solução tem de demonstrar. O ambiente on-premise já existe e está em produção. A SME, ou o time de infraestrutura dela, já opera a plataforma de containers. Este case não abre um projeto de datacenter.

**Decisão.** Os serviços Django, os workers e as peças de plataforma que couberem em container (Keycloak, RabbitMQ, Debezium, o Redis da aplicação, a stack de observabilidade) rodam no Kubernetes on-prem existente. Entrega por GitOps (Argo CD) e canário (Argo Rollouts). HPA no serviço web e KEDA no worker, com o cron do calendário letivo. A distribuição, os pools, o control plane e a capacidade são do time de infraestrutura da SME. Este case não dimensiona o on-prem. k3s pode existir na máquina do desenvolvedor; produção é o cluster que a SME já opera.

**Alternativas consideradas.**

- Desenhar um cluster novo (control plane, pools e nós) como parte desta proposta. Recusado: o ambiente existe, e capacidade sem a medição da Fase 0 vira chute. A infra ajusta nó e pool com o baseline e com o ensaio k6.
- VMs com Docker Compose (ou systemd) por serviço. Menos peças, e devolve escala manual e deploy sem canário. Para um serviço só seria honesto. Para oito microsserviços Django, cada um com API e worker, fila e autoscaler de calendário, Compose vira o monolito operacional de volta.
- OpenShift. Bom produto, e a subscrição contraria “livre de licença”.
- Trocar a distribuição que a SME já opera por outra, neste case. Recusado. Portabilidade de chart importa para o passo 2 opcional em EKS; a escolha da distribuição on-prem não é entregável desta proposta.

**Consequências positivas.** A mesma API de Kubernetes do EKS opcional. Canário, orçamento de disrupção e quota por namespace são prática de entrega. Nenhuma licença nova de control plane.

**Consequências negativas.** Upgrade de Kubernetes continua sendo pauta da infra, não um botão deste projeto. O time de produto precisa das duas pessoas de plataforma para GitOps, canário e observabilidade, mesmo com o cluster já existente. Se a SME ainda não tiver Kubernetes e a infra tiver de prover um, o prazo da Fase 1 depende dessa provisão: é premissa de ambiente, não um desenho de capacidade feito aqui.

## ADR-008 — RabbitMQ e Debezium Server; Kafka adiado; SQS fora do núcleo

**Status.** Aceito.

**Contexto.** Há pico sazonal, não um rio contínuo de evento. O assíncrono necessário é fila de trabalho (Celery), evento de domínio entre poucos contextos, e CDC durante a convivência. O brief fixa o limiar para reabrir Kafka: acima de ~10 mil eventos por segundo sustentados, ou necessidade de replay longo.

**Decisão.** RabbitMQ (MPL 2.0), quorum queues, três nós. Debezium Server (Apache 2.0) com sink RabbitMQ para o CDC do legado. Outbox nos serviços Django. SQS não é barramento do produto.

**Alternativas consideradas.**

- Kafka. Replay e retenção longa são melhores, e o custo de operar cluster, partição e Kafka Connect não cabe no time antes de o volume exigir. Adiar é a decisão; o critério de reabertura está num número, não num humor.
- SQS (e SNS). Serviço proprietário. No núcleo, viola o edital. Na extensão AWS, introduzir SQS faria o worker da nuvem falar uma API que o datacenter não tem. Se um dia houver worker na AWS, ele fala com o RabbitMQ — on-premises ou Amazon MQ for RabbitMQ — e o código do Celery não muda.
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

**Consequências positivas.** Corrige a queda de conexão sem magia. Relatório sai do OLTP. Failover automático abaixo de um minuto. A mesma engine na extensão RDS, se ela existir.

**Consequências negativas.** Réplica síncrona aumenta latência de commit. Se o p95 de escrita estourar 500 ms por causa do sync, o ajuste é disco e rede do ambiente existente, a cargo da infra, não desligar o sync — o RPO 0 é requisito. Partição por ano letivo exige cuidado de índice e de retenção; subpartição, se a medição a pedir, multiplica esse cuidado. PgBouncer em modo transação exige que a aplicação não dependa de estado de sessão: isso entra no template Django e num teste do legado na fase 0.

## ADR-010 — Apache APISIX: fachada da Fase 0, ingress interno e fallback 100% OSS

**Status.** Aceito, com papel revisado. Deixou de ser o gateway principal da visão alvo (substituído pela borda AWS, ADR-017).

**Contexto.** A Fase 0 precisa de uma fachada na frente do legado já no primeiro mês, sem esperar contrato AWS: WAF, rate limit e roteamento strangler. Depois, o tráfego que chega pela borda AWS ainda precisa de um ingress no Kubernetes on-prem existente, de espelhamento de leitura (shadow) e de mTLS com o legado em VM. E a proposta precisa de um plano B crível se a borda gerenciada for vetada. O ingress-nginx foi aposentado em 2026 e não entra no desenho.

**Decisão.** Apache APISIX (Apache 2.0) com APISIX Ingress Controller e Gateway API, em três papéis:

1. **Fase 0:** fachada em VM na frente do legado, com Coraza + OWASP CRS. Nenhuma dependência de AWS.
2. **Visão alvo:** ingress interno do Kubernetes on-prem existente. Recebe só tráfego que já passou pela borda AWS; **não autentica** no caminho normal. Mantém shadow de GET, `api-breaker` e mTLS até o legado.
3. **Contingência e fallback de compliance:** com Route 53 apontando para o IP público on-prem (runbook) ou se a instituição exigir 100% OSS, o APISIX volta a validar o JWT do Keycloak, aplicar WAF e rate limit, e injeta o mesmo contrato `X-SME-*`. Essa configuração vive no Git e é ensaiada a cada semestre.

**Alternativas consideradas.**

- Kong OSS. O corte entre a edição aberta e a enterprise tira da edição livre justamente recursos que a fachada usaria sem susto (o desenho não deve depender de plugin pago). APISIX mantém o conjunto necessário na licença Apache.
- Traefik. Mais simples de começar, mais fraco como ponto único de WAF, de espelhamento de shadow e de política de strangler. Bom ingress; gateway de migração incompleto para este caso.
- NGINX puro na frente, mais um ingress por dentro. Duas configurações de rota para a mesma migração. A rota de aplicação é uma só, no APISIX.

**Consequências positivas.** A Fase 0 entrega proteção sem contrato de nuvem. O fallback 100% OSS é real, não um slide: é o mesmo produto que já roda como ingress. A rota do strangler não se espalha em annotation de cada serviço. Licença Apache, sem subscrição.

**Consequências negativas.** Duas camadas de rota (borda AWS e ingress interno) precisam ficar coerentes: ambas saem do mesmo repositório GitOps e o teste de contrato de rota roda no pipeline. O modo de contingência, se não for ensaiado, apodrece. O etcd do APISIX não é o etcd do Patroni nem o da plataforma Kubernetes.

## ADR-011 — Terraform e HashiCorp Vault, no lugar de OpenTofu e OpenBao

**Status.** Aceito (revisado: substitui a decisão anterior por OpenTofu e OpenBao, que passam a fallback).

**Contexto.** A solução precisa de infraestrutura como código para dois mundos: o ambiente on-premises existente (namespaces, charts, Keycloak, filas, políticas) e o módulo AWS da borda (CloudFront, WAF, API Gateway, authorizer, ElastiCache, S3, VPC Link, ALB, Direct Connect). Também precisa de um cofre de segredos com credencial dinâmica de banco, rotação, trilha de auditoria, uma autoridade de certificação para o mTLS entre serviços e integração nativa com Kubernetes. Terraform e Vault são o padrão de mercado nessas duas funções: ecossistema de providers e módulos (AWS, Kubernetes, Helm, Vault, Keycloak, GitLab), documentação, exemplos, profissionais disponíveis e conhecimento prévio do time. O provider AWS e o suporte a serviços novos chegam primeiro ao Terraform.

**Licença, dita sem rodeio.** Desde agosto de 2023, Terraform (a partir da 1.6) e Vault (a partir da 1.15) estão sob **Business Source License 1.1**. BSL é *source available*, **não é licença aprovada pela OSI**. O uso em produção, inclusive interno e sem taxa, é permitido; a restrição é oferecer produto competitivo com a HashiCorp, o que a SME não faz. Mesmo assim, a leitura estrita de “somente software de código aberto, livre de licença” (R2) fica tensionada, e isso vai à governança junto com a borda AWS e o S3. A HashiCorp foi adquirida pela IBM em 2025: o risco de mudança de licença ou de política comercial não é zero e é parte do trade-off.

**Decisão.**

- **Terraform** (edição Community, CLI, sem HCP Terraform pago) para IaC do on-premises e do módulo AWS. Estado remoto cifrado e com lock: backend do GitLab para o módulo on-prem; bucket S3 com versionamento, KMS e lock por arquivo para o módulo AWS. O módulo AWS vive no mesmo repositório, em diretório e pipeline próprios, com credencial própria por OIDC (sem chave estática); o pipeline on-prem não o executa.
- **HashiCorp Vault** (edição Community) como cofre primário do ambiente on-prem, em três nós com armazenamento integrado (Raft). Papéis: segredos dinâmicos de PostgreSQL com TTL curto; PKI interna (autoridade intermediária que emite o certificado-âncora do Linkerd e os certificados de serviço, com rotação); autenticação por Kubernetes (ServiceAccount) e por AppRole no CI; transit para cifragem de campo e para o HMAC de pseudonimização da telemetria; **secrets engine AWS** para credencial de curta duração de acesso ao S3 pelos workloads on-prem (ADR-013). Injeção por External Secrets Operator.
- **Selo (unseal) local.** Shamir com custódia da secretaria, ou transit on-premises. O KMS da AWS não abre o cofre primário: se abrisse, o datacenter não subiria sem a nuvem.
- **AWS Secrets Manager continua onde a AWS o consome nativamente na borda**: chave privada da asserção de identidade (ADR-019), segredo `x-origin-verify` e senha mestre do RDS. Sem contradição: Secrets Manager guarda o que o serviço AWS gerencia; o Vault é a fonte de segredo de aplicação e de PKI. O External Secrets Operator lê do Vault pelo enlace privado, e nada é duplicado entre os dois.

**Alternativas consideradas.**

- **OpenTofu e OpenBao (MPL 2.0, forks sob a Linux Foundation).** Resolvem a licença, e por isso são o **fallback oficial**: o OpenTofu lê o mesmo HCL e o mesmo estado do Terraform (dos tempos da 1.5/1.6, com divergência crescente de recursos novos), e o OpenBao nasceu como fork do Vault 1.14, com API compatível **[Assunção a validar: migração direta só se a versão do Vault ficar na base do fork; acima dela o caminho exige ensaio]**. Descartados como escolha por ecossistema, maturidade e disponibilidade de gente: menos providers de terceiros testados, menos material e menos mercado. O ADR fica reaberto se a governança ou o jurídico decidir que BSL é inaceitável.
- **AWS CloudFormation ou CDK.** Só cobrem a AWS; o ambiente on-prem ficaria com outra ferramenta e outra linguagem.
- **AWS Secrets Manager como único cofre.** Atende a borda, mas não cobre o on-prem com credencial dinâmica, PKI nem Kubernetes sem o enlace estar de pé. Mantido só no escopo acima.
- Segredo em variável de CI e em Secret nativo do Kubernetes, sem cofre. Aceitável em dev. Em produção não há rotação, não há trilha e o Secret fica à mostra de quem tem acesso ao etcd. Recusado.
- SOPS com age, arquivos cifrados no Git. Bom complemento para um punhado de valores, fraco para rotação dinâmica e para auditoria. Não substitui o cofre.

**Consequências positivas.** Ecossistema e conhecimento do mercado e do time: onboarding e contratação mais simples, mais módulos prontos, suporte imediato a recurso novo da AWS. Segredo dinâmico e PKI do mTLS no mesmo produto, integrados ao Kubernetes. Integração nativa com a AWS (provider, secrets engine, OIDC). O selo do Vault fica no datacenter, então o cofre abre sem a AWS. A migração para OpenTofu e OpenBao existe e está documentada.

**Consequências negativas.** Licença BSL 1.1: não é OSI, tensiona R2 e depende da política futura de um fornecedor. Risco de lock-in de recurso que a HashiCorp deixar só na edição paga (replicação, namespaces e outros recursos do Vault Enterprise não entram no desenho). Providers e versões precisam ser fixados no Git. A custódia Shamir do unseal é processo de gente: se as chaves morarem na gaveta de uma pessoa só, o cofre é um incidente esperando férias. O jurídico precisa registrar o parecer sobre BSL antes de a Fase 1 depender dessas ferramentas; sem o parecer, o fallback é acionado.

## ADR-012 — Redis, no lugar de Valkey

**Status.** Aceito (revisado: substitui a decisão anterior por Valkey, que passa a fallback).

**Contexto.** O desenho precisa de cache, lock, rate limit por escola, chave de idempotência e, na borda, de JWKS compartilhado e denylist de sessão para o authorizer. Redis é o padrão de mercado para isso: o time conhece, a operação é conhecida, e as bibliotecas do ecossistema Django o tratam como destino de primeira classe (`django-redis` para cache e sessão, backend de resultado e utilitários do Celery, bibliotecas de rate limit e de lock distribuído). O ElastiCache for Redis entrega a mesma engine gerenciada, Multi-AZ, com failover automático, TLS, RBAC e KMS.

**Licença, dita sem rodeio.** O Redis deixou a licença BSD em 2024: as versões 7.4 a 7.8 saem sob **RSALv2 ou SSPLv1**, nenhuma aprovada pela OSI; a partir do Redis 8 (2025) volta a existir a opção **AGPL-3.0**, que é open source, com copyleft de rede, ao lado das duas anteriores. O uso interno, sem taxa, é permitido em todas elas; a restrição da RSAL e da SSPL é oferecer o Redis como serviço gerenciado a terceiros, o que a SME não faz. Uma aplicação que só fala o protocolo com um Redis não modificado não vira obra derivada. Ainda assim, a licença mudou uma vez e pode mudar de novo, e a leitura estrita de R2 fica tensionada. A linha de licença do ElastiCache é problema da AWS, mas a engine e a versão oferecidas por ela condicionam o que roda na borda **[Assunção a validar: o ElastiCache oferece Redis OSS até a linha 7.x sob BSD e orienta as versões novas para Valkey; confirmar a versão disponível na criação do cluster]**.

**Decisão.**

- **ElastiCache for Redis**, Multi-AZ, 1 primário + 2 réplicas em 3 AZs, TLS, RBAC e KMS, para o cache da borda (ADR-018).
- **Redis on-premises** (Redis Community / Open Source 8, na opção AGPL-3.0 quando a versão permitir; versão fixada no Harbor) em Sentinel com três nós, para o cache da aplicação. Cluster mode só com gatilho medido (dataset acima de ~32 GB ou mais de ~100 mil operações por segundo sustentadas).
- Biblioteca de cliente `redis-py` e `django-redis`; Celery usa RabbitMQ como broker (ADR-008) e o Redis apenas onde o resultado ou o cache pedir.
- **O Redis não é sistema de registro.** Sessão pode, nota não: se o cache some, a aplicação reconstrói a partir do PostgreSQL.

**Alternativas consideradas.**

- **Valkey (BSD-3-Clause, Linux Foundation).** Fork do Redis 7.2.4, licença permissiva, governança neutra e suportado pelo ElastiCache. É o **fallback oficial**: protocolo e comandos compatíveis, troca por endpoint e imagem, sem mudar `django-redis` nem Celery. Descartado como escolha porque o Redis é o que o mercado e o time operam hoje, e porque a decisão de produto prioriza o padrão de mercado; volta a ser a escolha se a governança vetar a licença do Redis, ou se o preço e a disponibilidade de versão no ElastiCache favorecerem o Valkey **[Assunção a validar na calculadora: a AWS costuma precificar o nó Valkey abaixo do Redis OSS]**.
- KeyDB ou outro fork menor. Comunidade pequena e alinhamento incerto com o ElastiCache.
- Memcached. Sem estruturas de dados, sem persistência e sem replicação: não serve para denylist, lock e idempotência.
- DynamoDB para a denylist da borda. Serverless, mas com mais latência por chamada e outro modelo de dado.
- Cache só no PostgreSQL (tabela `UNLOGGED` ou materialized view). Tira uma peça e devolve ao banco que estamos protegendo a carga do cache. Recusado como cache de borda e de sessão.

**Consequências positivas.** Padrão de mercado, conhecimento do time, compatibilidade total com `django-redis` e Celery. ElastiCache gerenciado e Multi-AZ na borda, sem operar failover. Sentinel é compreensível para o tamanho do time. Fallback de baixo custo, por protocolo.

**Consequências negativas.** Licença em RSAL/SSPL (7.4 a 7.8) ou AGPL (8+): não é BSD, tensiona R2, e a opção AGPL traz copyleft de rede. Uma versão nova do Redis pode trazer nova licença; a versão é fixada e revisada a cada release. A paridade de versão entre o Redis on-prem e o do ElastiCache não é garantida: o código não pode depender de comando exclusivo de uma versão. O ElastiCache custa mais que operar o cache no cluster existente, e é mais um serviço pago por uso.

## ADR-013 — Amazon S3, no lugar de Ceph via Rook e MinIO

**Status.** Aceito (revisado: substitui a decisão anterior por Ceph via Rook, que passa a alternativa descartada e base do fallback on-prem).

**Contexto.** O sistema guarda objetos que precisam de durabilidade longa e de imutabilidade: certificados, declarações, históricos e boletins em PDF assinado (guarda legal), backup e WAL do pgBackRest, trilha de auditoria exportada e os assets do SPA. Operar no prédio um storage distribuído (Ceph via Rook ou MinIO) é trabalho de infraestrutura que o time pequeno não deveria assumir, e a edição comunitária do MinIO entrou em modo de manutenção em 2025. A AWS já está na proposta (borda, ADR-017 a ADR-019), e o S3 é o serviço de objeto de referência do mercado, com a API que o pgBackRest, o Harbor, o Django (`django-storages`) e o CloudFront já falam.

**Decisão.** **Amazon S3 em `sa-east-1`** como armazenamento de objeto único da solução, com buckets separados por finalidade:

| Bucket | Conteúdo | Proteção |
|---|---|---|
| `documentos` | PDF oficial assinado (certificado, declaração, histórico, boletim) | Privado; versionamento; **Object Lock** (WORM) com retenção na guarda legal que o jurídico cravar; lifecycle para S3 Glacier depois do período de consulta frequente |
| `backups` | Repositório do pgBackRest (base e WAL), cópia da trilha de auditoria | Privado; versionamento; Object Lock em modo governança (compliance, quando o jurídico fechar a retenção); lifecycle para Glacier além da janela de PITR |
| `assets-spa` | Build estático do React | Privado; CloudFront com Origin Access Control; cache longo |

- **Cifra:** SSE-KMS com chave gerenciada pela SME (CMK) em `sa-east-1`, sem réplica de chave para fora do Brasil. Block Public Access em todos os buckets; política negando acesso sem TLS e fora do VPC endpoint.
- **Caminho de rede:** Direct Connect (interface virtual privada) com **VPC endpoint de interface do S3 (PrivateLink)**; a VPN é o backup. O tráfego dos serviços on-prem para o S3 não sai pela internet.
- **Identidade:** credencial de curta duração emitida pelo Vault (secrets engine AWS) ou IAM Roles Anywhere, com papel mínimo por serviço (`svc-documentos` grava em `documentos`; `svc-validacao` só lê o necessário). Nada de chave estática no Git.
- **Chave de objeto sem dado pessoal:** nome por identificador opaco, nunca nome de aluno ou CPF.
- **Validação pública:** o CloudFront entrega, por Origin Access Control e URL de curta duração, só o que a regra de validação permite expor, depois de o `svc-validacao` confirmar o código. A página pública continua lendo a projeção mínima, nunca o bucket de documentos direto.
- **Fase 0:** o backup do pgBackRest segue no repositório que a infra já opera; a migração para o S3 acontece depois do DPA e do parecer do DPO (Fase 1).
- **PostgreSQL de produção continua em disco local no prédio**, separado de tudo isto.

**Impacto em LGPD e na narrativa de residência, dito sem rodeio.** Antes, “o dado primário de aluno fica on-prem” era verdade para banco e para objeto. Agora é verdade para o **banco transacional**. Os **documentos oficiais** (que contêm nome, filiação, notas e frequência, inclusive de crianças e adolescentes, art. 14 da LGPD) e os **backups cifrados do banco** passam a ficar armazenados na AWS `sa-east-1`. Isso exige DPA com a AWS, registro da operação de tratamento, parecer do DPO e avaliação de impacto antes da Fase 1 ligar o S3. Também tensiona R1 (on-premise) e precisa constar do material enviado à banca.

**Mitigações.** SSE-KMS com chave da SME; bucket privado e Block Public Access; acesso só por VPC endpoint e por papel de curta duração; Object Lock e versionamento; região Brasil, sem replicação para outra região ou país; CloudTrail com eventos de dados nos buckets de documentos e backup, exportado ao Loki; backup do pgBackRest cifrado também pelo pgBackRest (cifra do cliente), de modo que o S3 só vê bytes opacos; retenção por lifecycle aprovada pelo jurídico.

**Alternativas consideradas.**

- **Ceph via Rook** (decisão anterior). Mantém o objeto no prédio, com RGW, sem licença e sem egress. Descartado: storage distribuído de verdade (disco, rede e recovery) é operação pesada para um time pequeno, e precisava de ensaio em homologação antes de guardar certificado. Continua sendo a base do **fallback on-prem**: como os clientes falam API S3, trocar o endpoint não muda o código.
- **MinIO.** API S3 simples de operar, mas a edição comunitária entrou em manutenção em 2025, e a edição comercial não atende a restrição de licença. Descartado, inclusive como fallback preferencial.
- **S3 com chave do cliente sem KMS (SSE-C)**, ou cifra só do lado do aplicativo. Aumenta o risco operacional de perder a chave sem ganho de isolamento proporcional. Recusado.
- NFS ou disco de VM para PDF. Sem API S3, sem Object Lock e sem o caminho de restore que o pgBackRest já usa.
- Só RBD, PDF em volume. Perde durabilidade de objeto e a validação pública por objeto imutável. Recusado para documento oficial.
- EFS ou EBS. Voltados a sistema de arquivos e a bloco; mais caros e sem WORM nativo para este uso.

**Consequências positivas.** Durabilidade de 11 noves e disponibilidade Multi-AZ sem operar nada. Versionamento e **Object Lock (WORM)** para documento oficial imutável e backup à prova de apagamento. Lifecycle automático para Glacier reduz o custo do histórico. Nenhum storage distribuído no prédio; menos trabalho para a infra e uma fonte a menos de incidente. Mesmo bucket para pgBackRest, Harbor (opcional) e documentos, com a API que todos já falam. Integração com CloudFront para os assets e para a validação pública. O backup já fora do prédio fecha boa parte do DR: o pilot light deixa de ser “a cópia”, passa a ser só o runbook de subida.

**Consequências negativas.** Documentos de alunos menores e backups ficam na AWS: impacto em LGPD, DPA e parecer do DPO; tensão com R1 e com a narrativa de dado primário on-prem. Custo de armazenamento, de requisições e de **egress** (restore e leitura em massa dependem de Direct Connect e custam por GB; ordem de grandeza no documento 11). Dependência de conectividade: sem o enlace, a emissão e a leitura de PDF dependem de VPN, e o restore de um banco de vários TB depende da banda do enlace e do ensaio de restore. Object Lock em modo compliance é irreversível: a retenção só se crava depois do parecer do jurídico, e o modo governança é o padrão até lá. Lock-in operacional do S3 é baixo (API aberta), mas o dado em volume dá custo de saída.

## ADR-014 — Linkerd como malha; Istio e “sem malha” recusados

**Status.** Aceito.

**Contexto.** O zero trust pede mTLS entre serviços, não só na borda. O time é pequeno. Cilium já está escolhido como CNI (política de rede e dataplane), o que cobre segmentação L3/L4 e não substitui identidade de aplicação.

**Decisão.** Linkerd (Apache 2.0) para mTLS e identidade entre pods. O APISIX interno faz mTLS até o legado em VM, que está fora da malha. Istio não entra. Operar sem malha também não.

**Alternativas consideradas.**

- Istio. Completo, e pesado para um squad de produto e duas pessoas de plataforma: mais CRDs, mais modos de quebrar rota, mais upgrade. O que precisamos é mTLS automático e política de tráfego simples, não um segundo gateway competindo com o APISIX.
- Sem malha, TLS manual e certificado por aplicação. Menos um componente no primeiro mês, e uma dívida certa: algum serviço novo nasce em HTTP claro dentro do cluster “por enquanto”. Com dado de aluno, “por enquanto” não serve. A NetworkPolicy continua existindo nos dois desenhos; ela não prova a identidade do chamador.
- Malha do Cilium, em vez de Linkerd. Evitaria um segundo produto. O brief escolhe Linkerd pela simplicidade operacional frente ao Istio e cita Cilium como alternativa. Manter o Cilium só como CNI deixa a malha num componente cujo trabalho é estreito e conhecido, e evita depender do modo de malha do CNI no mesmo lugar em que a rede já é nova para o time.

**Consequências positivas.** mTLS e métrica de serviço sem desenhar PKI à mão. O certificado rotaciona com a malha; a autoridade intermediária que assina o certificado-âncora vem da PKI do Vault (ADR-011). Apache 2.0.

**Ponto de atenção de licença.** O código do Linkerd é Apache 2.0, mas desde 2024 o artefato *stable* é distribuído como Buoyant Enterprise for Linkerd, gratuito só para organizações com menos de 50 empregados — a SME passa desse corte. A proposta usa apenas artefatos Apache 2.0 (releases *edge* fixados em versão e validados em homologação, ou build próprio a partir do fonte). **Gatilho:** se operar *edge* pesar para o time, migrar o mTLS para o modo de criptografia/autenticação mútua do Cilium (já presente como CNI), sem mudar o desenho de zero trust.

**Consequências negativas.** Todo pod paga um proxy. Latência adicional pequena, a medir no k6 do diário; se o p95 apertar, o primeiro suspeito é o banco, o segundo é o proxy, e a decisão de isentar um namespace é explícita. Upgrade do Linkerd entra no calendário de plataforma, fora do freeze. Mesclar Istio “num serviço só” está proibido: duas malhas é o pior dos dois custos.

## ADR-015 — Conectividade híbrida: Direct Connect redundante como caminho principal, VPN como backup

**Status.** Aceito (revisado: com a borda AWS, o enlace passou a carregar o tráfego interativo e virou caminho crítico).

**Contexto.** Na versão anterior, a AWS era só DR e o enlace carregava WAL e asset. Com a borda AWS (ADR-017), toda requisição autenticada da escola atravessa VPC Link → ALB → enlace → datacenter. Latência, jitter e disponibilidade do enlace passam a ser a latência e a disponibilidade do produto. A operadora pode levar meses para entregar o circuito.

**Decisão.** Dois Direct Connect de 1 Gbps em **locais distintos** (modelo de alta resiliência da AWS), com BGP e MACsec onde a operadora oferecer, terminando num Direct Connect Gateway / VGW da VPC da borda. AWS Site-to-Site VPN redundante (dois customer gateways, quatro túneis) como **backup** com BGP de menor preferência. Na Fase 1, enquanto o DX não chega, a VPN é o caminho interino da borda em modo pass-through, com carga controlada. O pico interativo (escrita do diário na Fase 2 e matrícula na janela de novembro a fevereiro) só passa pela borda depois que o DX estiver ativo e ensaiado. Transit Gateway fica de fora até existir mais de uma VPC. PrivateLink não é o tronco.

**Alternativas consideradas.**

- Só VPN. Barata e rápida, mas sem SLA e com jitter de internet no caminho de cada clique. Aceitável como interino e como backup; recusada como caminho principal do pico.
- Um único DX. Troca um ponto único de falha (o datacenter exposto) por outro (o circuito). Recusado.
- Borda AWS sem enlace privado (ALB on-prem exposto na internet, protegido por IP allowlist). Reabre a superfície que a borda deveria fechar. Recusado.

**Consequências positivas.** Latência previsível entre a borda e o núcleo (ordem de 2–15 ms em São Paulo **[Assunção: datacenter na região metropolitana]**). SLA de 99,99% no modelo de alta resiliência. A queda de um circuito não derruba a escola; a queda dos dois cai na VPN.

**Consequências negativas.** Custo de porta (~US$ 220/mês por porta de 1 Gbps) mais o circuito da operadora, que não está incluso. Prazo de entrega pode empurrar o corte do diário. Se DX e VPN caírem juntos, a borda fica sem origem: o runbook de contingência aponta o DNS para o APISIX on-prem (ADR-010).

## ADR-016 — RDS for PostgreSQL, e não Aurora, na extensão AWS

**Status.** Aceito.

**Contexto.** Se a governança aprovar DR na AWS, o banco de recuperação tem de ser a mesma engine do datacenter, ou o restore vira migração no meio do desastre. Aurora PostgreSQL usa camada de armazenamento proprietária, com failover rápido e com comportamento que não existe no PostgreSQL comunitário.

**Decisão.** RDS for PostgreSQL, Multi-AZ, mesma major do on-premises (16 ou 17). Restore por pgBackRest para o S3 e, no modo warm, réplica que recebe WAL. Sem Aurora. Sem leitor Aurora, sem Backtrack, sem endpoint específico como parte do desenho.

**Alternativas consideradas.**

- Aurora PostgreSQL. Failover mais rápido e leitura que escala com leitor, ao preço de uma engine que não volta para o Patroni/CloudNativePG por restore físico simples. O RTO de 4 h do desastre de sítio não exige o failover de dezenas de segundos do Aurora; exige restore ensaiado. O I/O faturado à parte também dificulta a conta previsível.
- Babelfish ou qualquer compatibilidade SQL Server. O legado é .NET e o banco já é PostgreSQL. Não há motivo.
- RDS Custom. Mais controle do SO, mais operação, sem ganho sobre o RDS padrão para este uso de DR.

**Consequências positivas.** `pg_dump`, replicação lógica e cliente psycopg se comportam como no prédio. Sair da AWS é desligar a réplica, não reescrever consulta. A major acompanha a do datacenter de propósito, inclusive na janela de upgrade.

**Consequências negativas.** Failover Multi-AZ do RDS é mais lento que o do Aurora (tipicamente um a dois minutos, contra dezenas de segundos). Para um standby que só assume no desastre do prédio, isso cabe no RTO de 4 h. A instituição opera dois modos de PostgreSQL se a extensão ligar (CloudNativePG e RDS): o runbook de DR não pode assumir comando de Patroni na nuvem. Custo de Multi-AZ é aproximadamente o dobro da instância, e está nas faixas do documento de custos.

## ADR-017 — Borda AWS: CloudFront + Amazon API Gateway (HTTP API) + Lambda Authorizer, no lugar do APISIX como gateway principal

**Status.** Aceito (visão alvo recomendada). Fallback: ADR-010.

**Contexto.** No desenho anterior, todo pedido — inclusive anônimo, malformado ou com token vencido — atravessava a internet do datacenter e o APISIX, e cada serviço Django validava o JWT de novo. No pico de matrícula e de notas, uma parte relevante do tráfego é inválida (sessão expirada, bot, retry agressivo de rede ruim) e consome exatamente os recursos que estão escassos: banda de entrada, conexões e worker Gunicorn. O objetivo é **cortar cedo** e tirar autenticação da responsabilidade central dos serviços.

**Decisão.**

- **CloudFront** na frente de tudo: TLS (ACM), HTTP/2 e HTTP/3, cache dos assets do SPA React (S3 com OAC), behaviors por caminho e AWS WAF + Shield Standard.
- **Amazon API Gateway, tipo HTTP API**, como origem de `/api/*`, `/auth/*` e das rotas legadas. Rotas por prefixo espelham o strangler.
- **Lambda Authorizer** (tipo REQUEST, payload 2.0, respostas simples com contexto; Python 3.12 em arm64, dentro da VPC). Valida o JWT RS256 do Keycloak (`iss`, `aud`, `exp`, `nbf`, `kid` pelo JWKS), confere o escopo da rota, consulta a denylist de sessão no Redis e devolve o contexto (`sub`, escolas da lotação, escopos, coorte do strangler) mais uma asserção de identidade curta (ADR-019). Nega com 401/403 **na borda**.
- **Cache de decisão** do API Gateway com TTL de 60 s (ajustável entre 30 e 120 s) e fontes de identidade `$request.header.Authorization`, `$context.routeKey` e o cabeçalho secreto de origem. Incluir a rota impede que a decisão de uma rota vaze para outra.
- **Proteção de origem:** CloudFront adiciona `x-origin-verify` (segredo no Secrets Manager, rotacionado). Até as rotas públicas (`/auth`, `/validar`) passam por um authorizer leve que só confere esse cabeçalho, para ninguém chamar o API Gateway direto.
- **Integração privada:** API Gateway → VPC Link → **ALB interno** (regras por caminho e pelo cabeçalho `x-sme-coorte`). No passo 1 os alvos são IPs on-prem via Direct Connect (ingress do Kubernetes on-prem existente e a entrada do legado); no passo 2, pods do EKS (AWS Load Balancer Controller, modo IP). **Pedido não autorizado nunca entra no VPC Link.**
- **WAF no CloudFront** (o HTTP API não aceita associação direta de WAF): OWASP Core, Known Bad Inputs, IP reputation, regras de taxa por IP e por cabeçalho `Authorization`. Throttling por rota no API Gateway. Limite por escola continua no serviço, com Redis, porque o WAF não enxerga claims.
- **Cold start:** provisioned concurrency do authorizer ligada por agendamento (Application Auto Scaling) nas janelas do calendário letivo; concorrência reservada para o authorizer não disputar cota com nada.

**HTTP API ou REST API — trade-off.** HTTP API custa cerca de US$ 1,59 por milhão de requisições em `sa-east-1` (primeiros 300 milhões; US$ 1,43 depois), contra US$ 4,25 do REST (consultado no AWS Pricing), e tem menor latência adicional. REST seria justificado por: WAF associado direto ao estágio, resource policy, cache de resposta nativo, usage plans e API keys para terceiros (ex.: integração com secretarias parceiras) e validação de request por schema. Como o WAF fica no CloudFront, o cache de resposta fica no CloudFront/Redis e não há API para terceiros no escopo, **HTTP API**. Gatilho de reabertura: surgir API pública para parceiros com cota por cliente. A diferença de custo no volume estimado (200–500 milhões de requisições/mês) é de ~US$ 530–1.325/mês.

**Alternativas consideradas.**

- **APISIX on-prem como gateway principal** (desenho anterior). OSS e sem dependência de nuvem, mas todo tráfego inválido entra no datacenter antes de morrer, e a capacidade de absorver pico e ataque é a do link e do ambiente on-prem que a SME já opera. Mantido como Fase 0, ingress interno e fallback (ADR-010).
- **JWT authorizer nativo do HTTP API** (sem Lambda). Mais barato e sem cold start, e valida assinatura, `iss`, `aud` e escopos. Não consulta denylist de revogação, não enriquece com lotação e coorte, não emite a asserção de identidade. Fica como **modo degradado documentado**: se a Lambda tiver incidente, a troca para o JWT authorizer nativo é uma mudança de configuração da rota. Nesse modo não há asserção de identidade, então o middleware Django entra no modo de contingência e valida o JWT do Keycloak localmente (ADR-019).
- **ALB com autenticação OIDC** direto, sem API Gateway. Faz login com cookie de sessão, mas não valida Bearer de SPA com escopo por rota nem dá throttling por rota.
- **Validação só nos serviços** (sem gateway autenticando). É o problema que se quer resolver.

**Consequências positivas.** Token inválido, expirado ou revogado custa zero CPU de serviço e zero banda do Direct Connect. Os serviços não carregam biblioteca de OIDC nem buscam JWKS. Borda Multi-AZ gerenciada absorve pico e ataque volumétrico. Estrangulamento por caminho e por escola fica num lugar só.

**Consequências negativas.** Dependência de contrato AWS e da região `sa-east-1`. Serviços proprietários na borda (ver compliance no ADR-006). O cache de decisão pode aceitar um token por até 60 s depois do `exp` ou da revogação: por isso o TTL é curto e o access token dura 5 minutos. A composição de SLAs contratuais (CloudFront 99,9% × API Gateway 99,95% × Lambda 99,95% × DX 99,99%) dá ~99,8%, abaixo dos 99,9% pedidos; a diferença é coberta pelo runbook de contingência (DNS para o APISIX on-prem) e pelo fato de o SLA contratual ser piso, não a disponibilidade observada — e isso precisa ser dito assim.

## ADR-018 — ElastiCache for Redis na borda, com cache em camadas

**Status.** Aceito.

**Contexto.** O Lambda Authorizer não pode ir ao Keycloak a cada chamada nem depender de memória de uma instância que pode ser reciclada. Revogação de sessão (logout, desligamento de servidor, troca de lotação) precisa valer em segundos, não no fim do token. E as leituras quentes (turmas do professor, calendário, configuração de período) se repetem milhares de vezes no pico.

**Decisão.** Cache em quatro camadas, cada uma com TTL deliberado:

| Camada | O quê | TTL | Onde |
|---|---|---|---|
| Decisão do API Gateway | Allow/Deny + contexto por token + rota + origem | 60 s (30–120) | API Gateway |
| Memória do authorizer | JWKS por `kid` | 10 min, refresh em background | Lambda |
| Redis da borda | JWKS compartilhado, denylist `sid`/`jti` (backchannel logout do Keycloak), lotação (eventos do `svc-cadastro`), snapshot de coorte do Unleash | JWKS 10 min; denylist até o `exp` do token; lotação 5 min | ElastiCache Redis |
| Redis da aplicação | Idempotência, leituras quentes, rate limit por escola | 24 h idempotência; segundos a minutos para leitura | Sentinel on-prem (passo 1) / ElastiCache (passo 2) |

- ElastiCache for **Redis** (mesma engine do ADR-012; Valkey é o fallback compatível), Multi-AZ, 1 primário + 2 réplicas em 3 AZs, TLS em trânsito, RBAC/IAM, cifrado com KMS. **Nunca guarda token bruto**: só hash de `jti`, ids e claims mínimas.
- `kid` desconhecido dispara um refresh único (*single flight*, no máximo 1 por minuto) para não virar amplificador de ataque contra o Keycloak.
- Cluster da borda **separado** do cache da aplicação: incidente em um não derruba o outro.
- **Falha do Redis:** fail-soft. O authorizer continua validando assinatura e claims com o JWKS em memória e pula só a denylist, emitindo métrica e alarme. O risco aceito é um token revogado valer até 5 minutos.

**Alternativas consideradas.** DynamoDB para denylist (serverless, mas mais latência por chamada e outro modelo de dado); só o cache do API Gateway (não resolve revogação nem JWKS); Valkey no ElastiCache (protocolo idêntico; fica como fallback do ADR-012, caso licença ou preço do Redis mudem a decisão).

**Consequências positivas.** No caminho quente, a validação não sai da AWS: decisão em cache (0 ms de Lambda) ou Lambda morna com Redis (5–15 ms). Revogação em segundos. Menos carga no Keycloak e no banco.

**Consequências negativas.** Mais um cluster gerenciado (US$ 260–400/mês com 2–3 `cache.m7g.large` em `sa-east-1`). Invalidação de lotação depende de evento chegando: o TTL de 5 minutos é a rede de segurança. Dados de lotação na borda entram no registro de operações de tratamento (LGPD).

## ADR-019 — Autenticação fora dos serviços: asserção de identidade da borda e autorização fina no domínio

**Status.** Aceito.

**Contexto.** Antes, o JWT era validado no APISIX e de novo em cada serviço Django. Isso duplica biblioteca, chamada ao JWKS e regra de escopo em cada microsserviço, e cada serviço vira um lugar onde a autenticação pode estar errada. Com oito serviços, repetir essa verificação seria ainda mais caro. Ao mesmo tempo, confiar cegamente num cabeçalho `X-User` é inseguro se alguém alcançar o serviço por fora da borda.

**Decisão.**

- **Autenticação é responsabilidade da borda.** O Lambda Authorizer autentica; o API Gateway, via parameter mapping, **sobrescreve** os cabeçalhos `X-SME-Sub`, `X-SME-Escolas`, `X-SME-Escopos`, `X-SME-Coorte` e `X-SME-Identity` a partir de `$context.authorizer.*` (o que o cliente mandar com esse nome é descartado).
- `X-SME-Identity` é uma **asserção JWS curta** assinada pelo authorizer (Ed25519, TTL ≤ 120 s, `aud=sme-backend`, rotação por `kid`; chave privada no Secrets Manager, chave pública distribuída por Vault/ConfigMap). O middleware Django verifica a assinatura **localmente, sem rede**, e popula `request.user`.
- **Os serviços fazem só autorização fina de domínio:** o professor está lotado nesta turma? O período de lançamento está aberto? A secretaria é da escola do aluno? Isso depende de dado do domínio e não pode subir para a borda.
- Defesa em profundidade continua: ALB aceita só o VPC Link, rede on-prem aceita só os CIDRs do ALB, Linkerd faz mTLS dentro do cluster, NetworkPolicy default-deny.
- **Modo de contingência:** com o APISIX validando (fallback) ou com o JWT authorizer nativo, o middleware aceita o JWT do Keycloak e valida localmente com JWKS em cache. É o mesmo código, outro modo de configuração.
- Chamadas serviço-a-serviço continuam com client credentials do Keycloak + mTLS; não passam pela borda.

**Alternativas consideradas.** Repassar o JWT original e revalidar em cada serviço (duplicação que se quer eliminar); confiar só em cabeçalho sem assinatura (inseguro se houver caminho lateral); mTLS por usuário (inviável em escola).

**Consequências positivas.** Menos CPU e menos latência por requisição no serviço (sem verificação RS256 nem ida ao JWKS). Serviços mais simples e testáveis: a identidade chega pronta. Um único ponto de mudança de política de autenticação.

**Consequências negativas.** O contrato de cabeçalhos vira interface crítica: muda só com versão e teste de contrato. A rotação da chave da asserção é processo operacional. Um bug no authorizer afeta todos os serviços de uma vez: o authorizer tem canário (alias ponderado da Lambda) e teste de contrato no pipeline.

## ADR-020 — Observabilidade obrigatória durante toda a migração, como gate de go/no-go e rollback

**Status.** Aceito.

**Contexto.** O legado não tem métrica confiável de volumetria nem de latência por rota. Sem esses números não há como provar que o serviço novo é igual ou melhor que o legado, nem decidir com critério se um corte avança ou volta. Num strangler de cerca de 12 meses, com coorte e CDC, a decisão de corte é a decisão mais arriscada do projeto.

**Decisão.**

- Instrumentar **legado e novo desde a Fase 0**, antes de qualquer extração: OpenTelemetry .NET (auto-instrumentação) no monolito, OpenTelemetry SDK no Django, OpenTelemetry Web/Grafana Faro no SPA React.
- OpenTelemetry Collector on-prem enviando para Prometheus (métricas), Loki (logs), Tempo (traces), Grafana (painéis) e Alertmanager. CloudWatch e X-Ray da borda AWS entram como data source no mesmo Grafana. Trace context W3C da borda ao legado.
- Medir **volumetria** (req/s por rota, escola e janela do calendário, escritas/s no banco, mensagens/s, lag do CDC) e **performance** (p50/p95/p99, erro, saturação de pool e banco, Web Vitals).
- Baseline de 4–6 semanas do legado na Fase 0, incluindo uma janela de pico.
- **Go/no-go por número:** p95 do novo ≤ p95 do legado e ≤ meta; erro < 0,5%; lag do CDC < 30 s; divergência de reconciliação = 0; 2 semanas estáveis na coorte.
- **Rollback por flag em < 5 min:** 5xx > 1% por 5 min, p99 > 2× baseline ou lag do CDC > 5 min.
- Detalhe em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

**Alternativas consideradas.** Instrumentar só o novo (sem baseline não há comparação); APM proprietário (fere R2 e cria custo por host); só CloudWatch (não enxerga o on-prem nem o legado com o mesmo modelo).

**Consequências positivas.** Corte e rollback deixam de ser opinião. O dimensionamento do ambiente on-prem existente sai de dado medido. O mesmo painel serve à operação depois da migração.

**Consequências negativas.** A stack exige retenção, custo de armazenamento e duas pessoas de plataforma para sustentá-la. Sem baseline, o calendário não anda: a Fase 0 é pré-requisito, não opcional. Log e trace têm de ser filtrados para não carregar dado pessoal (LGPD).
