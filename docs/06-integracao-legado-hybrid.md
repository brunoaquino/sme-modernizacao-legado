# Integração com o legado

**Resumo.** O .NET 6 e os serviços Django convivem atrás de uma fachada só, o **Apache APISIX**, que estrangula por rota, por escola e por feature flag desde a Fase 0. O APISIX autentica o usuário **antes** de o pedido chegar a qualquer serviço; o serviço recebe a identidade pronta, por mTLS. O dado caminha do legado para o novo por CDC (Debezium Server no WAL do PostgreSQL, entregue no RabbitMQ) e volta, enquanto o legado ainda tem consumidor, pelo outbox do serviço novo. Não há escrita dupla síncrona nem SQL cruzado entre bancos. Tudo acontece dentro dos datacenters da SME: não há enlace com nuvem nem dado de aluno fora do prédio.

Diagramas oficiais (Lucid): **06 Integração com o legado**, **09 Fluxo: autenticação na entrada** e **11 Fluxo: sincronização com o legado**, na [galeria de diagramas](../README.md#diagramas). Os diagramas de sequência abaixo são apoio desses três. *(Os diagramas serão atualizados para esta versão depois da aprovação dos documentos.)*

## 1. Fachada strangler

Todo acesso de usuário entra por uma fachada única. O cliente — SPA React novo ou SPA React legado — não escolhe o backend.

- **Fase 0:** APISIX na frente do legado, com Coraza (modo detecção), rate limit e métrica. Ele sobe em VM ou já no cluster `prod`, conforme a plataforma estiver pronta; a configuração é a mesma. Todas as rotas vão para o .NET.
- **Fase 1 em diante:** o mesmo APISIX, no pool `edge` do cluster `prod`, com autenticação no Keycloak ligada, passa a rotear prefixos e coortes para os serviços Django. O desenho é o **06 Integração com o legado**.
- **Contingência:** perda do sítio A é DR (corte para o APISIX do sítio B, [05](05-arquitetura-infraestrutura.md) seção 6). Não existe outra entrada paralela para manter.

Três granularidades de roteamento, usadas na ordem:

| Granularidade | Mecanismo | Exemplo |
|---|---|---|
| Rota | Rota por prefixo no APISIX (SPA novo × legado; API nova × .NET) | `/api/documentos` vai para `svc-documentos`; `/api/validacao` vai para `svc-validacao`; frequência e notas têm prefixos próprios. O resto permanece no .NET |
| Escola ou regional | Flag no **Unleash**; o plugin de contexto do APISIX lê um snapshot da flag no Redis da entrada, cruza com a escola do token e define a coorte; o `traffic-split` roteia por ela | Diário novo só nas escolas piloto da regional escolhida |
| Usuário ou percentual | Estratégia da flag, avaliada do mesmo jeito | Canário de 5% depois que a regional piloto estabilizou |

A coorte fica no cache de decisão de 60 s do APISIX: mudar a flag leva até um minuto para valer, o que é aceitável para corte e para rollback (< 5 min). Se o snapshot do Unleash estiver indisponível, a política durante a migração é **fail-closed para o legado**: a coorte volta `legado` e a rede não é jogada inteira no serviço novo. Depois que um contexto foi aposentado no .NET, a regra daquele prefixo deixa de olhar coorte.

Rate limit: por IP, por token e por rota no APISIX (contadores no Redis da entrada); por escola no serviço (Redis da aplicação). O circuit breaker do APISIX (`api-breaker`) protege o legado quando ele começar a recusar conexão, para o estouro do .NET não virar timeout em cascata no navegador. O cliente Python usa `pybreaker` nas chamadas que o serviço novo ainda faz ao legado.

**Legado e autenticação.** O .NET não conhece o Keycloak no início. Enquanto não for integrado, as rotas legadas passam pelo WAF e pelo rate limit do APISIX, e o login continua sendo o do .NET. Integrar o legado ao Keycloak (OIDC no ASP.NET Core) fecha na Fase 1, antes do piloto de escrita do diário, e só então as rotas legadas passam pela autenticação completa do APISIX.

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

## 5. Conectividade

Sem nuvem, não há enlace híbrido no caminho da requisição. Ficam três ligações, todas dentro da rede da SME:

| Ligação | O que passa | Desenho |
|---|---|---|
| Internet → sítio A | Todo acesso de usuário (escolas, famílias, secretaria) | Link da SME com mitigação de DDoS do provedor, firewall de perímetro, VIP do APISIX anunciado por BGP. **[Assunção]** dois links de operadoras distintas, se a SME já tiver |
| Legado (VMs) ↔ cluster `prod` | Rotas do strangler, CDC, adaptador do legado | Mesma rede do datacenter, em VLANs distintas; mTLS de upstream do APISIX até o .NET; regra de firewall só entre os pares necessários |
| Sítio A ↔ sítio B | Réplica do PostgreSQL, replicação do Ceph RGW, snapshot do Vault, telemetria de DR | Enlace dedicado entre os prédios, cifrado (IPsec ou WireGuard entre os roteadores, ou MACsec se o equipamento suportar). Banda dimensionada pelo volume de WAL e de objeto medido na Fase 0 **[Assunção]** |

Se o enlace entre sítios cair, a produção no sítio A continua; o WAL e a replicação de objeto acumulam e o alerta dispara quando o atraso ameaçar o RPO de 5 minutos.

## 6. Zero trust

“Rede interna” não é autenticação. Cada chamada carrega identidade, e o caminho é cifrado mesmo dentro do datacenter.

### 6.1 Identidade

**Keycloak**, federado ao AD/LDAP que a secretaria já usa. O professor não ganha uma senha nova.

| Chamada | Fluxo | Token |
|---|---|---|
| Navegador (SPA React) | Authorization Code com **PKCE**, `oidc-client-ts` | Access token curto; refresh rotacionado |
| Serviço para serviço | Client credentials | Token curto, audience do serviço destino |
| Serviço para legado | Client credentials + mTLS até o upstream .NET | O .NET não vê a senha do professor; vê um token de audiência limitada |

Escopo é por contexto e por ação (`notas.lancar`, `frequencia.lancar`, `documento.emitir`, `matricula.efetivar`), não um escopo `admin` reaproveitado. **A entrada autentica e confere o escopo da rota; o serviço autoriza o domínio.** O token prova quem é a pessoa e o que ela pode fazer em geral (checado no APISIX, antes de qualquer serviço); a lotação prova se ela pode lançar nota **naquela** turma, no período aberto (checado no serviço, que conhece a regra). As duas checagens existem, em lugares diferentes, e o serviço não repete a primeira.

**[Assunção]** Access token na casa de 5 minutos, refresh na casa de horas, com revogação de sessão no Keycloak para desligamento de servidor. O número fino é parâmetro de homologação, não constante de código espalhada.

```mermaid
sequenceDiagram
    actor U as Professor
    participant S as React
    participant G as APISIX + Coraza
    participant V as Redis da entrada
    participant K as Keycloak
    participant D as svc-notas

    U->>S: Abre o diário
    S->>G: /auth: Authorization Code + PKCE
    G->>K: rota pública /auth (WAF, rate limit por IP)
    K-->>S: Access token (5 min) + refresh rotativo
    S->>G: POST da nota, Bearer, Idempotency-Key
    G->>G: WAF, rate limit, remove X-SME-* de entrada
    alt decisão em cache (≤ 60 s)
        G->>G: reusa Allow + contexto
    else cache vazio
        G->>G: valida assinatura com JWKS em cache
        G->>V: denylist, lotação, coorte
    end
    alt Allow
        G->>D: mTLS (identidade do gateway) + X-SME-*
        D->>D: confere par mTLS, lotação na turma, período aberto
        D-->>U: 200 ou 202
    else Deny
        G-->>U: 401/403 no APISIX, nada chega ao serviço
    end
```

O diagrama oficial deste fluxo é o **09 Fluxo: autenticação na entrada**, na [galeria de diagramas](../README.md#diagramas). Contrato de cabeçalhos e confiança por mTLS estão nos ADR-017, ADR-018 e ADR-019.

### 6.2 mTLS e segmentação

- Entre serviços no cluster: **Istio em modo ambient**, mTLS automático com identidade SPIFFE por service account, sem sidecar. `AuthorizationPolicy` default-deny: só o APISIX chama a API pública de cada serviço; serviço-a-serviço só nos pares declarados (ADR-014).
- Entre o APISIX e o .NET em VM: mTLS de upstream. O legado não fica em HTTP claro “porque está na mesma VLAN”.
- NetworkPolicy do Cilium por namespace, default-deny: o `svc-relatorios` não fala com o primário de frequência nem com o de notas; fala com a réplica de leitura ou com o data mart. O namespace de observabilidade raspa métrica e não abre porta de banco.
- VLANs separadas para DMZ (pool `edge`), aplicação, dados, storage e gestão. O firewall do datacenter só publica 443 do VIP do APISIX para a internet.

### 6.3 WAF

**Coraza com OWASP CRS** no APISIX, para todas as rotas, novas e legadas. Modo detecção na primeira semana e bloqueio depois de log limpo das rotas legítimas. Bloquear no primeiro dia, com o tráfego real da secretaria, gera falso positivo em formulário de nome próprio e de observação de aluno. Paranoia nível 1 de início; sobe por rota sensível (login, validação pública). Ataque volumétrico que satura o link não é problema de WAF: é da mitigação do provedor do link ([10](10-nao-funcionais-performance-ha-seguranca.md)).

### 6.4 Segredos, cifra e auditoria

| Assunto | Como |
|---|---|
| Cofre | **Vault** no cluster `gestao` (3 réplicas, Raft), unseal Shamir com custódia da secretaria ou *transit* a partir do Vault do sítio B |
| Injeção | External Secrets Operator; nada de segredo em imagem nem em repositório (gitleaks no CI) |
| Credencial dinâmica | PostgreSQL (role por serviço com TTL), usuário do Ceph RGW, certificados pela PKI intermediária |
| Rotação | Banco, client secret do Keycloak e chave de assinatura com prazo e runbook; sobreposição de `kid` no JWKS |
| Trânsito | TLS 1.2+ no APISIX; mTLS dentro do cluster; mTLS até o legado; enlace entre sítios cifrado |
| Repouso | LUKS nos discos de dados e de storage; cifra no servidor no Ceph RGW; segredos do Kubernetes cifrados no etcd; SSL no PostgreSQL |
| Trilha | Log de auditoria de domínio (quem lançou nota, quem emitiu certificado) em tabela append-only e cópia para bucket `auditoria` do RGW com Object Lock. Audit device do Vault, evento do Keycloak, access log do APISIX (sem token bruto; só `sub` e `jti` com hash), audit log do Kubernetes e do Rancher, todos no Loki |

Cifra de coluna (CPF, dado de saúde da inclusão) só entra se o DPO pedir. Ela quebra índice e busca, e o disco já cifrado cobre extravio de hardware. Dado sensível de inclusão fica em tabela de acesso restrito, com papel de banco próprio, mesmo sem cifra de coluna.

## 7. LGPD

Boa parte dos titulares é criança ou adolescente. O art. 14 da LGPD exige o melhor interesse e um cuidado que o sistema de RH de adulto não tem. O histórico escolar, ao mesmo tempo, tem prazo de guarda legal longo. Minimizar não é apagar o ano letivo.

| Tema | Posição |
|---|---|
| Base legal | Execução de política pública e obrigação legal (art. 7º, II e III). Dado sensível de inclusão, quando existir, tratado à parte, com acesso mínimo (art. 11). **[Assunção]** a base exata é confirmada pelo jurídico da secretaria; a arquitetura não inventa consentimento de marketing onde a base é política pública |
| Minimização | Coleta limitada à finalidade escolar. Log de acesso sem dado de nota. Responsável só no vínculo necessário. Validação pública com o mínimo de dado. Nenhum uso secundário |
| Retenção | Histórico, certificado e o que a norma educacional manda guardar permanece (Object Lock no RGW com o prazo legal). Log técnico e backup de PITR expiram (PITR de 14–30 dias; log operacional de 30 dias, salvo trilha de auditoria de negócio) |
| Localização | **Todo dado de aluno fica nos datacenters da SME** (sítios A e B): banco, documento, backup, log e trace. Não há operador de nuvem nem transferência internacional |
| Operador | Fornecedor de suporte (se contratado) ou de manutenção de hardware que tenha acesso a sistema com dado pessoal entra no registro de operações e assina cláusula de proteção de dados. Acesso remoto só por bastião com sessão gravada |
| Direitos do titular | Canal da secretaria (acesso, correção). Retificação de nota segue a regra pedagógica, não um “delete” genérico. Eliminação esbarra no prazo legal do histórico: a resposta ao titular explica a guarda, não apaga o boletim por API aberta |
| Ambiente de teste | Dev sem dado real. Homologação com amostra anonimizada, irreversível, revisada pelo DPO antes da primeira carga |
| Descarte de hardware | Disco de nó desativado é apagado criptograficamente (descarte da chave LUKS) antes de sair do prédio |

A trilha de quem emitiu documento oficial é requisito de órgão de controle e de LGPD ao mesmo tempo. Ela fica no `svc-documentos`, é imutável, e sobrevive ao desligamento do .NET.

## 8. O que a convivência não faz

Não faz o Django e o .NET gravarem juntos na mesma requisição. Não abre o banco legado para o serviço novo. Não cria segunda entrada paralela ao APISIX “para emergência”: a contingência é o sítio B, com a mesma configuração vinda do Git. Quando o último consumidor do legado desliga, o adaptador, a publication e a outbox daquele contexto saem no mesmo release — convivência deixada para trás é o monolito renascendo em fila.
