# MLOps para congestionamento portuário (AIS)

TCC do MBA em Machine Learning in Production (UFSCar/ITI), de **Luiz Eduardo e Aliclei**. Entrega em 12/12/2026.

O sistema coleta dados AIS de navios em tempo real, prevê **quantos navios de carga e tanque estarão fundeados em 12 horas** nos portos de **Santos** e do **Rio de Janeiro**, detecta anomalias de fluxo e monitora o próprio desempenho com rótulos que chegam atrasados.

> **Status (06/12/2026):** em produção num servidor AWS Lightsail.
> - Coleta 24/7 desde 07/11/2026.
> - Previsão, monitoramento e anomalias a cada hora desde 06/12/2026.
>
> Estado detalhado em [docs/ESTADO.md](docs/ESTADO.md).

![Arquitetura do sistema](docs/img/arquitetura.png)

## Como funciona

| Etapa | O que faz | Código |
|---|---|---|
| **Ingestão** | WebSocket do AISStream → dado bruto imutável (JSONL gzip por hora, SHA-256), com reconexão automática | [`ingest/collector.py`](ingest/collector.py) |
| **Dados** | Camada tratada em Parquet; polígonos de fundeio e cais validados; episódios fundeio → atracação | [`ingest/normalize.py`](ingest/normalize.py), [`features/`](features/) |
| **Alvo** | Navios fundeados em t+12 h, por porto e por hora (P-22), com memória de 24 h para compensar falhas de recepção (P-25) | [`features/queue.py`](features/queue.py) |
| **Treino** | Walk-forward semanal; 4 modelos (regressão linear, árvore de decisão, random forest, gradient boosting) contra 2 baselines (persistência e sazonal); MLflow; campeão por porto (P-26) | [`scripts/planb_train.py`](scripts/planb_train.py), [`ml/planb.py`](ml/planb.py) |
| **Serving** | Job horário prevê com o campeão; API FastAPI só de leitura | [`serving/predict_job.py`](serving/predict_job.py), [`serving/app.py`](serving/app.py) |
| **Monitoramento** | Erro real quando o rótulo chega (12 h depois), drift com limiar calibrado (P-27), qualidade do dado, gatilhos de retreino | [`serving/monitor.py`](serving/monitor.py) |
| **Anomalias** | z-score robusto da fila e das chegadas, com Isolation Forest como comparação | [`ml/anomaly.py`](ml/anomaly.py) |
| **Retreino** | Campeão × desafiante: um método novo só entra se vencer a semana mais recente | [`scripts/retrain.sh`](scripts/retrain.sh) |

## Resultados (walk-forward de 3 semanas, 17/11 a 05/12/2026)

Erro da previsão da fila em 12 h, em número de navios. **MASE < 1** significa que o modelo vence a regra "daqui a 12 h, a fila será igual à de agora".

| Porto | Campeão | MAE | MASE | Persistência (MAE) | Sazonal (MAE) |
|---|---|---|---|---|---|
| Rio de Janeiro | random forest | **2,67** | **0,96** | 2,79 | 3,82 |
| Santos | regressão linear | **3,51** | **0,99** | 3,56 | 3,67 |

- **Ganho modesto:** 4% no Rio e 1% em Santos, sobre 3 semanas de teste. O monitoramento em produção é que confirma ou derruba esses números.
- **Anomalias de fluxo:** em anomalias **sintéticas** injetadas nas séries reais, o z-score robusto detectou ~77% dos eventos, contra ~40% do Isolation Forest.

Detalhes e ressalvas em [docs/DECISOES.md](docs/DECISOES.md).

## API

Disponível no servidor em `127.0.0.1:8000`, acessível por túnel SSH:

```bash
ssh -L 8000:localhost:8000 mlops-tcc
```

Com o túnel aberto, a documentação interativa fica em `http://localhost:8000/docs`.

| Endpoint | Retorna |
|---|---|
| `GET /predictions/latest` | Fila prevista em 12 h, por porto, e qual modelo previu |
| `GET /predictions?port=rio&hours=24` | Histórico de previsões |
| `GET /monitoring` · `/monitoring/report` | Erro real, drift, qualidade do dado e gatilhos de retreino (JSON e página HTML) |
| `GET /anomalies` | Status de anomalia de fluxo por porto |
| `GET /champion` · `/health` | Modelo servido e saúde do sistema |

## Como rodar

Pré-requisitos: [uv](https://docs.astral.sh/uv/) e Docker.

```bash
uv sync                          # dependências (inclui MLflow para treino)
uv run pre-commit install        # hooks de qualidade e de segredos
uv run pytest -q                 # testes offline (dados sintéticos)
```

```bash
cp .env.example .env             # depois preencha AISSTREAM_API_KEY
docker compose up -d collector   # coleta
```

Ciclo de treino no notebook, a partir dos dados do servidor:

```bash
scripts/retrain.sh               # sincroniza, normaliza, treina e escolhe o campeão
scripts/retrain.sh --deploy      # o mesmo, publicando o campeão no servidor
uv run mlflow ui --backend-store-uri sqlite:///data/mlflow/mlflow.db
```

Previsão e API no servidor:

```bash
docker compose up -d --no-deps api
docker compose --profile jobs run --rm --no-deps predictor   # agendado no cron, a cada hora
```

A chave do AISStream fica **apenas** no `.env`, que não é versionado.

## Documentação

| Arquivo | Conteúdo |
|---|---|
| [docs/ESTADO.md](docs/ESTADO.md) | Estado atual, riscos, como retomar |
| [docs/DECISOES.md](docs/DECISOES.md) | Registro de decisões (P-05 a P-27), com números e ressalvas |
| [docs/MODELO.md](docs/MODELO.md) | Especificação original do modelo (P-18) |
| [docs/JORNADA.md](docs/JORNADA.md) | Diário do projeto: decisões, dificuldades, material para a banca |
| [docs/LICENCAS.md](docs/LICENCAS.md) | Licenças das dependências e termos das fontes |

## Licença

Código sob [MIT](LICENSE). Os dados AIS brutos não são publicados: só código e agregados (ver [docs/LICENCAS.md](docs/LICENCAS.md)).
