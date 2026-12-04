# Integração com o legado e extensão híbrida

**Resumo.** O .NET 6 e os serviços Django convivem atrás de uma fachada só, que estrangula por rota, por escola e por feature flag: o APISIX on-prem na Fase 0 e, a partir da Fase 1, a **borda AWS** (behaviors do CloudFront, rotas do API Gateway e coorte por escola devolvida pelo Lambda Authorizer, aplicada em regra do ALB). A borda autentica o usuário **antes** de o pedido atravessar o Direct Connect; o serviço recebe a identidade pronta. O dado caminha do legado para o novo por CDC (Debezium Server no WAL do PostgreSQL, entregue no RabbitMQ) e volta, enquanto o legado ainda tem consumidor, pelo outbox do serviço novo. Não há escrita dupla síncrona nem SQL cruzado entre bancos. Com a borda AWS, o enlace híbrido vira caminho crítico: dois Direct Connect em locais distintos, VPN de backup e um runbook de contingência que devolve a entrada ao APISIX on-prem.

Diagramas oficiais (Lucid): **06 Integração híbrida**, **09 Fluxo: autenticação na borda** e **11 Fluxo: sincronização com o legado**, na [galeria de diagramas](../README.md#diagramas). Os diagramas de sequência abaixo são apoio desses três.

## 1. Fachada strangler

Todo acesso de usuário entra por uma fachada única. O cliente — SPA React novo ou SPA React legado — não escolhe o backend.

- **Fase 0:** APISIX em VM, na frente do legado, no ambiente que a SME já opera. Sem AWS.
- **Fase 1 em diante (visão alvo):** CloudFront → API Gateway → (Lambda Authorizer) → VPC Link → ALB interno → Direct Connect → entrada on-prem → APISIX no Kubernetes on-prem existente, como ingress interno. A fachada strangler passa a ser a borda AWS. Na Fase 1 ela entra em **pass-through** (todas as rotas para o legado), primeiro pela VPN enquanto o Direct Connect não chega, com o APISIX on-prem ainda como entrada principal até o ensaio de carga passar. O desenho dessa fachada é o **06 Integração híbrida**.
- **Contingência / fallback de compliance:** Route 53 aponta para o IP público on-prem e o APISIX volta a ser fachada completa (JWT, Coraza, rate limit, mesma injeção de `X-SME-*`).

Três granularidades de roteamento, usadas na ordem:

| Granularidade | Mecanismo | Exemplo |
|---|---|---|
| Rota | Behavior do CloudFront (estático novo × legado) e rota por prefixo no API Gateway → regra de caminho no ALB | `/api/documentos` vai para o target group de `svc-documentos`; `/api/validacao` vai para `svc-validacao`; frequência e notas têm prefixos próprios. O resto permanece no .NET |
| Escola ou regional | Flag no **Unleash**; o Lambda Authorizer lê um snapshot da flag no Redis, cruza com a escola do token e devolve `coorte` no contexto; o API Gateway injeta `x-sme-coorte`; o ALB roteia por esse cabeçalho | Diário novo só nas escolas piloto da regional escolhida |
| Usuário ou percentual | Estratégia da flag, avaliada do mesmo jeito | Canário de 5% depois que a regional piloto estabilizou |

A coorte viaja junto com a decisão de autenticação e fica no cache de 60 s do API Gateway: mudar a flag leva até um minuto para valer, o que é aceitável para corte e para rollback (< 5 min). Se o snapshot do Unleash estiver indisponível, a política durante a migração é **fail-closed para o legado**: a coorte volta `legado` e a rede não é jogada inteira no serviço novo. Depois que um contexto foi aposentado no .NET, a regra daquele prefixo deixa de olhar coorte. Na Fase 0 e no fallback, o mesmo papel é feito pelo APISIX com forward-auth curto ao Unleash.

Rate limit: por IP e por token no AWS WAF, por rota no throttling do API Gateway, por escola no serviço (Redis). O circuit breaker do APISIX interno (`api-breaker`) protege o legado quando ele começar a recusar conexão, para o estouro do .NET não virar timeout em cascata no navegador. O cliente Python usa `pybreaker` nas chamadas que o serviço novo ainda faz ao legado.

**Legado e autenticação.** O .NET não conhece o Keycloak no início. Enquanto não for integrado, as rotas legadas na borda usam o authorizer leve (só confere a origem) e o WAF; o login continua sendo o do .NET. Integrar o legado ao Keycloak (OIDC no ASP.NET Core) fecha na Fase 1, antes do piloto de escrita do diário, e só então as rotas legadas passam pelo Lambda Authorizer completo.

Coexistência de frontends é por rota, no mesmo domínio e no mesmo SSO. Isso é estrangulamento temporário, não microfrontend. A decisão de não adotar microfrontend está no ADR-005 e em [07-avaliacao-microfrontend.md](07-avaliacao-microfrontend.md).

## 2. Anti-Corruption Layer

O modelo do monolito (turma, enturmação, “aluno x série” do jeito que o .NET gravou há anos) não vaza para dentro do Django. Cada serviço novo fala com o legado por um adaptador na borda do bounded context:

- traduz o DTO do legado para o comando do contexto (matrícula, lançamento, emissão);
- impõe o invariante novo (uma matrícula ativa por aluno e ano na rede, nota dentro da escala vigente);
- esconde URL, código de erro e nome de tabela do .NET;
- aplica timeout curto e circuit breaker;
- não recebe credencial do banco legado.

Nenhum serviço Django abre conexão no PostgreSQL do .NET. O único leitor do WAL legado é o Debezium Server, com usuário de replicação, sem direito de tabela de aplicação. Serviço novo não faz join “só desta vez” no schema antigo: esse atalho vira acoplamento permanente e impede desligar o banco.

No sentido inverso, enquanto um relatório ou uma tela antiga ainda não foi cortada, um adaptador no legado consome evento do RabbitMQ e grava no modelo antigo. O adaptador é código de convivência, com data para morrer, listado no plano de migração. Não é API nova de produto.

## 3. CDC e outbox

### 3.1 Legado para o novo: Debezium Server

**Debezium Server** (Apache 2.0), não Kafka Connect. Ele lê o WAL do PostgreSQL legado e publica no RabbitMQ. É o caminho certo para um time pequeno que adiou Kafka: um processo, um destino, sem cluster de conectores.

Condições no banco legado, tratadas como pré-requisito de fase e não como detalhe:

- `wal_level = logical`;
- publication das tabelas que cada contexto precisa, e nada além;
- `REPLICA IDENTITY FULL` onde a chave natural não basta para o upsert no destino;
- slot lógico monitorado. Slot abandonado enche o disco do primário e derruba o legado — o oposto do que a fase 0 busca. Alerta quando o lag do slot passar de 30 s no caminho de um corte, e runbook de rollback se passar de 5 minutos, sem deixar o slot órfão. Os limiares são os do gate de migração ([12-observabilidade-migracao.md](12-observabilidade-migracao.md)).

O serviço novo aplica o evento com upsert idempotente. O legado continua sendo a fonte da verdade **daquele agregado** até o cutover do contexto. Depois do cutover, a publication daquele agregado é desligada de propósito.

### 3.2 Novo para o legado: outbox

Enquanto houver consumidor no .NET (no diário, Fase 2, os relatórios antigos ainda leem o banco antigo até a Fase 4), o serviço Django grava o fato de negócio e a linha de outbox **na mesma transação** do seu PostgreSQL. Um publicador lê a outbox e coloca o evento no RabbitMQ. O adaptador do legado consome e aplica.

Não se publica no broker de dentro da requisição, antes do commit. Não se pede ao .NET para gravar junto, na mesma chamada HTTP.

### 3.3 Por que a escrita dupla síncrona fica de fora

Escrita dupla síncrona é o serviço novo gravar no próprio banco e, na mesma operação, chamar o .NET (ou o banco dele) e exigir os dois commits. Ela falha do jeito que mais custa numa rede de ensino:

- se o segundo commit falha, os dois lados divergem e ninguém é a fonte;
- não existe transação distribuída honesta entre o processo Django e o processo .NET;
- a latência e a disponibilidade do diário passam a ser as do monolito, que é o sistema que está caindo no pico;
- o rollback vira arqueologia.

CDC mais outbox tem uma escrita transacional de cada lado e um canal assíncrono no meio. A divergência vira atraso, e atraso se mede. A divergência da escrita dupla vira dado conflitante, e conflito de nota se explica para órgão de controle.

```mermaid
sequenceDiagram
    participant L as PostgreSQL legado
    participant Z as Debezium Server
    participant Q as RabbitMQ
    participant N as Serviço Django novo
    participant O as Outbox do serviço novo
    participant R as Adaptador no .NET

    L->>Z: WAL da publication
    Z->>Q: evento CDC com chave idempotente
    Q->>N: entrega ao menos uma vez
    N->>N: upsert idempotente no schema novo
    Note over N,O: Depois do cutover, o sentido da fonte inverte
    N->>O: fato e outbox na mesma transação
    O->>Q: publicação após o commit
    Q->>R: evento, enquanto o legado tiver consumidor
    R->>L: aplica no modelo antigo, via ACL
```

O desenho oficial deste fluxo é o **11 Fluxo: sincronização com o legado**, na [galeria de diagramas](../README.md#diagramas).

## 4. Ordem, duplicidade e reconciliação

O RabbitMQ entrega **ao menos uma vez**. Quorum queue sobrevive à perda de um nó; não vira exatamente-uma-vez de ponta a ponta. O desenho assume duplicata e inversão entre agregados diferentes.

| Problema | Tratamento |
|---|---|
| Duplicata | Chave idempotente do evento (agregado + versão, ou identificador do Debezium). O consumidor registra a chave no PostgreSQL ou no Redis e ignora a repetição. POST de nota, frequência e matrícula também exige `Idempotency-Key` na API síncrona |
| Ordem dentro do agregado | Partição lógica por `escola_id` (e, no diário, por turma quando o volume de uma escola exigir). Um consumidor ativo por partição preserva a ordem daquela escola. Ordem global entre escolas não é prometida e não é necessária |
| Evento fora de ordem entre contextos | O consumidor de avaliação não calcula boletim a partir de um evento de nota isolado sem olhar a versão. Versão monotônica por agregado; evento velho é descartado |
| Mensagem poison | Depois de N tentativas com backoff, DLQ. DLQ tem dono (o squad do contexto) e alerta. Não há consumidor “pega-tudo” que engole erro |
| Relógio entre legado e novo | A versão do agregado manda, não o timestamp da parede. Relógio de VM atrasa; versão não |

**Reconciliação diária**, fora do caminho da requisição. Um job por contexto compara legado e novo por escola e por dia: contagem, e hash de linha do que importa (aluno, turma, componente, valor, versão). Divergência acima do limiar abre incidente, não “se acerta sozinha” reescrevendo os dois lados.

**[Assunção]** Limiar inicial de alerta: qualquer divergência em documento já emitido (certificado e declaração não podem divergir); no diário, divergência acima de 0,1% das linhas do dia ou qualquer diferença de nota fechada. O número 0,1% é gatilho de investigação, não tolerância de nota errada: nota fechada que divergiu é corrigida uma a uma.

O job também confere o que o CDC deveria ter visto e não viu (buraco de LSN, slot desconectado). Reconciliação não substitui o CDC; ela diz se o CDC mentiu.

A convivência é monitorada o tempo todo, não só no job diário. O lag do slot de CDC, a idade da outbox, a profundidade da fila e a divergência da reconciliação (legado × novo, por escola e por dia) entram no mesmo painel do corte. O go/no-go de cada coorte exige, entre outros limites, lag de CDC abaixo de 30 s e divergência zero em dado crítico; lag acima de 5 minutos é gatilho de rollback por flag. Números, baseline e o painel estão em [12-observabilidade-migracao.md](12-observabilidade-migracao.md).

## 5. Conectividade on-premises ↔ AWS

Com a borda AWS, o enlace híbrido **é caminho crítico**: toda requisição autorizada atravessa VPC Link → ALB → enlace → VIP on-prem. Ele também carrega o tráfego de objeto (WAL e base do pgBackRest e o PDF oficial para o S3, por VPC endpoint) e o JWKS do Keycloak que o authorizer guarda em cache. Se o enlace cair por inteiro, o arquivamento de WAL acumula em disco local e a leitura e a emissão de PDF passam pela VPN até o enlace voltar. Se o Direct Connect cair, o BGP desvia para a VPN. Se os dois caminhos caírem, a borda fica sem origem: Route 53 (health check) aponta o domínio para o IP público on-prem e o APISIX entra no modo de contingência, validando o JWT. O núcleo (Kubernetes on-prem existente e PostgreSQL) não para; o que muda é a porta de entrada. O WAL acumula em disco local, com alerta quando o atraso ameaçar o RPO de 5 minutos.

| Opção | Custo (ordem de grandeza) | Latência | Banda | SLA | Complexidade | Quando usar |
|---|---|---|---|---|---|---|
| **Site-to-Site VPN**, 2 customer gateways, 2 conexões, 4 túneis, BGP | ~US$ 0,05 por conexão-hora (~US$ 70–150/mês nas duas conexões, mais IPv4 público e a tarifa de saída). Tráfego de entrada na AWS não é cobrado | Soma a internet do datacenter; jitter existe. **[Assunção]** dezenas de ms acima do RTT da operadora | Teto nominal 1,25 Gbps por conexão; o prático é o da internet contratada | A AWS responde pelo endpoint. O caminho de internet não tem SLA de ponta a ponta | Baixa. Dias, não meses | **Fase 1** como caminho interino da borda em pass-through; depois, **backup** do Direct Connect |
| **Direct Connect** dedicado 1 Gbps | Porta AWS ~US$ 0,30/h (~US$ 220/mês) mais DTO menor que o da internet. O circuito da operadora e o cross-connect em São Paulo **não** estão nesse número e costumam ser a maior parcela | Estável, sem jitter de internet | 1 Gbps dedicado | SLA da porta e, à parte, SLA do parceiro | Alta. Prazo de instalação de semanas a meses | **Caminho principal** da borda a partir da Fase 2; contratado na Fase 1 |
| **Direct Connect + VPN de backup** | Soma das duas linhas | DX no dia a dia; VPN se o circuito cair | 1 Gbps com recuo para internet | SLA de 99,99% com dois DX em locais distintos | Alta, e é o desenho alvo | Dois DX + VPN antes de o pico passar pela borda. DX sozinho troca um risco (internet) por outro (um circuito) |
| **Transit Gateway** | Attachment da ordem de US$ 0,05/h cada, mais processamento por GB | Um hop a mais | Alta | Gerenciado | Só se justifica com várias VPC ou várias contas | Fora do primeiro desenho. Uma VPC não precisa de TGW |
| **PrivateLink** | Endpoint por hora por AZ, mais dados | Baixa, sem expor a VPC | Por serviço | Gerenciado | Média | Expor um serviço pontual (validação pública de documento) sem abrir a rede. Não é o tronco entre os dois mundos |

**Recomendação:** contratar **dois Direct Connect de 1 Gbps em locais distintos** já na Fase 1 (o prazo de operadora é o caminho crítico) e subir a **VPN redundante** imediatamente — dois customer gateways no datacenter, em saídas de rede e operadoras distintas se a instituição tiver duas saídas, quatro túneis, BGP. A VPN carrega a borda em pass-through enquanto o DX não chega e vira backup (BGP de menor preferência) depois. O pico de matrícula e de notas só passa pela borda AWS com o DX ativo e com o failover DX → VPN → contingência on-prem ensaiado (ADR-015).

Quatro túneis não são quatro conexões faturadas. Cada conexão Site-to-Site já traz dois túneis. Duas conexões (uma por customer gateway) entregam os quatro túneis.

```mermaid
flowchart LR
  subgraph onprem [On-prem existente]
    rtr1[Roteador de borda 1]
    rtr2[Roteador de borda 2]
    vip[Entrada on-prem → APISIX interno]
  end
  subgraph aws [VPC sa-east-1]
    alb[ALB interno]
    dxgw[DX Gateway / VGW]
  end
  alb --> dxgw
  dxgw ===|DX local 1, BGP preferido| rtr1
  dxgw ===|DX local 2, BGP preferido| rtr2
  dxgw -.-|VPN 4 túneis, backup| rtr1
  dxgw -.-|VPN, backup| rtr2
  rtr1 --> vip
  rtr2 --> vip
```

## 6. Zero trust

“Rede interna” não é autenticação. Cada chamada carrega identidade, e o caminho é cifrado mesmo dentro do datacenter.

### 6.1 Identidade

**Keycloak**, federado ao AD/LDAP que a secretaria já usa. O professor não ganha uma senha nova.

| Chamada | Fluxo | Token |
|---|---|---|
| Navegador (SPA React) | Authorization Code com **PKCE**, `oidc-client-ts` | Access token curto; refresh rotacionado |
| Serviço para serviço | Client credentials | Token curto, audience do serviço destino |
| Serviço para legado | Client credentials + mTLS até o upstream .NET | O .NET não vê a senha do professor; vê um token de audiência limitada |

Escopo é por contexto e por ação (`notas.lancar`, `frequencia.lancar`, `documento.emitir`, `matricula.efetivar`), não um escopo `admin` reaproveitado. **A borda autentica e confere o escopo da rota; o serviço autoriza o domínio.** O token prova quem é a pessoa e o que ela pode fazer em geral (checado no Lambda Authorizer, antes do cluster); a lotação prova se ela pode lançar nota **naquela** turma, no período aberto (checado no serviço, que conhece a regra). As duas checagens existem, em lugares diferentes, e o serviço não repete a primeira.

**[Assunção]** Access token na casa de 5 minutos, refresh na casa de horas, com revogação de sessão no Keycloak para desligamento de servidor. O número fino é parâmetro de homologação, não constante de código espalhada.

```mermaid
sequenceDiagram
    actor U as Professor
    participant S as React
    participant C as CloudFront + WAF
    participant G as API Gateway
    participant L as Lambda Authorizer
    participant V as ElastiCache Redis
    participant K as Keycloak (on-prem)
    participant D as svc-notas

    U->>S: Abre o diário
    S->>C: /auth: Authorization Code + PKCE
    C->>G: rota pública /auth (WAF, rate limit por IP)
    G->>K: VPC Link + Direct Connect
    K-->>S: Access token (5 min) + refresh rotativo
    S->>C: POST da nota, Bearer, Idempotency-Key
    C->>G: WAF ok, x-origin-verify
    alt decisão em cache (≤ 60 s)
        G->>G: reusa Allow + contexto
    else cache vazio
        G->>L: invoca (token, rota, origem)
        L->>V: JWKS por kid, denylist, lotação, coorte
        L-->>G: Allow/Deny + contexto + asserção JWS
    end
    alt Allow
        G->>D: VPC Link → ALB → DX, cabeçalhos X-SME sobrescritos
        D->>D: verifica asserção local, lotação na turma, período aberto
        D-->>U: 200 ou 202
    else Deny
        G-->>U: 401/403 na borda, nada entra na VPC
    end
```

O diagrama oficial deste fluxo é o **09 Fluxo: autenticação na borda**, na [galeria de diagramas](../README.md#diagramas). Contrato de cabeçalhos, asserção de identidade e modo de contingência estão nos ADR-017, ADR-018 e ADR-019.

### 6.2 mTLS e segmentação

- Entre serviços no cluster: **Linkerd**, mTLS automático, política default-deny de meshe quando o squad estiver estável o bastante para ligar. Até lá, default-deny de NetworkPolicy já vale.
- Entre o APISIX interno e o .NET em VM: mTLS de upstream. O legado não fica em HTTP claro “porque está na mesma VLAN”.
- Entre a borda AWS e o datacenter: Direct Connect (com MACsec onde houver) ou VPN IPsec, TLS do ALB até o VIP, e o roteador on-prem aceita só os CIDRs das sub-redes do ALB. O ALB aceita só o VPC Link.
- NetworkPolicy por namespace: o `svc-relatorios` não fala com o primário de frequência nem com o de notas; fala com a réplica de leitura ou com o data mart. O namespace de observabilidade raspa métrica e não abre porta de banco.
- Na AWS: security group por camada (ENIs do VPC Link e do authorizer, ALB, Redis, endpoint do S3, nó, dado) e NACL grosseira na sub-rede de dados, negando rota de internet. Security group não substitui a identidade da aplicação.

### 6.3 WAF

Visão alvo: **AWS WAF na distribuição CloudFront** — managed rules (Core, Known Bad Inputs, IP reputation), regra de taxa por IP e por cabeçalho `Authorization`, e exceções explícitas para campos de texto livre da secretaria. O HTTP API do API Gateway não aceita WAF associado; por isso o WAF fica no CloudFront e o API Gateway só aceita chamadas com o cabeçalho secreto de origem. Como o VIP do datacenter deixa de ser publicado na internet, todo acesso passa por esse WAF.

Fase 0 e fallback: **Coraza com OWASP CRS** no APISIX. Nos dois casos, modo detecção na primeira semana e bloqueio depois de log limpo das rotas legítimas. Bloquear no primeiro dia, com o tráfego real da secretaria, gera falso positivo em formulário de nome próprio e de observação de aluno.

### 6.4 Segredos, cifra e auditoria

| Assunto | On-premises | AWS, se houver |
|---|---|---|
| Cofre | HashiCorp Vault, selo local | Secrets Manager só para o que a AWS gerencia (chave privada da asserção de identidade, segredo `x-origin-verify`, senha mestre do RDS) |
| Injeção | External Secrets Operator | O mesmo operador, SecretStore apontando para o Vault pelo enlace privado (Direct Connect, VPN de backup), para segredo de aplicação. O Vault também emite credencial de curta duração para o S3. Não se duplica a fonte |
| Rotação | Banco, client secret do Keycloak e chave de assinatura com prazo e runbook | Segredo de origem e chave da asserção rotacionados com sobreposição de `kid`; rotação nativa do RDS |
| Trânsito | TLS 1.2+ do ALB até o VIP, mTLS dentro | TLS 1.2+ no CloudFront e no API Gateway, TLS no ALB e no DX/VPN; ElastiCache e RDS só com cifra ligada |
| Repouso | LUKS nos discos das VMs, SSL no PostgreSQL | KMS, chave na região `sa-east-1`, sem réplica de chave para fora do Brasil; SSE-KMS nos buckets S3 e cifra do pgBackRest no backup |
| Trilha | Log de auditoria de domínio (quem lançou nota, quem emitiu certificado) em tabela append-only e cópia para bucket S3 com Object Lock. Audit device do Vault, evento do Keycloak, access log do APISIX interno | CloudTrail, logs do WAF, access log do API Gateway e log do authorizer (sem token bruto; só `sub` e `jti` com hash), exportados ao Loki |

Cifra de coluna (CPF, dado de saúde da inclusão) só entra se o DPO pedir. Ela quebra índice e busca, e o disco já cifrado cobre extravio de hardware. Dado sensível de inclusão fica em tabela de acesso restrito, com papel de banco próprio, mesmo sem cifra de coluna.

## 7. LGPD

Boa parte dos titulares é criança ou adolescente. O art. 14 da LGPD exige o melhor interesse e um cuidado que o sistema de RH de adulto não tem. O histórico escolar, ao mesmo tempo, tem prazo de guarda legal longo. Minimizar não é apagar o ano letivo.

| Tema | Posição |
|---|---|
| Base legal | Execução de política pública e obrigação legal (art. 7º, II e III). Dado sensível de inclusão, quando existir, tratado à parte, com acesso mínimo (art. 11). **[Assunção]** a base exata é confirmada pelo jurídico da secretaria; a arquitetura não inventa consentimento de marketing onde a base é política pública |
| Minimização | Coleta limitada à finalidade escolar. Log de acesso sem dado de nota. Responsável só no vínculo necessário. Nenhum uso secundário |
| Retenção | Histórico, certificado e o que a norma educacional manda guardar permanece. Log técnico e backup de PITR expiram (PITR de 14–30 dias; log operacional de 30 dias, salvo trilha de auditoria de negócio) |
| Fonte primária | Banco transacional on-premises. A AWS não é sistema de matrícula. **Exceção declarada:** documentos oficiais e backups cifrados ficam no S3 (linha abaixo) |
| Borda AWS | Termina TLS e processa o pedido em trânsito; guarda só identificadores, lotação e denylist com TTL curto, nunca nota ou token bruto. Exige DPA, região `sa-east-1` e registro da operação; **pré-requisito da Fase 1** |
| **S3 com documentos e backups** | Documentos oficiais assinados (PDF com nome, filiação, notas e frequência, inclusive de menores) e backups cifrados do banco ficam **armazenados** no S3 `sa-east-1`. Mitigações: SSE-KMS com chave da SME, bucket privado com Block Public Access, acesso só por VPC endpoint e credencial de curta duração (Vault), Object Lock e versionamento, nome de objeto sem dado pessoal, CloudTrail de dados, nenhuma réplica fora do Brasil. Exige DPA, avaliação de impacto, registro da operação e parecer do DPO; **pré-requisito da Fase 1**. Sem o parecer, o objeto fica em storage S3-compatível on-prem |
| DR na AWS | Backup e réplica cifrados, região São Paulo, sem cópia para outra região. O backup já está no S3; a réplica warm é a parte adicional. É o gap que o brief já marca para o DPO |
| Passo 2 (EKS/RDS) e bursting que processa aluno | Desligado até parecer específico. Asset estático não espera o parecer |
| Operador | Quem sustenta o datacenter e, se contratada, a AWS, são operadores. O contrato de nuvem não substitui o registro de operações de tratamento |
| Direitos do titular | Canal da secretaria (acesso, correção). Retificação de nota segue a regra pedagógica, não um “delete” genérico. Eliminação esbarra no prazo legal do histórico: a resposta ao titular explica a guarda, não apaga o boletim por API aberta |
| Ambiente de teste | Dev sem dado real. Homologação com amostra anonimizada, irreversível, revisada pelo DPO antes do primeiro carga |

A trilha de quem emitiu documento oficial é requisito de órgão de controle e de LGPD ao mesmo tempo. Ela fica no `svc-documentos`, é imutável, e sobrevive ao desligamento do .NET.

## 8. O que a convivência não faz

Não faz o Django e o .NET gravarem juntos na mesma requisição. Não abre o banco legado para o serviço novo. Não leva o banco transacional nem o processamento de dado de aluno para a AWS só porque o chart cabe lá (os objetos no S3 são exceção declarada e condicionada ao parecer do DPO). Não deixa o enlace híbrido sem redundância agora que ele é caminho crítico: dois DX, VPN e contingência on-prem. Quando o último consumidor do legado desliga, o adaptador, a publication e a outbox daquele contexto saem no mesmo release — convivência deixada para trás é o monolito renascendo em fila.
