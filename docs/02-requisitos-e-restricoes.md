# Requisitos e restrições

**Resumo.** Este documento fixa o que o sistema acadêmico da rede precisa fazer, com que número, e dentro das quatro restrições do case. Os requisitos funcionais cobrem matrícula, histórico, boletim, frequência, notas, certificados, declarações, relatórios e o cadastro mestre que os sustenta. Os não funcionais carregam as metas de latência, disponibilidade, RTO e RPO. **As quatro restrições são atendidas por desenho:** R1, porque tudo roda nos datacenters da SME, numa plataforma Kubernetes própria (RKE2 gerido por Rancher), sem nenhum serviço de nuvem pública; R2, porque todo software instalado é gratuito, sem assinatura nem chave, e de código aberto — com a exceção declarada de Terraform e Vault, que são *source available* (BSL 1.1) e gratuitos para uso interno; R3, porque a regra de negócio nova é Django; R4, porque o microfrontend foi avaliado e recusado com critério. A matriz no fim liga cada tema do deck ao arquivo que o demonstra, e o inventário lista a licença de cada peça. Diagramas oficiais: ver a [galeria de diagramas](../README.md#diagramas).

## Como ler os identificadores

- `RF-*` é requisito funcional. A regra fina de vaga, de média e de frequência mínima é política da rede: entra como parâmetro, não como número inventado aqui **[Assunção]**.
- `RNF-*` é requisito não funcional. Meta é compromisso de desenho. O baseline do legado ainda não existe; a Fase 0 mede o “antes”.
- `R1`–`R4` são as restrições do material do case, na formulação original.

Rastreio de módulo para serviço e fase está na última coluna. O plano das fases está em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md).

## Requisitos funcionais

### Matrícula — `svc-matricula` (Fase 3, M6–M10)

| ID | Requisito | Observação |
|---|---|---|
| RF-MAT-01 | Registrar intenção de matrícula e, no pico, posição em fila virtual de admissão | Protege o write path; a família vê a posição em vez de erro genérico |
| RF-MAT-02 | Alocar vaga e efetivar matrícula na turma | Critério de prioridade (irmão, proximidade, deficiência, transferência) é política configurável **[Assunção]** |
| RF-MAT-03 | Rematricular aluno que já é da rede | Não recria o cadastro da pessoa |
| RF-MAT-04 | Transferir entre escolas da rede, com rastro de origem e destino | Gera insumo para declaração e para o histórico |
| RF-MAT-05 | Consultar a situação da matrícula por aluno, escola e regional | Leitura; não depende do processamento da fila |
| RF-MAT-06 | Publicar `MatriculaEfetivada` e `TransferenciaConcluida` após o commit | Frequência e notas só abrem lançamento para matrícula efetivada |

### Frequência — `svc-frequencia` (Fase 2, M4–M7)

| ID | Requisito | Observação |
|---|---|---|
| RF-FRE-01 | Lançar frequência por aluno, turma, dia e aula | Comando curto, idempotente |
| RF-FRE-02 | Reenviar lote ou rascunho offline sem duplicar presença | A chave natural e a `Idempotency-Key` seguram o replay |
| RF-FRE-03 | Recusar ou enfileirar lançamento quando o período já está fechado | Retificação é outro comando, auditado, não um update silencioso |
| RF-FRE-04 | Publicar `FrequenciaRegistrada` após o commit | Avaliação e relatório não leem o banco de frequência |

### Notas — `svc-notas` (Fase 2, M4–M7, mesma coorte da frequência)

| ID | Requisito | Observação |
|---|---|---|
| RF-NOT-01 | Lançar nota por aluno, turma, componente e período | Mesma política de idempotência da frequência, em outro serviço e outro banco |
| RF-NOT-02 | Corrigir lançamento enquanto o período está aberto, com autoria | Quem lançou e quando fica no registro |
| RF-NOT-03 | Publicar `NotaLancada` após o commit | Avaliação e relatório não leem o banco de notas |

O percentual de frequência e a média não são calculados por consulta pesada no OLTP de frequência nem no de notas. Quem consolida é `svc-avaliacao`, a partir dos eventos. Os dois serviços sobem no mesmo corte de produto; a escala de cada um é independente.

### Boletim, fechamento e histórico — `svc-avaliacao` (Fase 5, ano 2)

| ID | Requisito | Observação |
|---|---|---|
| RF-BOL-01 | Manter boletim projetado por aluno, turma e período | A leitura do boletim já projetado cabe na meta de 300 ms |
| RF-BOL-02 | Fechar bimestre em processamento assíncrono, com status consultável | HTTP 202; o request do diretor não segura transação longa |
| RF-BOL-03 | Gerar boletim em massa sem ocupar o caminho de lançamento do diário | Fila própria, prioridade abaixo de documento legal |
| RF-BOL-04 | Publicar `BimestreFechado` ao concluir o fechamento | Documentos e relatórios reagem ao evento |
| RF-HIS-01 | Manter histórico escolar consolidado por aluno e ano letivo | Fonte para certificado e transferência |
| RF-HIS-02 | Tratar período fechado como imutável, salvo retificação explícita e auditada | Corrige o dado sem apagar o rastro |
| RF-HIS-03 | Publicar `HistoricoAtualizado` quando a consolidação muda o histórico | `svc-documentos` consome |

Regra de aprovação, recuperação e conceito é da rede **[Assunção]**. O serviço executa a política configurada; não embute uma rede específica no código.

### Certificados e declarações — `svc-documentos` (Fase 4, M8–M10)

| ID | Requisito | Observação |
|---|---|---|
| RF-CER-01 | Emitir certificado em PDF de forma assíncrona | Meta: conclusão em menos de 30 s no caso unitário |
| RF-CER-02 | Assinar o PDF em PAdES, com ICP-Brasil quando a norma do ato exigir | Quais atos exigem ICP é decisão jurídica **[Assunção]** |
| RF-CER-03 | Expor código de verificação e QR para validação pública | Quem responde é `svc-validacao`, com o mínimo de dado do aluno; o recorte passa pelo DPO **[Assunção]**. A emissão não atende essa rota |
| RF-CER-04 | Guardar o PDF em armazenamento de objeto on-prem (Ceph RGW, API S3, com versionamento e Object Lock) | O banco guarda metadado e hash, não o binário. Retenção pela guarda legal (A9) |
| RF-DEC-01 | Emitir declarações de matrícula, frequência e conclusão | Mesmo pipeline do certificado, outro modelo |
| RF-DEC-02 | Validar declaração pelo mesmo código e QR | O mesmo `svc-validacao` serve certificado e declaração |
| RF-DOC-01 | Priorizar fila de documento legal acima do aviso do próprio serviço e acima de qualquer relatório | Protege o prazo quando tudo pede CPU ao mesmo tempo. Relatório nem é fila deste serviço |
| RF-DOC-02 | Publicar `DocumentoEmitido` | Relatório de produção e auditoria consomem |

### Relatórios e prestação de contas — `svc-relatorios` (Fase 4, M8–M10)

| ID | Requisito | Observação |
|---|---|---|
| RF-REL-01 | Gerar relatório gerencial e extração de prestação de contas fora do OLTP | Lê data mart ou réplica; nunca o primário de frequência, de notas ou de matrícula |
| RF-REL-02 | Produzir o insumo do Educacenso/Censo Escolar a partir do mart | O layout vigente do Inep é insumo externo, versão a versão **[Assunção]** |
| RF-REL-03 | Registrar quem gerou, quando, qual recorte e qual versão de layout | Trilha para órgão de controle |
| RF-REL-04 | Permitir reprocessar um relatório sem relançar nota | O mart é reconstruível a partir dos eventos |
| RF-REL-05 | Não bloquear lançamento, matrícula nem emissão quando um relatório está rodando | Bulkhead de fila e de pool |

### Cadastro mestre — `svc-cadastro` (Fase 5, ano 2)

O case não lista cadastro como módulo. Sem escola, turma, aluno e servidor os outros contextos não têm identidade estável. **[Assunção de escopo]**

| ID | Requisito | Observação |
|---|---|---|
| RF-CAD-01 | Manter rede, regional, escola, turma, aluno e servidor | Fonte da verdade no alvo; durante a convivência o legado ainda é o mestre |
| RF-CAD-02 | Publicar alteração de mestre como evento | Os outros serviços atualizam read model; não fazem join no banco de cadastro |
| RF-CAD-03 | Impedir exclusão física de aluno com vida escolar | Baixa é estado, com rastro |

### Identidade e acesso — Keycloak (Fase 1, M2–M3)

Identidade não é serviço Django. É subdomínio genérico, produto pronto, federado ao diretório da rede.

| ID | Requisito | Observação |
|---|---|---|
| RF-ACE-01 | Autenticar usuário com OIDC/OAuth2, PKCE no frontend | Federation com AD/LDAP existente **[Assunção: o diretório existe e é alcançável a partir do datacenter]** |
| RF-ACE-02 | Autorizar por papel e por recorte: professor na sua turma, escola na sua unidade, regional no seu território, gestão na rede, responsável no aluno vinculado | Lista fina de papéis a validar com o negócio **[Assunção]** |
| RF-ACE-03 | Serviço chama serviço com client credentials e mTLS | Credencial de usuário não é repassada como se fosse identidade do serviço |
| RF-ACE-04 | Mesmo realm e mesmo domínio durante a convivência dos dois SPAs React (legado e novo) | O professor não faz dois logins no meio do strangler |

Notificação (e-mail) não é serviço e não é worker compartilhado. Cada microsserviço que avisa usa o próprio worker Celery, depois do evento. Não há banco de domínio de notificação. Falha de e-mail não falha matrícula nem emissão.

## Requisitos não funcionais

Metas numéricas da proposta. Onde o número depende do porte da rede, está marcado **[Assunção]**.

| ID | Classe | Meta |
|---|---|---|
| RNF-DISP-01 | Disponibilidade | 99,9% ao ano |
| RNF-DISP-02 | Disponibilidade em janela crítica | 99,95% na matrícula e no fechamento de bimestre |
| RNF-LAT-01 | Latência de leitura | p95 < 300 ms |
| RNF-LAT-02 | Latência de escrita no diário | p95 < 500 ms |
| RNF-LAT-03 | Documento | Geração assíncrona < 30 s no unitário, e 100% dentro do prazo legal |
| RNF-RPO-01 | Continuidade no site | RTO < 1 min e RPO = 0 na falha de nó no sítio (réplica síncrona, failover Patroni ou CloudNativePG) |
| RNF-RPO-02 | Desastre de site | RTO ≤ 4 h e RPO ≤ 5 min, no segundo datacenter da SME (sítio B), com réplica assíncrona do PostgreSQL e replicação do objeto |
| RNF-ESC-01 | Pico de usuários | ~25–40 mil simultâneos **[Assunção]** |
| RNF-ESC-02 | Pico na entrada | ~3–5 mil req/s **[Assunção]** |
| RNF-ESC-03 | Pico de escrita no diário | ~1.500 escritas/s **[Assunção]** |
| RNF-ESC-04 | Escala seletiva | `svc-frequencia`, `svc-notas` e `svc-matricula` escalam sem escalar os demais. `svc-validacao` escala sem escalar a emissão. O worker de cada serviço escala sem escalar a API |
| RNF-OPS-01 | Deploy | Canary sem derrubar a rede; rollback < 5 min |
| RNF-OPS-02 | Calendário | Change freeze na matrícula e no fechamento; nenhum cutover de strangler nessas janelas |
| RNF-OPS-03 | Migração de schema | Expand/contract; um deploy não quebra contrato e schema juntos |
| RNF-CON-01 | Conexão de banco | Pool de transação; ordem de grandeza de 3.000 conexões de aplicação para 150–300 físicas no PostgreSQL |
| RNF-CUS-01 | Licença | Nenhuma licença paga e nenhum software fora da lista OSI. Nenhum serviço de nuvem pública. Suporte comercial de um produto OSS é opcional e não muda a licença |
| RNF-CUS-02 | Capacidade | A plataforma roda em hardware da SME. O dimensionamento inicial é indicativo ([05](05-arquitetura-infraestrutura.md)) e é corrigido pela medição da Fase 0 e pelo ensaio k6 antes de cada janela crítica |
| RNF-SEG-01 | Residência | Todo dado de aluno (banco, documento, backup, log e trace) fica nos datacenters da SME. Nada transita nem é armazenado em nuvem pública |
| RNF-SEG-02 | Trânsito e repouso | TLS 1.2+ na entrada (APISIX, certificado público por ACME); mTLS entre serviços (Istio ambient); cifra em repouso no disco (LUKS/dm-crypt nos nós de dados) e no objeto (cifra do lado do servidor no Ceph RGW, chaves no Vault) |
| RNF-SEG-03 | Superfície do legado | WAF (Coraza + OWASP CRS no APISIX) na frente do .NET 6 enquanto ele existir |
| RNF-OBS-01 | Operação | Log, métrica e trace com identificador de correlação; SLO com alerta de burn-rate |
| RNF-OBS-02 | Gate da migração | Legado e novo instrumentados com OpenTelemetry desde a Fase 0; go/no-go e rollback de cada corte por indicador (latência, erro, lag de CDC, reconciliação). Painel único no Grafana, com a entrada (APISIX), a plataforma (Kubernetes, Ceph) e os serviços. Ver [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |
| RNF-IDE-01 | Integridade de escrita | POST de matrícula, nota e frequência exige chave de idempotência |
| RNF-DEG-01 | Degradação | Se o write path saturar, consulta segue em modo leitura; o cliente de diário guarda rascunho e reenvia |

Detalhe de cenário de falha, ensaio de carga e controle de segurança: [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md). Dinheiro e faixa de custo: [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).

## Restrições do case

### R1. O sistema é on-premise

**Como atendemos, integralmente.** Tudo roda nos datacenters da SME: o legado (.NET 6 e React em VMs) até o desligamento, os oito serviços Django, os bancos PostgreSQL novos, a entrada (APISIX + Coraza), a identidade (Keycloak), a fila (RabbitMQ), o cache (Redis), o objeto (Ceph RGW), o cofre (Vault) e a observabilidade. Não há borda em nuvem, armazenamento em nuvem nem DR em nuvem. O TLS do usuário termina no APISIX, dentro do datacenter.

A plataforma é **Kubernetes on-prem próprio do projeto**: distribuição **RKE2**, clusters geridos pelo **Rancher**, workloads entregues por **Argo CD**. O desenho de clusters, pools de nós, rede, storage e DR está em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md). O dimensionamento inicial é indicativo e a capacidade final se ajusta pela medição da Fase 0 ([12-observabilidade-migracao.md](12-observabilidade-migracao.md), ADR-020).

O que **não** é software da solução e continua com a infraestrutura da SME: energia, rack, cabeamento, firewall de perímetro, link de internet e a mitigação de DDoS volumétrico do provedor do link. Este último é serviço de rede contratado, não software; sem ele, nenhum WAF on-prem segura um ataque que satura o link (risco declarado em [10](10-nao-funcionais-performance-ha-seguranca.md)).

### R2. Só software de código aberto, livre de licença

**Como atendemos.** A regra aplicada, confirmada pelo cliente, é: **software de código aberto, livre de licença paga e gratuito**. Todo componente que a solução instala é gratuito para o uso que a SME faz (interno), sem royalty, sem assinatura e sem chave de ativação. Quase todos têm licença aprovada pela OSI. **A exceção é declarada e aceita:** Terraform e Vault são *source available*.

| Software | Licença | Situação em R2 |
|---|---|---|
| **Terraform** (CLI, versão mais recente) | BSL 1.1 desde ago/2023 (MPL-2.0 até então). Providers continuam MPL-2.0 | *Source available*, não OSI. **Gratuito para uso interno**: rodar no CI/CD para provisionar a infraestrutura da própria SME é permitido. A BSL só restringe quem hospeda ou embarca o produto para concorrer com a HashiCorp/IBM |
| **HashiCorp Vault** (Community, versão mais recente) | BSL 1.1 desde ago/2023. Plugins continuam MPL-2.0 | Idem: cofre interno da SME é uso permitido e gratuito |
| **Redis Open Source 8** (última versão estável) | Tri-licença RSALv2 / SSPLv1 / **AGPLv3**; a SME adota a **AGPLv3** | **Open source OSI** e gratuito. A AGPL é copyleft de rede: só obriga a publicar o código se a SME modificar o Redis e oferecê-lo como serviço a terceiros. Usar sem modificar, como cache interno, não gera obrigação |

Os demais componentes que substituíram serviços de nuvem são OSI:

| Antes | Agora | Licença |
|---|---|---|
| Amazon S3 | **Ceph RGW via Rook** | LGPL-2.1/3 (Ceph), Apache-2.0 (Rook) |
| CloudFront, AWS WAF, API Gateway, Lambda Authorizer, ElastiCache | **APISIX + Coraza + OWASP CRS + Keycloak + Redis** | Apache-2.0, AGPLv3 |
| Linkerd (artefato *stable* pago para a SME) | **Istio em modo ambient** | Apache-2.0 |
| Semgrep CE com regras da Semgrep (regras sob licença própria desde dez/2024) | **Opengrep** | LGPL-2.1 |

Dois pontos de governança ficam registrados: (1) Terraform e Vault dependem da política futura da HashiCorp/IBM; a versão é fixada e, se a licença endurecer, OpenTofu e OpenBao (MPL-2.0) leem o mesmo HCL e falam a mesma API, sem mudar os serviços (ADR-011); (2) algumas organizações têm política interna contra AGPL; **o jurídico da SME confirma** que a AGPL do Redis (e a de Grafana, Loki, Tempo e k6) é aceitável. Se não for, Valkey (BSD-3-Clause) é compatível por protocolo (ADR-012). Suporte comercial de um produto aberto (por exemplo, SUSE para Rancher e RKE2, ou uma consultoria de PostgreSQL) é contratação de serviço, opcional, e não muda a licença do software. O inventário completo está no fim deste documento.

### R3. A instituição está migrando a stack para Python Django

### R3. A instituição está migrando a stack para Python Django

**Como atendemos.** A regra de negócio nova é Django 5.2 LTS com Django REST Framework, um microsserviço por subdomínio: `svc-cadastro`, `svc-matricula`, `svc-frequencia`, `svc-notas`, `svc-avaliacao`, `svc-documentos`, `svc-validacao`, `svc-relatorios`. Celery executa tarefa do próprio serviço, em Deployment separado da API. O admin do Django cobre backoffice interno de cada serviço, atrás do mesmo SSO.

R3 não obriga reescrever gateway, banco, fila, identidade e malha em Django. Esses são produtos especializados de plataforma, também open source. Keycloak permanece Keycloak. Trocar identidade madura por um app Django caseiro aumentaria risco de autenticação sem atender o case. A justificativa de produtividade e o contorno dos limites de performance do Django estão em [03-proposta-de-solucao.md](03-proposta-de-solucao.md).

### R4. Avaliar ganhos e riscos de microfrontend

**Como atendemos.** A avaliação está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md), com matriz ponderada. A decisão é não adotar microfrontend. O frontend alvo é um SPA React modular por feature (TypeScript, Vite), com code splitting por rota, servido por nginx no cluster, atrás do APISIX. A convivência temporária do SPA React legado com o SPA novo é roteamento no APISIX, por rota, no mesmo framework, sem composição de microfrontend em runtime. Registro formal: ADR-004 e ADR-005 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

## Assunções

Todas as premissas numéricas e de organização usadas nos requisitos. Se uma delas cair, o desenho se ajusta no ponto indicado, sem trocar o estilo da arquitetura. O calendário de cerca de 12 meses (Fases 0 a 4 no ano 1, Fase 5 no ano 2) usa o time de A4. Acelera: senioridade em Django, React e Kubernetes, hardware disponível no início, acesso rápido a DBA e à infra, regras do legado documentadas. Atrasa: time menor ou júnior, compra de hardware lenta, regra de negócio escondida no código, divergência na reconciliação.

| ID | Assunção | Se for falsa |
|---|---|---|
| A1 | Porte da rede: ~1.500 escolas, ~800 mil alunos, ~40 mil servidores, ~1,5 milhão de usuários potenciais | Recalibrar partição, pool e capacidade; contextos permanecem |
| A2 | Pico: 25–40 mil simultâneos, 3–5 mil req/s na entrada, ~1.500 escritas/s no diário | Ensaio k6 redefine HPA, KEDA e fila virtual |
| A3 | Frequência na ordem de 800 milhões de linhas por ano letivo | Abaixo disso a partição ainda vale pelo ciclo de vida do ano; o desenho não depende do número exato |
| A4 | Time de ~8–10 pessoas: 1 squad de produto (~6–7: tech lead/arquiteto, 3 backend Django, 1–2 frontend React, 1 QA) e 2 de plataforma/SRE/observabilidade, com apoio part-time do DBA e da infra on-prem da SME. O cronograma usa esse tamanho e essa senioridade e muda se a composição mudar | Time menor ou júnior alonga o ano 1: um squad de ~5 sem SRE dedicado entrega Fases 0, 1 e 2 (Diário) e Documentos; Matrícula só entra se estiver pronta até o início de novembro — se perder a janela, desliza um ciclo letivo. Mais de 3 squads de frontend reabrem microfrontend pelos gatilhos do documento 07 |
| A5 | Existe AD/LDAP alcançável no datacenter | Keycloak opera com usuário local até o diretório existir |
| A6 | Há janelas de calendário conhecidas (matrícula, bimestre, Censo) | O cron scaler do KEDA usa o calendário real que a SME publicar |
| A7 | Regras de vaga, média e frequência mínima serão entregues pelo negócio como política | Shadow traffic contra o legado segura o corte até a regra fechar |
| A8 | Quais documentos exigem ICP-Brasil será definido pelo jurídico | pyHanko cobre PAdES nos dois casos; o fluxo de certificado ICP é que muda |
| A9 | O prazo de guarda do diário e do PDF será informado pelo jurídico | Partição anual permite destacar ano sem escolher o prazo agora |
| A10 | O layout do Educacenso muda por edição do Inep | O gerador é versionado por layout; o mart não imita o arquivo |
| A11 | A SME fornece hardware para a plataforma (ou capacidade livre nos datacenters atuais) conforme o dimensionamento indicativo de [05](05-arquitetura-infraestrutura.md), disponível até o fim da Fase 0 | Se o hardware atrasar, a Fase 0 roda só no legado (PgBouncer, réplica, APISIX em VM) e a Fase 1 desliza; a compra entra no caminho crítico do plano |
| A12 | A SME tem um segundo datacenter (sítio B) com energia, rede e enlace dedicado ao primário | Sem sítio B, o DR vira cópia imutável de backup em outro prédio e RTO de dias, com o risco aceito por escrito pela governança |
| A13 | O time de infraestrutura da SME assume, com a squad de plataforma, a operação de RKE2, Rancher, Ceph e da entrada | Se não houver gente para operar Ceph, contratar suporte comercial de Ceph/Rancher (opcional pela R2) ou reduzir o Ceph ao mínimo (só objeto) e usar storage em bloco que a infra já opere |

## Entregáveis pedidos pelo material

O case pede uma apresentação com diagnóstico, proposta, trade-offs, plano incremental e ganhos. O pacote reparte isso assim:

| Entregável | Arquivo que responde |
|---|---|
| Diagnóstico do problema | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) |
| Proposta de arquitetura (visão) | [03-proposta-de-solucao.md](03-proposta-de-solucao.md) |
| Proposta de arquitetura (aplicação, DDD, APIs, eventos) | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) |
| Proposta de arquitetura (infraestrutura on-prem: Kubernetes, entrada, dados, DR) | [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) |
| Convivência com o legado e híbrido | [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) |
| Avaliação de microfrontend (restrição R4) | [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md) |
| Plano de migração incremental, sem big bang | [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) |
| Trade-offs e ADRs | [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md) |
| Performance, disponibilidade, resiliência, segurança | [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) |
| Ganhos quantificados e custo | [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) |
| Ganhos em performance, disponibilidade, custo e operação (visão executiva) | [03-proposta-de-solucao.md](03-proposta-de-solucao.md), com número de custo em 11 |
| Observabilidade da migração (baseline, go/no-go, rollback) | [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |
| Diagramas | [galeria de diagramas](../README.md#diagramas) |

## Matriz de rastreabilidade — temas da seção 1 do deck

A seção 1 do material pede que o case demonstre, na prática, os temas abaixo. A coluna da direita é onde a proposta faz isso, não onde apenas cita o nome.

| Tema da seção 1 | Onde a proposta demonstra |
|---|---|
| DDD e desacoplamento do monolito com domínios claros | [03-proposta-de-solucao.md](03-proposta-de-solucao.md) (microsserviço por subdomínio); [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (mapa de contextos, agregados, linguagem publicada); [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) (ordem de extração); ADR-001 e ADR-002 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md) |
| Síncrono (REST) versus assíncrono (eventos; Kafka, RabbitMQ, SQS citados no deck) | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (política, endpoints, outbox, RabbitMQ); ADR-008 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md). Kafka foi avaliado e adiado. SQS não entra: é serviço proprietário de nuvem, fora de R1 e R2 |
| Resiliência: circuit breaker, retry, rate limit, observabilidade (log, trace, métrica) | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (timeout, retry idempotente, pybreaker, bulkhead, `Idempotency-Key`, OpenTelemetry no serviço e no SPA); [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) (Coraza, rate limit e api-breaker no APISIX); [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) (SLO, burn-rate, OTel, Prometheus, Grafana, Loki, Tempo); [12-observabilidade-migracao.md](12-observabilidade-migracao.md) (baseline, painel legado × novo, go/no-go e rollback); ADR-020 |
| PostgreSQL: consulta, índice, partição, isolamento entre serviços | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) (causa); [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (partição de frequência e de notas, índice, banco por serviço); [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) (CloudNativePG, PgBouncer, réplica, PITR); ADR-009 e ADR-016 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md); técnicas de consulta em [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) |
| DevOps e Kubernetes: blue/green, canary, infraestrutura como código | [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) (RKE2 + Rancher, pools de nós, Cilium, Rook-Ceph, HPA, KEDA, Terraform, Argo CD); [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) (canary no cutover); ADR-007, ADR-011, ADR-021 e ADR-022 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md) |
| Legado: integração on-prem com nuvem (AWS, Azure, GCP citados no deck) | [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) (convivência legado × novo, CDC, strangler no APISIX); ADR-006 e ADR-015 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md). **Por decisão do cliente, a solução é 100% on-prem.** O desenho continua portátil (Kubernetes, PostgreSQL, API S3, protocolo Redis, AMQP): se um dia a governança aprovar nuvem, os mesmos charts sobem num Kubernetes gerenciado, sem reescrita. Isso é propriedade do desenho, não plano |
| Governança: risco, débito técnico, roadmap, stakeholders (C-level e PMs) | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) (matriz de riscos, débito do .NET 6); este arquivo (rastreabilidade e restrições); [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) (roadmap e stakeholders); [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md); custo para decisão de C-level em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) |

O tema de microfrontend é restrição R4 do case prático, não um tópico da seção 1. Está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md) e no ADR-005.

## Inventário OSS e licenças

### Como ler a licença

“Livre de licença” no case é ausência de royalty, assinatura e chave, com código aberto. As classes abaixo cabem nessa regra, com obrigação diferente se a SME modificar o código:

| Classe | Licenças deste inventário | Obrigação prática |
|---|---|---|
| Permissiva | MIT, BSD-2-Clause, BSD-3-Clause, ISC, Apache-2.0, PostgreSQL License, PSF | Uso interno sem royalty. Apache-2.0 pede manter aviso e registrar mudança relevante. Não obriga abrir o sistema acadêmico |
| MPL-2.0 | RabbitMQ; providers do Terraform; plugins do Vault | Copyleft de arquivo: arquivo MPL modificado se publica; código nosso em outros arquivos não vira MPL |
| LGPL | psycopg 3 (LGPL-3.0), Ceph (LGPL-2.1/3), Opengrep (LGPL-2.1) | Copyleft da biblioteca. A aplicação que só vincula ou usa permanece nossa. Modificação na biblioteca se publica |
| GPL | Ansible (GPL-3.0), Linux, HAProxy (GPL-2.0, se usado no perímetro) | Ferramenta e sistema. Playbook de infraestrutura e serviço Django não viram GPL |
| AGPL-3.0 | Redis Open Source 8, Grafana, Loki, Tempo, Mimir (quando entrar), k6 | Open source OSI. Se modificarmos e oferecermos pela rede, publicamos o fonte da modificação. Política: imagem e binário upstream; patch nosso só com essa publicação |

| *Source available* (BSL 1.1), gratuito para uso interno | Terraform, HashiCorp Vault | Uso interno em produção, sem taxa, permitido. Proibido hospedar ou embarcar para concorrer com a HashiCorp/IBM, o que a SME não faz. Não é OSI: exceção declarada em R2, aceita pelo cliente |

**Nenhum item é proprietário nem pago.** Política operacional: pin de versão, imagem a partir do Harbor com scan Trivy, e revisão deste inventário a cada mudança de licença de um projeto. Terraform, Vault, Redis, MinIO, Linkerd stable, as regras do Semgrep e o catálogo gratuito da Bitnami mudaram nos últimos três anos; a revisão é contínua, não um anexo esquecido.

### Decisões de licença e de fornecimento

| Decisão | Adotado | Licença | Recusado e por quê |
|---|---|---|---|
| Distribuição Kubernetes | RKE2 | Apache-2.0 | OpenShift (assinatura); OKD (viável, mais pesado de operar e com comunidade menor); Talos com Omni (Omni é BSL) |
| Gestão de clusters | Rancher | Apache-2.0 | Rancher Prime e OpenShift (assinatura; o Rancher open source é o mesmo código). Suporte SUSE é opcional |
| IaC | Terraform (versão mais recente) | BSL 1.1, gratuito para uso interno | OpenTofu fica como saída compatível (MPL-2.0) se a licença da HashiCorp/IBM mudar |
| Segredos e PKI | HashiCorp Vault Community (versão mais recente) | BSL 1.1, gratuito para uso interno | OpenBao fica como saída compatível (MPL-2.0); Vault Enterprise (pago) fora |
| Cache | Redis Open Source 8 (última estável) | AGPLv3 (opção OSI da tri-licença) | Redis 7.4–7.8 (RSAL/SSPL, não OSI); Redis Enterprise/Cloud (pagos). Valkey (BSD) fica como saída compatível se o jurídico vetar AGPL |
| Objeto | Ceph RGW via Rook | LGPL (Ceph), Apache-2.0 (Rook) | MinIO: o projeto comunitário deixou de publicar binário e console em 2025 e entrou em modo de manutenção; não é base segura para guarda legal de documento |
| Gateway e WAF | Apache APISIX + Coraza + OWASP CRS | Apache-2.0 | Kong OSS (recursos de produção relevantes na edição paga); ingress-nginx (aposentado em mar/2026) |
| Malha / mTLS | Istio (modo ambient) | Apache-2.0 | Linkerd: o código é Apache-2.0, mas desde 2024 só o artefato *edge* é público; o *stable* é da distribuição paga para organização com 50+ empregados |
| SAST | Opengrep | LGPL-2.1 | Semgrep CE com o pacote de regras da Semgrep (licença das regras deixou de ser aberta em dez/2024) |
| Charts e imagens | Imagens e charts oficiais de cada projeto, espelhados no Harbor | Conforme o projeto | Catálogo Bitnami (redução do catálogo gratuito pela Broadcom em 2025) |

Kafka é Apache-2.0 e mesmo assim foi adiado: o motivo é custo operacional para o time pequeno, não licença (ADR-008).

### Inventário do que a solução instala

**Aplicação e frontend**

| Componente | Função | Licença |
|---|---|---|
| Python 3.12+ | Runtime | PSF License |
| Django 5.2 LTS | Framework dos serviços de negócio | BSD-3-Clause |
| Django REST Framework | API HTTP | BSD-3-Clause |
| Gunicorn | Servidor WSGI | MIT |
| Uvicorn | Workers ASGI onde a view é I/O | BSD-3-Clause |
| psycopg 3 | Driver PostgreSQL | LGPL-3.0 |
| Celery | Tarefa assíncrona | BSD-3-Clause |
| django-redis / redis-py | Cliente de cache | BSD-3-Clause / MIT |
| boto3 | Cliente S3 (fala com Ceph RGW) | Apache-2.0 |
| django-health-check | Probe de saúde | MIT |
| pybreaker | Circuit breaker no cliente Python | BSD-3-Clause |
| WeasyPrint | PDF | BSD-3-Clause |
| pyHanko | Assinatura PAdES | MIT |
| OpenTelemetry SDK (Python, JS Web) | Instrumentação | Apache-2.0 |
| React, React Router, TanStack Query, React Hook Form, Zod | UI e estado | MIT |
| TypeScript | Tipagem do frontend | Apache-2.0 |
| Vite, Vitest, Testing Library | Build, code splitting e teste | MIT |
| oidc-client-ts, Dexie, Playwright | OIDC + PKCE, rascunho offline, teste E2E | Apache-2.0 |
| Grafana Faro | RUM e Web Vitals | Apache-2.0 |
| nginx | Servidor do build estático do SPA | BSD-2-Clause |

**Plataforma Kubernetes**

| Componente | Função | Licença |
|---|---|---|
| Ubuntu Server 24.04 LTS | Sistema operacional dos nós | Software livre (GPL e outras); sem assinatura obrigatória |
| RKE2 | Distribuição Kubernetes (CIS hardened, etcd embutido) | Apache-2.0 |
| Rancher | Gestão de clusters, RBAC, upgrade, catálogo | Apache-2.0 |
| Cilium + Hubble | CNI, NetworkPolicy, LB-IPAM e BGP, observabilidade de rede | Apache-2.0 |
| Istio (ambient) | mTLS e identidade entre serviços | Apache-2.0 |
| Rook + Ceph | Storage em bloco (RBD) e objeto (RGW, API S3) | Apache-2.0 / LGPL |
| TopoLVM | Volume local NVMe para PostgreSQL | Apache-2.0 |
| cert-manager | Certificados: emissor ACME (Let's Encrypt, DNS-01) para o domínio público; emissor Vault PKI para o interno | Apache-2.0 |
| ExternalDNS | Registros DNS a partir das rotas e VIPs do cluster (RFC2136 no DNS da SME) | Apache-2.0 |
| istio-csr | Assina o mTLS do Istio pela PKI do Vault, via cert-manager | Apache-2.0 |
| Kyverno | Política de admissão | Apache-2.0 |
| Falco | Detecção em runtime | Apache-2.0 |
| Velero | Backup de objetos do cluster | Apache-2.0 |
| KEDA | Escala por fila e por calendário | Apache-2.0 |
| Helm | Pacote de manifest | Apache-2.0 |
| Argo CD, Argo Rollouts | GitOps, canário e blue/green | Apache-2.0 |
| Terraform | IaC (Rancher, Keycloak, Vault, Harbor, DNS) | BSL 1.1 (gratuito para uso interno); providers MPL-2.0 |
| Ansible | Configuração do SO e das VMs do legado | GPL-3.0 |

**Entrada, identidade, dados e mensageria**

| Componente | Função | Licença |
|---|---|---|
| Apache APISIX + APISIX Ingress Controller | Gateway de entrada, strangler, rate limit, Gateway API | Apache-2.0 |
| Coraza + OWASP CRS | WAF | Apache-2.0 |
| Keycloak (com operador) | OIDC/OAuth2, federação AD/LDAP | Apache-2.0 |
| PostgreSQL 17 | Banco | PostgreSQL License |
| CloudNativePG + plugin Barman Cloud | Operador, HA, PgBouncer (Pooler), PITR | Apache-2.0 |
| PgBouncer | Pool de transação (inclusive no legado) | ISC |
| Patroni + etcd | Failover do PostgreSQL legado em VM, se já for o que a infra opera | MIT / Apache-2.0 |
| Redis Open Source 8 | Cache, sessão, rate limit, lock, idempotência, denylist da entrada | AGPLv3 |
| RabbitMQ + Cluster Operator | Fila e evento | MPL-2.0 |
| Debezium Server | CDC do PostgreSQL legado | Apache-2.0 |
| HashiCorp Vault (Community) + External Secrets Operator | Segredo, credencial dinâmica, PKI interna (mTLS e certificados internos) | BSL 1.1 (gratuito para uso interno) / Apache-2.0 |
| Unleash (linha OSS) | Feature flag e coorte por escola | Apache-2.0 |

**Entrega e observabilidade**

| Componente | Função | Licença |
|---|---|---|
| GitLab CE | Repositório e CI | MIT |
| Harbor | Registry, scan e assinatura de imagem | Apache-2.0 |
| Trivy, gitleaks, Opengrep | Scan de imagem, segredo e código | Apache-2.0 / MIT / LGPL-2.1 |
| k6 | Ensaio de carga | AGPL-3.0 |
| OpenTelemetry Collector | Recebimento de telemetria | Apache-2.0 |
| Prometheus, Alertmanager | Métrica e alerta | Apache-2.0 |
| Grafana, Loki, Tempo | Painel, log, trace | AGPL-3.0 |

### O que não está neste inventário de propósito

| Peça | Situação |
|---|---|
| Qualquer serviço de nuvem pública (AWS, Azure, GCP) | Fora da solução por decisão do cliente (R1 estrita) |
| Redis 7.4–7.8 (RSAL/SSPL), Redis Enterprise/Cloud, Terraform Cloud/HCP e Vault Enterprise, MinIO, Semgrep Rules, Bitnami | Fora: licença não aberta, pagos ou sem manutenção aberta (tabelas acima) |
| OpenShift, Rancher Prime, Buoyant Enterprise for Linkerd, GitLab EE, Unleash Enterprise, Red Hat build de Keycloak, AIStor | Assinatura. Fora da solução. Suporte comercial do mesmo código aberto pode ser contratado como serviço, sem virar requisito |
| VMware ou outro hipervisor proprietário | O legado continua nas VMs onde já está até o desligamento. A plataforma nova roda em bare metal e não depende de hipervisor |
| Firewall de perímetro, link e anti-DDoS do provedor | Infraestrutura de rede da SME, não software da solução. Se a SME quiser firewall OSS, OPNsense (BSD-2-Clause) cabe |
