# Registro de decisões (ADR curto)

Formato: data · ID · status. Contexto, decisão e consequências. Decisões só entram aqui após resposta explícita do Luiz (`APROVO`, `REJEITO`, `AJUSTE`).

---

## 2026-11-06 · P-05 · Aprovada (via PE-0a) · Coleta antecipada desde o dia 1

**Contexto.** O AISStream não oferece histórico nem replay ("events are not durably replayed", documentação). O tempo de coleta é o gargalo do TCC (~4 semanas até 05/12/2026).
**Decisão.** O primeiro artefato da Fase 0 é um coletor mínimo que grava o payload bruto, append-only, particionado por data/hora, com checksum. O teste de cobertura (G0) é calculado sobre esse mesmo bruto.
**Consequências.** As horas do teste de cobertura já viram dataset. Se o formato de armazenamento mudar, o bruto continua reprocessável porque guarda o frame original.

## 2026-11-06 · P-06 · Aprovada (via PE-0a) · uv para ambiente e lockfile

**Contexto.** Reprodutibilidade exige dependências travadas.
**Decisão.** `uv` (pyproject + `uv.lock`); `pytest` e `ruff` como ferramentas de desenvolvimento.
**Alternativas descartadas.** poetry (mais lento), pip-tools (mais manual).
**Consequências.** `uv sync --frozen` reproduz o ambiente, inclusive no Docker. Reversível migrando o `pyproject.toml`.

## 2026-11-06 · P-09 · Aprovada com AJUSTE (P-11) · Coletar amplo, modelar poucos portos

**Contexto.** O custo que cresce por porto é o rótulo (geofences validadas, máquina de estados, testes), não a coleta.
**Decisão.** A coleta assina a costa brasileira inteira (bbox única, aproximada). A modelagem fica restrita aos portos-alvo (ver P-11).
**Consequências.** Há portos reserva caso algum falhe no G0; mais disco (não estimado). Base para a Release 2.

## 2026-11-06 · P-11 · Aprovada · Portos-alvo: Santos, Paranaguá e Itajaí

**Contexto.** O Luiz decidiu trabalhar com os "3 maiores portos". Como o critério de tamanho não foi verificado contra o ranking da ANTAQ, o Luiz escolheu explicitamente o trio.
**Decisão.** Modelagem em Santos, Paranaguá e Itajaí. A restrição vale só para a modelagem; a coleta segue nacional (P-09). Rio de Janeiro e Suape saem dos alvos.
**Consequências.** Escopo de rótulo menor e mais profundo. As bboxes em `config/collect.yaml` são grosseiras e **não validadas**; validação visual com o Luiz antes da Fase 2.

## 2026-11-06 · P-10 · Aprovada · Docker e Compose desde a Fase 0

**Contexto.** A coleta precisa ficar de pé 24/7 e religar sozinha; a Fase 4 exige demo com um comando.
**Decisão.** O coletor roda em container (`restart: unless-stopped`, usuário não-root, chave só via `env_file` em tempo de execução, limite de memória, healthcheck por heartbeat).
**Alternativa descartada.** Serviço `systemd` no WSL (funcionaria, mas não serve à demo).
**Consequências.** O coletor depende do Docker Desktop estar em execução ("Start Docker Desktop when you sign in" precisa estar ativo). Reversível: o coletor roda fora do container com `uv run`.

## 2026-11-06 · P-12 · Aprovada · Coleta contínua em Lightsail (conta AWS exclusiva do TCC)

**Contexto.** Coletar no notebook arrisca lacunas (suspensão, reinícios, quedas de energia e rede). O Luiz criou uma conta AWS exclusiva para o TCC (nova experiência de cadastro, plano gratuito, US$ 100 em créditos, válido até 06/05/2027) e uma instância Lightsail.
**Decisão.** O coletor roda em Lightsail: Ubuntu 24.04, 1 GB de RAM, 2 vCPUs, 40 GB SSD, região us-east-2 (atribuída automaticamente ao projeto, sem opção de São Paulo). Firewall só com SSH/22; acesso apenas por chave; Docker do repositório do Ubuntu; atualizações automáticas. A coleta começa direto no servidor (opção A), sem coleta paralela no notebook.
**Alternativas descartadas.** EC2 com SSM (mais complexa), Hetzner (sem ganho de portfólio), notebook (risco de lacunas), Oracle Free (risco de a instância ser recuperada).
**Consequências.** O custo é coberto pelos créditos (preço do plano não verificado). O disco de 40 GB pode ser insuficiente para a costa inteira, e o volume precisa ser medido. Se a conta não migrar para o plano pago até 06/05/2027, ela é apagada 90 dias depois (risco para a Release 2). Reversível: copiar os dados e apagar a instância e o IP estático.

## 2026-11-07 · P-14 · Aprovada · Portos-alvo pós-G0: Santos e Rio de Janeiro (substitui P-11)

**Contexto.** Gate G0 com 19 h de coleta (07/11, 00:01–18:59 UTC), medido sobre a coleta nacional (P-09) com bboxes aproximadas:

| Região | MMSI | Carga/tanque | Intervalo mediano | G0 |
|---|---|---|---|---|
| Santos | 143 | 106 | 9,0 min | PASS/PASS |
| Rio de Janeiro (Guanabara + entrada) | 157 | 51 | 9,0 min | PASS/PASS |
| Itajaí | 11 | 7 | 9,0 min | FAIL/PASS |
| Paranaguá | 0 | 0 | n/a | FAIL/FAIL |
| Vitória/Vila Velha + Tubarão/Praia Mole | 5 | 3 | 12,0 min | FAIL/FAIL |
| Itaguaí/Sepetiba (referência) | 0 | 0 | n/a | FAIL/FAIL |

**Decisão.** Os portos-alvo da modelagem passam a ser **Santos e Rio de Janeiro**. Saem Paranaguá e Itajaí. O Espírito Santo foi avaliado a pedido do Luiz e descartado pela cobertura. A coleta continua nacional, e o coletor não foi reiniciado.
**Alternativas descartadas.** Manter Itajaí como porto de baixa cobertura (poucas atracações para treinar); Espírito Santo (sem cobertura); Plano B de outra região ou domínio (desnecessário, porque 2 portos passaram).
**Consequências.** A comparação por porto fica mais estreita, mas os perfis são distintos (Santos: porto público de contêiner e granel; Rio: baía urbana com mais embarcações de apoio). A bbox do Rio é aproximada e precisa de validação visual antes da Fase 2. A cobertura gratuita do AISStream no Brasil se concentra no Sudeste, o que é um achado em si.

## 2026-11-07 · P-13 · Aprovada · Documentação da jornada do projeto

**Contexto.** O Luiz quer estudar o projeto depois e gerar uma apresentação profissional para a banca, destacando decisões, dificuldades, gargalos e restrições.
**Decisão.** Criar `docs/JORNADA.md` (diário cronológico por sessão, com a etiqueta [BANCA] e só fatos verificados) e `docs/ESTADO.md` (foto atual, para retomar o trabalho). `docs/DECISOES.md` continua sendo o registro formal.
**Consequências.** Cerca de 15 minutos por sessão para manter. A apresentação da banca será gerada a partir dessa base, na Fase 5.

## 2026-11-06 · Desvio do PE-0a · Aprovado · Dependência `pyyaml`

**Contexto.** `config/collect.yaml` exige um parser YAML, não previsto no PE-0a.
**Decisão.** Adicionar `pyyaml` (escolha do Luiz entre pyyaml e TOML).
**Consequências.** Uma dependência a mais, pequena e madura.

## 2026-11-07 · P-15 · Aprovada (PE-1) · pre-commit com gitleaks e ruff

**Contexto.** O repositório vai para o GitHub, e a chave do AISStream existe no `.env` local. Um vazamento é um incidente.
**Decisão.** Adotar `pre-commit` (dependência de dev, 4.7.0) com:
- gitleaks v8.30.0;
- pre-commit-hooks v6.0.0 (arquivos grandes, chave privada, YAML/TOML, fim de linha);
- ruff local via `uv run`, para usar a mesma versão do `uv.lock`.

O histórico inteiro (3 commits) foi varrido antes do primeiro push: nenhum vazamento.
**Alternativa descartada.** detect-secrets (mais falsos positivos e exige arquivo de baseline).
**Consequências.** O primeiro commit numa máquina nova baixa o gitleaks (pre-commit compila com Go). A varredura da pasta acusa o `.env`, como esperado, porque ele contém a chave e é ignorado pelo Git. Reversível: apagar `.pre-commit-config.yaml` e remover a dependência.

## 2026-11-07 · P-16 · Aprovada (PE-1) · CI no GitHub Actions

**Decisão.** O workflow `ci` roda a cada push e PR, em três jobs:
- pre-commit em todos os arquivos + pytest;
- gitleaks sobre o histórico completo (`gitleaks-action@v2`);
- `docker build` da imagem do coletor.

**Alternativa descartada.** Sem CI (perde a evidência automática de qualidade para a banca).
**Consequências.** Os minutos de CI de repositório privado são limitados no plano gratuito (*cota não verificada*). **Ajuste aprovado em 08/11:** a `gitleaks-action@v2` falhou no primeiro push da branch (tentou varrer a partir do pai do commit raiz, que não existe, e varreu 0 bytes). Ela foi trocada pela imagem oficial `ghcr.io/gitleaks/gitleaks:v8.30.0`, a mesma versão do hook local, que sempre varre o histórico inteiro. Desde a execução 42430671392 o CI está verde.

## 2026-11-07 · P-17 · Aprovada (PE-1) · Repositório privado, licença MIT e dados brutos fora do Git

**Contexto.** O AISStream não publica termos de uso (ver `docs/LICENCAS.md`).
**Decisão.**
- Repositório GitHub **privado** até a defesa, com o Aliclei como colaborador. A abertura ao público é decisão posterior.
- Código sob **MIT**.
- Dados AIS brutos **nunca** no Git nem publicados; só código e agregados.
- `main` só recebe merge quando o Luiz pedir.

**Consequências.** A banca verá o código por convite ou depois da publicação.

## 2026-11-08 · P-18 · Aprovada · Desenho do modelo: espera de cada navio na chegada ao fundeio (substitui P-01)

**Contexto.** A P-01 (rótulo de espera derivado do AIS) não definia o momento da previsão, a saída, os baselines nem o critério de sucesso. Revisão feita em 07/11 com o deck do TCC e a página oficial do MBA.
**Decisão.** A especificação completa está em [`MODELO.md`](MODELO.md). Em resumo:
- **alvo:** espera fundeio → atracação, derivada do AIS, prevista quando o fundeio é confirmado;
- **saída:** P10/P50/P90 em horas;
- **personas:** principal = planejador (previsão); secundária = agente marítimo (anomalias);
- **baselines:** B0 histórico e B1 de fila;
- **avaliação:** walk-forward semanal; campeão = menor MAE do P50 com cobertura do P90 ≥ 85%;
- **monitoramento:** 4 camadas, incluindo o desempenho real com rótulo atrasado;
- **retreino:** semanal ou por gatilho;
- **anomalias:** z-score robusto, com Isolation Forest como comparação;
- **gate G1** em 14/11, com Plano B (fila em t+12 h).

**Alternativas descartadas.** Fila em t+h como alvo principal (vira o Plano B); rótulo da ANTAQ (atraso de semanas ou meses); reprevisão a cada hora; modelos de sobrevivência (extensão).
**Consequências.** Define as semanas 2 a 4. A stack (tracking, serving, orquestração) e a RAM do servidor ficam para propostas próprias. Os limiares são heurísticos até o G1. Reversível por nova proposta; o Plano B é a saída prevista.

## 2026-11-08 · PE-2 · Aprovado · Semana 2: camada tratada, polígonos, episódios e G1

**Decisão.** Branch `feat/phase2-episodes`. A semana tem 7 passos:
1. cópia só de leitura dos dados do servidor;
2. camada tratada em Parquet;
3. polígonos candidatos tirados dos dados;
4. validação dos polígonos pelo Luiz;
5. extrator de esperas;
6. relatório do G1;
7. execução do G1 em 14/11.

**Consequências.** A correção da medição de lacunas do coletor fica fora do PE-2, porque o deploy exige reiniciar o coletor, o que precisa de confirmação separada.

## 2026-11-08 · P-19 · Aprovada · polars e shapely na camada de dados

**Contexto.** A camada tratada precisa caber no servidor de 1 GB, e o geofencing precisa de teste ponto-em-polígono confiável.
**Decisão.** `polars` para tabelas e Parquet; `shapely` para polígonos. As licenças (MIT, BSD-3) estão em `LICENCAS.md`.
**Alternativas descartadas.** pandas (mais memória); DuckDB (mais uma linguagem, SQL); ray-casting escrito à mão.
**Consequências.** Medido: a normalização de 1,7 dia leva cerca de 5 s, com 127 MB de pico. Reversível com `uv remove` e reescrita do `normalize.py`.

## 2026-11-08 · PE-2 passo 4 · Aprovado · Polígonos de fundeio e cais congelados

**Contexto.** Os polígonos candidatos foram gerados a partir de onde navios de carga e tanque realmente param, usando 07/11 00:01 a 08/11 17:59 UTC de dados. Eles foram mostrados ao Luiz num mapa com as posições reais.
**Decisão.** Os polígonos foram congelados em `config/geofences.yaml`:
- Santos: 2 de fundeio e 7 de cais;
- Rio: 1 de fundeio e 8 de cais.

**Consequências.** Esses polígonos definem os rótulos. Qualquer mudança neles exige nova proposta, e os rótulos precisam ser recalculados.

## 2026-11-08 · P-20 · Aprovada · Espera só conta com a chegada ao fundeio observada

**Contexto.**
- Na rodada preliminar do G1, a recepção de AIS no fundeio de Santos se mostrou fraca: intervalo mediano de 18 min e 37 silêncios acima de 6 h, contra 7 min nos cais.
- Por isso, muitos navios aparecem já fundeados, e o início real da espera fica desconhecido.

**Decisão.** Um episódio só vira rótulo útil se `arrival_observed` for verdadeiro: o ponto anterior ao fundeio está em movimento ou fora do fundeio, e no máximo 6 h antes. Os demais episódios continuam no relatório, contados à parte.
**Alternativa descartada.** Usar o primeiro ponto ouvido como início do fundeio. Daria mais rótulos, mas subestimaria a espera sem aviso, e esse é o erro mais caro para o planejador.
**Consequências.** Menos rótulos, principalmente em Santos. O teto preliminar por chegadas ficou em 144, abaixo dos 150 da tabela do G1. Reversível com uma linha em `scripts/g1_report.py`.

## 2026-11-10 · P-21 · Aprovada (opção A) · Commits sem coautoria do Claude

**Contexto.** A linha `Co-Authored-By` fazia o GitHub mostrar o avatar do Claude como coautor dos commits.
**Decisão.** A partir de 10/11, commits e PRs saem sem a linha de coautoria e sem linha de atribuição à IA (regra no `CLAUDE.md`). O histórico já publicado não é reescrito.
**Alternativa descartada (por ora).** Opção B: reescrever o histórico e fazer `push --force`. Ela contraria a regra de nunca usar force push e mudaria todos os hashes. Pode ser reavaliada enquanto ninguém mais tiver clonado o repositório.
**Consequências.** O ícone sai dos commits novos e da página inicial, mas continua nos 18 commits anteriores. O uso de IA continua registrado no `JORNADA.md`, e a declaração no texto do TCC segue as regras do MBA.

## 2026-11-14 · Gate G1 · Executado · Santos abaixo do limiar: Plano B acionado

**Contexto.** O G1 foi rodado em 14/11 com 7,7 dias de dados, usando os polígonos congelados e a regra da P-20.
**Resultado.**
- Esperas completas úteis: Santos 2 e Rio 28.
- Projeção até 28/11: Santos 5 (limiar de 100) e Rio 76 (limiar de 50).
- Causa: recepção fraca de AIS no fundeio de Santos, com 80 de 97 episódios tendo silêncio acima de 6 h.
- Pela tabela da P-18, Santos abaixo de 100 aciona o Plano B.

**Consequências.** A decisão formal do alvo foi registrada só em 06/12 (P-22). Reprocessado em 06/12 com 29,1 dias: Santos 15 e Rio 122 esperas úteis.

## 2026-12-06 · PE-3 · Aprovado · Reta final até 12/12

**Contexto.** A organização adiou a entrega de 05/12 para 12/12. Entre 14/11 e 05/12 não houve trabalho no código; o coletor seguiu no ar, com 30 dias de dados.
**Decisão.** Branch `feat/phase3-plan-b`. O plano diário está em `ESTADO.md`: alvo e baselines, modelo e tracking, API, monitoramento e retreino, anomalias e replay, texto e entrega.
**Consequências.** Se atrasar, sai primeiro o replay com drift, depois as anomalias. O deploy no servidor tem confirmação separada e não reinicia o coletor.

## 2026-12-06 · P-22 · Aprovada · Plano B como alvo principal

**Contexto.** O G1 acionou o Plano B pela regra da P-18.
**Decisão.**
- Alvo: número de navios de carga e tanque fundeados em t+12 h, por porto (Santos e Rio), com previsão emitida a cada hora.
- Métrica: MAE em número de navios.
- Baselines: persistência e sazonal.
- Campeão: o modelo só entra se vencer os dois baselines no walk-forward.

**Alternativa descartada.** Manter a previsão de espera só no Rio: 28 rótulos úteis no G1, pouco para validar com rigor em 7 dias.
**Consequências.** A previsão de espera (P-18) vira trabalho futuro. Os mesmos polígonos e eventos servem aos dois alvos, e o rótulo continua atrasado (12 h).

## 2026-12-06 · P-23 · Aprovada · Stack mínima de ML para o servidor de 1 GB

**Decisão.**
- Modelo: scikit-learn (gradient boosting).
- Tracking e registro: MLflow local, em arquivo.
- Serving: FastAPI em container.
- Monitoramento: PSI e MAE próprios, com relatório em HTML.
- Orquestração: timers do sistema.

**Alternativas descartadas.** Airflow ou Prefect, Evidently e um servidor MLflow dedicado: exigem mais memória e mais tempo de configuração.
**Consequências.** Cada peça é substituível. Reversível com `uv remove`.

## 2026-12-06 · P-24 · Aprovada · Repositório público (emenda à P-17)

**Contexto.** O Luiz tornou o repositório público em 14/11 para o Aliclei acessar.
**Decisão.** O código fica público. O dado bruto continua fora do Git, e só código e agregados são publicados.
**Consequências.** gitleaks em todo o histórico (20 commits): sem vazamentos. Para o Aliclei fazer commits, ainda é preciso adicioná-lo como colaborador. Reversível nas configurações do GitHub, pelo Luiz.

## 2026-12-06 · P-25 · Aprovada · Memória de 24 h na contagem do fundeio

**Contexto.** Com memória de 6 h, a contagem de Santos caía de cerca de 22 para 6 navios todas as tardes. A causa é a recepção de AIS no fundeio, que cai de 25–30 para 5–10 mensagens por hora entre 10 e 17 UTC. É um ciclo da antena, não da fila.
**Decisão.** Um navio conta como fundeado se o último sinal, de até **24 h** atrás, o coloca parado dentro do fundeio (`QueueParams.max_age`).
**Evidência.** Média por hora em Santos: de 6,0 × 23,1 (com 6 h) para 26,9 × 29,3 (com 24 h). No Rio, de 20,0 para 20,3 navios, sem alteração relevante.
**Alternativas descartadas.** 12 h (o ciclo continua: 14,8 × 26,5); 48 h (mais risco de contar navios que já saíram sem serem vistos).
**Consequências.** A regra de qualidade do rótulo de espera (P-20, 6 h) não muda. Reversível em um parâmetro.

## 2026-12-06 · Treino 1 · Resultado · O modelo não venceu os baselines

**Resultado (walk-forward com 3 semanas, MAE em navios).**
- Rio: persistência 2,79; sazonal 3,82; gradient boosting 4,05.
- Santos: persistência 3,56; sazonal 3,67; gradient boosting 4,12.

**Consequência.** Pela regra da P-22, o campeão servido é a **persistência**. O modelo foi registrado no MLflow como `planb-queue-gbm` v1, sem o alias de campeão.

## 2026-12-06 · P-26 · Aprovada · Quatro modelos, previsão da variação e campeão por porto

**Contexto.** O professor sugeriu comparar outros modelos, como árvore de decisão. Uma análise prévia mostrou que prever a **variação** da fila em 12 h é melhor do que prever o nível, em todos os modelos.
**Decisão.**
- Candidatos: regressão linear (Ridge), árvore de decisão, random forest e gradient boosting, todos prevendo a variação. A previsão é a fila atual mais a variação prevista.
- Campeão **por porto**: o candidato com menor MAE que vença os dois baselines naquele porto. Se nenhum vencer, o melhor baseline é servido.

**Resultado (walk-forward com 3 semanas, MAE em navios).**

| Modelo | Rio | Santos |
|---|---|---|
| random forest | **2,63** | 3,62 |
| gradient boosting | 2,71 | 3,91 |
| árvore de decisão | 2,76 | 3,95 |
| persistência | 2,79 | 3,56 |
| regressão linear | 3,58 | **3,48** |
| sazonal | 3,82 | 3,67 |

- Campeões: **random forest no Rio** e **regressão linear em Santos**, registrados no MLflow com o alias `champion-<porto>`.

**Ressalva honesta.** As margens sobre a persistência são pequenas (0,08 a 0,16 navio) e o teste cobre só 3 semanas. Escolher o melhor entre vários candidatos pode favorecer um deles por acaso. O monitoramento e o ciclo campeão × desafiante vão confirmar ou derrubar a escolha.
**Alternativa descartada.** Um único modelo para os dois portos: nenhum candidato vence nos dois, e o resultado seria persistência em tudo.

## 2026-12-06 · Achado · Vazamento de informação corrigido pela checagem de paridade

**Contexto.** Antes de servir, as variáveis calculadas pelo job de previsão foram comparadas com as do treino na mesma hora. Santos divergiu: `arrivals_24h` deu 3 no treino e 2 no job.
**Causa.** O treino datava a chegada em "início + 30 min", mas com AIS esparso o fundeio só é confirmado no próximo sinal, às vezes horas depois. O treino via chegadas que ainda não eram conhecidas naquela hora.
**Correção.** Os episódios passam a registrar quando cada evento ficou conhecido (`anchor_known_at`, `berth_known_at`), e as variáveis usam esses horários. Um teste automatizado cobre o caso. Depois da correção, a paridade é exata nos dois portos.
**Efeito (walk-forward, MAE em navios).**
- Rio: random forest 2,63 → 2,67; persistência 2,79.
- Santos: regressão linear 3,48 → 3,51; persistência 3,56.
- Árvore de decisão no Rio: 2,76 → 3,09. Era o modelo que mais se beneficiava do vazamento.
- **Os campeões não mudam e vencem sem o vazamento.**

## 2026-12-06 · PE-3 dia 3 · Serving em lote horário

**Decisão.**
- **Job horário** (`serving/predict_job.py`): lê os últimos 9 dias de dado bruto, só na região dos portos, reconstrói as variáveis exatamente como no treino, prevê com o campeão de cada porto e grava o log de previsões (`data/predictions/log.jsonl`), que é a base do monitoramento com rótulo atrasado.
- **API FastAPI** (`serving/app.py`): só leitura, com `/health`, `/predictions/latest`, `/predictions` e `/champion`.
- **Containers:** imagem `mlops-tcc/app:dev` (826 MB, sem MLflow) separada da do coletor. API com limite de 192 MB (usa cerca de 39 MB). Job com limite de 700 MB (pico medido de cerca de 430 MB).
- **Acesso:** só pelo próprio servidor (`127.0.0.1:8000`), via túnel SSH. O firewall continua só com a porta 22.

**Alternativa descartada.** Inferência a cada requisição: reconstruir as variáveis custa cerca de 30 s e 430 MB, o que não cabe numa API em 1 GB. Previsão em lote é o padrão adequado para um horizonte de 12 h.

## 2026-12-06 · PE-3 dia 4 · Monitoramento com rótulo atrasado e retreino campeão × desafiante

**Decisão.**
- O job horário calcula as 4 camadas da P-18: qualidade do dado, drift das entradas, drift da previsão e desempenho real.
- O desempenho real junta cada previsão ao rótulo que chega 12 h depois e compara o campeão com os dois baselines nas mesmas horas.
- A saída fica em `data/monitoring` e nos endpoints `/monitoring` e `/monitoring/report`.
- Gatilhos de retreino:
  - campeão pior que o melhor baseline em 72 h (com pelo menos 24 rótulos);
  - drift acima do limiar calibrado;
  - modelo com mais de 7 dias.
- O retreino (`scripts/retrain.sh`) roda no notebook, onde fica o MLflow. Um **método novo** só substitui o servido se vencer a semana de teste mais recente, que o treino dele não viu. Manter o mesmo método é só uma atualização com mais dados.

**Limitação declarada.** O gatilho é automático, mas o retreino é disparado no notebook (o servidor de 1 GB não comporta o MLflow).

## 2026-12-06 · P-27 · Aprovada · Limiar de drift calibrado e métricas além do MAE

**Contexto.** Com o limiar clássico de PSI 0,25, o monitoramento acusava drift em quase tudo (PSI de 1 a 5). Medindo janelas de 48 h dentro do próprio treino, onde por construção não há drift, o PSI natural tem mediana de 1,4 a 4,5 e p95 de até 5,9. O 0,25 vem de amostras independentes; numa série horária, horas vizinhas são quase iguais.
**Decisão.**
1. **Drift:** o alerta dispara quando o PSI passa do **p95 das janelas sem drift do treino**, calculado por porto e variável no treino e salvo em `reference.json`. Janela de 48 h para as entradas e de 7 dias para a previsão.
2. **Métricas:** além do MAE, treino, MLflow e monitoramento reportam MASE (MAE dividido pelo MAE da persistência), RMSE, viés e % de erros acima de 5 navios. **O MAE continua sendo o critério de escolha** (P-22). O MASE é o número principal da apresentação.

**Evidência.**
- Campeões em walk-forward: Rio MASE 0,96 (random forest) e Santos MASE 0,99 (regressão linear).
- Em Santos, o campeão tem MAE menor, mas mais erros acima de 5 navios do que a persistência (27,4% contra 23,1%). É um trade-off declarado.
- **Primeiro alerta real:** só `arrivals_24h` passou do limiar calibrado nos dois portos (Rio 4,19 contra 2,57; Santos 5,24 contra 3,28). Foi conferido nos dados: as chegadas no Rio subiram ao máximo do período (11,8 por dia em 04/12, média de 7,7), e em Santos caíram ao mínimo (1,9 em 05/12, média de 6,8).

**Alternativas descartadas.** Manter 0,25 (alarme permanente); teste KS (também sensível à autocorrelação); escolher o campeão por RMSE (mudaria um critério já definido).

## 2026-12-06 · PE-3 dia 5 · Anomalias de fluxo (P-18, seção 10)

**Decisão.**
- **Método principal:** z-score robusto da fila de fundeados e das chegadas em 24 h, contra a mediana e o MAD dos 7 dias anteriores. Alerta quando |z| > 3.
- **Comparação:** Isolation Forest sobre o vetor horário (fundeados, atracados, chegadas, atracações), treinado nos 7 dias anteriores.
- O status entra no job horário, no relatório de monitoramento e no endpoint `/anomalies`.

**Avaliação com anomalias SINTÉTICAS injetadas nas séries reais** (5 sementes, 12 blocos de 3 a 6 h por porto: picos e quedas da fila, surtos de chegadas):

| Porto | Método | Eventos detectados | Precisão por hora | Alarmes falsos por dia |
|---|---|---|---|---|
| Rio | **z-score robusto** | **77%** | **65%** | 1,0 |
| Rio | Isolation Forest | 42% | 38% | 1,2 |
| Santos | **z-score robusto** | **78%** | **54%** | 1,5 |
| Santos | Isolation Forest | 37% | 27% | 1,2 |

**Ressalvas honestas.**
- Os "alarmes falsos" são contados nas horas sem injeção, que podem conter anomalias reais; o número é um limite superior.
- Cerca de 1 alarme por dia ainda é alto para um agente marítimo. Subir o limiar de 3 seria uma mudança de métrica e exige proposta.
- Resultados no MLflow, experimento `flow-anomalies`.

**Correção junto:** quando o campeão troca, a mesma hora pode ser prevista duas vezes. O monitoramento agora pontua só a primeira previsão de cada hora, que é a que um usuário veria.
**Ressalva honesta.** O p95 vem de só 21 janelas: é uma calibração grosseira.

## 2026-12-06 · P-28 · Aprovada · Deck v4: ajustes visuais, 3 slides novos e correções de consistência

**Contexto.** Revisão do deck de 06/12 pelo Luiz. Os slides 4, 9, 15, 16 e 24 ainda descreviam a previsão da espera de cada navio (P10/P50/P90), anterior ao Plano B (P-22).
**Decisão.**
- **Visual:** jornada do navio com os passos 2 a 4 em vermelho suave ("objeto do estudo") e a definição de espera num box centralizado; cards do problema com ícone e cor próprios; palavras-chave destacadas em cor e sublinhado.
- **Slides novos:** termos do porto em fotos reais (Wikimedia Commons, licenças livres, créditos no slide); case do Porto de Roterdã (Pronto, 2018), com a ressalva de que os 20% de redução média da espera são declarados pelo próprio porto; mosaico semanal dos polígonos congelados com 4 semanas de dados reais.
- **Consistência:** jornada, problema, impacto, visão e G1 alinhados ao Plano B; "ATÉ 05/12" corrigido para 12/12; a pendência do G1 marcada como decidida pela P-22.

**Evidência do mosaico** (navios de carga e tanque, 1 ponto por navio por hora, status AIS informado pela tripulação, com ruído): de 82% a 95% dos pontos "fundeado" caem no polígono de fundeio; nos cais, de 97% a 99% em Santos e de 75% a 84% no Rio. No Rio há atracações fora dos 8 trechos desenhados: revisar na v2, por proposta.
**Alternativas descartadas.** Ilustrações em vez de fotos (menos fiéis); case sem fonte verificada.
**Consequências.** Deck com 38 slides, salvo como "v4" em Downloads; a versão de 06/12 fica intacta. O dado bruto não sai do repositório: o mosaico mostra só agregados. Em seguida, também aprovado pelo Luiz: os slides 8 (glossário de dados: P10/P50/P90 trocado por MAE e MASE; rótulo e baseline da fila) e 12 (justificativa: o rótulo é a fila, que chega 12 h depois) foram alinhados ao Plano B.

## 2026-12-06 · P-29 · Aprovada · Varredura de vulnerabilidades com Trivy

**Contexto.** Pedido do professor. O projeto procurava segredos (gitleaks), mas não vulnerabilidades conhecidas (CVEs) nas imagens e dependências.
**Decisão.**
- Trivy 0.77.0 instalado no WSL em `~/.local/bin`, a partir da release oficial, com checksum SHA-256 conferido.
- No CI, o job `docker-build` instala o mesmo binário fixado por checksum, em vez de uma action de terceiros, e roda `trivy fs` (dependências, segredos, Dockerfile) e `trivy image` (HIGH e CRITICAL) **só relatando** (`--exit-code 0`).

**Evidência (06/12, rodada local):**
- Imagem do Dockerfile atual (API e job): **0 críticas e 14 altas** únicas, todas em pacotes do sistema base (Debian 13 do `python:3.12-slim`): util-linux, sqlite, OpenSSL, ncurses, systemd, acl, perl, zstd. **3 têm correção publicada** (2 do OpenSSL, 1 do zstd). O pip do sistema base tem 5 médias e 1 baixa; o projeto usa uv.
- `uv.lock`: 0 vulnerabilidades. Segredos: 0. Dockerfile: 1 achado baixo (sem `HEALTHCHECK`; o healthcheck do coletor está no compose).
- Cópia local da imagem do coletor (de 4 semanas atrás): 15 altas, 4 corrigíveis. A imagem que roda no servidor **não foi varrida lá**.

**Alternativas descartadas.** Grype e pip-audit (menor cobertura ou menos conhecidos); a `trivy-action` (uma tag movida mudaria o que roda no CI).
**Consequências.** O job só relata. Passar a falhar em CRITICAL e atualizar os pacotes do sistema na imagem (para corrigir as 3 altas) exigem nova proposta. Reversível removendo os três passos do `ci.yml` e o binário de `~/.local/bin`.

## 2026-12-06 · P-30 · Aprovada · Deck v5: componentes, vulnerabilidades, MLOps e trabalhos correlacionados

**Contexto.** Pedidos do professor: separar os componentes da arquitetura, mostrar vulnerabilidades, contextualizar termos e apresentar trabalhos correlacionados.
**Decisão.** Cinco slides novos sobre o deck v4 (P-28), no total de 43:
- **Termos de MLOps** (slide 9): drift, PSI, walk-forward, persistência, campeão × desafiante, MLflow, paridade, z-score robusto.
- **Trabalhos correlacionados** (slides 14 e 15): Martins et al. (2020, porto do Rio, indicadores de congestionamento com AIS), Kolley et al. (2022), Evmides et al. (2024), Choi e Yoon (2025), Sculley et al. (2015) e Kreuzberger et al. (2023). Metadados e resumos conferidos no OpenAlex; os textos completos não foram lidos (os sites bloquearam acesso automatizado).
- **Visão de componentes** (slide 25): camada, componente, tecnologia, onde roda e saída, antes do diagrama de fluxo.
- **Vulnerabilidades com Trivy** (slide 39): resultado da P-29 e superfície de ataque.

**Alternativa descartada.** Trabalhos correlacionados só no texto do TCC.
**Consequências.** A afirmação de lacuna ("nos trabalhos de AIS que lemos, a avaliação é offline") vale para os resumos lidos, não é revisão sistemática, e o slide diz isso. Salvo como "v5" em Downloads; a v4 fica intacta.
