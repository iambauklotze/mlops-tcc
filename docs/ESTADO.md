# Estado do projeto

> Arquivo vivo: atualizado ao fim de cada sessão. Histórico completo em [JORNADA.md](JORNADA.md); decisões em [DECISOES.md](DECISOES.md).

**Última atualização:** 06/12/2026, tarde (dias 1 a 5 do PE-3 concluídos; serving, monitoramento e anomalias no ar; deck v5 da apresentação pronto, P-28 e P-30; Trivy no CI, P-29)
**Fase atual:** **PE-3, reta final**, na branch `feat/phase3-plan-b`. O alvo principal é o Plano B (P-22): navios fundeados em t+12 h, por porto. A previsão já roda em produção a cada hora.
**Prazo:** entrega em **12/12/2026**. A organização adiou a data, que antes era 05/12.

## Feito e verificado

- **Coletor** no Lightsail desde **07/11/2026 00:01 UTC**.
  - Checado em 06/12: `healthy` há 4 semanas e 30 dias de dados (141 MB).
  - 47 reconexões desde 14/11; a maior lacuna foi de **100 s**, em 04/12.
- **G0 (07/11):** Santos e Rio aprovados (P-14).
- **Polígonos** de fundeio e cais validados e congelados em `config/geofences.yaml` (08/11).
- **Camada tratada, extrator de episódios e relatório do G1** (semana 2): 29 testes offline, todos com dados sintéticos.
- **G1 oficial (14/11, 7,7 dias):**
  - Santos teve 2 esperas completas úteis, com projeção de 5 até 28/11;
  - o Rio teve 28, com projeção de 76;
  - Santos ficou abaixo de 100, o que aciona o **Plano B**;
  - decisão registrada na P-22 em 06/12.
- **G1 reprocessado em 06/12, com 29,1 dias:** Santos tem 15 esperas úteis e o Rio, 122. A recepção fraca no fundeio de Santos se confirma.
- **Repositório público** desde 14/11, para o Aliclei acessar (P-24). gitleaks em todo o histórico (20 commits) sem vazamentos; nenhum dado bruto versionado.
- **Alvo do Plano B** com memória de 24 h na contagem do fundeio (P-25): remove o ciclo diário de recepção de Santos.
- **Treino** (`scripts/planb_train.py`):
  - walk-forward com 3 semanas e 4 modelos prevendo a variação da fila;
  - campeão por porto (P-26): **random forest no Rio** (MAE 2,67 contra 2,79 da persistência) e **regressão linear em Santos** (3,51 contra 3,56);
  - tudo no MLflow local (`data/mlflow`).
- **Vazamento de informação** encontrado pela checagem de paridade entre serving e treino, e corrigido. A paridade agora é exata.
- **Serving em produção desde 06/12, 03:39 UTC:**
  - API `mlops-tcc-api-1` em `127.0.0.1:8000` no servidor;
  - job de previsão no crontab, a cada hora no minuto 7, com cerca de 37 s por execução;
  - memória do servidor entre 428 e 646 MB de 909 durante o job;
  - primeira previsão: Rio 19,25 e Santos 25,1 navios para 15:00 UTC;
  - o coletor não foi reiniciado (rodando desde 07/11, 0 reinícios).
- **Cron verificado:** a primeira execução automática foi às 04:07 UTC de 06/12.
- **Monitoramento em produção desde 06/12, 04:11 UTC** (P-27):
  - `/monitoring` e `/monitoring/report` na API;
  - limiar de drift calibrado;
  - MASE, RMSE e viés no relatório;
  - primeiro alerta real em `arrivals_24h` nos dois portos, conferido nos dados;
  - os primeiros rótulos atrasados chegam às 15:00 UTC de 06/12;
  - memória do servidor no máximo em 605 MB durante o job.
- **Retreino campeão × desafiante** em `scripts/retrain.sh`, que roda no notebook.
- **Anomalias de fluxo em produção desde 06/12, 04:36 UTC:**
  - z-score robusto, com Isolation Forest como comparação;
  - endpoint `/anomalies` e seção no relatório;
  - em anomalias **sintéticas** injetadas, o z-score detectou ~77% dos eventos contra ~40% do Isolation Forest;
  - pico de memória do servidor de 655 MB durante o job.
- **CI verde** no último push (execução 47605308495), com 54 testes.
- **Deck v4 da apresentação (P-28), 38 slides**, em Downloads como "TCC – Projeto e sistema (06-12-2026, v4)" (HTML e PDF):
  - jornada do navio com o objeto do estudo destacado, cards do problema com ícone e cor, palavras-chave destacadas;
  - 3 slides novos: termos do porto em fotos reais (Wikimedia Commons, licenças livres), case do Porto de Roterdã e mosaico semanal dos polígonos;
  - slides 4, 8, 10, 12, 17, 18 e 27 alinhados ao Plano B (sem P10/P50/P90, entrega em 12/12, G1 decidido pela P-22);
  - mosaico com 4 semanas de dados reais: 82% a 95% dos pontos fundeados caem no polígono de fundeio; nos cais, 97% a 99% em Santos e 75% a 84% no Rio.
  - O gerador (`deck4.py`) fica fora do repositório, no scratchpad da sessão.
- **Deck v5 (P-30), 43 slides:** termos de MLOps, trabalhos correlacionados (2 slides, 6 trabalhos com DOI), visão de componentes e vulnerabilidades com Trivy. Salvo como "(06-12-2026, v5)" em Downloads.
- **Trivy (P-29):** imagem atual com 0 críticas e 14 altas, todas no sistema base Debian, 3 com correção; `uv.lock` e segredos limpos. No CI, a cada push, só relatando. A imagem do coletor no servidor não foi varrida lá.

## Em andamento: PE-3 (06/12 a 12/12)

| Dia | Entrega |
|---|---|
| 06/12 | ✅ Cópia dos 30 dias · registro de G1 e P-22 a P-25 · alvo do Plano B · baselines com walk-forward |
| 07/12 | ✅ Modelos, tracking e registro (MLflow local), campeão por porto (P-26), feito em 06/12 |
| 08/12 | ✅ API em container e log de previsões no servidor, no ar em 06/12 às 03:39 UTC |
| 09/12 | ✅ Monitoramento com rótulo atrasado e retreino campeão × desafiante; limiar calibrado e métricas extras (P-27). No ar em 06/12 às 04:11 UTC |
| 10/12 | ✅ Anomalias (z-score robusto), no ar em 06/12 · ⏳ replay com drift **sintético** (opcional) |
| 11/12 | Texto do TCC e ensaio · ✅ slides: deck v5 pronto em 06/12 (P-28, P-30) |
| 12/12 | Folga e entrega |

**Ordem de corte se atrasar:** primeiro o replay com drift, depois as anomalias. O núcleo não se corta.

## Pendências de aprovação

- **P-02**, critério de cobertura (aplicado no G0), e **P-04**, TCC antes da plataforma: falta a aprovação formal.
- **P-03**, replay com drift simulado, está incluído no PE-3 (10/12).

## Perguntas em aberto (para o Luiz)

- **Formato da entrega de 12/12:** texto (template?), sistema rodando, apresentação.
- **Divisão com o Aliclei:** a recomendação é que ele assuma o texto. Para ele fazer commits, falta o usuário GitHub dele.

## Riscos abertos

- **Prazo de 7 dias, com o texto do TCC começando do zero.**
- **Recepção fraca no fundeio de Santos:** tratada na contagem pela P-25, que usa memória de 24 h. Um navio que sai para o mar sem ser visto pode ser contado por até 24 h.
- **Ganho pequeno dos modelos sobre a persistência** (0,05 a 0,12 navio) e só 3 semanas de teste: o monitoramento precisa confirmar.
- **Servidor com 1 GB:** chega a 646 MB durante o job horário. Se apertar, desligar o agendamento.
- **Cerca de 1 alarme falso de anomalia por dia** nas injeções sintéticas: alto para um agente marítimo. Ajustar o limiar exige proposta.
- **14 vulnerabilidades altas no sistema base das imagens** (P-29), 3 com correção. A maioria exige acesso local e a API não fica exposta, mas corrigir (atualizar os pacotes do sistema na imagem) e fazer o CI falhar em CRITICAL exigem proposta.
- **Cais do Rio incompletos:** só 75% a 84% dos pontos atracados caem nos 8 trechos desenhados (mosaico da P-28). Não afeta o alvo do Plano B, que usa o fundeio; revisar na v2, por proposta.
- **Apenas 2 portos;** AISStream sem SLA; fim do plano gratuito da AWS em 06/05/2027.

## Como retomar

```bash
scripts/sync_data.sh && uv run python -m ingest.normalize && uv run python -m scripts.g1_report
```
```bash
ssh mlops-tcc 'cd ~/mlops-tcc && docker compose ps && docker compose logs --tail 5'
```
```bash
uv run python -m scripts.planb_train
```
```bash
ssh -L 8000:localhost:8000 mlops-tcc
```
Com o túnel aberto, a documentação interativa da API fica em `http://localhost:8000/docs`.

**Rollback do serving** (o coletor não é afetado):
```bash
ssh mlops-tcc 'cd ~/mlops-tcc && docker compose stop api && crontab -l | grep -v "profile jobs" | crontab -'
```

## Lista v2 (depois do TCC)

- Previsão da espera de cada navio (P-18), começando pelo Rio, que já tem 122 esperas úteis.
- Plataforma web (Release 2); ANTAQ como validação externa; correção da medição de lacunas do coletor; actions do CI em Node.js 24.
