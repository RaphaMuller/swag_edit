# Mapa do Projeto: swag_edit

Estrutura atual do pipeline modular Audio-First para descoberta, curadoria contextual e recorte de gameplays.

## Módulos Homologados (`src/audio/`)

- `src/audio/__init__.py` — Exportação pública da camada de áudio.
- `src/audio/slicer.py` — Carrega e valida `metadata.json` do bot Discord e fatia faixas `.wav` multi-track pelos `markers` de partida (read-only nos originais).
- `src/audio/normalizer.py` — Analisa energia/picos (rage) e silêncios (`TrackEnergyReport`) por faixa e normaliza para `-14 LUFS` (`TP -1.0 dBTP`) com compressão suave via FFmpeg.
- `src/audio/sync.py` — Sincroniza a faixa `Mic` (`0:a:1`) do vídeo OBS com a faixa `.wav` do bot Discord via correlação cruzada FFT (`scipy`), retornando `offset_ms` e `confidence`.
- `src/audio/match_detector.py` — Particiona a gravação inteira em segmentos contínuos `lobby` e `match` usando a faixa isolada do `LoL.exe` (`0:a:2`), sem descartar conversas do lobby/loading.
- `src/audio/transcriber.py` — Transcreve cada faixa `.wav` sob demanda com `faster-whisper` (`large-v3-turbo`, CUDA), aplica o offset do OBS e mescla numa timeline única palavra por palavra com nome do falante (`WordTimestamp`, `TranscriptLine`, `MatchTranscript`).

## Próximos Módulos Previstos no MVP

- **Fusão de Sinais Sonoros (`audio_timeline`):** Agregação determinística de transcrição + picos/silêncios + `voice_overlap` + intensidade do `LoL.exe` (detalhado em `PLAN.md`).
- **Curadoria Contextual (Subagents + Playbook):** Base `.agents/context/` e esteira Minerador → Arquiteto de Progressão → Crítico de Retenção 2s.
- **Empacotador Lossless (`scene_payload.json`):** Extração FFmpeg `-c copy` com margem de keyframe e serialização do contrato de cenas para motores externos.

## Testes Unitários (`tests/`)

- `tests/test_slicer.py` — Testes unitários do contrato `metadata.json`, corte exato por sample, clamp de borda, filtro por partida e integridade read-only.
- `tests/test_normalizer.py` — Testes unitários de detecção de picos/silêncio e normalização `-14 LUFS` com proteção contra clipping.
- `tests/test_sync.py` — Testes unitários de sincronização (offset positivo, negativo com ruído, sinais sem correlação e extração via FFmpeg).
- `tests/test_match_detector.py` — Testes unitários da divisão contínua `lobby`/`match`, tolerância a silêncios curtos e exportação JSON.
- `tests/test_transcriber.py` — Testes unitários de transcrição, aplicação de offset do OBS, merge cronológico multi-falante e exportação JSON.

## Documentação, Skills & Dados

- `AGENTS.md` — Diretrizes globais/locais de arquitetura e segurança de mídia (`read-only`).
- `PLAN.md` — Roadmap oficial do MVP Audio-First e progressão por fases.
- `README.md` — Visão geral e instruções de operação do repositório.
- `.agents/skills/` — Skills operacionais do pipeline (`swag-curator`, `ffmpeg-skill`, `remotion-*`).
- `assets/` — Catálogo local de mídias auxiliares (`avatars/`, `broll/`, `music/`, `overlays/`, `sfx/`, `stickers/`, `voices/`, `catalog.json`).
- `data/` — Outputs, execuções e telemetrias de sessões (`output/`, `session_2026-11-26/`, `test_run/`, `vision_smoke/`).
