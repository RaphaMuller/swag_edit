# Plano de Execução: swag_edit (League of Legends)

Roadmap modular construído passo a passo, com testes automatizados em cada etapa e meta de acurácia 95%+.

---

## Fase 1 — Áudio & Sincronia (Tópico 1) — [CONCLUÍDA]

- [x] `src/audio/slicer.py` — Fatiamento multi-track read-only via `metadata.json` (`wavPath` e `file`).
- [x] `src/audio/normalizer.py` — Normalização `-14 LUFS` (`TP -1.0 dBTP`), compressão suave de rage e detecção de picos/silêncios.
- [x] `src/audio/sync.py` — Sincronização OBS (`Mic` faixa `0:a:1`) × Bot Discord via FFT cross-correlation (`scipy`).
- [x] `src/audio/transcriber.py` — `faster-whisper` (`large-v3-turbo`, RTX 3060) sob demanda, palavra por palavra em ms + nome do falante.
- [x] `src/audio/match_detector.py` — Divisão contínua `lobby` / `match` usando a faixa `LoL.exe` (`0:a:2`), preservando 100% das conversas.
- [x] Validação real em vídeo do OBS + bot Discord (24 testes unitários passando).

---

## Fase 2 (Ordem Atual) — Visão Local LoL (`qwen2.5vl:7b`) (Tópicos 3 & 4) — [EM ANDAMENTO]

- [x] Ollama + `qwen2.5vl:7b` validado na RTX 3060 (~2.5s–4.1s/chamada em `960x540`).
- [x] `src/vision/client.py` + `tests/test_vision_client.py` — Extrator de keyframes (`960x540` + crop HUD 1080p) e cliente JSON Schema rígido.
- [x] Smoke tests iniciais nos 4 cenários reais (`2026-11-24 21-45-58.mp4`): cartas, compra de item, habilidade no HUD e dano/burst.
- [ ] **Calibração necessária (próximo passo):** enviar **mais contexto/detalhes** no prompt e **sequência com mais frames** (ex: 3–4 frames ao redor do evento) para melhorar a precisão das coordenadas (`mouse_xy` chutou centro `0.5, 0.5`; alvo de burst precisa ser mais cirúrgico no campeão específico).
- [ ] `src/vision/detectors.py` + `tests/test_vision.py` — Empacotar os 4 detectores calibrados + benchmark de acurácia em frames rotulados.

---

## Fase 3 — Câmera & Zoom Suave (Tópico 2) — [PENDENTE]

- [ ] `src/camera/zoom.py` — Curvas suaves (easing), travas anti-*bumping* (duração/velocidade mín e máx), tradução de `[target_x, target_y, scale]` para FFmpeg / Kdenlive.
- [ ] `tests/test_zoom.py` — Testes matemáticos de suavidade, limites de borda e render de clipe curto com alvo vindo da LLM.

---

## Fase 4 — Especialistas & `cut_manifest.json` (Tópicos 5, 6 & 7) — [PENDENTE]

- [ ] Especialista de Diálogos & Continuidade (sobre `transcript.json` + segmentos `lobby`/`match`).
- [ ] Especialista de Memes/SFX (sobre `assets/catalog.json` com regras de intenção e cooldown).
- [ ] Revisor Final — Consolida o quebra-cabeça sem conflitos de timing e gera o `cut_manifest.json` validado.

---

## Fase 5 — Render, Kdenlive & Localhost Visual — [PENDENTE]

- [ ] Exportador `.kdenlive` (MLT XML) + render direto via FFmpeg NVENC.
- [ ] Painel `localhost` para preview de assets/memes, aprovação de cortes e envio de escolhas no prompt.

---

## Fase 6 — Golden Dataset & Calibração (Meta 95%+) — [PENDENTE]

- [ ] Comparar o `cut_manifest.json` gerado pelo pipeline contra o vídeo editado manualmente pelo operador.
- [ ] Ajustar prompts, thresholds e testes de regressão até atingir 95%+ nos critérios objetivos.
