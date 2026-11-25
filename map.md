# Mapa do Projeto: swag_edit

Estrutura atual do pipeline modular de edição de vídeo para League of Legends.

## Módulos (`src/`)

- `src/audio/slicer.py` — Carrega e valida `metadata.json` do bot Discord e fatia faixas `.wav` multi-track pelos `markers` de partida (read-only nos originais).
- `src/audio/normalizer.py` — Analisa energia/picos (rage) e silêncios por faixa e normaliza para `-14 LUFS` (`TP -1.0 dBTP`) com compressão suave via FFmpeg.
- `src/audio/sync.py` — Sincroniza a faixa `Mic` do vídeo OBS com a faixa `.wav` do bot Discord via correlação cruzada FFT (`scipy`), retornando offset em ms e confiança.
- `src/audio/transcriber.py` — Transcreve cada faixa `.wav` sob demanda com `faster-whisper` (RTX 3060), aplica o offset do OBS e mescla numa timeline única com nome do falante.
- `src/audio/match_detector.py` — Particiona a gravação inteira em segmentos contínuos `lobby` e `match` usando a faixa isolada do `LoL.exe` no OBS (sem descartar conversas do lobby/loading).
- `src/vision/client.py` — Extrator de keyframes (`960x540` e crop da HUD 1080p) e cliente estruturado (JSON Schema rígido) para `qwen2.5vl:7b` via Ollama local.

## Testes (`tests/`)

- `tests/test_slicer.py` — Testes unitários do contrato `metadata.json`, corte exato por sample, clamp de borda, filtro por partida e integridade read-only.
- `tests/test_normalizer.py` — Testes unitários de detecção de picos/silêncio e normalização `-14 LUFS` com proteção contra clipping.
- `tests/test_sync.py` — Testes unitários de sincronização (offset positivo, negativo com ruído, sinais sem correlação e extração via FFmpeg).
- `tests/test_transcriber.py` — Testes unitários de transcrição, aplicação de offset do OBS, merge cronológico multi-falante e exportação JSON.
- `tests/test_match_detector.py` — Testes unitários da divisão contínua `lobby`/`match`, tolerância a silêncios curtos e exportação JSON.
- `tests/test_vision_client.py` — Testes unitários do cliente Ollama VLM (envio de múltiplas imagens e JSON Schema rígido).

## Documentação

- `PLAN.md` — Roadmap oficial em 6 fases + anotações de calibração da visão local.

## Assets (`assets/`)

- `assets/avatars/`, `assets/broll/`, `assets/music/`, `assets/overlays/`, `assets/sfx/`, `assets/stickers/`, `assets/voices/`, `assets/catalog.json`
