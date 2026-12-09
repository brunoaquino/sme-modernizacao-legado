# Ganhos esperados e estimativa de custos

**Resumo.** Os ganhos abaixo são metas. O edital descreve a queda e a lentidão e não publica percentual atual; inventar o “antes” em número seria falso. A partir da Fase 0 (março–abril) a observabilidade mede legado e sistema novo com os mesmos indicadores, e cada ganho desta página só se considera obtido quando aparecer contra esse baseline ([12-observabilidade-migracao.md](12-observabilidade-migracao.md)). O destino continua sendo disponibilidade de 99,9% (99,95% nas janelas críticas), leitura em p95 abaixo de 300 ms, escrita do diário abaixo de 500 ms e deploy sem derrubar a rede.

**Licença de software: R$ 0. Nuvem: R$ 0.** Toda a solução é open source, gratuita, e roda nos datacenters da SME. O custo que sobra é **hardware, datacenter (sítio B incluído), link e pessoas**. O hardware é a maior linha nova: pelo dimensionamento indicativo de [05](05-arquitetura-infraestrutura.md), **cerca de 40–48 servidores físicos** nos dois sítios, na ordem de **R$ 3–6 milhões** se tudo for comprado novo **[Assunção: preço de mercado a cotar; não é orçamento]**, ou **R$ 0,6–1,2 milhão por ano** amortizado em 5 anos. Reaproveitar servidores que a SME já tenha, rodar control planes em VMs (KVM/Proxmox) e comprar o sítio B só na Fase 4 reduzem e escalonam esse número. A Fase 0 mede o legado e corrige o dimensionamento antes da compra final.

Diagramas oficiais (Lucid): ver a [galeria de diagramas](../README.md#diagramas). Clusters, pools e DR estão em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md).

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
| Documento e prestação de contas | Atraso compromete prazo legal e órgão de controle | Fila prioritária, geração **< 30 s**, **100%** dentro do prazo legal, trilha de quem emitiu, PDF imutável (Object Lock) |
| Licença de software | .NET 6 fora de suporte desde novembro de 2024 | **R$ 0** de licença. Código aberto (OSI), com Terraform e Vault sob BSL 1.1 (gratuitos para uso interno) e Redis 8 sob AGPLv3. Nada de OpenShift, Redis 7.4–7.8 (RSAL/SSPL), edições Enterprise |
| Dependência externa | — | **Nenhuma nuvem pública.** Dado de aluno nunca sai dos datacenters da SME |
| Operação do pico | Equipe reage à queda | Pré-escala, ensaio k6 contra o baseline, degradação em fila visível em vez de timeout opaco |
| Tráfego inválido | Todo pedido, inclusive bot e sessão vencida, chega ao servidor da aplicação | Token inválido, bot e excesso de taxa param no APISIX (WAF, rate limit, autenticação), sem consumir worker nem banco |
| Medição | A dor é relatada; o percentual e a latência atuais não estão publicados | Baseline na Fase 0 e painel legado × novo dali em diante. Go/no-go e rollback saem desse painel |
| Recuperação de desastre | Sítio único, sem plano | Sítio B com réplica de banco e de objeto; RTO ≤ 4 h, RPO ≤ 5 min, ensaio semestral |

Impacto na operação, em uma frase: a secretaria deixa de escolher entre “não mexer no sistema” e “arriscar a matrícula”, porque mudança pequena deixa de ser deploy do monolito, o fechamento deixa de ser uma transação síncrona de toda a rede, e a decisão de corte passa a ter indicador.

## 2. Quando cada ganho aparece

O calendário de referência está em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md). Mês 1 é março, logo após o congelamento de matrícula. Premissa de time: **~8–10 pessoas** — um squad de produto (~6–7: tech lead/arquiteto, 3 backend Django, 1–2 frontend React, 1 QA) e 2 de plataforma, SRE e observabilidade — com apoio part-time do DBA e da infraestrutura da SME. O cronograma cabe nesse tamanho e nessa senioridade e está sujeito a alteração se a composição mudar. **A compra do hardware começa antes de T0**; se atrasar, a Fase 1 desliza o mesmo tanto.

| Ganho | Janela em que passa a valer |
|---|---|
| Baseline, painel legado × novo, critérios de corte | Fase 0, março–abril. É o gate do resto |
| Menos queda de conexão (PgBouncer, réplica de leitura, cache Redis, APISIX na frente do legado) | Fase 0, março–abril, ainda no monolito |
| Plataforma Kubernetes de pé (RKE2 + Rancher, Ceph, GitOps) | Fase 0 (gestão e não produção) e Fase 1 (produção), se o hardware chegou |
| Tráfego inválido parado no APISIX; shell React no ar | Fase 1, abril–maio |
| Deploy sem derrubar a rede | A partir da Fase 1, no primeiro serviço que sobe por canário |
| Diário no pico de notas (p95, pré-escala, frequência e nota) | 3º bimestre: sombra de leitura em junho, piloto de escrita em uma regional em agosto, expansão por coortes até o fechamento do bimestre |
| Documento dentro do prazo legal | Emissão de fim de ano, Fase 4 (outubro–dezembro) |
| Relatório fora do primário | Fase 4, outubro–dezembro, lendo réplica ou CDC |
| DR no sítio B ensaiado | Antes da matrícula de janeiro (o sistema novo não atende a matrícula sem DR ensaiado) |
| Matrícula sem queda, com fila virtual | Ciclo de janeiro–fevereiro, em operação assistida, se o corte fechar até o início de dezembro |
| Disponibilidade de 99,9% medida num ano cheio | Depois de um ciclo letivo no sistema novo |
| Legado desligado | Fase 5, ano 2 (estimativa março–agosto) |

## 3. Licenças: R$ 0, todas open source

Todo o software da solução é gratuito; quase todo tem licença aprovada pela OSI. Terraform e Vault são *source available* (BSL 1.1), gratuitos para o uso interno que a SME faz. O inventário completo, com a licença de cada peça, está em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md). Resumo:

| Camada | Software | Licença |
|---|---|---|
| Plataforma | Ubuntu, RKE2, Rancher, Cilium, Istio, Rook, Ceph, TopoLVM, cert-manager, Kyverno, Falco, Velero, KEDA, Helm | Apache-2.0, LGPL, GPL |
| Entrega | GitLab CE, Harbor, Argo CD, Argo Rollouts, Terraform, Ansible, Trivy, gitleaks, Opengrep | MIT, Apache-2.0, BSL 1.1 (Terraform, uso interno gratuito), GPL-3.0, LGPL |
| Entrada e identidade | Apache APISIX, Coraza, OWASP CRS, Keycloak | Apache-2.0 |
| Dados | PostgreSQL, CloudNativePG, PgBouncer, Redis, RabbitMQ, Debezium, Vault | PostgreSQL License, Apache-2.0, ISC, AGPLv3 (Redis 8), MPL-2.0, BSL 1.1 (Vault, uso interno gratuito) |
| Observabilidade | OpenTelemetry, Prometheus, Alertmanager, Grafana, Loki, Tempo, k6 | Apache-2.0, AGPL-3.0 |
| Aplicação | Python, Django, DRF, Celery, React, TypeScript, Vite | PSF, BSD, MIT, Apache-2.0 |

AGPL (Redis 8, Grafana, Loki, Tempo, k6) é licença OSI; o uso é interno, sem modificação distribuída, e não gera obrigação de abrir o sistema acadêmico.

**Suporte comercial é opcional.** Rancher/RKE2 (SUSE), Ceph, PostgreSQL e Keycloak têm empresas que vendem suporte para o mesmo código aberto. Não é requisito de funcionamento e não muda a licença. A proposta recomenda **avaliar** suporte de Ceph e de Rancher no primeiro ano se a equipe não tiver experiência prévia (seção 6), como seguro operacional, e decidir com a série de incidentes da Fase 1.

## 4. Hardware (dimensionamento indicativo)

O dimensionamento vem das assunções de escala de [02](02-requisitos-e-restricoes.md) e é **ponto de partida para cotação**, corrigido pela medição da Fase 0 e pelo ensaio k6. Perfis por nó em [05](05-arquitetura-infraestrutura.md).

| Cluster / pool | Nós | Perfil | Quando comprar |
|---|---|---|---|
| `gestao` | 6 (3 control plane + 3 workers) | Pequeno (8–16 vCPU, 32–64 GB) — pode ser VM em KVM/Proxmox. Roda Rancher, Argo CD, Harbor, GitLab CE e Vault | Pré-T0 |
| `gestao` `obs` | 3 | 16 vCPU, 64 GB, SSD — físicos. Observabilidade central de todos os clusters | Pré-T0 |
| `prod` control plane | 3 | Pequeno (8–16 vCPU, 32 GB) — pode ser VM | Pré-T0 |
| `prod` `edge` | 3 | 16 vCPU, 32 GB, 2× 25 GbE | Pré-T0 |
| `prod` `app` | 6–10 | 32 vCPU, 128 GB | 6 pré-T0; o resto depois do k6 |
| `prod` `dados` | 6 | 32 vCPU, 256 GB, NVMe local | Pré-T0 |
| `prod` `storage` | 5 | 16 vCPU, 128 GB, discos de dados + NVMe de metadado | Pré-T0 |
| `nao-prod` | 6–8 | Misto (control plane e worker juntos) | Pré-T0 |
| `dr` (sítio B) | 9–10 | Control plane + dados + storage + app mínimos | Fase 3–4, antes da matrícula |
| **Total** | **~47–54 nós** | **~40–48 servidores físicos** se os control planes e o `gestao` forem VMs | |

**[Assunção]** Ordem de grandeza de preço, para cotação: servidor de computação de 2 soquetes entre R$ 60 e 120 mil; nó de storage com discos entre R$ 100 e 200 mil; switches de 25 GbE e cabeamento entre R$ 0,3 e 0,8 milhão nos dois sítios. **Total de R$ 3–6 milhões** se tudo for novo. Imposto, frete, garantia estendida e o processo de compra pública mudam o número; ele existe para a decisão de C-level ter escala, não para ser orçamento.

Alavancas que reduzem o número:

| Alavanca | Efeito |
|---|---|
| Reaproveitar servidores que a SME já tenha | Pode cobrir `nao-prod`, `obs` e parte do `app` |
| Control planes e `gestao` em VMs (KVM/Proxmox, abertos) | Menos 6–9 servidores físicos |
| Comprar o `dr` só na Fase 3–4 | Escalona metade do investimento do sítio B para depois de o diário provar o desenho |
| Começar o `app` com 6 nós | O k6 da Fase 2 diz se precisa de 8 ou 10 antes da matrícula |
| Reduzir o Ceph a objeto | Se a SME já tiver storage em bloco confiável, o pool `storage` diminui |

## 5. Outros custos de operação

| Item | Ordem de grandeza | Observação |
|---|---|---|
| Energia e refrigeração de ~40–48 servidores nos dois sítios | **[Assunção]** 25–45 kW de consumo médio; valor em reais depende da tarifa e do PUE do datacenter | A infra da SME fecha o número |
| Espaço em rack no sítio A e no sítio B | 4–6 racks no total | Se o datacenter já tiver espaço, custo marginal |
| Enlace dedicado entre sítios | Cotação com operadora ou rede própria da prefeitura | Banda dimensionada pelo volume de WAL e objeto medido na Fase 0 |
| Link de internet e anti-DDoS do provedor | Cotação | Recomendado segundo link de outra operadora; o anti-DDoS é serviço, não licença |
| Suporte comercial opcional (Rancher/RKE2, Ceph) | Cotação | Avaliar no primeiro ano; não é requisito (seção 3) |
| Garantia e manutenção de hardware | Normalmente embutida na compra (3–5 anos) | |

## 6. Pessoas

O time de ~8–10 descrito na seção 2 não entra como custo novo: ou o quadro já existe, ou a contratação é decisão de RH fora desta estimativa. **Com 100% on-prem, as duas pessoas de plataforma deixam de ser opcionais**: elas operam Kubernetes, Ceph, APISIX, Vault e DR junto com a infra da SME. Se faltar a função de plataforma, o reforço de uma pessoa fica na casa de **R$ 22–35 mil/mês** (**R$ 0,26–0,42 milhão em 12 meses**), fora do TCO técnico. Quadro estatutário pode ser outro número.

Capacitação recomendada no primeiro semestre: Kubernetes/RKE2/Rancher e Ceph para o time de plataforma e para a infra da SME; APISIX e Keycloak para o time de plataforma. Treinamento oficial das comunidades e documentação aberta cobrem a maior parte sem custo de licença.

## 7. TCO de 12 e de 36 meses (ordem de grandeza)

Sem imposto, sem salário do time existente, sem energia e espaço (seção 5, a fechar com a infra). Hardware em compra nova, sem reaproveitamento.

| Linha | 12 meses | 36 meses |
|---|---|---|
| Licença de software | R$ 0 | R$ 0 |
| Nuvem pública | R$ 0 | R$ 0 |
| Hardware sítio A (gestão, prod, não prod) | R$ 2,2–4,2 mi (compra) | R$ 2,2–4,2 mi (mesma compra; garantia de 3–5 anos) |
| Hardware sítio B (DR) | R$ 0,8–1,8 mi (compra na Fase 3–4) | R$ 0,8–1,8 mi |
| **Hardware total** | **R$ 3–6 mi** | **R$ 3–6 mi** (amortizado em 5 anos: R$ 0,6–1,2 mi/ano) |
| Suporte comercial opcional | a cotar | a cotar |
| Reforço de plataforma, se faltar | R$ 0,26–0,42 mi | R$ 0,8–1,3 mi |
| Energia, espaço, enlace, link | a fechar com a infra | a fechar com a infra |

**Leitura da tabela.** A conta deixa de ser consumo mensal de nuvem e passa a ser **investimento em hardware** (CAPEX) mais operação própria. Em 36 meses, o hardware novo fica na mesma ordem de grandeza do que a versão anterior desta proposta gastaria com borda AWS, S3 e DR em nuvem (R$ 0,7–1,7 mi), **mais** o que ela já pedia de capacidade on-prem para os serviços e bancos. Em troca, a SME fica com os ativos, sem dependência de câmbio, sem dado de aluno fora do prédio e sem nenhuma licença. **Se a SME já tiver parte do hardware, a linha cai na mesma proporção**: o primeiro trabalho da Fase 0, em paralelo ao baseline do legado, é o inventário do que pode ser reaproveitado.

## 8. O que esta estimativa não é

Não é cotação, não é orçamento e não é compromisso de preço. Os preços de servidor são ordens de grandeza de mercado, marcados como assunção, e mudam com câmbio, imposto, processo de compra e reaproveitamento. O dimensionamento é ponto de partida: a Fase 0 mede o legado e o k6 da Fase 2 confirma antes da segunda leva de compra. O sinal de arquitetura (Kubernetes próprio, open source, dois sítios) é estável dentro da faixa; ele muda se a SME não tiver sítio B (o DR vira cópia imutável em outro prédio, com RTO de dias e risco aceito por escrito) ou se não houver gente para operar Ceph (contratar suporte, ou reduzir o Ceph a objeto).
