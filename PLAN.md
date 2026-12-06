# Plano de Execução e Progressão: swag_edit (MVP Audio-First)

Documento oficial de progressão do pipeline `swag_edit` — focado em **inteligência de áudio local + decisão contextual por Subagents** para recorte automático de partidas (15 a 30 min) com foco em retenção (regra dos 2 segundos iniciais) e progressão de cena.

---

## Visão e Tese do MVP

- **Custo zero de visão pesada:** Cortar partidas longas baseando-se 100% em telemetria de áudio local (`OBS` + `Discord` + `faster-whisper`), mantendo todos os arquivos originais estritamente `read-only`.
- **Onde está o valor real (50%+ da edição):** O maior gargalo não é aplicar efeitos visuais, e sim identificar **pontos de atenção nos primeiros 2 segundos** (gancho imediato em vídeos curtos) e conectar **progressão narrativa entre cenas**.
- **Contrato de saída do `swag_edit`:** Entregar os clipes pré-recortados sem perda (`-c copy`) acompanhados de um payload estruturado (`scene_payload.json`) pronto para consumo manual ou por um motor externo de edição (ex.: Remotion, Kdenlive ou repositório futuro).

---

## Fase 1 — Captura Padronizada — [CONCLUÍDA / HOMOLOGADA]

- [x] Padronização de gravação no OBS (1080p60, faixas de áudio isoladas: `0:a:1` Mic do operador, `0:a:2` `LoL.exe`).
- [x] Coleta multi-track no Discord via bot local (`.wav` individual por participante + `metadata.json` com `markers` de partida).

---

## Fase 2 — Base de Áudio & Sincronia (`src/audio/`) — [CONCLUÍDA / HOMOLOGADA]

- [x] `src/audio/slicer.py` — Fatiamento multi-track read-only via `metadata.json` (`wavPath` e `file`).
- [x] `src/audio/normalizer.py` — Análise de energia/picos (rage) e silêncios (`TrackEnergyReport`) + normalização `-14 LUFS` (`TP -1.0 dBTP`).
- [x] `src/audio/sync.py` — Sincronização OBS (`Mic` `0:a:1`) × `.wav` do bot Discord via correlação cruzada FFT (`scipy`), retornando `offset_ms` e `confidence`.
- [x] `src/audio/match_detector.py` — Divisão contínua da gravação em segmentos `lobby` e `match` usando a faixa `LoL.exe` (`0:a:2`), preservando 100% das conversas.
- [x] `src/audio/transcriber.py` — Transcrição local por faixa via `faster-whisper` (`large-v3-turbo`, GPU CUDA), palavra por palavra em ms (`WordTimestamp`), alinhada ao timeline do OBS e mesclada por falante.
- [x] Suíte unitária validada (`24 passed` em `tests/test_*.py`).

---

## Fase 3 — Fusão Determinística de Sinais de Áudio (MVP Etapa 1) — [PENDENTE]

- [ ] Cruzamento unificado por partida (`audio_timeline.json`): combinar falas palavra por palavra (`transcriber`), picos vocais/risadas/rage e quedas de silêncio por participante (`normalizer`), sobreposição de vozes (`voice_overlap`) e curva de intensidade sonora do jogo (`LoL.exe` `0:a:2`).
- [ ] Compressão de transcrições longas em janelas densas de eventos sonoros para leitura enxuta pelos agentes.

---

## Fase 4 — Curadoria Contextual em Subagents & Memória de Nicho (MVP Etapa 2) — [PENDENTE]

- [ ] Base viva de contexto do canal/grupo (`.agents/context/`): perfil dos participantes na call, gírias internas, padrões de humor, arquétipos de jogada (ex.: *promessa confiante → falha seca*, *zika instantânea*, *escalada de build*) e anti-padrões (grito vazio sem contexto).
- [ ] **Subagent 1 — Minerador de Sinais (Scout):** seleciona candidatos brutos combinando falas + reação coletiva + picos do `LoL.exe`.
- [ ] **Subagent 2 — Arquiteto de Progressão:** conecta cenas dependentes em arcos narrativos (`setup` → `desenvolvimento/luta` → `payoff`) e classifica o destino (`short_standalone` vs. `longform_progression`).
- [ ] **Subagent 3 — Crítico de Retenção (Regra dos 2s):** refina `in_ms` e `out_ms` na palavra exata do `WordTimestamp` para garantir gancho nos primeiros 2 segundos e corte limpo no clímax/risada.
- [ ] Ciclo de calibração assistida com feedback real do operador rumo a alta taxa de acerto em decisões "virais"/viáveis.

---

## Fase 5 — Recorte Lossless & Payload de Cena (MVP Etapa 3) — [PENDENTE]

- [ ] Extrator FFmpeg lossless (`-c copy` com margem de keyframe controlada + timestamps exatos de trim) salvando os clipes brutos em `data/output/<sessao>/<partida>/` (originais estritamente `read-only`).
- [ ] Contrato e serializador `scene_payload.json` contendo arcos de progressão, função narrativa de cada cena, falantes dominantes, palavras re-indexadas ao clipe (`captions_words`) e `editing_hints` prontos para o próximo passo (uso manual ou motor de edição externo).

---

## Fora do Escopo Atual (Pós-MVP / Outro Motor)

- Detecção visual pesada, zoom/shake hardcoded e renderização final com overlays/memes ficam delegados ao futuro motor/repositório de edição que consumirá o `scene_payload.json`.
