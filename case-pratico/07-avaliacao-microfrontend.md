# Avaliação de microfrontend

**Resumo.** Microfrontend foi avaliado como restrição do case (R4) e a decisão é não adotar. Com um squad de produto, 1–2 pessoas de frontend e escolas em máquina fraca e rede ruim, o custo de composição, de bundle e de governança pesa mais do que deploy independente de tela. O alvo é um SPA React modular por feature, com fronteira de import que deixa uma cisão futura possível. Durante a migração, o SPA React legado e o SPA React novo convivem por rota na borda (behaviors do CloudFront e rotas do API Gateway; APISIX na Fase 0): isso é strangler, não microfrontend em runtime. Os dois lados já são React, então Module Federation seria tecnicamente fácil, e mesmo assim não compensa. Diagramas oficiais: ver a [galeria de diagramas](../README.md#diagramas).

## Decisão

Não adotar microfrontend como arquitetura alvo nem como mecanismo de migração. O registro formal é o ADR-005 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md). O texto abaixo é a avaliação que sustenta esse ADR, para a banca ver o raciocínio e não só a conclusão.

O frontend alvo é um único **SPA React modular por feature** (TypeScript, Vite), com pastas por contexto (`src/features/matricula`, `src/features/diario` e as demais), lazy routes, code splitting do Vite, design system em `src/shared/ui` e regra de fronteira no ESLint. A troca do SPA legado é rota a rota, no mesmo calendário do strangler dos serviços Django ([08-plano-migracao-strangler.md](08-plano-migracao-strangler.md)). Estrutura, bibliotecas e hospedagem em S3 + CloudFront: [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md).

## O que foi examinado

Microfrontend é a composição da interface a partir de aplicações frontend independentes, cada uma com build, deploy e, em geral, runtime próprios. As variações não são equivalentes. Tratá-las como um produto só é o erro que faz a moda parecer obrigatória.

| Variação | Como compõe | O que custaria aqui |
|---|---|---|
| Module Federation | Runtime carrega remoto de outro build, compartilhando algumas dependências | Pipeline, versão de dependência compartilhada, falha de remoto, TTI pior na escola |
| import maps e single-spa | Shell carrega microapps como módulos ES | Shell permanente, roteamento duplo, mesmo problema de runtime na ponta |
| Web Components | Custom element como contrato de UI | Bom para um widget; ruim como arquitetura da área logada inteira (roteamento, auth, formulário) |
| iframes | Isolamento forte de página | Pior desempenho, foco, acessibilidade e altura de tela. Inaceitável no diário, que é formulário denso |
| Composição no servidor | Edge inclui fragmentos HTML de apps diferentes | Mais um runtime de composição para um time pequeno; casa mal com rascunho offline |
| Split vertical por rota | Apps separados, navegação por link, sem composição em runtime | É o primo simples. Serve como mecanismo temporário de strangler. Como alvo, multiplica pipeline e recarrega a página entre áreas |

A matriz de pontuação compara três candidatos reais: o SPA React modular, Module Federation (o MFE “de verdade” mais citado) e o split vertical por rota (o único que chega perto de fazer sentido neste porte).

## Ganhos que o microfrontend promete, e se valem aqui

O contexto que julga o ganho é fixo: **[Assunção]** ~8–10 pessoas, sendo 1 squad de produto (~6–7, com 1–2 de frontend React) e 2 de plataforma/SRE/observabilidade; domínio coeso (a vida escolar do mesmo aluno); usuário em máquina fraca e rede instável na escola. O cronograma de cerca de 12 meses usa esse time e muda se o tamanho ou a senioridade mudarem.

| Ganho prometido | Aplica-se a esta SME? | Leitura |
|---|---|---|
| Deploy independente de cada pedaço de UI | Fraco | Um squad de produto convive com um artefato de frontend, canary e feature flag (Unleash). Deploy independente já existe onde dói: no serviço Django de cada contexto |
| Autonomia de times | Não | Não há squads de frontend com calendário de release em conflito. Há 1–2 pessoas de frontend no mesmo squad, em cima do mesmo domínio |
| Isolamento de falha | Parcial, e no lugar errado | Um bug de lançamento de nota não pode derrubar a chamada: isso o backend já separa (`svc-notas` e `svc-frequencia` são microsserviços diferentes). Na UI, error boundary por rota cobre o caso. Isolar runtime JS não protege o prazo legal |
| Tecnologias heterogêneas | Não | Legado e novo são React. A borda (behavior do CloudFront / rota do API Gateway) troca o SPA inteiro por rota. Não há segundo framework para acomodar na mesma página |
| Migração incremental | Já atendido de outro jeito | O strangler pede troca por rota, com volta por flag. MFE acrescentaria uma camada de composição em cima de um problema que a borda (CloudFront + API Gateway) já corta |

Nenhum ganho clássico é zero. Deploy independente de UI seria agradável. Ele não paga a conta no porte atual. O isolamento que a rede precisa é o do write path e o da fila de documento, desenhados em [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md), não um bundle JS separado para o boletim.

## Riscos e custos neste contexto

| Risco | Efeito na rede | Severidade aqui |
|---|---|---|
| Build e CI/CD compostos | Mais pipelines do que pessoas para cuidar. O time de plataforma é de duas pessoas | Alta |
| Versão de dependência compartilhada | Shell e remoto divergem; defeito intermitente “só na escola X”, que atualizou um remoto | Alta |
| Runtime e bundle duplicados | Mesmo compartilhando o React, shell e remoto esperam um ao outro e repetem o que um SPA modular manda uma vez, em chunk. Máquina fraca baixa de novo | Alta, pelo perfil da ponta |
| Latência de composição e TTI | A página espera shell e remoto. Rede ruim da escola transforma isso em tela em branco | Alta |
| Design system e UX inconsistentes | Documento oficial e diário com cara de sistemas diferentes. A família perde confiança na validação | Média a alta |
| Estado e autenticação compartilhados | Sessão Keycloak, turma selecionada, rascunho offline: tudo vira protocolo entre apps | Alta |
| Observabilidade e debug distribuídos | Erro de frontend espalhado em builds diferentes, no mesmo sintoma “não salva a nota” | Média |
| Teste de ponta a ponta mais caro | A matriz de versões de remotos explode. k6 não substitui esse E2E de UI | Média |
| Governança | Decisão de remoto sem dono. O SPA legado seria absorvido pelo shell e permaneceria depois da Fase 5 | Alta |

O perfil da ponta muda o peso. Num escritório com notebook novo e rede boa, bundle duplicado é incômodo. Num laboratório de informática da rede, ou no 4G do professor, é o produto falhar no dia do bimestre. A restrição de performance do frontend não é estética: é a mesma população do P6 do diagnóstico.

## Matriz de pontuação

Notas de 1 a 5. Cinco significa que o candidato atende bem **este** contexto. O peso soma 100. A nota final é a soma (nota × peso) dividida por 100, ainda na escala de 1 a 5.

Pesos escolhidos a partir do que o case torna caro: ponta fraca, time pequeno, migração sem big bang, UX de documento oficial. Autonomia de deploy de frontend pesa 10, não 30, porque o frontend cabe em 1–2 pessoas de um squad de produto. Se esse peso estivesse em 30, a pergunta seria outra rede.

| Critério | Peso | SPA React modular | MFE Module Federation | Split vertical por rota |
|---|---:|---:|---:|---:|
| Desempenho em máquina fraca e rede ruim | 20 | 4 | 2 | 4 |
| Custo operacional para time de ~8–10 pessoas | 18 | 5 | 1 | 3 |
| Consistência de UX e design system | 12 | 5 | 2 | 3 |
| Aderência à migração por rota | 12 | 4 | 3 | 5 |
| Autonomia de deploy de frontend | 10 | 2 | 5 | 4 |
| Isolamento de falha na UI | 8 | 3 | 4 | 4 |
| Observabilidade e diagnóstico | 8 | 5 | 2 | 3 |
| Governança de dependência | 7 | 5 | 1 | 3 |
| Custo de teste de ponta a ponta | 5 | 4 | 2 | 3 |
| **Nota final (1 a 5)** | **100** | **4,17** | **2,33** | **3,62** |

Conta, para auditoria:

- SPA React modular: (4×20) + (5×18) + (5×12) + (4×12) + (2×10) + (3×8) + (5×8) + (5×7) + (4×5) = 417 → 4,17.
- Module Federation: (2×20) + (1×18) + (2×12) + (3×12) + (5×10) + (4×8) + (2×8) + (1×7) + (2×5) = 233 → 2,33.
- Split vertical: (4×20) + (3×18) + (3×12) + (5×12) + (4×10) + (4×8) + (3×8) + (3×7) + (3×5) = 362 → 3,62.

O SPA React modular vence. O split vertical fica em segundo e é honesto como segundo: ele é exatamente o mecanismo de convivência com o SPA legado, e perde no alvo porque recarrega a página entre áreas, multiplica pipeline e deixa o design system divergir. Module Federation ganha só em autonomia de deploy e perde onde a SME é frágil: ponta, operação e governança.

Sensibilidade: o critério em que o modular tira nota 2 é autonomia de deploy. Dobrar o peso desse critério de 10 para 20 (total 110) leva o modular a 3,97 e o split vertical a 3,65. O vencedor não muda. Para empatar com o split vertical, o peso da autonomia teria de ir a 37,5 num total de 127,5, cerca de 30% da decisão. Isso corresponde a vários squads de frontend, que é gatilho de reavaliação, não o time de hoje.

Notas que merecem defesa curta, para não parecerem gosto:

- Modular tira 4 no desempenho, não 5, porque o runtime do React permanece no caminho crítico da escola. Code splitting por rota, orçamento de bundle no CI e cache longo no CloudFront são a mitigação.
- Modular tira 4 na migração, não 5, porque o artefato novo é um só. A convivência com o SPA legado mora na borda, não dentro do Vite.
- Modular tira 3 no isolamento: error boundary por rota, sem processo separado. Suficiente para UI; o isolamento forte está no serviço.
- Module Federation tira 3 na migração. Com o legado também em React, federar seria tecnicamente fácil, e a nota não sobe por isso: o strangler troca a página inteira na borda. Facilidade de compartilhar dependência não é motivo para compor em runtime.
- Split vertical tira 5 na migração porque cada área é um link. Tira 4 no desempenho porque o bundle de cada app é pequeno, com reload completo ao trocar de área.

## A convivência dos dois SPAs React não é microfrontend

Durante a migração os dois frontends existem. Os dois são React. O mecanismo:

| Aspecto | Como é | Como não é |
|---|---|---|
| Roteamento | Behavior do CloudFront manda o caminho novo para o estático React no S3 e o caminho antigo para o SPA legado (na Fase 0, o APISIX faz o mesmo) | Não há shell carregando remoto |
| Navegação | Link, carga de página inteira, um bundle ou o outro | Não há Module Federation nem single-spa |
| Identidade | Mesmo domínio, mesmo realm Keycloak, um login só | Não há ponte de token entre runtimes na mesma página |
| Cara | Mesmo cabeçalho visual. Componente do legado pode ser extraído para `src/shared/ui` no repositório novo | Não há design system injetado em runtime de um app no outro |
| Duração | Temporário, até a Fase 5 remover o SPA legado | Não é arquitetura alvo |
| Volta | Flag e rota na borda | Não é “desligar um remoto” |

Chamar isso de microfrontend inflaria o vocabulário e empurraria a equipe a introduzir composição em runtime “já que os dois existem”. Os dois existem **em momentos diferentes da navegação**, não na mesma página. Quando a última rota sair do SPA legado, o behavior some. Não fica um shell para manter.

O corte de API pode preceder a troca da tela: a rota do SPA legado passa a falar `/v1` até a tela nova entrar. Isso acopla a migração de UI à rota de negócio, e desacopla o dia do deploy. Detalhe da fachada strangler: [06-integracao-legado-hybrid.md](06-integracao-legado-hybrid.md).

## Module Federation seria fácil, e mesmo assim não compensa

Legado e novo em React tiram o argumento de “dois frameworks na mesma página”. O `shared` do React poderia ser um só, e um componente do legado caberia num remoto sem reescrever o modelo de UI. O custo que resta é o que o porte não paga.

Cada feature remota pede pipeline, versão de dependência alinhada, tratamento de remoto fora do ar e um shell permanente. O rascunho offline, a turma selecionada e a sessão OIDC viram protocolo entre apps. Na rede da escola, a página espera o shell e o remoto antes de mostrar o diário. O time tem 1–2 pessoas de frontend, não um squad por contexto. O deploy independente que importa já está no serviço Django. A borda já corta a migração por rota, com página inteira, sem composição. Federar porque é tecnicamente fácil seria pagar a operação de microfrontend para um ganho que o organograma não tem.

## Portas abertas, e quando reabrir a decisão

Recusar MFE agora sem fronteira interna só adia um monolito frontend. O SPA nasce modular de verdade:

- Pastas por área de tela (`src/features/diario`, `src/features/matricula`, `src/features/validacao` e as demais). A feature `diario` chama `svc-frequencia` e `svc-notas`; a feature `validacao` chama só `svc-validacao`. A fronteira de import é da UI. A fronteira de deploy é a do microsserviço.
- Design system em `src/shared/ui`, versionado com o app, com componentes evoluídos do React legado. Amanhã pode virar pacote de workspace sem mudar o visual.
- Lint de fronteira de import no CI: feature não importa interno de outra feature. O compartilhado é design system, auth e cliente HTTP.
- Sem store global mutável entre contextos. Auth e tokens visuais são o kernel. Turma selecionada não vaza por variável global de diário para matrícula.
- Code splitting por rota desde o primeiro dia, com orçamento de bundle no CI, para o custo de bundle já nascer no formato que um split futuro precisaria.

Gatilhos objetivos para reavaliar, todos eles, não um sentimento de “o mercado usa”:

1. **Mais de 3 squads de frontend** com deploy independente bloqueado pelo app único, quando o canary e o Unleash não absorvem o conflito de release.
2. **Acima de ~150 mil linhas** de frontend, com o modular virando o mesmo tipo de bloqueio que o monolito .NET é hoje.
3. **Necessidade real de tecnologias heterogêneas** na mesma sessão do usuário, que split por rota na borda não resolva.

Enquanto nenhum gatilho disparar, reabrir MFE é ADR novo, com a matriz refeita. Não é experimentação lateral em produção.

## Por que React

A restrição R3 fixa Django no servidor. O frontend é escolha da proposta, e a escolha é permanecer em React: React, TypeScript e Vite, num SPA modular por feature, servido por S3 + CloudFront.

O legado já é React. A troca de tela acompanha o strangler no mesmo framework: o time reaproveita conhecimento e componente, o mercado de contratação e o ecossistema são os maiores, e a convivência é rota a rota sem obrigar ninguém a manter duas tecnologias de UI. O behavior do CloudFront decide qual SPA atende cada caminho. Um componente do legado pode ir para `src/shared/ui` como código do app novo, sem ponte de runtime.

O risco que se aceita é o bundle: o runtime vai para a escola, em máquina fraca e rede ruim. A mitigação é code splitting por rota, orçamento de bundle no CI e cache longo no CloudFront. O outro risco é o SPA modular virar monolito de pasta. A mitigação é a regra de ESLint no CI, não uma convenção de boa vontade.

SvelteKit foi examinado pelo bundle menor e descartado: trocar de framework no meio do strangler custaria a segunda tecnologia de UI, o componente do legado e mercado de contratação, para um ganho de runtime que o code splitting já persegue. Angular e Next.js com SSR foram descartados pelo peso e por um farm Node que a área logada não pede. O registro curto é o ADR-004 em [09-trade-offs-e-adrs.md](09-trade-offs-e-adrs.md).

## ADR — Não adotar microfrontend

**Status.** Aceito. Espelha o ADR-005; se os dois divergirem, vale o ADR-005 no documento 09 e este texto deve ser alinhado.

### Contexto

A rede precisa trocar o SPA React do monolito sem big bang, com um squad de produto (1–2 pessoas de frontend), domínio único (a vida escolar) e usuário em máquina fraca. O case exige avaliar ganho e risco de microfrontend. Há pressão de mercado para tratar qualquer convivência de dois frontends como MFE, ainda quando os dois são o mesmo framework.

### Decisão

Não adotar microfrontend. Construir um SPA React modular por feature, com design system interno, code splitting por rota, orçamento de bundle no CI e lint de fronteira. Convivência com o SPA legado apenas por rota na borda (CloudFront na visão alvo; APISIX na Fase 0), temporária, até a Fase 5. Reavaliar somente se um gatilho objetivo disparar: mais de 3 squads de frontend com deploy independente bloqueado, frontend acima de ~150 mil linhas, ou tecnologia heterogênea que a borda não isole.

### Consequências

Positivas:

- Um pipeline de frontend, um runtime na página, TTI tratável na escola com chunk por rota.
- Design system em uma versão, com componente que pode nascer do legado.
- O time gasta calendário em matrícula, diário e documento, não em shell e remoto.
- A migração incremental continua possível, porque o strangler é na borda e no mesmo framework.

Negativas, aceitas:

- Release de frontend é acoplada. Canary do app e flag por rota reduzem o raio, e não dão o isolamento de vários times. Esse isolamento não foi pedido pelo porte atual.
- Uma cisão futura de squads será um projeto de empacotamento. As fronteiras de pasta e de import existem para esse projeto não reescrever o domínio.
- Durante a convivência há dois deploys de SPA e esforço no cabeçalho visual. É temporário, até a Fase 5, e menor do que manter um shell de MFE para sempre.
- O bundle do React é maior do que o de um framework sem runtime. A mitigação é code splitting, orçamento no CI e cache no CloudFront. O resíduo se mede em Web Vitals e não justifica composição em runtime.

## O que fica de fora desta avaliação

Comparar bundlers em detalhe e desenhar o token visual. Formulário, cliente HTTP, teste e hospedagem estão cravados em [04-arquitetura-aplicacao.md](04-arquitetura-aplicacao.md). A fronteira arquitetural está fechada: um SPA React modular por feature, sem composição de microfrontend em runtime.
