# Arquitetura de aplicação

**Resumo.** A aplicação fica em microsserviços Django, um subdomínio por serviço, cada um com banco, pipeline, imagem e escala próprios, e com linguagem publicada por eventos. Frequência, o maior pico de escrita, usa partição por ano letivo, transação curta e idempotência no `svc-frequencia`; nota vive no `svc-notas`, no mesmo corte de produto e em outro deploy. Boletim, documento e relatório consomem evento e não consultam o banco alheio. A validação pública é outro serviço, com projeção mínima, sem o processo que gera PDF. O frontend é um SPA React modular (TypeScript, Vite), servido por nginx no cluster atrás do APISIX, com OIDC no Keycloak e rascunho local para nota e frequência. A autenticação acontece na entrada (APISIX), antes de qualquer serviço: os serviços recebem a identidade pronta, por mTLS, e fazem só a autorização fina de domínio. O contrato é `/v1` em OpenAPI, com teste de contrato. Durante a convivência, o legado entra por camada anticorrupção e por CDC, nunca por join cruzado. Diagramas oficiais: **04 Mapa de Contextos DDD** e **03 C4 Componentes — Diário (React + Django)**, na [galeria de diagramas](../README.md#diagramas).

## Mapa de contextos

Nove contextos. Oito viram microsserviço Django. Identidade fica no Keycloak, de propósito: autenticação não é regra acadêmica da SME. Notificação não é serviço e não é worker compartilhado: quem avisa (matrícula, documentos) faz isso no próprio worker, depois do commit.

| # | Contexto | Serviço | Tipo | Fonte da verdade no alvo |
|---|---|---|---|---|
| BC1 | Identidade e acesso | Keycloak, federado ao AD/LDAP | Genérico | Usuário, papel, cliente OIDC |
| BC2 | Estrutura escolar | `svc-cadastro` | Suporte, dado mestre | Rede, escola, turma, aluno, servidor |
| BC3 | Matrícula | `svc-matricula` | Núcleo, pico no início do ano | Matrícula, vaga, transferência |
| BC4 | Frequência | `svc-frequencia` | Núcleo, maior pico de escrita | Frequência lançada |
| BC5 | Notas | `svc-notas` | Núcleo, pico nas janelas de avaliação | Nota lançada |
| BC6 | Avaliação e vida escolar | `svc-avaliacao` | Núcleo | Boletim, fechamento, histórico |
| BC7 | Emissão de documentos | `svc-documentos` | Núcleo, prazo legal | PDF, assinatura, metadado |
| BC8 | Validação pública | `svc-validacao` | Suporte, leitura pública | Código, status, dado mínimo |
| BC9 | Relatórios e prestação de contas | `svc-relatorios` | Suporte, leitura pesada | Data mart e extração gerada |

```mermaid
flowchart LR
  legado["Monolito .NET 6"]
  kc["Keycloak"]
  cad["Cadastro"]
  mat["Matrícula"]
  fre["Frequência"]
  not["Notas"]
  ava["Avaliação"]
  doc["Documentos"]
  val["Validação"]
  rel["Relatórios"]
  legado -.->|"ACL e CDC"| cad
  legado -.->|"ACL e CDC"| mat
  legado -.->|"ACL e CDC"| fre
  legado -.->|"ACL e CDC"| not
  kc -->|"OIDC"| cad
  kc -->|"OIDC"| mat
  kc -->|"OIDC"| fre
  kc -->|"OIDC"| not
  cad -->|"mestre"| mat
  cad -->|"mestre"| fre
  cad -->|"mestre"| not
  mat -->|"MatriculaEfetivada"| fre
  mat -->|"MatriculaEfetivada"| not
  fre -->|"FrequenciaRegistrada"| ava
  not -->|"NotaLancada"| ava
  ava -->|"BimestreFechado e HistoricoAtualizado"| doc
  mat -->|"eventos"| doc
  doc -->|"CodigoDeValidacaoPublicado"| val
  cad -->|"linguagem publicada"| rel
  fre -->|"linguagem publicada"| rel
  not -->|"linguagem publicada"| rel
  ava -->|"linguagem publicada"| rel
  doc -->|"linguagem publicada"| rel
```

| Upstream | Downstream | Relação | Contrato |
|---|---|---|---|
| Keycloak | Entrada (o APISIX lê o JWKS), os dois frontends e chamadas serviço-a-serviço | Open Host Service | OIDC, JWT |
| Legado .NET, enquanto for mestre do contexto | Serviço novo daquele contexto | Anticorrupção + CDC | Debezium para RabbitMQ; API do legado só via ingress interno (ACL) |
| Serviço novo | Legado, enquanto houver leitor antigo | Anticorrupção | Evento traduzido para a API antiga. Sem dual-write síncrono |
| Cadastro | Matrícula, frequência, notas, avaliação, documentos | Cliente-fornecedor | Evento de mestre e API de consulta do cadastro |
| Matrícula | Frequência e notas | Cliente-fornecedor | `MatriculaEfetivada` habilita lançamento nos dois serviços |
| Frequência | Avaliação | Cliente-fornecedor | `FrequenciaRegistrada` |
| Notas | Avaliação | Cliente-fornecedor | `NotaLancada` |
| Avaliação | Documentos | Cliente-fornecedor | `BimestreFechado`, `HistoricoAtualizado` |
| Matrícula | Documentos | Cliente-fornecedor | Efetivação e transferência para declaração |
| Documentos | Validação pública | Open Host | `CodigoDeValidacaoPublicado`: código, status, hash e o mínimo que o DPO autorizar. Validação não lê o banco de emissão |
| Contextos de núcleo | Relatórios | Conformista | Relatórios se adaptam à linguagem publicada e montam o mart |

O mapa desenhado é o **04 Mapa de Contextos DDD**, na [galeria de diagramas](../README.md#diagramas).

## Onde o subdomínio vira microsserviço

O corte não é “um deploy por tela” nem “um processo para o diário inteiro”. Separa o que tem pico, escala ou fronteira de segurança diferentes. Mantém junto o que precisa da mesma transação local ou do mesmo pipeline. Worker com HPA próprio não é serviço novo: é o segundo Deployment do mesmo microsserviço.

| Recorte | Decisão | Critério |
|---|---|---|
| Frequência e notas | Dois microsserviços, `svc-frequencia` e `svc-notas` | Pico diário de chamada contra janela de avaliação; volume de centenas de milhões de linhas só na frequência; um deploy ou um pool de nota não pode derrubar a chamada da manhã. A Fase 2 corta os dois na mesma coorte: a escola vê um diário. A escala, depois do corte, é independente |
| Emissão e validação pública | Dois microsserviços, `svc-documentos` e `svc-validacao` | Emissão é CPU, fila e dado completo, autenticada. Validação é leitura pública, dado mínimo, cacheável no APISIX (proxy-cache), com ameaça de internet. Rajada de QR não abre conexão no banco que assina PDF, e o WeasyPrint saturado não tira do ar a página de fé pública. As duas sobem na Fase 4, porque o código nasce com o documento |
| Rede, escola, turma, aluno, servidor | Um serviço, `svc-cadastro` | Mesmo mestre, carga baixa a média. Separar aluno colocaria um salto síncrono em toda tela. Se a medição mostrar pico próprio, o pedaço sai como serviço novo a partir do template |
| Vaga, matrícula, transferência | Um serviço, `svc-matricula` | Um processo e um pico sazonal. A fila virtual é worker com KEDA próprio, mesma imagem |
| Boletim, fechamento, histórico | Um serviço, `svc-avaliacao` | O fechamento grava boletim e histórico na mesma transação local. O worker de fechamento escala sem escalar a API de leitura |
| Certificado e declaração | Um serviço, `svc-documentos` | O mesmo pipeline de PDF, assinatura e guarda. O tipo do documento não é fronteira de deploy |
| Mart, Censo, gerencial | Um serviço, `svc-relatorios` | O mesmo mart e a mesma fila de baixa prioridade. O worker de extração escala à parte da API de status |

Não há kernel compartilhado de domínio entre serviços. O que se repete é plumbing (outbox, telemetria, cliente de idempotência), em biblioteca interna versionada. Duplicar um pouco de infraestrutura é o preço de deploy independente. Compartilhar agregado entre repositórios devolveria o monolito em forma de biblioteca.

Até o cutover de cada contexto, a fonte da verdade daquele dado continua no legado. O serviço novo projeta via CDC. Depois do cutover, o sentido inverte: o novo publica, e a camada anticorrupção alimenta o legado enquanto relatório antigo ainda depender dele. O dual-run do diário está na Fase 2 (sombra de leitura em junho, ensaio no recesso de julho, piloto de escrita no início do 3º bimestre). Sequência e sincronização: [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md) e [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md).

## Agregados e responsabilidade

Identidade de outro contexto entra como referência (`aluno_id`, `turma_id`), nunca como cópia editável do mestre. O nome do aluno numa tela de diário vem de read model local, atualizado por evento, com atraso de segundos. A tela de lançamento lê o que o próprio diário acabou de gravar: read-your-writes no serviço dono. O boletim pode atrasar alguns segundos; o fechamento só conclui quando a fila daquele período drena.

| Serviço | Responsabilidade | Agregados | Não faz |
|---|---|---|---|
| `svc-cadastro` | Ciclo de vida de escola, turma, aluno e servidor | `Rede`, `Escola`, `Turma`, `Aluno`, `Servidor` | Não matrícula, não nota |
| `svc-matricula` | Intenção, fila, vaga, efetivação, rematrícula, transferência | `IntencaoDeMatricula`, `Vaga`, `Matricula` | Não cria aluno; referencia `Aluno` |
| `svc-frequencia` | Lançamento de frequência no período aberto | `RegistroDeFrequencia` | Não lança nota, não calcula boletim, não emite PDF |
| `svc-notas` | Lançamento de nota no período aberto | `LancamentoDeNota` | Não registra presença, não calcula boletim, não emite PDF |
| `svc-avaliacao` | Projeção de boletim, fechamento de bimestre, histórico | `Boletim`, `FechamentoDePeriodo`, `HistoricoEscolar` | Não é o log de cada clique de presença nem de cada nota |
| `svc-documentos` | PDF, assinatura, guarda | `DocumentoOficial` | Não altera nota para “fazer o certificado sair”; não atende a página pública |
| `svc-validacao` | Consulta pública por código e QR | Projeção `CodigoDeValidacao` | Não gera PDF, não lê o banco de emissão, não devolve dado além do mínimo autorizado |
| `svc-relatorios` | Mart, extração gerencial, insumo de Censo | `RelatorioGerado`, projeções de leitura | Não é sistema de registro; não escreve no OLTP dos outros |

`Turma` e `Aluno` nascem no cadastro. `Matricula` nasce na matrícula e aponta para os dois. `RegistroDeFrequencia` nasce na frequência. `LancamentoDeNota` nasce nas notas. `Boletim` e `HistoricoEscolar` nascem na avaliação. `DocumentoOficial` nasce em documentos. `CodigoDeValidacao` nasce como projeção em validação, a partir do evento, e não como cópia do PDF. Essa frase é o teste de fronteira: se um caso de uso precisa transacionar dois agregados dessa lista que estão em serviços diferentes, o caso de uso está no lugar errado ou precisa virar saga assíncrona. Frequência e nota não compartilham transação: cada lançamento commita no seu banco e publica o seu evento. Avaliação junta os dois só na projeção.

## APIs

Prefixo `/v1`. Autenticação: bearer JWT emitido pelo Keycloak e validado **uma vez, na entrada**, pelo APISIX (assinatura, `iss`, `aud`, `exp`, escopo da rota, revogação). O APISIX descarta qualquer `X-SME-*` vindo do cliente e injeta `X-SME-Sub`, `X-SME-Escolas`, `X-SME-Escopos`, `X-SME-Coorte` e `X-Request-Id`. O middleware Django só aceita esses cabeçalhos quando a chamada chega pela identidade mTLS do gateway (política do Istio ambient); de qualquer outra origem, responde 401. O serviço não valida JWT nem busca JWKS: decide só a autorização de domínio (lotação na turma, período aberto, escola do aluno). Contrato e modo de contingência no ADR-019. Escrita de matrícula, nota e frequência exige cabeçalho `Idempotency-Key`. GET é seguro para retry. POST de comando unitário é síncrono quando cabe no orçamento de 500 ms. O que estoura esse orçamento, ou é em massa, responde **202** com `Location` do recurso de status.

| Serviço | Verbo e rota | Modo | Idempotência |
|---|---|---|---|
| Matrícula | `POST /v1/intencoes-de-matricula` | 202 quando a fila virtual estiver ativa; 201 fora do pico | Obrigatória |
| Matrícula | `GET /v1/intencoes-de-matricula/{id}` | Síncrono | n/a |
| Matrícula | `POST /v1/matriculas` | Síncrono se a vaga já está reservada e a transação é curta | Obrigatória |
| Matrícula | `POST /v1/transferencias` | 202 | Obrigatória |
| Matrícula | `GET /v1/matriculas/{id}` | Síncrono | n/a |
| Frequência | `POST /v1/frequencias` | Síncrono, uma aula ou lote pequeno | Obrigatória |
| Frequência | `POST /v1/frequencias:lote` | 202 quando o lote não cabe em 500 ms | Obrigatória |
| Frequência | `GET /v1/frequencias?turma=&data=` | Síncrono, página por chave | n/a |
| Notas | `POST /v1/notas` | Síncrono | Obrigatória |
| Notas | `GET /v1/notas?turma=&periodo=` | Síncrono, página por chave | n/a |
| Avaliação | `POST /v1/bimestres/{id}:fechar` | 202 | Obrigatória |
| Avaliação | `GET /v1/fechamentos/{id}` | Síncrono, status | n/a |
| Avaliação | `GET /v1/boletins/{alunoId}` | Síncrono, sobre a projeção | n/a |
| Avaliação | `GET /v1/historicos/{alunoId}` | Síncrono | n/a |
| Documentos | `POST /v1/documentos` | 202 | Obrigatória |
| Documentos | `GET /v1/documentos/{id}` | Síncrono, status e link do PDF | n/a |
| Validação | `GET /v1/validacao/{codigo}` | Síncrono, público, dado mínimo, cacheável no APISIX | n/a |
| Relatórios | `POST /v1/relatorios` | 202 | Obrigatória |
| Relatórios | `GET /v1/relatorios/{id}` | Síncrono | n/a |
| Cadastro | `GET /v1/escolas`, `/v1/turmas`, `/v1/alunos/{id}` | Síncrono, cacheável | n/a |
| Cadastro | `POST /v1/alunos`, `PATCH /v1/turmas/{id}` | Síncrono | Obrigatória no POST |

A lista é o contrato ilustrativo dos casos que carregam pico ou prazo. CRUD óbvio segue o mesmo padrão e o mesmo OpenAPI, sem ganhar seção própria.

Erro de domínio (período fechado, vaga esgotada, aluno fora da turma) é 409 ou 422 com código estável, para a tela mostrar mensagem de escola e não “erro interno”. 401 (sem token, token inválido, expirado ou revogado) e 403 por escopo de rota saem do APISIX, sem tocar o serviço. 403 de domínio (professor fora da turma, escola errada) sai do serviço. 429 traz `Retry-After` e, na matrícula, a posição da fila virtual.

## Eventos de domínio

Exchange topic `sme.dominio`. Routing key igual ao nome do evento. Envelope da linguagem publicada:

| Campo | Função |
|---|---|
| `event_id` | UUID. Consumidor deduplica |
| `event_type` | Nome estável, ex.: `NotaLancada` |
| `schema_version` | Inteiro. Campo novo é aditivo |
| `occurred_at` | Instante de negócio |
| `aggregate_type` e `aggregate_id` | Quem mudou |
| `aggregate_version` | Ordem por agregado |
| `payload` | Só o que o downstream precisa |

Consumidor tolera campo desconhecido. Campo removido ou sentido alterado sobe `schema_version` e convive com a versão anterior por, no mínimo, um bimestre entre serviços internos e um ano letivo para extração institucional **[Assunção de janela]**.

| Evento | Publica | Consome |
|---|---|---|
| `AlunoAtualizado`, `TurmaAberta` | Cadastro | Matrícula, diário, avaliação, documentos, relatórios (read model) |
| `MatriculaEfetivada` | Matrícula | Diário, documentos, relatórios, ACL do legado |
| `TransferenciaConcluida` | Matrícula | Diário, documentos, avaliação, relatórios |
| `FrequenciaRegistrada` | Frequência | Avaliação, relatórios, ACL do legado enquanto o relatório antigo existir |
| `NotaLancada` | Notas | Avaliação, relatórios, ACL do legado |
| `BimestreFechado` | Avaliação | Documentos, relatórios |
| `HistoricoAtualizado` | Avaliação | Documentos, relatórios |
| `DocumentoEmitido` | Documentos | Relatórios. O aviso à família, se houver, é worker do próprio `svc-documentos`, não um processo compartilhado |
| `CodigoDeValidacaoPublicado` | Documentos | Validação. Payload mínimo: código, status, hash, tipo e instante. Sem o PDF e sem o cadastro completo do aluno |

Relatórios são conformistas: guardam o evento que interessa ao mart e ignoram o resto. Não pedem mudança de payload para facilitar uma coluna de planilha.

## Outbox transacional

Publicar no RabbitMQ dentro da request, depois do commit, perde evento se o processo morrer no meio. Publicar antes do commit publica fato que pode sofrer rollback. O padrão é um só:

1. Na mesma transação PostgreSQL do agregado, o serviço insere a linha na tabela `outbox` do próprio banco.
2. Um relay (tarefa Celery ou processo dedicado, com `FOR UPDATE SKIP LOCKED`) publica no exchange e marca `publicado_em`.
3. Se o relay cair depois do commit e antes do publish, a linha continua na outbox e segue de novo. O consumidor deduplica por `event_id`.
4. Fila de carta morta recebe o que esgotar tentativa. Documento legal não é descartado em silêncio: alerta e reprocessamento.

Não há dual-write “banco + broker” a partir da request. Legado → novo é CDC (Debezium Server lendo o PostgreSQL antigo e publicando no RabbitMQ). Novo → legado é outbox mais tradução na ACL. Os dois caminhos evitam escrita síncrona dupla.

## Estrutura interna de cada microsserviço Django

Cada serviço é um microsserviço Django independente: um bounded context, um repositório (ou uma pasta de monorepo com pipeline isolado), uma imagem, um banco, um deploy. Não há monólito modular e não há app Django de outro subdomínio dentro do mesmo processo. Se um pedaço crescer a ponto de ter pico, escala ou fronteira de segurança próprios, ele nasce como outro microsserviço a partir do template. Não vira app interno.

O que se padroniza é a árvore de camadas, para o squad achar as coisas no mesmo lugar. Isso é template de serviço, não monólito. O cookiecutter (ou o template equivalente do GitLab) da Fase 1 gera sempre a mesma forma:

```text
svc-frequencia/                 # repositório próprio, ou pasta de monorepo com CI, imagem e chart isolados
  config/                       # settings 12-factor, urls, celery, wsgi
  api/                          # HTTP: view, serializer, permissão de domínio
  application/                  # casos de uso
  domain/                       # agregado, invariante, evento
  infrastructure/               # repositório, adaptadores HTTP, broker, persistência da outbox
  consumers/                    # consumidores de evento deste serviço
  outbox/                       # relay
  deploy/                       # Deployment da API, Deployment do worker, probes, HPA, KEDA
```

| Camada | Pode | Não pode |
|---|---|---|
| `api` | Traduzir HTTP e chamar um caso de uso | Regra de negócio, SQL, publish direto no broker |
| `application` | Orquestrar o caso de uso e a porta | Importar Django REST ou o cliente do RabbitMQ |
| `domain` | Invariante e evento | Django, broker, HTTP |
| `infrastructure` | Repositório, outbox, cliente HTTP, broker | Decidir regra acadêmica |
| `consumers` | Traduzir evento no caso de uso que a API já usa | SQL no banco de outro serviço |

Regra de dependência: `api` e `consumers` chamam `application`; `application` chama `domain` e porta de `infrastructure`; `domain` não importa Django REST nem cliente de broker. Tarefa Celery chama o mesmo caso de uso que a API chamaria, para não existir “regra da fila” diferente da “regra do POST”.

O template também crava o contrato operacional, igual em todos:

- **Doze fatores.** Configuração por ambiente, sem segredo na imagem. Processo stateless: a sessão fica no cliente e no Keycloak, não no pod. PostgreSQL, RabbitMQ, Redis e o endpoint S3 do Ceph RGW entram por URL e por variável de ambiente. Log no stdout. O mesmo chart sobe em dev e em produção.
- **Dois Deployments, uma imagem.** `web` (Gunicorn, HPA por CPU e por latência) e `worker` (Celery, KEDA por profundidade de fila e por cron do calendário). O worker escala sem escalar a API, e o contrário também. Não existe worker Celery compartilhado entre microsserviços.
- **Probes.** Liveness e readiness (`django-health-check`) em cada Deployment. Readiness sai do balanceamento antes de o pod receber tráfego. Sem afinidade de sessão.
- **Banco só seu.** Database-per-service. Sem connection string do vizinho.
- **Pipeline só seu.** CI no GitLab (por repositório ou por pasta, com regra de path), imagem no Harbor, Application do Argo CD e canário próprios. Subir nota não reconstrói frequência.
- **Saída só por contrato.** REST `/v1` ou evento (outbox → RabbitMQ). OpenAPI no CI e teste de contrato contra quem já consome.

Filas nomeadas por serviço, para o bulkhead ter onde se agarrar: `frequencia.lote`, `notas.lote`, `matricula.admissao`, `avaliacao.fechamento`, `documentos.alta`, `relatorios.baixa`, `outbox.<serviço>`. KEDA escala o worker daquele serviço pela fila dele. Relatório não pega worker de documento. Validação pública não tem fila de PDF: é API de leitura, com cache no APISIX.

| Serviço | O que o worker deste serviço faz | O que continua no mesmo processo |
|---|---|---|
| `svc-cadastro` | Relay de outbox; projeção recebida do CDC na convivência | Rede, escola, turma, aluno e servidor |
| `svc-matricula` | Admissão da fila virtual; aviso de posição; relay | Vaga, matrícula e transferência |
| `svc-frequencia` | Lote que não coube no request; relay | Só frequência |
| `svc-notas` | Lote que não coube no request; relay | Só nota |
| `svc-avaliacao` | Fechamento de bimestre; consolidação; relay | Boletim, fechamento e histórico |
| `svc-documentos` | PDF (WeasyPrint), assinatura (pyHanko), gravação no Ceph RGW pela API S3 (bucket `documentos`, Object Lock, cifra no servidor; `django-storages` com boto3), aviso de emissão, relay | Certificado e declaração. Não atende código público |
| `svc-validacao` | Consumidor que projeta o código. Sem worker de CPU | Só a consulta pública |
| `svc-relatorios` | Extração; carga do mart | Mart, Censo e gerencial |

## Estratégia de dados

| Serviço | Banco | Cluster |
|---|---|---|
| `svc-frequencia` | Próprio, role própria | Cluster PostgreSQL dedicado. É o volume (ordem de 800 milhões de linhas por ano) |
| `svc-notas` | Próprio, role própria | Cluster PostgreSQL dedicado. O pico de escrita é extremo e não divide vacuum nem disco com a frequência nem com o cadastro |
| `svc-matricula` | Próprio, role própria | Cluster PostgreSQL dedicado. Pico sazonal isolado dos outros dois |
| `svc-cadastro`, `svc-avaliacao`, `svc-documentos`, `svc-validacao` | Banco e role isolados por serviço. Validação guarda só a projeção do código | Cluster compartilhado de OLTP, separado dos três críticos, até a medição mostrar contenção. Keycloak e outras peças de plataforma que precisem de PostgreSQL usam database isolado nesse mesmo cluster ([05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md)) |
| `svc-relatorios` | Mart próprio | Lê réplica e evento; sem conexão no primário dos outros |

Sem join entre serviços. Sem foreign key cruzando banco. Sem view no banco do vizinho “só para o relatório”. Consulta que precisa de dado de outro contexto usa read model alimentado por evento, ou uma API síncrona de cadastro quando o dado é pequeno, cacheável e necessário para autorizar a escrita (a turma existe e está aberta). Essa chamada síncrona é a exceção, com timeout curto, e não acontece em cadeia.

Consistência: forte dentro do agregado, na transação local. Eventual entre contextos. Frescor da projeção de boletim é de segundos em horário normal e é métrica monitorada, não o p95 de 300 ms. Os 300 ms valem para ler a projeção que já está gravada.

Clusters novos usam CloudNativePG. O PostgreSQL do legado permanece em VM com Patroni até o desligamento. PgBouncer em transaction pooling na frente de todos. Consequência para o Django: sem `SET` de sessão, sem cursor nomeado do lado do servidor, prepared statement no modo que o pool tolera. A correção de conexão do P3 depende disso; um `CONN` com estado de sessão fura o pool.

### Frequência e notas: partição, índice, DDL ilustrativo

Frequência, no banco do `svc-frequencia`, na ordem de **[Assunção]** 800 milhões de linhas por ano. Partição declarativa por `ano_letivo`. Subpartição por regional só se uma partição anual passar do tamanho em que índice e vacuum do ano corrente deixem de caber na janela operacional. A chave primária inclui a chave de partição, exigência do PostgreSQL. `LancamentoDeNota`, no banco do `svc-notas`, segue o mesmo desenho de partição no cluster dele. O DDL abaixo é o da frequência.

DDL ilustrativo, não script de migração:

```sql
CREATE TABLE registro_frequencia (
  ano_letivo        smallint     NOT NULL,
  id                uuid         NOT NULL,
  escola_id         uuid         NOT NULL,
  turma_id          uuid         NOT NULL,
  aluno_id          uuid         NOT NULL,
  aula_em           date         NOT NULL,
  aula_seq          smallint     NOT NULL,
  presente          boolean      NOT NULL,
  lancado_por       uuid         NOT NULL,
  idempotency_key   uuid         NOT NULL,
  criado_em         timestamptz  NOT NULL DEFAULT now(),
  PRIMARY KEY (ano_letivo, id)
) PARTITION BY LIST (ano_letivo);

CREATE TABLE registro_frequencia_2026
  PARTITION OF registro_frequencia FOR VALUES IN (2026);

CREATE UNIQUE INDEX uq_freq_natural_2026
  ON registro_frequencia_2026 (turma_id, aluno_id, aula_em, aula_seq);

CREATE UNIQUE INDEX uq_freq_idem_2026
  ON registro_frequencia_2026 (idempotency_key);

CREATE INDEX ix_freq_escola_dia_2026
  ON registro_frequencia_2026 (escola_id, aula_em);
```

`LancamentoDeNota`, no banco do `svc-notas`, usa a mesma partição por `ano_letivo`. A chave natural é (`turma_id`, `aluno_id`, `componente_id`, `periodo`, `ano_letivo`). A unicidade natural é a idempotência que sobrevive à queda do Redis: o cache acelera o replay, e a constraint impede nota duplicada. Em frequência, a constraint equivalente impede presença duplicada.

Índices, e por quê:

| Acesso | Índice | Motivo |
|---|---|---|
| Professor abre a turma no dia | único `(turma_id, aluno_id, aula_em, aula_seq)` | Caminho quente do lançamento e trava de duplicidade |
| Replay do cliente offline | único `(idempotency_key)` | Segunda entrega não cria outra linha |
| Escola ou regional olha o dia | `(escola_id, aula_em)` | Operação do dia, dentro do ano |
| Varredura por intervalo na prestação de contas | BRIN em `aula_em` na partição, se a inserção for cronológica | Índice pequeno para leitura analítica; não substitui o btree do lançamento |

`statement_timeout` no OLTP de frequência e no de notas fica na casa de 2 s **[orçamento inicial]**. Consulta de Censo não roda nessas roles. Autovacuum é por partição. Ano encerrado: detach e arquivamento quando o jurídico cravar a guarda. Backup e PITR são do CloudNativePG (plugin Barman Cloud), com base e WAL no bucket `backups` do Ceph RGW, cifrado; o legado usa pgBackRest para o mesmo RGW; detalhe de réplica síncrona e de RPO em [05-arquitetura-infraestrutura.md](05-arquitetura-infraestrutura.md).

Tamanho de ordem de grandeza **[Assunção]**: linha estreita, da ordem de uma centena de bytes úteis, leva a heap na casa de uma centena de GB por ano letivo antes de índice e bloat. Cabe em PostgreSQL particionado. Não cabe como uma tabela única com relatório em cima.

## Quando REST, quando evento, quando 202

| Situação | Mecanismo | Por quê |
|---|---|---|
| Ler boletim, histórico, turma, status | REST síncrono | O usuário está olhando. O dado já está projetado |
| Lançar uma frequência, uma nota, um cadastro | REST síncrono, transação curta | Cabe em 500 ms e o professor precisa do ok na hora |
| Fechar bimestre, gerar PDF, extrair Censo, lote grande | Fila, HTTP 202 | Segurar isso no request recria transação longa e timeout |
| Matrícula online acima da admissão | Fila virtual, 202 ou 429 com posição | Pico previsível não entra todo no banco |
| Avisar outro contexto depois do commit | Evento de outbox | O chamador não espera o boletim consolidar |
| Comando que ainda precisa de resposta do legado | API síncrona via ingress interno, ACL, timeout de 1 s e circuit breaker | Exceção de convivência. O alvo é evento e CDC |

Cadeia síncrona de serviço em serviço fica proibida além de um salto, e esse salto é curto (orçamento inicial de 500 ms). Avaliação não chama frequência nem notas para montar boletim: ela já recebeu os dois eventos. Validação não chama documentos para responder um QR: ela lê a projeção local.

## Resiliência no nível da aplicação

O APISIX faz a sua parte (WAF, rate limit por IP e por token, limite por rota, autenticação, api-breaker até o legado). O serviço não delega a própria correção ao gateway.

| Mecanismo | Regra de aplicação |
|---|---|
| Timeout | Curto em toda saída. Orçamento inicial: legado 1 s; salto síncrono entre serviços 500 ms; corte na APISIX na API síncrona 3 s leitura e 5 s escrita curta (`timeout` por rota; o teto global do gateway fica em 30 s, que é teto, não orçamento). A meta de p95 está bem abaixo do corte. Calibrar no k6 e convergir com o documento 10 |
| Retry | Só em operação idempotente. Backoff exponencial com jitter. No máximo duas retentativas no caminho do usuário, e só se ainda couber no orçamento. 4xx não se tenta de novo, exceto 408 e 429 respeitando `Retry-After` |
| Idempotência | `Idempotency-Key` obrigatória no POST de matrícula, nota e frequência. Espelho em Redis para resposta rápida; unicidade no PostgreSQL como barreira durável. Queda do cache não duplica lançamento |
| Circuit breaker | `pybreaker` no cliente da ACL para o legado. Aberto, a chamada falha rápido e o caso de uso segue o plano de degradação (fila, ou mensagem clara). O APISIX interno também quebra upstream do legado com api-breaker |
| Bulkhead | Pool de conexão por serviço; cluster próprio para frequência, notas e matrícula; API e worker do mesmo serviço com HPA separados; filas Celery por serviço, documento legal na frente de relatório |
| Rate limit | Por IP, por token e por rota no APISIX (`limit-req`, `limit-count` com contador no Redis); **por escola no serviço**, com contador no Redis (a regra de escola é de domínio). Número fino sai do baseline da Fase 0, não de um chute neste documento |
| Degradação | Write path saturado: leituras seguem em cache e réplica; lançamento que não couber volta 202 e o cliente mantém o rascunho. Banner de “em fila”, não tela branca |
| Fila virtual | Matrícula online admite um máximo de processamentos em voo. O excedente espera com posição visível |

Tarefa Celery esgota tentativa e cai na DLQ. Documento legal gera alerta. Relatório pode ser pedido de novo pelo usuário. Outbox não usa a mesma fila de baixa prioridade do Censo.

## Frontend React

Um SPA, modular por feature, em React, TypeScript e Vite. O build é estático, empacotado numa imagem nginx não privilegiada, publicada no Harbor e entregue pelo Argo CD como qualquer serviço; o APISIX o serve com cache longo nos arquivos com hash no nome. A área logada não pede SSR nem um farm Node: o que a escola precisa é formulário, rascunho offline e code splitting. A página pública de validação é rota do mesmo build, com o mínimo de dado. É o mesmo artefato em todos os ambientes.

```text
src/
  main.tsx
  app/                     # providers: router, query client, auth
  routes/                  # React Router; cada rota de feature é lazy
  features/
    diario/                # telas do professor; chama svc-frequencia e svc-notas, sem importar o interior dos dois
    matricula/
    cadastro/
    avaliacao/
    documentos/            # emissão autenticada; chama svc-documentos
    validacao/             # página pública; chama só svc-validacao
    relatorios/
  shared/
    ui/                    # design system: componentes evoluídos do React legado
    auth/                  # oidc-client-ts, PKCE, sessão
    api/                   # cliente /v1, Idempotency-Key, 202, erro de domínio
    offline/               # Dexie sobre IndexedDB
```

| Decisão | Escolha |
|---|---|
| Fronteira | Feature não importa o interior de outra. O que atravessa sai por `shared/` ou pelo index público da feature. Regra de ESLint no CI quebra o build se a fronteira furar |
| Design system | `src/shared/ui`, componentes extraídos e evoluídos do React legado, com tokens próprios. Sem kit de UI com licença paga |
| Dados de servidor | TanStack Query. A tela lê o cache e revalida; o lançamento invalida a query da turma depois do 200 |
| Formulário | React Hook Form e Zod no diário (nota e frequência). O schema é o contrato que a mensagem de 409/422 explica para a escola |
| Code splitting | `React.lazy` por rota, chunk do Vite por feature. Abrir o diário não baixa o editor de certificado. O CI tem orçamento de bundle: se o chunk inicial ou o chunk do diário passar do teto, o pipeline quebra. O teto em kB é calibrado na Fase 1 com a rede da escola |
| Teste | Vitest e Testing Library no componente e no formulário; Playwright no fluxo de lançar nota e de retomar rascunho. O k6 continua no serviço |
| Auth | Authorization Code com PKCE, `oidc-client-ts`, cliente público no Keycloak. Access token curto, em memória. O refresh não vai para `localStorage`: XSS no SPA legado, enquanto ele existir, não pode ler token de longa duração. Mesmo domínio e mesmo realm: um login só para os dois SPAs |
| Offline | Rascunho de nota e frequência no IndexedDB, via Dexie. A `Idempotency-Key` nasce no primeiro save local e vai no POST. O evento `online` dispara o reenvio. Período fechado devolve 409 e o rascunho vira pendência visível |
| Flag | Unleash liga a rota nova por escola ou regional no cutover |
| Telemetria | OpenTelemetry Web e Grafana Faro no SPA, com Web Vitals (LCP, INP, CLS). O trace segue o contexto W3C até o APISIX e o serviço. Painel e gate de corte: [12-observabilidade-migracao.md](12-observabilidade-migracao.md) |

Os dois frontends são React, e cada página carrega um só. Quem decide é a rota do APISIX: o caminho já cortado serve o SPA novo, o caminho antigo serve o SPA legado. Navegação por link, carga de página inteira. Mesmo domínio, mesmo Keycloak, mesmo cabeçalho visual. Componente de `shared/ui` pode nascer de um componente do legado e passar a viver no design system: isso é reaproveitamento de código no repositório novo. A avaliação de por que a federação, mesmo fácil com os dois lados em React, continua recusada está em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

O corte de backend de uma rota pode preceder a troca da tela. A tela do SPA legado passa a chamar `/v1` pelo APISIX até a rota do SPA novo entrar. Os dois deploys não precisam sair no mesmo dia. Precisam sair na mesma rota, quando o contrato estabilizar.

O miolo do diário (tela React e os microsserviços `svc-frequencia` e `svc-notas`, cada um com as camadas do template) é o **03 C4 Componentes — Diário (React + Django)**. O caminho de lançar nota é o **10 Fluxo: lançamento de notas**. Os dois estão na [galeria de diagramas](../README.md#diagramas).

## Versionamento de API

| Regra | Prática |
|---|---|
| Versão no caminho | `/v1`. Quebra de contrato abre `/v2` com período de sobreposição |
| Compatibilidade | Campo novo é opcional. Remover ou mudar sentido é expand/contract, nunca no mesmo deploy do consumidor |
| Contrato | OpenAPI publicado no CI, a partir do serviço. É o artefato que frontend e ACL lêem |
| Teste de contrato | Pipeline no GitLab CE quebra se o OpenAPI deixar de cumprir o que o consumidor já usa. Ferramenta OSS de contrato, sem licença paga |
| Depreciação | Cabeçalho e entrada no OpenAPI. Janela mínima: um bimestre para serviço interno, um ano letivo para extração institucional **[Assunção]** |

O legado não ganha liberdade para chamar tabela nova. Ou consome `/v1` pela ACL, ou consome evento. Acesso direto de banco entre serviço novo e monolito não existe.

## O que a aplicação exige da plataforma

Liveness e readiness (`django-health-check`) em cada Deployment, para o rollout e para o balanceador tirarem o pod do tráfego. HPA da API e KEDA do worker são por serviço. Log estruturado com o mesmo correlation id que o APISIX injeta (`X-Request-Id` e `traceparent`, pelo plugin `request-id` e `opentelemetry`). Cada serviço Django entra com OpenTelemetry (SDK e auto-instrumentação) até o PostgreSQL e até o publish da outbox. Métrica RED por rota. O SPA React envia trace e Web Vitals por OpenTelemetry Web e Grafana Faro, no mesmo contexto W3C. Sem isso, canary é só um percentual cego, e corte de strangler não tem go/no-go. Baseline, painel legado × novo × entrada, SLO e gatilho de rollback: [12-observabilidade-migracao.md](12-observabilidade-migracao.md). Metas de produto (p95, disponibilidade) continuam em [10-nao-funcionais-performance-ha-seguranca.md](10-nao-funcionais-performance-ha-seguranca.md).
