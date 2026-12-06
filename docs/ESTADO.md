# Estado do projeto

> Arquivo vivo: atualizado ao fim de cada sessão. Histórico completo em [JORNADA.md](JORNADA.md); decisões em [DECISOES.md](DECISOES.md).

**Última atualização:** 06/12/2026 (início do PE-3)
**Fase atual:** **PE-3, reta final**, na branch `feat/phase3-plan-b`. O alvo principal agora é o Plano B (P-22): navios fundeados em t+12 h, por porto.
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
- **CI verde** no último push (10/11, execução 42908536632).

## Em andamento: PE-3 (06/12 a 12/12)

| Dia | Entrega |
|---|---|
| 06/12 | Cópia dos 30 dias ✅ · registro de G1 e P-22 a P-24 ✅ · alvo do Plano B · baselines com walk-forward |
| 07/12 | Modelo, tracking e registro (MLflow local), escolha do campeão |
| 08/12 | API em container e log de previsões no servidor (deploy com confirmação, sem reiniciar o coletor) |
| 09/12 | Monitoramento com rótulo atrasado (12 h) e retreino campeão × desafiante |
| 10/12 | Anomalias (z-score robusto) e replay com drift **sintético** |
| 11/12 | Texto do TCC, slides e ensaio |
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
- **Recepção fraca no fundeio de Santos:** afeta também a contagem do Plano B, porque navios em silêncio por mais de 6 h deixam de ser contados. A regra de contagem é documentada e o efeito, medido.
- **Servidor com 1 GB:** a API divide a memória com o coletor (o servidor usa 381 de 909 MB hoje).
- **Apenas 2 portos;** AISStream sem SLA; fim do plano gratuito da AWS em 06/05/2027.

## Como retomar

```bash
scripts/sync_data.sh && uv run python -m ingest.normalize && uv run python -m scripts.g1_report
```
```bash
ssh mlops-tcc 'cd ~/mlops-tcc && docker compose ps && docker compose logs --tail 5'
```

## Lista v2 (depois do TCC)

- Previsão da espera de cada navio (P-18), começando pelo Rio, que já tem 122 esperas úteis.
- Plataforma web (Release 2); ANTAQ como validação externa; correção da medição de lacunas do coletor; actions do CI em Node.js 24.
