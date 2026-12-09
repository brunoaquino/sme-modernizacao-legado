# Arquitetura de infraestrutura

**Resumo.** A solução roda **100% on-premise**, nos datacenters da SME, sobre uma **plataforma Kubernetes própria** e **só com software de código aberto e gratuito**. A distribuição é **RKE2**; os clusters são criados, atualizados e controlados pelo **Rancher**; os workloads entram por **Argo CD** (GitOps). A rede do cluster é **Cilium** (CNI, NetworkPolicy, VIP por BGP), o mTLS entre serviços é **Istio em modo ambient**, o storage é **Rook-Ceph** (bloco e objeto com API S3) e o PostgreSQL roda com **CloudNativePG** em disco NVMe local. A entrada é o **Apache APISIX** com WAF **Coraza + OWASP CRS**, num pool de nós dedicado, que autentica o token do Keycloak antes de qualquer serviço. Segredos no **Vault**, IaC em **Terraform** e **Ansible**. O DR é um cluster no **segundo datacenter (sítio B)**, gerido pelo mesmo Rancher, com réplica assíncrona do PostgreSQL e replicação do objeto. O dimensionamento abaixo é **indicativo** e é corrigido pela medição da Fase 0 e pelo ensaio k6.

Diagramas oficiais (Lucid): **05 Infraestrutura on-prem (Kubernetes)** e **06 Integração com o legado**, na [galeria de diagramas](../README.md#diagramas). *(Os diagramas serão atualizados para esta versão depois da aprovação dos documentos.)*

## 1. Posição: tudo no datacenter, tudo aberto

O edital fixa duas restrições duras: o sistema é on-premise (R1), e a solução só pode usar software de código aberto, livre de licença (R2). Por decisão do cliente, a proposta cumpre as duas **na leitura estrita**:

- **Nenhum serviço de nuvem pública.** Entrada, autenticação, cache, fila, banco, objeto, cofre, backup, DR e observabilidade rodam em hardware da SME.
- **Nenhum software pago.** Tudo é código aberto, com a exceção declarada de Terraform e Vault (BSL 1.1, gratuitos para uso interno). O inventário com a licença de cada peça está em [02-requisitos-e-restricoes.md](02-requisitos-e-restricoes.md).
- **O que fica com a infraestrutura da SME e não é software da solução:** energia, refrigeração, rack, cabeamento, switches e roteadores, firewall de perímetro, link de internet e mitigação de DDoS volumétrico contratada com o provedor do link.

**[Assunção]** A SME tem dois datacenters: o **sítio A** (primário) e o **sítio B** (DR), com enlace dedicado entre eles. Sem sítio B, a seção 6 descreve o plano reduzido.

## 2. Plataforma Kubernetes

### 2.1 Distribuição e gestão: RKE2 + Rancher

| Peça | Papel | Por que esta |
|---|---|---|
| **RKE2** (Apache-2.0) | Distribuição Kubernetes em bare metal | Conforme a CNCF, perfil CIS por padrão, etcd embutido, containerd, um binário por nó, upgrade por versão sem reinstalar. Não depende de hipervisor |
| **Rancher** (Apache-2.0) | Controle dos clusters | Cria e registra clusters RKE2, faz upgrade com janela e drenagem de nós, centraliza RBAC (login pelo Keycloak), separa times por projeto, mostra saúde e eventos, gerencia catálogo de charts. É o painel único da plataforma |
| **Argo CD** (Apache-2.0) | Entrega de workloads | GitOps: o repositório é a fonte da verdade. Rancher cuida do cluster; Argo CD cuida do que roda nele |
| **Terraform** (BSL 1.1, uso interno gratuito; providers MPL-2.0) | IaC declarativa | Provedores de Rancher, Keycloak, Vault, Harbor e DNS. Estado remoto cifrado no Ceph RGW (backend S3) |
| **Ansible** (GPL-3.0) | Base dos nós | SO, kernel, tuning, discos, LUKS, chrony, hardening; também as VMs do legado |

Rancher e Argo CD não competem: o Rancher é o **plano de controle da plataforma** (clusters, nós, acesso, versão); o Argo CD é o **plano de entrega da aplicação** (charts, versões, rollback). O time de produto nunca precisa de acesso administrativo ao cluster: abre merge request no repositório GitOps.

Alternativas avaliadas (ADR-021): **OpenShift** (assinatura, fora de R2); **OKD** (aberto, mas mais pesado, acoplado ao Fedora CoreOS e com comunidade menor); **Kubespray** (instala bem, mas não gere ciclo de vida nem dá console); **Talos + Omni** (Omni é BSL); **Cluster API + Metal3** (poderoso, mas complexo demais para dois engenheiros de plataforma).

### 2.2 Clusters

| Cluster | Onde | Nós (indicativo) | Para quê |
|---|---|---|---|
| `gestao` | Sítio A | 3 control plane + 3 workers (podem ser VMs) + pool `obs` com 3 nós físicos | Rancher, Argo CD, Harbor, GitLab CE (com runners), Vault e **a observabilidade central** (Prometheus, Alertmanager, Loki, Tempo, Grafana), que recebe a telemetria de todos os clusters. Tudo que constrói, publica e dá segredo ao `prod` fica fora dele, para que uma pane no `prod` não leve junto as ferramentas de reconstrução. PostgreSQL próprio (CloudNativePG) para Harbor e GitLab. Se o `gestao` cair, os clusters de workload continuam rodando (ver 6) |
| `prod` | Sítio A | 3 control plane + pools de workers (2.3) | Produção |
| `nao-prod` | Sítio A | 3 control plane + 6–8 workers | `homolog` e `dev` em namespaces separados por política; ensaio k6 roda aqui |
| `dr` | Sítio B | 3 control plane + capacidade mínima para as funções críticas | Recebe réplica de banco e objeto; mesmos charts, réplicas reduzidas |

Control plane sempre em três nós (quorum do etcd), sem workload de aplicação. Backup do etcd pelo RKE2 a cada 6 h para o Ceph RGW; restore ensaiado.

### 2.3 Pools de nós do cluster `prod` (indicativo)

O número vem das assunções de escala de [02](02-requisitos-e-restricoes.md) (pico de 25–40 mil simultâneos, 3–5 mil req/s, ~1.500 escritas/s no diário) e **é ponto de partida para compra, não promessa**. A Fase 0 mede o legado; o ensaio k6 antes de cada janela crítica confirma ou corrige.

| Pool | Nós | Perfil por nó | Quem roda | Isolamento |
|---|---|---|---|---|
| `edge` | 3 | 16 vCPU, 32 GB | APISIX, Redis da entrada, nginx do SPA | Taint `edge`; rede na DMZ do datacenter |
| `app` | 6–10 | 32 vCPU, 128 GB | APIs Django, workers Celery, Keycloak, Unleash, RabbitMQ | HPA e KEDA dentro do pool; `PriorityClass` alta para frequência, notas e matrícula |
| `dados` | 6 | 32 vCPU, 256 GB, NVMe local | PostgreSQL (CloudNativePG), Redis da aplicação | Taint `dados`; um primário por nó; anti-afinidade entre primário e réplica |
| `storage` | 5 | 16 vCPU, 128 GB, HDD/SSD para OSD + NVMe para metadado | Ceph (MON, MGR, OSD, RGW) via Rook | Taint `storage`; rede de replicação separada |

Em todos os nós do `prod` rodam só os agentes de telemetria (OpenTelemetry Collector em DaemonSet e Prometheus em modo *agent*): eles coletam e enviam para a observabilidade central no cluster `gestao` (seção 2.6). Por que pools e não um cluster “misturado”: o pico de nota não pode disputar CPU com o diário de outro serviço, e um rebalanceamento do Ceph não pode roubar disco do PostgreSQL. Por que bare metal: banco e storage distribuído pedem disco local e latência previsível, e um hipervisor proprietário estaria fora de R2.

### 2.4 Rede do cluster

| Peça | Função |
|---|---|
| **Cilium** (CNI, eBPF) | Rede de pods, NetworkPolicy padrão *deny*, Hubble para ver o fluxo entre serviços |
| **Cilium LB-IPAM + BGP** | Anuncia o VIP da entrada (e de serviços internos como o RabbitMQ) ao roteador do datacenter. MetalLB é a alternativa se a rede não aceitar BGP |
| **Istio em modo ambient** | mTLS e identidade SPIFFE entre serviços, sem sidecar (ztunnel por nó). `AuthorizationPolicy` define quem chama quem (ADR-014) |
| **cert-manager** | Emite e renova todo certificado, com dois emissores: **ACME (Let's Encrypt, validação DNS-01)** para o domínio público da entrada, porque o navegador do cidadão não confia na CA interna; **Vault PKI** para tudo que é interno (telas do `gestao`, webhooks, PostgreSQL, RabbitMQ, Redis). Se a prefeitura exigir certificado próprio (ICP-Brasil ou comercial já contratado), o cert-manager só guarda o certificado e alerta antes do vencimento |
| **ExternalDNS** | Cria e atualiza os registros DNS a partir do que está no cluster (`HTTPRoute`/Gateway API do APISIX e `Service` com VIP do Cilium), no DNS da SME via RFC2136 com chave TSIG (BIND; PowerDNS ou Infoblox também têm provider). Duas instâncias com `--domain-filter`: **zona pública** (portal e API, apontando para o IP público do NAT do firewall pela anotação `target`, não para o VIP interno) e **zona interna** (telas do `gestao`, RabbitMQ, endpoints internos). Registro de dono por TXT com `txt-owner-id` por cluster, política `upsert-only` em `prod` (não apaga registro sozinho), TTL de 60 s nos nomes da entrada para o corte de DR. Terraform segue dono das zonas, delegações e registros fixos; o ExternalDNS só cuida dos nomes que nascem do cluster |
| **istio-csr** | Liga o Istio ao cert-manager: o istiod deixa de usar a CA autoassinada e os certificados SPIFFE do mTLS passam a ser assinados pela intermediária do Vault. Uma raiz só para todo o ambiente, rotação centralizada (ADR-014) |
| Segmentação | VLANs separadas para DMZ (pool `edge`), aplicação, dados, storage (replicação Ceph) e gestão. O firewall do datacenter só abre 443 para a DMZ |

### 2.5 Storage: Rook-Ceph e disco local

| Uso | Onde | Por quê |
|---|---|---|
| PostgreSQL | **NVMe local** via TopoLVM | Latência previsível no diário. A redundância vem da replicação do próprio PostgreSQL (CloudNativePG), não do storage |
| PV geral (RabbitMQ, Keycloak, buffer dos agentes de telemetria) | **Ceph RBD** (bloco), replicação 3× | Volume que sobrevive à perda de um nó |
| Objeto | **Ceph RGW**, API S3 | PDF oficial, backup do PostgreSQL, imagens do Harbor, backup do Velero, estado do Terraform, chunks do Loki/Tempo |

Buckets do RGW:

| Bucket | Conteúdo | Proteção |
|---|---|---|
| `documentos` | PDF oficial assinado, anexo | Versionamento, **Object Lock em modo compliance** com prazo de guarda legal (A9), cifra no servidor (chave no Vault), replicação multisite para o sítio B |
| `backups` | Base e WAL do PostgreSQL (CloudNativePG/Barman e pgBackRest do legado) | Object Lock (governance) cobrindo a janela de PITR, cifra no cliente e no servidor, replicação para o sítio B |
| `harbor`, `velero`, `tofu-state`, `loki`, `tempo` | Plataforma | Versionamento onde faz sentido; acesso por usuário RGW por função |

O acesso ao RGW é por credencial de curta duração emitida pelo Vault (secrets engine de usuário RGW/STS do Ceph), nunca chave estática no código. O cliente fala a API S3 (boto3, `django-storages`), então trocar o backend no futuro não muda o serviço.

Ceph é a peça de maior custo operacional desta proposta. Mitigações: Rook automatiza implantação e upgrade; cinco nós de storage desde o início (perder um não força rebalanceamento crítico); painel do Ceph no Grafana; runbooks de OSD cheio e de nó perdido ensaiados na Fase 1. Se a SME não tiver como operar Ceph, ver A13 em [02](02-requisitos-e-restricoes.md).

### 2.6 Observabilidade: agentes nos clusters, central no `gestao`

| Onde | O que roda | Papel |
|---|---|---|
| Cada cluster (`prod`, `nao-prod`, `dr` e o próprio `gestao`) | **OpenTelemetry Collector** em DaemonSet (OTLP das aplicações, log dos containers, métricas do nó) e um Collector *gateway* por cluster (lote, filtro de atributo proibido, rótulo `cluster`); **Prometheus em modo agent** (coleta os exporters e o `ServiceMonitor` de APISIX, Cilium/Hubble, Ceph, CloudNativePG, RabbitMQ, Redis e Kubernetes) | Só coletam e enviam. Sem armazenamento de longo prazo, sem painel, sem alerta. Buffer em disco: WAL do Prometheus agent e fila persistente do Collector (algumas horas) |
| Pool `obs` do cluster `gestao` (3 nós físicos, 16 vCPU, 64 GB, SSD) | **Prometheus** central em duas réplicas que recebem *remote write* (cada agente escreve nas duas), **Alertmanager** em três réplicas, **Loki** e **Tempo** (chunks no Ceph RGW), **Grafana** | Guarda, correlaciona, mostra e página. Um painel para todos os clusters e para o legado |
| Cluster `dr` (sítio B) | Prometheus pequeno, não agent, com alerta *dead man's switch* | Vigia o `gestao`: se o heartbeat do Alertmanager central sumir, ele página o plantão |

Por que assim: o pico de nota no `prod` não disputa CPU, memória e disco com compactação de log e consulta pesada de painel; e quando o `prod` está com problema, a ferramenta que mostra o problema não está dentro dele. O custo é que o `gestao` passa a ser o lugar onde se enxerga tudo: se ele cair, os agentes seguram a telemetria em buffer e o vigia do `dr` avisa; os clusters de workload continuam atendendo.

### 2.7 Segurança da plataforma

- **Kyverno**: imagem só do Harbor e assinada; sem container privilegiado; `requests` e `limits` obrigatórios; rótulos de dono e de dado.
- **Falco**: detecção em runtime (shell em pod de produção, leitura de segredo fora do padrão).
- **Harbor**: registry único, scan Trivy, espelho das imagens upstream (nada vem direto da internet em produção), retenção de tags.
- **Vault** (3 réplicas com Raft nos workers do cluster `gestao`): segredo de aplicação, credencial dinâmica do PostgreSQL, PKI intermediária interna (mTLS do Istio via istio-csr e certificados internos via cert-manager; o certificado público da entrada vem do ACME), credencial do RGW. External Secrets Operator entrega o segredo ao pod. Unseal por Shamir com custódia na secretaria, ou *transit* a partir do Vault do sítio B.
- **Cifra em repouso**: LUKS nos discos dos pools `dados` e `storage`; cifra no servidor no RGW; segredos do Kubernetes cifrados no etcd.
- **Velero**: backup dos objetos do cluster (namespaces, CRDs) para o RGW, para reconstruir um cluster rapidamente.

## 3. Entrada: APISIX + Coraza

```mermaid
flowchart LR
  u["Usuário"] --> fw["Firewall + anti-DDoS do provedor"]
  fw --> vip["VIP 443 (BGP)"]
  subgraph edge [Pool edge — DMZ]
    gw["APISIX x3 + Coraza + OWASP CRS"]
    vkb[("Redis da entrada (Sentinel)")]
    fe["nginx: SPA React"]
  end
  vip --> gw
  gw --> vkb
  gw --> fe
  gw -->|"mTLS + X-SME-*"| svc["Serviços Django (pool app)"]
  gw -->|"rota não migrada"| leg["Legado .NET 6 (VMs)"]
  gw --> kc["Keycloak"]
```

| Ordem | Peça | O que faz | Configuração-chave |
|---|---|---|---|
| 1 | Firewall + anti-DDoS do provedor | Segura ataque volumétrico antes do link | Contrato com o provedor; só 443 aberto para a DMZ |
| 2 | VIP por BGP (Cilium) | Entrega o tráfego aos nós `edge` | Anunciado por mais de um nó; ECMP no roteador |
| 3 | APISIX + cert-manager | TLS 1.2/1.3, HTTP/2, roteamento por prefixo | Certificado público por ACME (Let's Encrypt, DNS-01 no DNS da SME via RFC2136; staging no `nao-prod`; saída HTTPS liberada no firewall só para a API do ACME), renovação automática aos 60 dias. Rotas declaradas por Gateway API/CRD do APISIX Ingress Controller, versionadas no Git |
| 4 | Coraza + OWASP CRS | WAF | Paranoia nível 1 no início, subindo por rota; modo detecção na Fase 0, bloqueio depois do ajuste de falso positivo |
| 5 | `limit-req` / `limit-count` | Rate limit por IP, por token e por rota | Contadores no Redis da entrada; número fino sai do baseline da Fase 0 |
| 6 | `openid-connect` (bearer only) + plugin de contexto | Autenticação | JWKS do Keycloak em cache; denylist e lotação no Redis; decisão em cache local de 60 s; remove `X-SME-*` de entrada e injeta o contexto (ADR-019) |
| 7 | `traffic-split` + coorte | Strangler e canário | Rota por prefixo e por coorte de escola (Unleash); Argo Rollouts usa o mesmo mecanismo para o canário |
| 8 | `api-breaker`, `proxy-cache` | Proteção do legado e cache | Circuit breaker até o legado; cache do SPA e da validação pública |

O plugin de contexto é código de plataforma (Lua, poucas dezenas de linhas), versionado no repositório da plataforma, com teste de contrato dos cabeçalhos `X-SME-*` contra o middleware Django. A configuração do APISIX fica no etcd próprio dele (três réplicas), separado do etcd do Kubernetes.

**Orçamento de latência da entrada:** APISIX + WAF 3–8 ms; validação com cache 0 ms (morna, 1–3 ms); salto ao pod com mTLS 1–2 ms. **Meta: p95 do overhead da entrada ≤ 15 ms.**

**Por que APISIX** (ADR-010 e ADR-017): todo o necessário (OIDC, rate limit distribuído, traffic split, circuit breaker, WAF por plugin, Gateway API) está na edição aberta, sob a Apache Software Foundation, sem edição paga que esconda recurso de produção. Kong OSS fica atrás (recursos relevantes na edição Enterprise); ingress-nginx foi aposentado em março de 2026; Envoy Gateway é boa opção técnica, mas exige mais código próprio para OIDC com denylist e para o strangler.

## 4. Dados, fila e cache

### 4.1 PostgreSQL

| Uso | Como |
|---|---|
| Legado | Permanece na VM atual até o desligamento. Na Fase 0 entram PgBouncer e réplica de leitura para relatório. Patroni continua se já for o HA da infra. Backup pgBackRest para o bucket `backups` |
| Serviços novos | **PostgreSQL 17 com CloudNativePG**, um cluster por serviço crítico (`svc-frequencia`, `svc-notas`, `svc-matricula`) e um compartilhado para `svc-cadastro`, `svc-avaliacao`, `svc-documentos`, `svc-validacao`, Keycloak e Unleash, com database e role isolados (Harbor e GitLab usam o PostgreSQL do cluster `gestao`) |

Cada cluster CloudNativePG tem **1 primário + 2 réplicas** no sítio A, uma delas **síncrona** (RPO 0 na falha de nó), failover automático em segundos, **Pooler PgBouncer** em modo transação na frente, backup contínuo (base + WAL) no RGW pelo plugin Barman Cloud e uma **réplica de cluster assíncrona no sítio B** para DR. Alvo herdado do brief, a confirmar no ensaio: **~3.000 conexões de aplicação para 150–300 físicas**. Sem réplica síncrona de pé, a escrita para; retomar em assíncrono é decisão de plantão, registrada. Janela de PITR: 14 a 30 dias **[Assunção]**.

Não há acesso cruzado de banco entre serviços. O legado não é lido por SQL a partir do Django; a convivência é por API e CDC ([06](06-integracao-legado-hybrid.md)).

### 4.2 RabbitMQ

RabbitMQ (MPL-2.0) pelo **Cluster Operator**, três nós, **somente quorum queues**. Topic exchange para evento de domínio, fila do Celery por serviço e por prioridade (documento com prazo legal na frente de relatório), DLQ e fila de espera da matrícula. O Debezium Server publica aqui durante a convivência com o legado.

### 4.3 Redis

**Redis Open Source 8** (última versão estável, sob a opção **AGPLv3** da tri-licença), imagem oficial, sem modificação, **Sentinel com três nós**, em duas instâncias separadas:

- **Redis da aplicação** (pool `dados`): sessão de backoffice, estrutura escolar, boletim já fechado, rate limit por escola, lock e chave de idempotência (TTL 24 h).
- **Redis da entrada** (pool `edge`): JWKS, denylist de sessão, lotação, coorte e contadores do APISIX. Nunca guarda token bruto (ADR-018).

Os clientes (django-redis, Celery, APISIX) falam o protocolo Redis sem mudança. Modo cluster só se a medição pedir.

## 5. Picos do calendário

Os picos são de calendário, não de surpresa: matrícula e início do ano (janeiro–fevereiro), lançamento de notas, fechamento de cada bimestre. Três mecanismos, usados juntos:

1. **Capacidade com folga medida.** O relatório de volumetria (desde a Fase 0; [12](12-observabilidade-migracao.md)) mostra CPU, memória, conexões e fila. O pool `app` tem folga para o pico medido mais 30%; se faltar, a compra de nós entra no planejamento antes da janela, não durante.
2. **Pré-escala por cron.** O KEDA sobe API e worker horas antes da janela, não depois do alerta. Exemplo ilustrativo:

```yaml
# Ilustrativo — pré-escala de notas antes do fechamento de bimestre.
# Frequência tem o mesmo mecanismo no horário de aula, com outro ScaledObject.
# O worker de cada serviço tem o seu, por profundidade de fila, e não escala a API.
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: svc-notas-web
spec:
  scaleTargetRef:
    name: svc-notas
  minReplicaCount: 4
  maxReplicaCount: 24
  triggers:
    - type: cron
      metadata:
        timezone: America/Sao_Paulo
        start: 0 6 * * 1-5
        end: 0 22 * * 1-5
        desiredReplicas: "12"
    - type: prometheus
      metadata:
        query: sum(rate(http_requests_total{job="svc-notas"}[1m]))
        threshold: "80"
```

3. **Ensaio k6** no cluster `nao-prod`, com dado anonimizado, antes de cada corte e de cada janela crítica, comparado ao baseline. Cenários mínimos: rampa até 40 mil sessões no APISIX, 1.500 escritas/s no diário e fila de documentos no volume de um fechamento.

Prioridade de agendamento: `svc-frequencia`, `svc-notas` e `svc-matricula` acima de `svc-relatorios`. Relatório espera; chamada e nota, não. Fila virtual de matrícula e geração assíncrona de documento estão em [10](10-nao-funcionais-performance-ha-seguranca.md).

## 6. Recuperação de desastre

Meta do brief para desastre de sítio: **RTO ≤ 4 h** e **RPO ≤ 5 min**. Falha de nó dentro do sítio é HA (réplica síncrona, três réplicas de cada componente, Ceph 3×) e não é DR.

| Camada | Sítio A → sítio B | RPO |
|---|---|---|
| PostgreSQL | Réplica de cluster CloudNativePG assíncrona (streaming), mais backup no RGW replicado | Segundos; ≤ 5 min no pior caso |
| Objeto (documentos, backups) | Replicação multisite do Ceph RGW | Minutos |
| Configuração e workloads | Mesmo repositório GitOps; Argo CD aplica no cluster `dr` | 0 (Git) |
| Segredos | Vault do sítio B (réplica por snapshot Raft agendado ou cluster próprio com os mesmos segredos sincronizados pelo Terraform) | ≤ 1 h para segredo estático; dinâmicos são reemitidos |
| Keycloak | Banco no cluster compartilhado, replicado como os demais | Igual ao PostgreSQL |

**Corte para o sítio B** (runbook ensaiado, decisão humana): promover as réplicas CloudNativePG, escalar os Deployments do cluster `dr` para o perfil de produção, trocar o anúncio BGP ou o DNS de entrada para o APISIX do sítio B (o ExternalDNS do `dr` fica com a zona pública desligada, em `--dry-run`, e o runbook o liga ao mesmo tempo em que desliga o do `prod`, para os dois nunca disputarem o mesmo nome; TTL de 60 s faz o corte propagar em minutos). O cluster `dr` roda com réplicas reduzidas no dia a dia, para custo de hardware menor; a capacidade de pico no sítio B é decisão de governança (operar degradado no desastre é aceitável fora de janela crítica). **Ensaio de DR pelo menos uma vez por semestre, fora de janela crítica.**

**Sem sítio B** (A12 falsa): backup no RGW do sítio A, mais **cópia imutável periódica para outro prédio** (um segundo cluster Ceph pequeno ou servidor com storage S3-compatível open source), e RTO de dias, aceito por escrito pela governança. A proposta recomenda o sítio B.

## 7. GitOps, IaC e ambientes

| Ferramenta | Camada | Licença |
|---|---|---|
| Ansible | SO dos nós, discos, LUKS, VMs do legado | GPL-3.0 |
| RKE2 + Rancher | Ciclo de vida dos clusters | Apache-2.0 |
| Terraform | Rancher (clusters, projetos, RBAC), Keycloak (realms, clients), Vault (políticas, engines), Harbor (projetos), DNS | BSL 1.1 (uso interno gratuito); providers MPL-2.0 |
| Argo CD + Argo Rollouts | Workloads, canário e blue/green | Apache-2.0 |

Ambientes:

| Ambiente | Topologia | Dado |
|---|---|---|
| `dev` | Namespace no cluster `nao-prod`, ou k3s local do squad | Sintético. Zero dado de aluno |
| `homolog` | Namespace no cluster `nao-prod`, com HA reduzida | Amostra anonimizada. Aqui roda o k6 |
| `prod` | Cluster `prod`, sítio A | Dado real |
| `dr` | Cluster `dr`, sítio B | Réplica do real |

Promoção por merge: `dev` → `homolog` → `prod`. Ninguém edita produção na mão. GitLab CE executa o pipeline: teste, Opengrep, gitleaks, build, Trivy, assinatura da imagem, push ao Harbor, commit do tag no repositório GitOps.

## 8. Deploy e congelamento

Canário com Argo Rollouts e roteamento no APISIX: **5% → 25% → 50% → 100%**, cada passo condicionado a um `AnalysisTemplate` lendo Prometheus (taxa de 5xx e latência p95 da rota). Falhou a análise, o rollout volta sozinho. Blue/green para o que não cabe em fatia de tráfego: upgrade do Keycloak, fluxo de assinatura de documento, mudança de contrato que já passou por expand/contract.

Migration de banco segue expand/contract. Rollback de aplicação em menos de 5 minutos é meta operacional; schema destrutivo não entra no mesmo release.

Upgrade de plataforma (RKE2, Rancher, Ceph, CloudNativePG, APISIX) segue a mesma disciplina: primeiro em `nao-prod`, depois `dr`, depois `prod`, nunca em janela crítica. O Rancher drena um nó por vez.

O congelamento de mudança segue o plano em [08-plano-migracao-strangler.md](08-plano-migracao-strangler.md): **janeiro–fevereiro** e **as duas últimas semanas de cada bimestre**. Dentro do congelamento cabem incidente, ajuste de capacidade e flag de rollback. Ficam de fora corte de rota, schema e upgrade de plataforma.

```mermaid
flowchart LR
  git[GitLab CE] --> ci[CI: teste, Opengrep, Trivy, assinatura]
  ci --> harbor[Harbor]
  ci --> gitops[Repositório GitOps]
  gitops --> argo[Argo CD]
  rancher[Rancher] -.->|clusters| argo
  argo --> homolog[nao-prod / homolog]
  homolog --> prod[prod]
  prod --> roll[Argo Rollouts + APISIX]
  prom[Prometheus] --> roll
```

## 9. O que esta infraestrutura resolve, e o limite

Ela acaba com escala em bloco, com a conexão direta e ilimitada no PostgreSQL, com deploy da aplicação inteira e com um único sítio sem plano de recuperação, sem pagar licença nem nuvem. Ela não multiplica o primário de frequência nem o de notas: 1.500 escritas/s no diário são problema de disco, pool, partição e fila ([10](10-nao-funcionais-performance-ha-seguranca.md)). E ela **transfere à SME a operação** do que seria serviço gerenciado: Kubernetes, Ceph, gateway e DR. Esse custo é de gente e de hardware, está no plano (2 pessoas de plataforma/SRE e o time de infra) e em [11-ganhos-e-estimativa-custos.md](11-ganhos-e-estimativa-custos.md).
