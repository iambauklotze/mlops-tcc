# Jornada do projeto

Diário cronológico da construção do projeto, feito para **estudo** e para a **apresentação à banca**.

## Como usar este diário

- Uma seção por sessão de trabalho, da mais antiga para a mais recente.
- Cada sessão registra: o que foi feito, **decisões** (com link para o ADR em [DECISOES.md](DECISOES.md)), **dificuldades**, **gargalos**, **restrições**, **riscos**, **lições aprendidas** e **evidências**.
- **[BANCA]** marca os pontos com maior valor para a apresentação.
- **Regra de honestidade:** só entram fatos verificados (comando executado e saída vista). Suposições aparecem marcadas como *não verificado*.
- Horários em UTC; Brasília = UTC−3.

## Linha do tempo

| Data (UTC) | Marco |
|---|---|
| antes de 06/11 | Projeto anterior (MVTec AD) rejeitado pela banca por falta de originalidade; novo tema: congestionamento portuário com AIS em streaming |
| 06/11 | Planejamento inicial (Passo 0), repositório criado, coletor implementado e testado |
| 06/11 | Conta AWS exclusiva do TCC e servidor Lightsail configurado |
| **07/11 00:01** | **Início da coleta contínua de AIS** (marco zero do dataset autoral) |
| 07/11 ~19:00 | **Gate G0**: Santos e Rio passam; Paranaguá, Itajaí e Espírito Santo reprovam; portos-alvo trocados sem perder coleta (P-14) |
| 08/11 | Fase 0 fechada (repositório, CI verde); desenho do modelo aprovado (P-18) |
| 08/11 | Semana 2: camada tratada, polígonos candidatos e extrator de episódios; achado da recepção fraca no fundeio de Santos |

---

## Sessão 1 · 06/11/2026 → 07/11/2026 00:05 UTC · Fundação e início da coleta

### Ponto de partida

- Prazo de entrega: **05/12/2026**, cerca de 4 semanas.
- Tema novo depois da rejeição do MVTec AD. O diferencial pretendido é um **dataset autoral coletado em streaming** e o monitoramento de um modelo cuja verdade-terreno chega atrasada. **[BANCA]**
- Regra de trabalho da dupla com o assistente de IA: nada é criado, alterado ou executado sem aprovação explícita (`APROVO` / `REJEITO` / `AJUSTE`), e toda decisão vira ADR.

### O que foi feito (em ordem)

1. **Planejamento (Passo 0).** Entendimento do projeto, lacunas identificadas, cronograma replanejado e propostas P-01 a P-04 (rótulo de espera derivado do AIS, critério de cobertura, drift simulado, prioridade do TCC sobre a plataforma). *P-01 a P-04 ainda aguardam aprovação formal.*
2. **Repositório** criado em `~/programming/projects/mlops-tcc` (WSL), com `git init -b main`.
3. **Pesquisa de dados históricos.** Resultado: o AISStream **não oferece histórico nem replay**. A documentação diz que os eventos "are not durably replayed". Alternativas mapeadas para avaliação futura: ANTAQ (atracações) e Global Fishing Watch (port visits). Um rastreador comercial foi descartado porque os termos proíbem usar os dados para treinar ou avaliar modelos de ML sem autorização escrita. **[BANCA]**
4. **Escopo de portos.** Decisão de coletar a **costa brasileira inteira** e modelar só **Santos, Paranaguá e Itajaí** (P-09 e P-11).
5. **Docker desde o início** (P-10), após discutir se ele era necessário já na coleta.
6. **Coletor implementado (PE-0a).**
   - Cliente WebSocket assíncrono com compressão, reconexão com backoff exponencial e timeout de inatividade.
   - Camada bruta append-only, particionada por data e hora (JSONL gzip), com checksum SHA-256 e proibição de sobrescrever arquivos finalizados.
   - Log de eventos de conexão e de lacunas, e heartbeat para o healthcheck.
   - Relatório de cobertura para o gate G0.
   - Evidências: 12 testes passando, ruff sem erros, imagem de 185 MB rodando como usuário não-root.
7. **Onde coletar: notebook ou nuvem.** Comparação de riscos e benefícios, depois de provedores (Hetzner, DigitalOcean, AWS, Google Cloud). Escolha: **AWS**, numa **conta exclusiva do TCC**.
8. **Conta AWS na "nova experiência" de cadastro (lançada em 16/09/2026).**
   - A conta é organizada em projetos, sem usuários IAM, com a região atribuída automaticamente (**us-east-2**, sem opção de São Paulo).
   - Plano gratuito com US$ 100 em créditos, válido até **06/05/2027**.
   - 2FA no provedor de login e orçamento "zero-spend" criados.
9. **Servidor Lightsail (PE-1).**
   - Máquina: Ubuntu 24.04.4, 1 GB de RAM, 2 vCPUs, 40 GB de SSD, IP estático.
   - Firewall: só SSH/22 aberto (a porta 80 foi removida).
   - Hardening: atualizações aplicadas e automáticas, swap de 1 GB, UTC, SSH só por chave e sem login de root (validado antes de aplicar), reinício controlado.
   - Código enviado por `rsync` sem o `.env`. O segredo foi criado pelo próprio Luiz no servidor, com permissão 600.
10. **Início da coleta: 07/11/2026 00:01:12 UTC.** Conexão confirmada com `CompressionEnabled: true`, container `healthy`. **[BANCA]**

### Decisões desta sessão

| ID | Decisão | Por que importa |
|---|---|---|
| [P-05](DECISOES.md) | Coletar desde o dia 1, gravando o bruto | Sem histórico na fonte, cada dia sem coletar é perdido |
| [P-06](DECISOES.md) | `uv` com lockfile | Reprodutibilidade |
| [P-09 / P-11](DECISOES.md) | Coletar amplo, modelar 3 portos | O custo por porto está no rótulo, não na coleta; a coleta ampla dá portos reserva |
| [P-10](DECISOES.md) | Docker desde a Fase 0 | Religa sozinho e é o mesmo ambiente da demo final |
| [P-12](DECISOES.md) | Lightsail numa conta AWS exclusiva | Tira a coleta (o gargalo) da dependência do notebook |
| [P-13](DECISOES.md) | Este diário | Rastreabilidade para estudo e para a banca |

### Dificuldades

- **A fonte de dados não tem histórico.** Isso impôs a ordem do projeto: coletar primeiro, construir o resto depois.
- **A documentação do AISStream diverge do dado real.** A documentação mostra `MetaData.Latitude` e `MetaData.Longitude`; o stream real envia `latitude`, `longitude` e `time_utc` em minúsculas, além de `MMSI_String`. O coletor não foi afetado, porque grava o frame inteiro. Um teste usa o formato da documentação e será corrigido na Fase 1. É uma evidência concreta da instabilidade de API prevista no planejamento. **[BANCA]**
- **O console da AWS era diferente do roteiro.** O passo a passo inicial (root, IAM, região São Paulo) supunha o console clássico. A conta caiu na nova experiência, onde não há IAM e a região é imposta. Foi preciso ler a documentação oficial e refazer o checklist.
- **Espaços reservados executados literalmente.** O comando com `NOME-DA-CHAVE` e o bloco de `~/.ssh/config` colado no terminal falharam. Os dois foram resolvidos sem dano.
- **Suposição não verificada do assistente.** Arquivos antigos em `~/.ssh` foram atribuídos a outro projeto sem verificação. O erro foi corrigido quando o Luiz apontou.

### Gargalos

- **Tempo de coleta:** é o principal gargalo do TCC. A coleta só começou no fim do dia 1.
- **Cobertura AIS terrestre:** ainda desconhecida por porto. É o gate G0.

### Restrições

- Prazo de 05/12/2026; apenas dados públicos ou simulados; manutenção preditiva fora do escopo.
- AISStream: beta, sem SLA, até 3 conexões por conta, conexão encerrada se o cliente não consumir rápido, sem histórico, sem acesso direto pelo navegador.
- AWS na nova experiência: região imposta (us-east-2), sem IAM, plano gratuito com US$ 100 de créditos e término em 06/05/2027.
- Servidor: 1 GB de RAM (por isso o swap) e 40 GB de disco.

### Riscos abertos

| Risco | Situação |
|---|---|
| Cobertura fraca em Paranaguá e Itajaí | Leitura parcial com **3,6 h** (07/11 00:01–03:39 UTC, madrugada): Santos com 104 MMSIs (70 de carga ou tanque); Itajaí com 9 (6); **Paranaguá com 0**, sem nenhuma mensagem nas células de 1° em volta do porto, ou seja, não é erro da bbox. A região do Rio tem 149 MMSIs. *Ainda não é o G0, que exige 24 a 48h.* O Rio é o reserva natural |
| Disco de 40 GB insuficiente | 688 KB em 3,6 h (cerca de 5 MB/dia pela extrapolação). **Risco praticamente descartado** |
| Quedas do AISStream | Reconexão automática; lacunas registradas em `data/ops/connection_events.jsonl` |
| Fim do plano gratuito da AWS (06/05/2027) | Sem migração, a conta é apagada 90 dias depois (afeta a Release 2) |
| Rótulo de espera (P-01) | Desenho proposto, ainda sem aprovação (substituído pela P-18 em 08/11) |

### Lições aprendidas

- **Verificar a fonte antes de desenhar o pipeline.** A ausência de histórico mudou a ordem do trabalho inteiro.
- **Ler o dado real, não só a documentação.** A divergência de campos apareceu nos primeiros 2 minutos.
- **Separar coleta de modelagem.** Coletar amplo custa pouco e protege contra a falha de cobertura de um porto.
- **Instruções operacionais precisam distinguir "comando" de "conteúdo de arquivo"** e evitar espaços reservados que possam ser executados literalmente.
- **Validar antes de aplicar mudanças arriscadas.** O `sshd -t` e um login de teste antes do reinício evitaram perder o acesso ao servidor.

### Evidências (comandos e saídas reais)

- Testes locais: `uv run pytest` resultou em `12 passed`; `uv run ruff check .` resultou em `All checks passed!`.
- Commit `5c8077b`: `feat(ingest): add containerized raw AIS collector`.
- Hardening: `sshd -T` mostrou `passwordauthentication no`, `kbdinteractiveauthentication no` e `permitrootlogin no`.
- Container: `id` dentro da imagem mostrou `uid=1000(app)`.
- Início da coleta (log do coletor):
  ```
  {"msg": "start", "ts": "2026-11-07T00:01:12.784589+00:00", ...}
  {"msg": "connected", "ts": "2026-11-07T00:01:13.327776+00:00", ...}
  {"msg": "subscription_confirmed", "message": {"CompressionEnabled": true}}
  ```
- Primeiros ~2 minutos: 39 mensagens e 30 MMSIs distintos. Tipos: `PositionReport`, `StandardClassBPositionReport`, `ShipStaticData`, `StaticDataReport`.
- Relatório de cobertura com 3,6 h de dados (`scripts/coverage_report.py --since-hours 24`), com 7.527 frames e 0 reconexões:

  | Porto | Reports de posição | MMSI | Carga/tanque | Intervalo mediano (min) | Critério MMSI | Critério intervalo |
  |---|---|---|---|---|---|---|
  | Santos | 2013 | 104 | 70 | 10,5 | PASS | FAIL |
  | Paranaguá | 0 | 0 | 0 | n/a | FAIL | FAIL |
  | Itajaí | 95 | 9 | 6 | 9,0 | FAIL | PASS |

### Continuação em 07/11: gate G0 (cobertura)

**O que aconteceu**
- Com 18,8 h de coleta, o relatório de cobertura mostrou Santos aprovado (106 navios de carga ou tanque, intervalo de 9 min), Itajaí fraco (7) e **Paranaguá zerado**.
- A pedido do Luiz, foram medidos candidatos substitutos sobre os dados já coletados, **sem coletar de novo**. Isso só foi possível porque a coleta é nacional (P-09). Ver a tabela na [P-14](DECISOES.md).
- **Decisão (P-14):** portos-alvo Santos e Rio de Janeiro. **[BANCA]**

**Dificuldades e achados**
- **A cobertura gratuita é concentrada no Sudeste.** Paranaguá, Itaguaí/Sepetiba e o canal de Vitória tiveram zero navios; Tubarão/Praia Mole, 1. O planejamento já tratava cobertura como risco bloqueante, e o gate G0 existia para isso. **[BANCA]**
- **Lacuna mal medida.** Às 04:30 UTC, o stream ficou 2 min sem enviar nada; o coletor detectou (timeout de inatividade) e reconectou em ~1 s. O relatório mostrou "0.0 min" de lacuna porque mede só o intervalo entre desconectar e reconectar, e não o silêncio anterior. A lacuna real foi de pelo menos 2 min. A correção (registrar o horário do último frame recebido) fica para a Fase 1. **[BANCA]**: lacunas "detectadas, medidas e nunca escondidas", inclusive quando a própria medição falha.
- O aviso `truncated or unreadable part … .inprogress` no relatório é esperado: é o arquivo da hora corrente, ainda sendo gravado.

**Evidências**
- 19 h: 40.460 frames, 331 navios com tipo conhecido, 1 reconexão (`IdleTimeoutError: no frame for 120s`, conexão anterior viva por 16.161 s).
- Disco: 3,5 MB em 19 h (cerca de 4,4 MB/dia), com 34 GB livres.

**Lições**
- Coletar amplo e decidir com dados: a troca de porto custou minutos de análise, não dias de coleta.
- Toda métrica operacional precisa ser conferida contra o evento bruto. O "0.0 min" parecia ótimo e estava errado.

### Continuação em 07/11: validação visual das caixas (Santos e Rio)

**O que aconteceu**
- Foi gerado um mapa interativo (página privada no claude.ai) com as posições reais de 07/11, 00:01–19:02 UTC, amostradas em 1 ponto por navio a cada 5 min (cerca de 6.900 pontos em Santos e 8.200 no Rio). Os pontos são coloridos por status AIS (fundeado, atracado, parado, em movimento), sobre as caixas do `config/collect.yaml`.
- **O Luiz aprovou as duas caixas como estão.**

**Evidências** (navios distintos, área exportada = caixa + ~0,1°)

| | Santos | Rio |
|---|---|---|
| Fundeados dentro / só fora | 56 / 0 | 73 / 0 |
| Atracados dentro / só fora | 62 / 0 | 53 / 0 |
| Parados (outro status) dentro / só fora | 54 / 0 | 67 / 0 |
| Extensão dos fundeados | 24°14′S–23°57′S, 46°22′W–46°08′W | toda dentro da Baía de Guanabara |

**Dificuldades e limitações**
- A página publicada não pode carregar mapas de fundo externos. A forma da água foi "desenhada" pelos próprios navios, com um link para o OpenStreetMap para comparar com a costa.
- A exportação só olhou ~11 km além das caixas; fundeios mais distantes não teriam aparecido (*não verificado além dessa margem*).
- As caixas são largas de propósito (incluem marinas, estaleiros, base naval, praias). A distinção fina (polígonos de fundeio e de cais) fica para a Fase 2.

**Lição**
- A validação foi feita com o comportamento real dos navios, e não só com a carta náutica: o dado mostra onde os navios efetivamente fundeiam. **[BANCA]**

### Continuação em 07/11: fechamento da Fase 0 (PE-1)

**O que foi feito**
- **pre-commit** com gitleaks, ruff e hooks de higiene (P-15). A varredura do **histórico completo** antes do primeiro push não encontrou vazamentos. A varredura da pasta acusou só o `.env`, que é ignorado pelo Git (comportamento esperado).
- **CI** no GitHub Actions (P-16): lint, testes, segredos no histórico e build da imagem. *Ainda não executado*, porque falta o repositório remoto.
- **README**, **CLAUDE.md**, licença **MIT** e **docs/LICENCAS.md** (P-17).
- Todas as dependências têm licença permissiva (MIT, BSD, Apache, PSF).

**Achado importante [BANCA]**
- **O AISStream não publica termos de uso.** Não há regra sobre armazenar, usar em pesquisa, redistribuir ou atribuir. Daí a postura conservadora: dado bruto privado, publicação só de agregados, e consulta ao provedor antes de qualquer dataset derivado.
- A documentação avisa que conexões **sem compressão** têm limite de banda desde setembro de 2026. A escolha de ativar compressão no coletor (Fase 0) evitou esse problema.

**Repositório e primeiro CI (08/11)**
- **Bloqueios em sequência, todos resolvidos:**
  1. O `gh` não estava instalado.
  2. O `apt` estava travado por um `dpkg` interrompido antes (resolvido com `sudo dpkg --configure -a`).
  3. O navegador não abre a partir do WSL (o login foi por código no navegador do Windows).
  4. A chave SSH tem passphrase, então o agente não consegue usá-la sem interação. O push passou a usar HTTPS com o token do `gh`, configurado só neste repositório.
  5. O token não tinha a permissão `workflow`, que o GitHub exige para enviar `.github/workflows/` (resolvido com `gh auth refresh -s workflow`).
- **Primeiro CI vermelho:** lint, testes e build passaram, mas o job de segredos falhou. A `gitleaks-action` tenta varrer a partir do pai do commit raiz numa branch nova, e esse commit não existe, então ela varreu 0 bytes. Ela foi trocada pela imagem oficial do gitleaks, testada localmente antes do push. **Segundo CI: verde nos 3 jobs**, com 8 commits varridos e nenhum vazamento.

**Lição [BANCA]**
- Um CI "verde" só vale se o passo realmente executou: a action falhou *e* reportou "no leaks found in partial scan". Ler o log, e não só o ícone, revelou que nada tinha sido varrido.


### Continuação em 08/11: desenho do modelo (P-18)

**O que aconteceu**
- O Luiz pediu uma revisão aprofundada antes de decidir. A base foi o deck do TCC e a página oficial do MBA (iti.ufscar.mba/mlp), que define o TCC como "Projeto de Engenharia de ML" com aplicação real, avaliado por banca de mercado e academia. **A rubrica de avaliação não é pública.**
- Três alvos comparados: espera de cada navio, fila do porto e rótulo da ANTAQ. **Escolhido: espera de cada navio**, prevista na confirmação do fundeio, em quantis.
- **Personas:** o Luiz perguntou se o produto pode servir a dois públicos. Decisão: sim, com o **planejador como principal** e o **agente marítimo como secundário**. O principal desempata as decisões; daí o critério de campeão "menor MAE do P50 com cobertura do P90 ≥ 85%", porque subestimar a espera é o erro mais caro para o planejador.

**Decisões-chave [BANCA]**
- O rótulo derivado do AIS amadurece em **horas ou dias**, dentro da janela do TCC. Isso torna o monitoramento com rótulo atrasado **demonstrável de verdade**; a ANTAQ (semanas ou meses de atraso) fica como validação externa.
- **Dois baselines**, um estatístico e um de teoria de filas, e um compromisso explícito: não vencer os baselines é resultado, não fracasso.
- O **gate G1** com Plano B automático transforma o maior risco (volume de rótulos, ainda não medido) em uma decisão com critério definido antes de ver os dados.
- Matriz de cobertura do currículo: supervisionado (espera), não supervisionado (anomalias), ciclo de vida (retreino e promoção), DevOps, Containers, Serving e Cloud.

---

## Sessão 3 · 08/11/2026 · Semana 2 (PE-2): camada tratada, polígonos, episódios

### O que foi feito
- **PE-2 e P-19 aprovados.** Branch `feat/phase2-episodes`.
- **Cópia dos dados** do servidor por rsync, só leitura, ignorando arquivos ainda abertos. Resultado: 42 partes, todas conferidas pelo sha256, 8 MB.
- **Camada tratada** (`ingest/normalize.py`): o JSONL bruto vira Parquet diário de posições e de dados estáticos.
  - Volume: 69 mil posições em 1,7 dia.
  - Desempenho: cerca de 5 s e 127 MB de pico de memória, compatível com o servidor de 1 GB.
  - O teste agora usa o formato real das mensagens (metadados em minúsculas).
- **Polígonos candidatos** (`features/geofences.py`): desenhados a partir de onde navios de carga e tanque realmente param, usando o status AIS de cada um (1 = fundeado, 5 = atracado).
  - **Primeira tentativa falhou:** com grade de 400 m, o fundeio de Santos virou ilhas de 3 navios, porque navios fundeados ficam a centenas de metros uns dos outros.
  - **Correção:** grade própria para cada tipo, 1,5 km no fundeio e 400 m no cais.
  - Resultado em Santos: 1 fundeio com 53 navios e 7 trechos de cais. No Rio: 1 fundeio com 32 navios e 8 trechos de cais.
- **Extrator de episódios** (`features/episodes.py`): implementa a seção 2 da P-18, com 12 testes em trajetórias **sintéticas**.
- **Relatório do G1** (`scripts/g1_report.py`).

### Achado importante [BANCA]: a recepção de AIS no fundeio de Santos é fraca
- Uma rodada **preliminar** do G1 usou 1,7 dia de dados e polígonos **ainda não validados**. Ela mostrou que só **12 de 55** fundeios em Santos tiveram a chegada observada (no Rio, 18 de 41).
- **Causa, medida:**
  - No fundeio de Santos, o intervalo mediano entre mensagens é de **18 min** (P90 de 153 min), com 37 silêncios acima de 6 h.
  - Nos cais de Santos, o intervalo mediano é de 7 min.
  - O fundeio fica ao largo, longe das antenas terrestres que alimentam o AISStream.
- **Consequência:** muitos navios "aparecem" já fundeados, sem que se saiba quando chegaram. Usar o primeiro ponto como início do fundeio **subestimaria a espera** em silêncio. O extrator ganhou a marca `arrival_observed`, e esses episódios ficam fora do treino e são contados à parte (proposta P-20).
- **Lição:** a cobertura do G0 era medida na caixa do porto inteira. Ela escondia que a qualidade varia **dentro** do porto, justamente na zona onde o rótulo começa.

### Limitações desta rodada
- Com só 1,7 dia, as esperas longas ainda não terminaram. A projeção por esperas completas fica enviesada para baixo; o G1 oficial usa 7 dias.
- Os números acima **não são o G1** e não disparam nenhuma decisão.

### Decisões de 08/11
- O Luiz **validou os polígonos** no mapa, e eles foram congelados em `config/geofences.yaml`. Rodar o G1 com o arquivo congelado reproduz os números da rodada com os candidatos.
- **P-20 aprovada:** espera só vira rótulo quando a chegada ao fundeio foi observada.
- [BANCA] O polígono é tratado como parte da definição do rótulo: ele fica versionado, é validado por um humano e só muda por proposta.

---

## Sessão 4 · 14/11/2026 · Gate G1 e apresentação aos orientadores

- **G1 oficial com 7,7 dias:**
  - Santos teve 2 esperas completas úteis e o Rio, 28.
  - As projeções para 28/11 foram 5 e 76.
  - A recepção fraca no fundeio de Santos se confirmou: 80 de 97 episódios tiveram silêncio acima de 6 h.
  - Pela regra definida antes, o resultado aciona o Plano B.
- **Apresentação aos orientadores (16h):** ganhou uma introdução ao setor portuário, um glossário, números do setor com fonte e o diagrama de arquitetura.
- **Repositório tornado público** pelo Luiz, para o Aliclei acessar.

**Lição [BANCA]:** o gate funcionou como planejado. Detectou um problema real de dado na semana 2, e não na véspera da entrega, e acionou um plano alternativo já definido.

## Sessão 5 · 06/12/2026 · Diagnóstico e início da reta final (PE-3)

- **Hiato de 14/11 a 05/12:** não houve trabalho no código. A entrega foi adiada pela organização para 12/12.
- **O coletor não parou:**
  - 4 semanas `healthy` e 30 dias de dados (141 MB);
  - 47 reconexões, a maior com 100 s de lacuna.
- **Reprocessamento com 29,1 dias:** Santos tem 15 esperas úteis e o Rio, 122. O alvo principal passa a ser o Plano B (P-22), e a espera no Rio fica para trabalho futuro.

**Lição [BANCA]:** coletar desde o primeiro dia, em servidor dedicado e sem depender de ninguém olhar, salvou o projeto. Quatro semanas sem atenção humana não custaram nenhum dia de dado.

### Do alvo ao serving em produção (06/12)

1. **Alvo do Plano B e baselines.** Em Santos, a persistência errava 11 navios numa fila média de 17. A investigação mostrou que a recepção no fundeio cai todas as tardes e a contagem acompanhava a antena, não a fila. **[BANCA]** Com memória de 24 h (P-25) o ciclo some, e o Rio, bem coberto, quase não muda. É a prova de que a regra corrige a medição sem inflar o dado.
2. **Primeiro treino.** O gradient boosting perdeu para a persistência nos dois portos, e a regra serviu o baseline. **[BANCA]** Critério honesto em ação.
3. **Pedido do professor: outros modelos.** Comparamos 4 modelos (regressão linear, árvore de decisão, random forest e gradient boosting), prevendo a **variação** da fila. Campeões: random forest no Rio e regressão linear em Santos (P-26). Os ganhos são pequenos e foram declarados assim.
4. **Vazamento pego antes do deploy.** **[BANCA]** A checagem de paridade entre as variáveis do treino e as do job de produção revelou que o treino datava chegadas antes de elas serem conhecidas. Corrigido com testes. Os campeões continuaram vencendo, e o modelo que mais "ganhava" com o vazamento, a árvore de decisão, caiu.
5. **Deploy com confirmação.** A API (39 MB) e o job horário (cerca de 37 s, pico de 646 MB no servidor) estão em imagem separada. O coletor não foi tocado: segue sem reinícios desde 07/11.

### Revisão do deck para a banca (06/12, P-28)

- O Luiz revisou o deck e pediu ajustes visuais, fotos reais dos termos do porto, um case de sucesso e um mosaico dos polígonos.
- **Inconsistência encontrada na revisão:** sete slides ainda descreviam a previsão da espera por navio (P10/P50/P90), anterior ao Plano B. Foram todos alinhados à fila em 12 h.
- **Case real:** o Porto de Roterdã lançou o Pronto em 2018 e declarou redução média de 20% na espera, com base num teste de 2017 com a Shell. O número é do próprio porto, sem auditoria independente, e o slide diz isso.
- **Mosaico de validação:** os polígonos congelados em 08/11, com 1,7 dia de dados, foram conferidos contra 4 semanas. De 82% a 95% dos pontos fundeados caem no polígono de fundeio. No Rio, só 75% a 84% dos atracados caem nos cais desenhados: há atracações fora dos 8 trechos.

**Lição [BANCA]:** um artefato congelado precisa ser reverificado com o dado novo. O polígono de fundeio, que define o alvo, se manteve; os cais do Rio, fora do alvo, mostraram uma lacuna, registrada e não escondida.

### Pedidos do professor: componentes, vulnerabilidades, termos e trabalhos correlacionados (06/12, P-29 e P-30)

- **Trivy** instalado a partir da release oficial, com checksum conferido. Na imagem atual: 0 críticas e 14 altas, todas no sistema base Debian; as nossas dependências Python (`uv.lock`) estão limpas. No CI, o binário é fixado por checksum em vez de uma action de terceiros.
- **Trabalhos correlacionados:** os sites dos artigos bloquearam acesso automatizado; metadados e resumos vieram do OpenAlex. O mais próximo é Martins et al. (2020), no mesmo porto do Rio e com AIS.
- **Deck v5** com 43 slides: termos de MLOps, 2 slides de trabalhos correlacionados, visão de componentes e vulnerabilidades.

**Lição [BANCA]:** o risco das imagens estava no sistema base, não no nosso código. Medir antes de afirmar "seguro" mudou a conversa de "usamos não-root" para números e um plano de correção.

---

## Material para a banca

- A narrativa "**dataset autoral nasce em 07/11/2026**", com a justificativa: a fonte não tem histórico, então a coleta foi priorizada.
- A decisão "coletar amplo, modelar estreito" como gestão de risco, comprovada no G0: Paranaguá e Itajaí substituídos pelo Rio sem perder coleta.
- A divergência entre a documentação e o dado real como caso concreto de API instável e de validação de esquema na entrada.
- A arquitetura de coleta: container não-root, bruto imutável com checksum, lacunas medidas e nunca escondidas.
- O processo de decisão rastreável: propostas e ADRs, com aprovação explícita.
- Segurança como gate: varredura de segredos no commit e no CI, e uma fonte de dados sem termos de uso tratada com postura conservadora.
- O CI que falhou "em silêncio" (varredura parcial de 0 bytes) como exemplo de verificar a evidência e não só o status.
- O mosaico semanal dos polígonos como validação do rótulo com dado novo (P-28).
- O case do Porto de Roterdã como prova de valor do problema, com a ressalva de que o ganho é declarado pelo próprio porto.
