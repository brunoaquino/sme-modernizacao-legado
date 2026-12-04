# Requisitos e restrições

**Resumo.** Este documento fixa o que o sistema acadêmico da rede precisa fazer, com que número, e dentro das quatro restrições do case. Os requisitos funcionais cobrem matrícula, histórico, boletim, frequência, notas, certificados, declarações, relatórios e o cadastro mestre que os sustenta. Os não funcionais carregam as metas de latência, disponibilidade, RTO e RPO. R3 e R4 são atendidas por desenho (regra de negócio em Django; frontend React modular sem microfrontend). R1 e R2 são atendidas **com tensões declaradas**: serviços e banco transacional no on-prem existente, mas com borda AWS e documentos e backups no Amazon S3; stack sem pagamento de licença, mas com Terraform e Vault (BSL 1.1) e Redis (licença alterada). Cada tensão tem fallback e parecer pendente. A matriz no fim liga cada tema do deck ao arquivo que o demonstra. Diagramas oficiais: ver a [galeria de diagramas](../README.md#diagramas).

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
| RF-CER-04 | Guardar o PDF em armazenamento de objeto (Amazon S3, com versionamento e Object Lock) | O banco guarda metadado e hash, não o binário. Retenção pela guarda legal (A9) |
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
| RNF-RPO-02 | Desastre de site | RTO ≤ 4 h e RPO ≤ 5 min (WAL / pgBackRest), segundo datacenter ou extensão AWS |
| RNF-ESC-01 | Pico de usuários | ~25–40 mil simultâneos **[Assunção]** |
| RNF-ESC-02 | Pico na borda | ~3–5 mil req/s **[Assunção]** |
| RNF-ESC-03 | Pico de escrita no diário | ~1.500 escritas/s **[Assunção]** |
| RNF-ESC-04 | Escala seletiva | `svc-frequencia`, `svc-notas` e `svc-matricula` escalam sem escalar os demais. `svc-validacao` escala sem escalar a emissão. O worker de cada serviço escala sem escalar a API |
| RNF-OPS-01 | Deploy | Canary sem derrubar a rede; rollback < 5 min |
| RNF-OPS-02 | Calendário | Change freeze na matrícula e no fechamento; nenhum cutover de strangler nessas janelas |
| RNF-OPS-03 | Migração de schema | Expand/contract; um deploy não quebra contrato e schema juntos |
| RNF-CON-01 | Conexão de banco | Pool de transação; ordem de grandeza de 3.000 conexões de aplicação para 150–300 físicas no PostgreSQL |
| RNF-CUS-01 | Licença | Nenhuma licença paga de software na solução (Terraform, Vault e Redis são usados sem taxa; a nuvem é consumo, não licença) |
| RNF-CUS-02 | Capacidade | O núcleo usa o ambiente on-prem existente; a capacidade segue a medição, e este case não dimensiona o on-prem. Bursting na AWS é otimização de capital, não condição do SLO |
| RNF-SEG-01 | Residência | O banco transacional de aluno tem fonte primária on-prem. Documentos oficiais e backups ficam em S3 `sa-east-1`, somente cifrados (SSE-KMS), em bucket privado, com base legal, DPA e parecer do DPO. Nada sai da região Brasil |
| RNF-SEG-02 | Trânsito e repouso | TLS 1.2+ na borda; mTLS entre serviços; cifra em repouso no disco e no objeto (SSE-KMS no S3, acesso por VPC endpoint) |
| RNF-SEG-03 | Superfície do legado | WAF na frente do .NET 6 enquanto ele existir |
| RNF-OBS-01 | Operação | Log, métrica e trace com identificador de correlação; SLO com alerta de burn-rate |
| RNF-OBS-02 | Gate da migração | Legado e novo instrumentados com OpenTelemetry desde a Fase 0; go/no-go e rollback de cada corte por indicador (latência, erro, lag de CDC, reconciliação). Painel único no Grafana, inclusive a borda AWS. Ver [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |
| RNF-IDE-01 | Integridade de escrita | POST de matrícula, nota e frequência exige chave de idempotência |
| RNF-DEG-01 | Degradação | Se o write path saturar, consulta segue em modo leitura; o cliente de diário guarda rascunho e reenvia |

Detalhe de cenário de falha, ensaio de carga e controle de segurança: [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md). Dinheiro e faixa de custo: [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).

## Restrições do case

### R1. O sistema é on-premise

**Como atendemos.** Os serviços Django, os bancos PostgreSQL novos e o legado permanecem no ambiente on-premise que a SME já opera. Este case não redesenha esse ambiente: usa o legado (.NET 6 e React em VMs) e o PostgreSQL dele até o desligamento; coloca os bancos novos e os serviços Django em containers na plataforma que a infra já oferece (Kubernetes on-prem existente); e convive com AD/LDAP, Keycloak, RabbitMQ, Debezium, o Redis da aplicação e a stack de observabilidade. A distribuição e a capacidade do cluster são do time de infraestrutura; este case não dimensiona o on-prem. A capacidade se ajusta pela medição da Fase 0 ([12-observabilidade-migracao.md](12-observabilidade-migracao.md), ADR-020).

**Tensões declaradas com R1.** A visão alvo recomendada **não é 100% on-premise**:

1. **Borda AWS** (CloudFront, WAF, API Gateway, Lambda Authorizer, ElastiCache) na entrada: o TLS do usuário termina na AWS, e o dado de aluno transita pela nuvem.
2. **Amazon S3 `sa-east-1` com documentos oficiais e backups cifrados** (ADR-013): documentos de alunos, inclusive menores, e cópias do banco passam a ficar **armazenados** na AWS. Vale “banco transacional on-prem”, não mais “dado de aluno só on-prem”. Mitigações: SSE-KMS com chave da SME, bucket privado, acesso por VPC endpoint e credencial de curta duração, Object Lock, região Brasil, sem replicação para fora do país; DPA e parecer do DPO antes da Fase 1.

A Fase 0 não usa AWS (o backup segue no repositório que a infra já opera). O fallback 100% on-premise está documentado e ensaiado para o caso de a leitura literal de R1 prevalecer: APISIX + Keycloak validando na entrada (ADR-006, ADR-010) e armazenamento S3-compatível on-prem no lugar do S3 (ADR-013), sem mudar os serviços, porque eles falam API S3.

A nuvem entra como decisão de governança, descrita em [03-proposta-de-solucao.md](03-proposta-de-solucao.md) e desenhada em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md). Desligar a borda e o S3 devolve o mesmo chart e o mesmo cliente S3 ao datacenter. Esse é o sentido operacional de “on-prem” aqui: o banco e a execução obrigatórios não moram na conta de um provedor.

### R2. Só software de código aberto, livre de licença

**Como atendemos.** A maior parte do que a solução instala está no inventário abaixo, com licença OSI ou da Free Software Foundation, sem royalty e sem chave de ativação. A proposta recusa a linha estável paga do Linkerd para instituição grande, OpenShift por assinatura, Aurora por engine fechada e a edição comercial do MinIO.

**Tensões declaradas com R2.** Duas escolhas de mercado **não são software livre na leitura estrita (OSI)**:

- **Terraform e HashiCorp Vault** estão sob Business Source License 1.1 (*source available*, não OSI). O uso interno, em produção e sem taxa, é permitido; o que a BSL restringe é oferecer produto concorrente da HashiCorp (ADR-011).
- **Redis** mudou de licença: 7.4 a 7.8 saem sob RSALv2 ou SSPLv1 (não OSI); a partir do Redis 8 há também a opção AGPL-3.0 (open source, com copyleft de rede). Uso interno sem taxa é permitido (ADR-012).

“Livre de licença” aqui significa, no mínimo, sem pagamento para usar e operar. Terraform, Vault e Redis cabem nessa leitura funcional, e **não** cabem em “somente código aberto” na leitura estrita. O fallback é compatível e está pronto: **OpenTofu e OpenBao** (MPL-2.0) e **Valkey** (BSD-3-Clause). A troca não muda os serviços (HCL e API do Vault compatíveis; protocolo Redis idêntico) e é gatilho de reabertura se o jurídico ou a governança vetar a licença.

Serviço gerenciado de nuvem (CloudFront, AWS WAF, API Gateway, Lambda, ElastiCache, EKS, RDS, S3, KMS) não é software instalado pela solução e não entra no inventário de licenças. **Isso não elimina a tensão:** na visão alvo, a borda de entrada e o armazenamento de objeto são serviços proprietários pagos por uso. A proposta assume essa leitura (R2 vale para o software que a instituição instala e opera; serviço gerenciado é contratação de infraestrutura) e a submete à governança. Se a leitura prevalecente for a literal, a borda volta a ser APISIX + Coraza + Keycloak on-prem e o objeto volta a ser storage S3-compatível on-prem (Ceph via Rook), tudo open source (ADR-006, ADR-010, ADR-013).

### R3. A instituição está migrando a stack para Python Django

**Como atendemos.** A regra de negócio nova é Django 5.2 LTS com Django REST Framework, um microsserviço por subdomínio: `svc-cadastro`, `svc-matricula`, `svc-frequencia`, `svc-notas`, `svc-avaliacao`, `svc-documentos`, `svc-validacao`, `svc-relatorios`. Celery executa tarefa do próprio serviço, em Deployment separado da API. O admin do Django cobre backoffice interno de cada serviço, atrás do mesmo SSO.

R3 não obriga reescrever gateway, banco, fila, identidade e malha em Django. Esses são produtos especializados de plataforma, também open source. Keycloak permanece Keycloak. Trocar identidade madura por um app Django caseiro aumentaria risco de autenticação sem atender o case. A justificativa de produtividade e o contorno dos limites de performance do Django estão em [03-proposta-de-solucao.md](03-proposta-de-solucao.md).

### R4. Avaliar ganhos e riscos de microfrontend

**Como atendemos.** A avaliação está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md), com matriz ponderada. A decisão é não adotar microfrontend. O frontend alvo é um SPA React modular por feature (TypeScript, Vite), com code splitting por rota, servido por S3 + CloudFront. A convivência temporária do SPA React legado com o SPA novo é roteamento na borda, por rota, no mesmo framework, sem composição de microfrontend em runtime. Registro formal: ADR-004 e ADR-005 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

## Assunções

Todas as premissas numéricas e de organização usadas nos requisitos. Se uma delas cair, o desenho se ajusta no ponto indicado, sem trocar o estilo da arquitetura. O calendário de cerca de 12 meses (Fases 0 a 4 no ano 1, Fase 5 no ano 2) usa o time de A4. Acelera: senioridade em Django e React, acesso rápido a DBA e à infra, Direct Connect e parecer do DPO cedo, regras do legado documentadas. Atrasa: time menor ou júnior, contratação AWS ou DPA lenta, regra de negócio escondida no código, divergência na reconciliação.

| ID | Assunção | Se for falsa |
|---|---|---|
| A1 | Porte da rede: ~1.500 escolas, ~800 mil alunos, ~40 mil servidores, ~1,5 milhão de usuários potenciais | Recalibrar partição, pool e capacidade; contextos permanecem |
| A2 | Pico: 25–40 mil simultâneos, 3–5 mil req/s na borda, ~1.500 escritas/s no diário | Ensaio k6 redefine HPA, KEDA e fila virtual |
| A3 | Frequência na ordem de 800 milhões de linhas por ano letivo | Abaixo disso a partição ainda vale pelo ciclo de vida do ano; o desenho não depende do número exato |
| A4 | Time de ~8–10 pessoas: 1 squad de produto (~6–7: tech lead/arquiteto, 3 backend Django, 1–2 frontend React, 1 QA) e 2 de plataforma/SRE/observabilidade, com apoio part-time do DBA e da infra on-prem da SME. O cronograma usa esse tamanho e essa senioridade e muda se a composição mudar | Time menor ou júnior alonga o ano 1: um squad de ~5 sem SRE dedicado entrega Fases 0, 1 e 2 (Diário) e Documentos; Matrícula só entra se estiver pronta até o início de novembro — se perder a janela, desliza um ciclo letivo. Mais de 3 squads de frontend reabrem microfrontend pelos gatilhos do documento 07 |
| A5 | Existe AD/LDAP alcançável no datacenter | Keycloak opera com usuário local até o diretório existir |
| A6 | Há janelas de calendário conhecidas (matrícula, bimestre, Censo) | O cron scaler do KEDA usa o calendário real que a SME publicar |
| A7 | Regras de vaga, média e frequência mínima serão entregues pelo negócio como política | Shadow traffic contra o legado segura o corte até a regra fechar |
| A8 | Quais documentos exigem ICP-Brasil será definido pelo jurídico | pyHanko cobre PAdES nos dois casos; o fluxo de certificado ICP é que muda |
| A9 | O prazo de guarda do diário e do PDF será informado pelo jurídico | Partição anual permite destacar ano sem escolher o prazo agora |
| A10 | O layout do Educacenso muda por edição do Inep | O gerador é versionado por layout; o mart não imita o arquivo |
| A11 | O ambiente on-prem existente absorve o SLO do núcleo; bursting na AWS é opção, não premissa. Este case não dimensiona o on-prem | Se a medição da Fase 0 mostrar que o ambiente atual não cabe o pico, ampliar (infra da SME ou bursting) é decisão de C-level e sai do núcleo obrigatório |
| A12 | Segundo site de DR será ou outro datacenter ou a extensão AWS em sa-east-1 | Os dois cumprem RTO/RPO; a recomendação de AWS está no documento 03. Como o backup já vai para o S3, o pilot light é mais barato |
| A13 | DPO e jurídico aprovam: documentos oficiais e backups cifrados no S3 `sa-east-1`; uso interno de Terraform, Vault e Redis sob BSL, RSAL/SSPL ou AGPL | Se o S3 for vetado: storage S3-compatível on-prem (Ceph via Rook, ADR-013) e backup no repositório da infra. Se a licença for vetada: OpenTofu, OpenBao e Valkey (ADR-011, ADR-012). Serviços não mudam |

## Entregáveis pedidos pelo material

O case pede uma apresentação com diagnóstico, proposta, trade-offs, plano incremental e ganhos. O pacote reparte isso assim:

| Entregável | Arquivo que responde |
|---|---|
| Diagnóstico do problema | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) |
| Proposta de arquitetura (visão) | [03-proposta-de-solucao.md](03-proposta-de-solucao.md) |
| Proposta de arquitetura (aplicação, DDD, APIs, eventos) | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) |
| Proposta de arquitetura (infraestrutura on-prem e extensão) | [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) |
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
| Síncrono (REST) versus assíncrono (eventos; Kafka, RabbitMQ, SQS citados no deck) | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (política, endpoints, outbox, RabbitMQ); ADR-008 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md). Kafka foi avaliado e adiado. SQS não entra: é protocolo proprietário sem equivalente on-prem, e o RabbitMQ roda dos dois lados. Na extensão AWS a fila continua RabbitMQ (Amazon MQ), um modelo só |
| Resiliência: circuit breaker, retry, rate limit, observabilidade (log, trace, métrica) | [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (timeout, retry idempotente, pybreaker, bulkhead, `Idempotency-Key`, OpenTelemetry no serviço e no SPA); [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) (AWS WAF e rate limit na borda, throttling do API Gateway, api-breaker do APISIX interno); [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) (SLO, burn-rate, OTel, Prometheus, Grafana, Loki, Tempo); [12-observabilidade-migracao.md](12-observabilidade-migracao.md) (baseline, painel legado × novo × borda, go/no-go e rollback); ADR-020 |
| PostgreSQL: consulta, índice, partição, isolamento entre serviços | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) (causa); [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md) (partição de frequência e de notas, índice, banco por serviço); [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) (CloudNativePG, Patroni, PgBouncer, réplica); ADR-009 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md); técnicas de consulta em [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md) |
| DevOps e Kubernetes: blue/green, canary, infraestrutura como código. Este case não dimensiona o on-prem | [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) (Kubernetes on-prem existente, HPA, KEDA); [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) (canary no cutover); ADR-007 e ADR-011 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md) (plataforma existente e GitOps; Terraform e Vault) |
| Legado: integração on-prem com nuvem (AWS, Azure, GCP citados no deck) | [03-proposta-de-solucao.md](03-proposta-de-solucao.md) (posição: serviços e banco on-prem, com borda AWS e S3); [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md); ADR-006, ADR-015 e ADR-016 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md). O padrão (Kubernetes, PostgreSQL, API S3, protocolo Redis, VPN) é portátil; a nuvem concreta recomendada é AWS sa-east-1, não três nuvens ao mesmo tempo |
| Governança: risco, débito técnico, roadmap, stakeholders (C-level e PMs) | [01-entendimento-e-diagnostico.md](01-entendimento-e-diagnostico.md) (matriz de riscos, débito do .NET 6); este arquivo (rastreabilidade e restrições); [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md) (roadmap e stakeholders); [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md); custo para decisão de C-level em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md) |

O tema de microfrontend é restrição R4 do case prático, não um tópico da seção 1. Está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md) e no ADR-005.

## Inventário OSS e licenças

### Como ler a licença

“Livre de licença” no case é ausência de royalty, assinatura e chave. As classes abaixo cabem nessa regra, com obrigação diferente se a SME modificar o código:

| Classe | Licenças deste inventário | Obrigação prática |
|---|---|---|
| Permissiva | MIT, BSD-2-Clause, BSD-3-Clause, ISC, Apache-2.0, PostgreSQL License, PSF | Uso interno sem royalty. Apache-2.0 pede manter aviso e registrar mudança relevante. Não obriga abrir o sistema acadêmico |
| MPL-2.0 | RabbitMQ (e OpenTofu e OpenBao, se o fallback for acionado) | Copyleft de arquivo: arquivo MPL modificado se publica; código nosso em outros arquivos não vira MPL |
| LGPL | psycopg 3 (LGPL-3.0) | Copyleft da biblioteca. A aplicação que só vincula permanece nossa. Modificação na biblioteca se publica |
| GPL-3.0 | Ansible | Ferramenta de automação. Playbook de infraestrutura não transforma o Django em GPL |
| AGPL-3.0 | Grafana, Loki, Tempo, k6; Redis 8+ (opção AGPL) | Se modificarmos e oferecermos pela rede, publicamos o fonte da modificação. Política: imagem e binário upstream; patch nosso só com essa publicação |
| Source available, **não OSI** | Terraform e Vault (BSL 1.1); Redis 7.4–7.8 (RSALv2 ou SSPLv1) | Uso interno e sem taxa permitido. Proibido oferecer o produto como serviço concorrente do fornecedor, o que a SME não faz. **Não cabe em “open source” estrito:** tensão declarada com R2, com fallback (OpenTofu, OpenBao, Valkey). Fixar versão; revisar a cada release; parecer do jurídico |

Política operacional: pin de versão, imagem a partir do Harbor com scan Trivy, e revisão deste inventário quando um projeto mudar a licença. Foi o que aconteceu com Terraform, Vault, Redis e MinIO, e é por isso que as três primeiras escolhas têm fallback registrado. A revisão é contínua, não um anexo esquecido.

### Escolhas com tensão de licença ou de fornecimento

Estas quatro escolhas (em três ADRs) são decisão de produto com custo de restrição declarado, não preferência estética. A decisão anterior (OpenTofu, OpenBao, Valkey, Ceph) foi substituída pelo usuário em favor de maturidade, ecossistema e conhecimento do time; as opções antigas viraram fallback. O registro completo está nos ADR-011, ADR-012 e ADR-013 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

| Decisão | Adotado | Licença | Fallback (compatível) | Tensão com R1/R2 |
|---|---|---|---|---|
| IaC | Terraform | Business Source License 1.1 (desde ago/2023), não OSI | OpenTofu (MPL-2.0): lê o mesmo HCL e o mesmo estado, com divergência crescente | R2: BSL não é open source OSI. Uso interno sem taxa é permitido |
| Segredos e PKI | HashiCorp Vault | Business Source License 1.1 (desde ago/2023), não OSI | OpenBao (MPL-2.0), fork do Vault 1.14 **[Assunção a validar]** | R2, mesma restrição |
| Cache | Redis (ElastiCache for Redis na borda; Redis on-prem na aplicação) | 7.4–7.8: RSALv2 ou SSPLv1, não OSI. 8+: RSALv2, SSPLv1 ou AGPL-3.0 | Valkey (BSD-3-Clause, Linux Foundation): mesmo protocolo | R2: licença mudou; AGPL tem copyleft de rede |
| Objeto | Amazon S3 `sa-east-1` (serviço gerenciado) | Proprietário, fora do inventário | Ceph RGW via Rook (LGPL-2.1 e Apache-2.0), com a mesma API S3; MinIO só se a licença e a manutenção forem reavaliadas | R1: documentos e backups ficam na AWS. R2: serviço proprietário |

Kafka é Apache-2.0 e mesmo assim foi adiado: o motivo é custo operacional para o time pequeno, não licença (ADR-008). ingress-nginx é Apache-2.0 e foi aposentado em março de 2026; por isso o ingress interno (e o gateway da Fase 0 e do fallback) é APISIX com Gateway API. OpenShift fica de fora por assinatura. Aurora fica de fora porque a engine é proprietária; se a extensão AWS existir, o banco gerenciado é RDS for PostgreSQL.

Linkerd tem uma armadilha de licença que o inventário torna explícita. O código é Apache-2.0. Desde 2024 o projeto open source publica artefato *edge*; o artefato *stable* da distribuição Buoyant Enterprise for Linkerd é gratuito só para organização com menos de 50 empregados. A SME ultrapassa esse corte. **A proposta usa código e artefato Apache-2.0 (edge, ou build nosso a partir do fonte). Não usa a distribuição paga.** Se a operação de edge pesar demais no time, a alternativa de malha é Cilium, também Apache-2.0, sem mudar o desenho de mTLS. Isso é gatilho do ADR-014, não uma segunda malha no dia um.

### Inventário do que a solução instala

| Componente | Função | Licença | Por que é livre de licença |
|---|---|---|---|
| Python 3.12+ | Runtime | PSF License | Permissiva, sem royalty |
| Django 5.2 LTS | Framework dos serviços de negócio | BSD-3-Clause | Permissiva, sem royalty |
| Django REST Framework | API HTTP | BSD-3-Clause | Permissiva, sem royalty |
| Gunicorn | Servidor WSGI | MIT | Permissiva, sem royalty |
| Uvicorn | Workers ASGI onde a view é I/O | BSD-3-Clause | Permissiva, sem royalty |
| psycopg 3 | Driver PostgreSQL | LGPL-3.0 | Open source; copyleft só do driver |
| Celery | Tarefa assíncrona | BSD-3-Clause | Permissiva, sem royalty |
| django-health-check | Probe de saúde | MIT | Permissiva, sem royalty |
| pybreaker | Circuit breaker no cliente Python | BSD-3-Clause | Permissiva, sem royalty |
| WeasyPrint | PDF | BSD-3-Clause | Permissiva, sem royalty |
| pyHanko | Assinatura PAdES | MIT | Permissiva, sem royalty |
| OpenTelemetry SDK | Instrumentação | Apache-2.0 | Permissiva, sem royalty |
| React | UI | MIT | Permissiva, sem royalty |
| TypeScript | Tipagem do frontend | Apache-2.0 | Permissiva, sem royalty |
| Vite | Build e code splitting do frontend | MIT | Permissiva, sem royalty |
| React Router | Rotas da SPA | MIT | Permissiva, sem royalty |
| TanStack Query | Cache e estado de servidor | MIT | Permissiva, sem royalty |
| React Hook Form | Formulário do diário | MIT | Permissiva, sem royalty |
| Zod | Validação de formulário | MIT | Permissiva, sem royalty |
| oidc-client-ts | OIDC Authorization Code + PKCE | Apache-2.0 | Permissiva, sem royalty |
| Dexie | Rascunho offline em IndexedDB | Apache-2.0 | Permissiva, sem royalty |
| Vitest | Teste de unidade do frontend | MIT | Permissiva, sem royalty |
| Testing Library | Teste de componente | MIT | Permissiva, sem royalty |
| Playwright | Teste de ponta a ponta de UI | Apache-2.0 | Permissiva, sem royalty |
| OpenTelemetry JS (Web) | Trace do navegador | Apache-2.0 | Permissiva, sem royalty |
| Grafana Faro | RUM e Web Vitals no Grafana | Apache-2.0 | Permissiva, sem royalty |
| Apache APISIX | Ingress interno; gateway da Fase 0 e do fallback | Apache-2.0 | Permissiva, sem royalty |
| APISIX Ingress Controller | Gateway API no Kubernetes | Apache-2.0 | Permissiva, sem royalty |
| Coraza | WAF on-prem | Apache-2.0 | Permissiva, sem royalty |
| OWASP CRS | Regras do WAF | Apache-2.0 | Permissiva, sem royalty |
| Keycloak | OIDC/OAuth2 | Apache-2.0 | Permissiva, sem royalty. Build upstream, não o produto com subscrição |
| PostgreSQL 16/17 | Banco | PostgreSQL License | Permissiva, sem royalty |
| CloudNativePG | Operador dos clusters novos | Apache-2.0 | Permissiva, sem royalty |
| Patroni | Failover do PostgreSQL legado em VM | MIT | Permissiva, sem royalty |
| etcd | Consenso do Patroni | Apache-2.0 | Permissiva, sem royalty |
| PgBouncer | Pool de transação | ISC | Permissiva, sem royalty |
| pgBackRest | Backup e PITR | MIT | Permissiva, sem royalty |
| Redis (Community / Open Source 8) | Cache da aplicação, rate limit, lock, chave de idempotência | RSALv2 / SSPLv1 (7.4–7.8); AGPL-3.0 como opção (8+) | **Não é OSI** nas versões 7.4–7.8. Sem royalty para uso interno. Ver escolha e fallback Valkey |
| RabbitMQ | Fila e evento | MPL-2.0 | Open source, sem royalty; copyleft de arquivo |
| Debezium Server | CDC do PostgreSQL legado | Apache-2.0 | Permissiva, sem royalty |
| Kubernetes | Orquestração no ambiente on-prem existente | Apache-2.0 | Permissiva, sem royalty. A distribuição é a que a SME já opera; este case não a escolhe |
| Helm | Pacote de manifest | Apache-2.0 | Permissiva, sem royalty |
| Harbor | Registry e admissão de imagem | Apache-2.0 | Permissiva, sem royalty |
| Trivy | Scan de imagem e de CVE | Apache-2.0 | Permissiva, sem royalty |
| Argo CD | GitOps | Apache-2.0 | Permissiva, sem royalty |
| Argo Rollouts | Canary e blue/green | Apache-2.0 | Permissiva, sem royalty |
| KEDA | Escala por fila e por calendário | Apache-2.0 | Permissiva, sem royalty |
| Karpenter | Escala de nó só na extensão AWS | Apache-2.0 | Permissiva, sem royalty. Fora do núcleo |
| Terraform (CLI Community) | IaC | BSL 1.1 | **Não é OSI.** Sem royalty para uso interno. Ver escolha e fallback OpenTofu |
| Ansible | Configuração de VM e de base | GPL-3.0 | Open source, sem royalty; não cobre o código da aplicação |
| GitLab CE | Repositório e CI | MIT (edição Community) | Permissiva, sem royalty. Feature exclusiva da edição paga não entra |
| HashiCorp Vault (Community) | Segredo, rotação, PKI do mTLS | BSL 1.1 | **Não é OSI.** Sem royalty para uso interno. Ver escolha e fallback OpenBao |
| External Secrets Operator | Segredo no cluster | Apache-2.0 | Permissiva, sem royalty |
| Unleash | Feature flag, linha OSS | Apache-2.0 | Permissiva, sem royalty. Feature exclusiva da linha paga não entra |
| Linkerd | mTLS, linha Apache-2.0 | Apache-2.0 | Permissiva, sem royalty, desde que não se use a distribuição stable paga |
| k6 | Ensaio de carga | AGPL-3.0 | Open source, sem royalty. Ferramenta de CI/ensaio; política AGPL acima |
| OpenTelemetry Collector | Recebimento de telemetria | Apache-2.0 | Permissiva, sem royalty |
| Prometheus | Métrica | Apache-2.0 | Permissiva, sem royalty |
| Alertmanager | Alerta | Apache-2.0 | Permissiva, sem royalty |
| Grafana | Painel | AGPL-3.0 | Open source, sem royalty, com a política de não fork silencioso |
| Loki | Log | AGPL-3.0 | Idem |
| Tempo | Trace | AGPL-3.0 | Idem |

Ferramenta de segurança de pipeline citada no documento 10 (análise estática, teste dinâmico, segredo em repositório, política de cluster) segue a mesma regra: só entra se a licença estiver nesta tabela de classes. O inventário vivo mora com a plataforma e acompanha o roadmap de débito.

### O que não está neste inventário de propósito

| Peça | Situação |
|---|---|
| CloudFront, Amazon S3 (documentos oficiais, backups, assets do SPA), AWS WAF, API Gateway, Lambda, ElastiCache (engine Redis), KMS, Secrets Manager, Direct Connect, VPN | Borda da visão alvo, armazenamento de objeto e enlace. Serviço gerenciado, pago por uso, fora deste inventário. O fallback OSS é APISIX + Coraza + Keycloak na borda e Ceph via Rook no objeto, e o mesmo build estático do SPA pode ser servido por lá |
| EKS, RDS for PostgreSQL, Amazon MQ (engine RabbitMQ) | Passo 2 opcional. Não é instalado no núcleo. RDS é PostgreSQL, não Aurora. Amazon MQ fala a mesma API do RabbitMQ |
| SQS, Aurora, Azure, GCP | Não adotados. SQS e Aurora quebram a regra de engine aberta. Outra nuvem permanece portabilidade do chart, não um segundo desenho |
| Buoyant Enterprise for Linkerd, GitLab EE, Unleash Enterprise, Red Hat build de Keycloak ou de OpenShift, AIStor (MinIO comercial), Terraform Cloud/HCP Terraform e Vault Enterprise (edições pagas) | Assinatura. Fora da solução |
