# Entendimento e diagnóstico

**Resumo.** A rede municipal (SME) opera matrícula, diário, boletim, histórico, certificados, declarações e prestação de contas num monolito .NET 6 com frontend React e um PostgreSQL único. Os sete problemas do case se reforçam: pico sem fila, conexão direta sem pool, relatório em cima do OLTP, tabela que só cresce, escala em bloco e deploy da aplicação inteira. Cada sintoma abaixo tem uma causa técnica provável, a métrica que a confirma na Fase 0 e a resposta da proposta. A ordem de extração segue o calendário letivo de um plano de cerca de 12 meses: o diário entra na primeira janela segura (recesso de julho e 3º bimestre), a matrícula precisa caber antes de novembro, documentos e relatórios saem antes da emissão de fim de ano, e avaliação e cadastro ficam para a Fase 5, no ano 2. Diagramas oficiais: ver a [galeria de diagramas](../README.md#diagramas).

## Contexto

O case descreve uma instituição que administra o sistema acadêmico de uma grande rede de educação. Na prática da SME isso é o sistema de gestão escolar da rede municipal: a secretaria, as regionais e as escolas usam o mesmo sistema para o ano letivo inteiro.

O que o sistema faz hoje, num único deploy:

| Módulo citado no case            | Uso na rede                      | Quando dói                                       |
| -------------------------------- | -------------------------------- | ------------------------------------------------ |
| Matrícula                        | Vaga, rematrícula, transferência | Início do ano letivo                             |
| Frequência                       | Presença por aula, base do Censo | Todo dia letivo; pico no fechamento              |
| Lançamento de notas              | Nota por componente e período    | Fim de bimestre                                  |
| Boletim e fechamento             | Consolidação do período          | Fechamento de bimestre                           |
| Histórico                        | Vida escolar do aluno            | Consulta contínua; emissão em massa na conclusão |
| Certificados e declarações       | Documento com prazo e fé pública | Formatura, transferência, pedido de família      |
| Relatórios e prestação de contas | Educacenso e órgãos de controle  | Janelas do Inep e da fiscalização                |

A stack atual é a do case: **.NET 6**, **React**, **PostgreSQL**. O .NET 6 saiu de suporte em 12 de novembro de 2024. Em dezembro de 2026 o runtime está há mais de dois anos sem correção de segurança do fabricante. Isso é fato, não hipótese.

Premissas de porte usadas no diagnóstico, a calibrar com telemetria real na Fase 0. Até lá são **[Assunção]**:

| Grandeza                                                           | Valor de trabalho                                                                                                                                                            |
| ------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Escolas                                                            | ~1.500                                                                                                                                                                       |
| Alunos                                                             | ~800 mil                                                                                                                                                                     |
| Professores e servidores                                           | ~40 mil                                                                                                                                                                      |
| Usuários potenciais, com responsáveis                              | ~1,5 milhão                                                                                                                                                                  |
| Pico simultâneo (matrícula online + lançamento no fim do bimestre) | ~25–40 mil                                                                                                                                                                   |
| Pico na entrada                                                    | ~3–5 mil req/s                                                                                                                                                               |
| Pico de escrita no diário                                          | ~1.500 escritas/s                                                                                                                                                            |
| Frequência                                                         | ~800 mil alunos × 200 dias × ~5 aulas ≈ 800 milhões de linhas por ano letivo                                                                                                 |
| Time de engenharia                                                 | ~8–10 pessoas: 1 squad de produto (~6–7) e 2 de plataforma/SRE/observabilidade, com DBA e infra on-prem em apoio part-time. O cronograma depende do tamanho e da senioridade |

Oitocentos milhões de linhas por ano, no mesmo banco que também fecha boletim e gera o Censo, explicam por que “colocar mais máquina no monolito” não fecha a conta.

## O que o case pede e o que este documento entrega

O material pede diagnóstico, proposta, trade-offs, plano incremental e ganhos em performance, disponibilidade, custo e operação. Este arquivo é só o diagnóstico. A proposta executiva está em [03-proposta-de-solucao.md](03-proposta-de-solucao.md), a aplicação em [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md), a infraestrutura em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md), a convivência com o legado em [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md), o plano em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md). A medição que confirma as causas, compara legado e novo e libera cada corte está em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

As causas abaixo são as mais prováveis diante dos sintomas e da stack. A Fase 0 instrumenta o legado e o caminho novo (OpenTelemetry), tira o baseline de volumetria e de performance, liga `pg_stat_statements`, o PgBouncer e a réplica de leitura. Esse baseline é o gate do que vem depois. Nenhuma reescrita começa antes dessa medição.

## Mapa das causas

| Causa-raiz                                                      | Problemas que explica | Resposta                                                                                             |
| --------------------------------------------------------------- | --------------------- | ---------------------------------------------------------------------------------------------------- |
| Escala em bloco do monolito                                     | P1, P5                | Microsserviço Django por subdomínio; HPA da API e KEDA do worker, por serviço                        |
| Ausência de cache e de fila                                     | P1, P6, P7            | Redis; fila Celery; 202 no fechamento, no documento e no relatório; fila virtual na matrícula |
| Relatórios pesados no mesmo OLTP                                | P1, P6, P7            | Réplica de leitura já na Fase 0; `svc-relatorios` sobre data mart                                    |
| Conexões diretas, sem pool, e transações longas                 | P3, P6                | PgBouncer em transaction pooling; transação curta; `statement_timeout` no OLTP                       |
| Locks e contenção no lançamento simultâneo de nota e frequência | P1, P3                | Partição, escrita curta e idempotente, lote por fila, bulkhead de pool                               |
| Tabelas gigantes sem particionamento                            | P2, P6                | Partição declarativa por `ano_letivo` em frequência e nota                                           |
| Deploy único, sem canary                                        | P4                    | Argo Rollouts (canary e blue/green), migração expand/contract, change freeze                         |
| .NET 6 fora de suporte desde nov/2024                           | P4, P7                | Débito de segurança com data de desligamento; WAF na frente já na Fase 0                             |

P1 a P7 são os sete problemas do case, na ordem do material.

## Os sete problemas

### P1. Picos derrubam o sistema

**Sintoma.** No início do ano letivo, na matrícula, no lançamento de notas e no fechamento de bimestre, o acesso simultâneo derruba o sistema por sobrecarga.

**Causa-raiz provável.** O processo é um só. O pico de um módulo ocupa CPU, pool e banco dos outros. Não há cache de leitura quente (estrutura escolar, boletim já consolidado) nem fila para achatar a rajada. O relatório que roda no mesmo OLTP compete com o lançamento. A matrícula online, se aceitar todo mundo ao mesmo tempo, transforma um pico previsível em queda.

**Evidência a coletar.** Requisições por segundo, sessões simultâneas e taxa de 5xx/timeout no ponto de entrada, quebradas por rota e sobrepostas ao calendário letivo. CPU, memória e saturação de thread do processo único. No PostgreSQL, conexões ativas e espera de lock no mesmo intervalo. Registro de qual módulo estava em pico quando o outro também falhou: isso separa “falta capacidade total” de “falta isolar”.

**Resposta na proposta.** Escalar `svc-frequencia`, `svc-notas` e `svc-matricula` à parte, com HPA da API e com KEDA do worker pré-agendado no calendário letivo. Cache Redis para leitura quente. Tráfego inválido descartado no APISIX (WAF Coraza, rate limit por IP, por token e por rota, autenticação com 401/403 antes de qualquer serviço); limite por escola no serviço. Fila virtual na matrícula online. Fechamento de bimestre e geração em massa saem do caminho síncrono (HTTP 202). Relatório sai do primário. Meta: o pico de **[Assunção]** 25–40 mil simultâneos ocorre sem queda. Detalhe de escala em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md) e [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md).

### P2. Volume de dados e de usuários só cresce

**Sintoma.** O volume de dados e de usuários cresce de forma constante. O que era lento no ano passado fica pior neste, mesmo sem pico.

**Causa-raiz provável.** Frequência e nota são tabelas append-only de centenas de milhões de linhas por ano letivo, sem partição. Índice, vacuum e backup varrem a história inteira para servir o ano corrente. Usuários crescem com a rede (responsáveis entram no canal online) e o monolito trata cadastro, diário e relatório no mesmo modelo físico.

**Evidência a coletar.** Linhas e bytes por tabela e por ano, se a coluna existir; se não existir, essa ausência já é achado. Crescimento mensal, dead tuples, duração de vacuum e de reindex, tamanho do backup, tempo de restore. Usuários distintos por mês. Projeção de três anos letivos com a regra de **[Assunção]** ~800 milhões de frequências por ano.

**Resposta na proposta.** Partição declarativa por `ano_letivo`, com subpartição por regional só se a medição pedir. Banco por serviço; clusters PostgreSQL dedicados para frequência, notas e matrícula. Ano encerrado pode ser destacado e arquivado sem reescrever a partição quente. O prazo de guarda é norma da rede e orientação jurídica, não chute de arquitetura **[Assunção: prazo a confirmar com o jurídico]**. Modelagem em [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md).

### P3. Queda de conexão no lançamento simultâneo

**Sintoma.** Quedas frequentes de conexão com o banco, em especial no lançamento simultâneo de notas e frequências.

**Causa-raiz provável.** A aplicação abre conexão direta ao PostgreSQL, sem pooler de transação. Cada worker do monolito segura sessão. No pico de escrita o número de sessões passa de `max_connections` e o banco recusa conexão nova. Transação longa (tela aberta, lote grande, lock de atualização na mesma turma) segura lock e sessão `idle in transaction`. O efeito visto pelo professor é “caiu a conexão”, não “houve espera de lock”.

**Evidência a coletar.** `pg_stat_activity` por estado (`active`, `idle`, `idle in transaction`) no horário do lançamento. Erros `too many connections`, reset e timeout no log da aplicação. Duração de transação (`xact_start`). Locks não concedidos e deadlocks. Relação entre conexões vindas da aplicação e `max_connections`. Se a recusa acontece com CPU de banco folgada, a causa é pool, não “PostgreSQL fraco”.

**Resposta na proposta.** PgBouncer em transaction pooling na frente de todo PostgreSQL, já na Fase 0, antes de reescrever o diário. Meta de trabalho do brief: na ordem de 3.000 conexões de aplicação para 150–300 conexões físicas (cerca de 10–20 vezes). Transação de lançamento curta, uma escrita idempotente por request. Lote grande vai para fila. Pools separados por serviço, para o relatório não consumir o pool do diário. Django sem estado de sessão, porque transaction pooling não preserva `SET`, cursor nomeado nem lock consultivo fora da transação.

### P4. Deploy arriscado

**Sintoma.** Qualquer alteração pequena exige subir a aplicação inteira e gera indisponibilidade em momento crítico.

**Causa-raiz provável.** Um artefato só, um banco só, uma janela só. Não há canary nem blue/green. Migração de schema e código sobem juntos, então o rollback de código não desfaz o schema. O medo do deploy reduz a frequência de correção, o que aumenta o tamanho de cada mudança. O .NET 6 sem patch transforma correção de segurança na mesma janela arriscada.

**Evidência a coletar.** Percentual de deploys com janela anunciada de indisponibilidade. Duração da janela. Taxa de mudança que volta atrás. Tempo real de rollback. Número de módulos recompilados para uma correção de uma tela. Contagem de CVE do runtime sem correção disponível upstream.

**Resposta na proposta.** Cada serviço novo tem deploy próprio. Argo Rollouts faz canary 5% → 25% → 50% → 100%, com análise de erro e latência no Prometheus, e blue/green quando a mudança for sensível. Rollback de deploy em menos de 5 minutos. Schema em expand/contract: o deploy nunca quebra o contrato e o schema ao mesmo tempo. Change freeze no calendário de matrícula e de fechamento de bimestre. Fora do freeze, o alvo é deploy diário sem derrubar a rede. Dentro do freeze, só correção com aprovação explícita e o mesmo canary.

### P5. Escala em bloco

**Sintoma.** Não dá para escalar só o módulo sobrecarregado. A aplicação inteira escala em bloco.

**Causa-raiz provável.** Um processo e um banco. Réplica horizontal copia matrícula, diário, relatório e emissão juntos. O recurso ocioso de um módulo não alivia o outro, e o recurso do módulo quente não pode ser comprado sem carregar o resto. Connection string e cache, se existirem, também são globais.

**Evidência a coletar.** No pico do diário, uso de CPU do processo comparado ao tráfego das rotas de matrícula e de relatório (perfil por rota). Impossibilidade objetiva de definir réplica, limite de CPU ou pool só para o diário. Incidentes em que relatório ou emissão derrubou o lançamento, e o inverso.

**Resposta na proposta.** Oito microsserviços Django, um subdomínio por serviço, mais Keycloak para identidade. `svc-frequencia`, `svc-notas` e `svc-matricula` têm cluster PostgreSQL próprio. O resto usa banco e role isolados. A API escala por HPA e o worker por KEDA, só no serviço quente. O desenho recusa nanosserviço por tela: com cerca de 8–10 engenheiros, dezenas de serviços custam mais do que isolam. O que cabe nesse time é plataforma padronizada (template, GitOps, observabilidade, contrato de API), não monólito modular. Registro da decisão: ADR-002 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

### P6. Tempo de resposta degradado

**Sintoma.** O tempo de resposta degradado atrapalha o trabalho nas escolas e gera reclamação constante.

**Causa-raiz provável.** Soma das anteriores, vista pela ponta: consulta de relatório e de histórico varre tabela gigante no primário; não há cache; o ORM ou o SQL do legado faz trabalho demais por tela; a contenção de lock infla a cauda da latência justo quando a escola inteira lança nota. A reclamação é constante porque a base cresce o ano todo (P2), e vira crise no bimestre (P1).

**Evidência a coletar.** p95 e p99 por rota. Hoje isso pode não existir: a Fase 0 instala a medição (log de acesso e OpenTelemetry no legado) antes de prometer número. No banco, `pg_stat_statements` ordenado por tempo total, com destaque para consulta de relatório, histórico e listagem de turma. Hit ratio inexistente de cache. Volume de chamados de “sistema lento”, por tipo de escola e por regional, para não otimizar só a sede.

**Resposta na proposta.** Meta: p95 de leitura abaixo de 300 ms e p95 de escrita no diário abaixo de 500 ms. Caminho: cache de leitura, réplica para leitura pesada, índice e partição no diário, paginação por chave (não `OFFSET` profundo), projeção de boletim alimentada por evento, e tudo o que passa de meio segundo sai do request e vai para fila. O “antes” do case é qualitativo (“segundos”, reclamação). Não inventamos um percentual atual. O baseline numérico é entregável da Fase 0.

### P7. Risco institucional e prazo legal

**Sintoma.** Atraso ou falha compromete prazo legal de emissão de documento e de prestação de contas a órgão de controle.

**Causa-raiz provável.** Documento e Censo compartilham o mesmo processo e o mesmo banco do lançamento de notas. Quando o diário satura, o certificado espera. Não há fila com prioridade nem SLO da emissão. O dado que o órgão de controle vai pedir pode estar num relatório que não roda no dia. Por cima disso, o .NET 6 sem patch é risco de incidente com dado de aluno, muitos deles crianças e adolescentes (LGPD, art. 14).

**Evidência a coletar.** Percentual de certificados e declarações emitidos dentro do prazo combinado com a secretaria. Idade da fila de pedidos. Datas do Educacenso contra dias em que o relatório não rodou ou o sistema estava fora. Trilha de quem gerou o arquivo enviado ao órgão de controle: se não existir, o achado é de governança, não só de performance. Inventário de CVE abertas no .NET 6 e no React legado.

**Resposta na proposta.** `svc-documentos` com fila de prioridade acima de relatório, geração assíncrona em menos de 30 s como meta, e 100% dentro do prazo legal como objetivo de negócio monitorado. `svc-validacao` responde o código público sem abrir o banco de emissão. `svc-relatorios` lê réplica e data mart, nunca o primário de frequência ou de notas. Auditoria de quem emitiu o quê. Saída do .NET 6 no fim da Fase 5 (estimado até o mês 18, no ano 2). Ao fim do ano 1 o legado ainda atende avaliação e cadastro, e Diário, Matrícula, Documentos e Relatórios já estão no novo. WAF (Coraza e OWASP CRS) na frente do legado desde a Fase 0. Dado pessoal permanece on-prem como fonte primária.

## Mapa de calor dos módulos

Escala de pico: Baixo, Médio, Alto, Extremo. Criticidade legal: Média, Alta, Crítica. A prioridade de extração segue o calendário letivo de um plano de cerca de 12 meses (Mês 1 = março, logo após o freeze de matrícula), com o time de cerca de 8–10 pessoas declarado em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md). Se o time for menor, o ano 1 encolhe; a ordem abaixo é a desse time, e o plano fino está em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md).

O diário é o maior pico e é o primeiro corte de escrita porque o recesso de julho serve para ensaiar e o 3º bimestre (agosto) cabe um piloto de uma regional, com expansão por coorte até 100% antes do fechamento, sem corte nas duas últimas semanas do bimestre. A matrícula vem em seguida e tem de estar cortada até o início de dezembro: a janela de janeiro–fevereiro roda no novo, em hypercare, e perder o início de novembro empurra a matrícula um ciclo inteiro. Documentos e relatórios saem no segundo semestre, antes da emissão de fim de ano; a réplica de leitura já tira relatório do primário na Fase 0. Avaliação (boletim, histórico) e cadastro mestre permanecem no legado ao fim do ano 1 e migram na Fase 5 (estimado do mês 13 ao 18). A Fase 0 alivia pool, índice, cache e relatório e instala a observabilidade e o baseline que servem de gate para cada corte ([12-observabilidade-migracao.md](12-observabilidade-migracao.md)).

| Módulo                                                 | Pico                          | Criticidade legal | Prioridade de extração                                       | Serviço alvo     | Alívio já na Fase 0                        |
| ------------------------------------------------------ | ----------------------------- | ----------------- | ------------------------------------------------------------ | ---------------- | ------------------------------------------ |
| Frequência                                             | Extremo                       | Alta              | 1 — Fase 2 (M4–M7, jun–set), mesma coorte das notas      | `svc-frequencia` | Parcial: pool, índice, timeout             |
| Lançamento de notas                                    | Extremo                       | Alta              | 1 — Fase 2 (M4–M7, jun–set), mesma coorte da frequência      | `svc-notas`      | Parcial: pool, índice, timeout             |
| Matrícula                                              | Extremo e sazonal             | Alta              | 2 — Fase 3 (M6–M10, ago–dez), corte até o início de dez      | `svc-matricula`  | Parcial: rate limit e cache de consulta    |
| Certificados                                           | Médio, em rajada de formatura | Crítica           | 3 — Fase 4 (M8–M10, out–dez), antes da emissão de fim de ano | `svc-documentos` | Baixo; o legado segue emitindo até o corte |
| Declarações                                            | Médio                         | Alta              | 3 — Fase 4 (M8–M10, out–dez)                                 | `svc-documentos` | Baixo                                      |
| Relatórios e prestação de contas                       | Alto em leitura               | Crítica           | 3 — Fase 4 (M8–M10, out–dez)                                 | `svc-relatorios` | Sim: a consulta pesada vai para a réplica  |
| Boletim e fechamento de bimestre                       | Alto, em rajada               | Alta              | 4 — Fase 5 (ano 2, est. M13–M18)                             | `svc-avaliacao`  | Parcial: cache de boletim já fechado       |
| Histórico escolar                                      | Médio em leitura              | Crítica           | 4 — Fase 5, junto da avaliação                               | `svc-avaliacao`  | Baixo                                      |
| Cadastro mestre (rede, escola, turma, aluno, servidor) | Baixo a médio                 | Média             | 4 — Fase 5; passa a ser a fonte da verdade                   | `svc-cadastro`   | Cache de consulta                          |

Cadastro não vem nomeado no texto do case. **[Assunção de escopo]** matrícula, diário e documento dependem de escola, turma, aluno e servidor. Sem esse contexto o strangler não tem fonte da verdade no fim do plano. Ele é o último corte de propósito: enquanto isso, o legado segue como mestre e o serviço novo recebe o dado por CDC.

Frequência e nota são dois microsserviços e o mesmo corte de produto: a escola migra o diário uma vez, e cada serviço escala sozinho depois. Histórico e boletim são o mesmo serviço, porque o fechamento grava os dois na mesma transação. Certificado e declaração são o mesmo serviço de emissão; a validação pública é outro, porque a página de QR não pode compartilhar processo nem banco com a geração de PDF. Abrir um deploy por tela recriaria a escala em bloco do outro lado, em forma de nanosserviço. O critério e a lista fechada estão no ADR-002.

## Matriz de riscos institucionais

Probabilidade operacional é leitura inicial a partir dos sintomas do case **[Assunção]**, até a Fase 0 medir. Severidade é efeito na secretaria, na família e no órgão de controle. Dono sugerido é papel, não organograma real **[Assunção de papéis]**.

| ID    | Risco                                                          | Efeito institucional                                      | Prob. hoje                                       | Severidade | Resposta                                                                                                                                        | Dono sugerido              |
| ----- | -------------------------------------------------------------- | --------------------------------------------------------- | ------------------------------------------------ | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------- |
| RI-01 | Indisponibilidade na janela de matrícula                       | Aluno sem vaga no prazo; exposição política da secretaria | Alta                                             | Crítica    | `svc-matricula` com fila virtual, ensaio de carga e change freeze                                                                               | PM e operação              |
| RI-02 | Perda ou duplicidade de nota e frequência                      | Histórico contestado pela família; retrabalho da escola   | Alta                                             | Crítica    | Idempotência, rascunho local, partição, dual-run com o legado                                                                                   | PM do diário               |
| RI-03 | Atraso de certificado ou declaração                            | Descumprimento de prazo e de fé pública do documento      | Alta                                             | Crítica    | Fila prioritária, SLO e validação pública por código                                                                                            | PM e jurídico              |
| RI-04 | Falha ou atraso na prestação de contas (Educacenso e controle) | Exigência de órgão de controle; risco a recurso da rede   | Média a alta                                     | Crítica    | Relatório fora do OLTP, data mart e trilha de geração                                                                                           | PM e setor de dados da SME |
| RI-05 | Incidente no .NET 6 sem patch desde nov/2024                   | Vazamento de dado de criança e adolescente                | Alta                                             | Crítica    | WAF já, segmentação, desligamento do runtime na Fase 5 (estimado até o mês 18)                                                                  | Segurança e C-level        |
| RI-06 | Tratamento de dado de menor fora do regime da LGPD             | Sanção e dano de confiança                                | Média                                            | Crítica    | Todo dado de aluno nos datacenters da SME (banco, documento, backup, log); cifra em repouso, mTLS, minimização, trilha imutável; base legal e parecer do DPO a confirmar | DPO e jurídico             |
| RI-07 | Reescrita big bang em janela crítica                           | Parar matrícula ou fechamento                             | Alta, se a tentação existir                      | Crítica    | Strangler por fase, rollback por feature flag, proibição de corte em janela crítica                                                             | Arquitetura e C-level      |
| RI-08 | Comprar hardware sem baseline, ou hardware atrasar             | Corte às cegas, folga ociosa, ou Fase 1 parada esperando servidor | Média-alta (compra pública é lenta)        | Alta       | Compra iniciada antes de T0 com dimensionamento indicativo; segunda leva só com a medição da Fase 0 e o k6; inventário do que reaproveitar; Fase 0 entrega sem depender do hardware novo | C-level e plataforma       |
| RI-09 | Um componente open source mudar de licença ou deixar de publicar release aberta (já aconteceu com Terraform, Vault, Redis, MinIO, Linkerd) | Descumprir R2 no meio do projeto ou passar a pagar licença | Média | Alta       | Só projetos sob fundação neutra ou com histórico estável onde possível (CNCF, Apache, Linux Foundation); inventário e licenças em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md); versão fixada e espelhada no Harbor; revisão a cada release; alternativa registrada em cada ADR (OpenTofu, OpenBao e Valkey para Terraform, Vault e Redis) | Arquitetura e jurídico     |
| RI-10 | Plataforma grande demais para ~8–10 pessoas                    | Arquitetura que não opera no segundo mês                  | Média                                            | Alta       | Oito microsserviços, não dezenas. Template de serviço, GitOps, observabilidade, contratos de API, plataforma padronizada e malha simples | Plataforma                 |
| RI-11 | Regra de vaga ou de avaliação implícita no código legado       | Corte “correto” tecnicamente e errado na secretaria       | Alta                                             | Alta       | Regra configurável; shadow traffic e comparação com o legado antes do cutover                                                                   | PM e negócio               |
| RI-12 | Operar plataforma própria (Kubernetes, Ceph, APISIX, DR) sem experiência prévia | Incidente de storage ou de cluster na janela crítica | Média | Crítica    | Duas pessoas de plataforma dedicadas; Rancher e GitOps; runbooks e ensaio de falha na Fase 1; DR ensaiado antes da matrícula; suporte comercial opcional do mesmo software no primeiro ano | C-level e plataforma       |

RI-06 é GAP: a arquitetura não fecha base legal no lugar do jurídico, mas deixa todo dado de aluno dentro dos datacenters da SME, sem operador de nuvem. RI-12 é o preço declarado de 100% on-prem: a SME passa a operar o que seria serviço gerenciado, e a mitigação é gente dedicada, padronização e ensaio, não esperança.

## Débito técnico do .NET 6

O runtime fora de suporte não é um oitavo “pico”. É a condição que torna os outros sete mais caros de corrigir:

- Não há patch oficial de CVE. Cada mês a partir de novembro de 2024 aumenta a distância até uma correção.
- Corrigir qualquer coisa, inclusive contorno de segurança, exige o deploy único do P4.
- Permanecer no monolito enquanto se troca o framework no lugar (upgrade in-place para uma versão suportada de .NET) reduziria o risco de segurança e manteria a escala em bloco, o pool e o relatório no OLTP. Isso não atende o pedido de escalar módulo e de migrar a stack para Django.
- A proposta trata o upgrade in-place como alternativa recusada no ADR-001 ([09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md)). A mitigação de curto prazo é de contenção: WAF, menor superfície publicada, observabilidade, PgBouncer. A mitigação de fato é o desligamento no fim da Fase 5 (estimado até o mês 18, no ano 2).

React legado acompanha esse débito de frontend: bundle e deploy presos ao mesmo ritmo do monolito. O frontend novo permanece em React (TypeScript e Vite). A troca de tela é rota a rota, no mesmo calendário do strangler, reaproveitando conhecimento e componentes. A avaliação de microfrontend está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

## O que precisa ser verdade para este diagnóstico continuar valendo

| Hipótese                                                          | Como a Fase 0 confirma ou derruba                          |
| ----------------------------------------------------------------- | ---------------------------------------------------------- |
| O banco recusa conexão no lançamento                              | Contagem de `too many connections` na janela real          |
| Há transação longa segurando lock                                 | `idle in transaction` e duração de `xact` no mesmo horário |
| Relatório domina o tempo de banco                                 | Top de `pg_stat_statements` por tempo total                |
| Frequência está na ordem de centenas de milhões de linhas por ano | `COUNT` por ano ou estimativa por página da tabela         |
| O pico é de calendário, não aleatório                             | Série de req/s contra o calendário letivo                  |
| Um processo só impede escala parcial                              | Perfil por rota no mesmo PID                               |

Se a medição mostrar outra causa dominante (por exemplo, um único índice ausente que explica a latência), a Fase 0 aplica o índice mesmo assim. O strangler continua, porque escala em bloco, deploy único e runtime sem suporte não se resolvem com índice. O índice entra no alívio imediato, não no lugar da arquitetura.

## Síntese

Os sete problemas são um sistema só. Pico sem isolamento (P1, P5) encontra banco sem pool (P3) e tabela sem partição (P2), no mesmo momento em que o relatório varre o OLTP (P6) e o documento legal espera (P7). O deploy único (P4) impede corrigir isso em passo pequeno, e o runtime sem suporte fecha a porta de “só atualizar o .NET”.

A resposta segue o calendário: medir e estancar na Fase 0 (incluindo o baseline de observabilidade), fundar a plataforma Kubernetes e a entrada na Fase 1, extrair o diário na janela do 2º semestre letivo, a matrícula a tempo do ciclo de novembro, documentos e relatórios antes do fim do ano. Ao fim do ano 1, esses quatro contextos estão no novo (cerca de 70–80% do tráfego) e o legado ainda atende avaliação e cadastro. A Fase 5, no ano 2, torna o cadastro a fonte da verdade, deixa o legado somente leitura e o desliga. Freeze de mudança em janeiro–fevereiro e nas duas últimas semanas de cada bimestre: nenhum corte nessas janelas.
