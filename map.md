# Mapa de Arquitetura e Módulos: swag_edit

Mapeamento estruturado de todos os arquivos, pastas, interfaces e fluxos do projeto. Mantenha este documento atualizado a cada adição ou alteração.

---

## 1. Visão Geral dos Diretórios

```
swag_edit/
├── .gitignore                                      # Filtro de mídias e caches
├── AGENTS.md                                       # Regras locais do projeto e segurança
├── map.md                                          # Este arquivo (árvore viva e interfaces)
├── README.md                                       # Visão geral, setup e fluxo operacional
│
├── .agents/
│   ├── learnings.md                                # Aprendizados validados em testes reais (regras de edição/câmera)
│   └── skills/
│       ├── swag-audio-intel/                       # Protocolo de análise de áudio, Whisper large-v3-turbo e dialogue_blocks
│       ├── swag-curator/                           # Protocolo de curadoria, pre-roll MOBA e manifesto de corte
│       ├── swag-edit-director/                     # Direção criativa: 4 arquétipos, catálogo de 54 assets e títulos breves
│       ├── swag-camera-fx/                         # Câmera fluida (pan/zoom keyframes), FX e audio ducking
│       ├── swag-clip-maker/                        # Montagem e renderização FFmpeg NVENC
│       ├── ffmpeg-skill/                           # [Open-Source] kajisho5/ffmpeg-skill (42 ferramentas FFmpeg + gotchas)
│       ├── remotion-create/                        # [Open-Source] remotion-dev/skills (layout de vídeo e criação React)
│       ├── remotion-markup/                        # [Open-Source] remotion-dev/skills (crop, zoom, chroma key, SFX, transições)
│       ├── remotion-captions/                      # [Open-Source] remotion-dev/skills (legendas sincronizadas estilo TikTok)
│       └── remotion-render/                        # [Open-Source] remotion-dev/skills (renderização 1080p60)
│
├── assets/
│   ├── catalog.json                                # Inventário semântico dos assets locais
│   ├── sfx/                                        # Efeitos sonoros curtos por categoria (.wav/.mp3)
│   ├── music/                                      # Trilhas de fundo leves (.mp3/.wav)
│   ├── overlays/                                   # Memes green-screen (.mp4) e overlays (.png)
│   ├── stickers/                                   # Figurinhas PNG de reação acopladas às legendas (felicidade/tristeza/susto_erro/risada)
│   ├── avatars/                                    # Avatares PNGTuber (5 amigos × 8 expressões RGBA + cast.json)
│   ├── voices/                                     # Amostras vocais (5-15s) para reconhecimento neural WeSpeaker
│   └── broll/                                      # Vídeos de apoio para split-screen 9:16 (.mp4)
│
├── data/
│   ├── cache/                                      # Áudios temporários (.wav mono) e dados voláteis
│   ├── telemetry/                                  # Manifestos de telemetria brutos (telemetry.json)
│   └── output/                                     # Clipes finais renderizados (.mp4)
│
├── templates/
│   ├── ffmpeg_presets.json                         # Presets técnicos (9:16 35/65, blur, zoom, 16:9 Desktop, Lossless)
│   ├── edit_recipes.json                           # Receitas criativas (banter podcast, action hype, split-screen)
│   └── style_guide.json                            # Design System fixo + 4 arquétipos (resenha, outplay, reação, gameplay)
│
├── pyproject.toml                                  # Configuração Python 3.12 e dependências (uv)
├── src/
│   ├── audio_intel/
│   │   ├── __init__.py                             # Exports públicos do pacote audio_intel
│   │   ├── extractor.py                            # Extração read-only de WAV 16kHz mono via FFmpeg
│   │   ├── analyzer.py                             # Análise de RMS dBFS, picos, tensão e silêncio abrupto
│   │   ├── transcriber.py                          # Transcrição local faster-whisper large-v3-turbo e dialogue_blocks
│   │   ├── voiceprint.py                           # Reconhecimento neural de voz (sherpa-onnx + WeSpeaker ResNet34-LM)
│   │   ├── diarizer.py                             # Identificação de voz (prioriza Voiceprint real; fallback clustering)
│   │   └── cli.py                                  # Entrada CLI que gera *_telemetry.json e --enroll-voice
│   └── clip_maker/
│       ├── __init__.py                             # Exports públicos do pacote clip_maker
│       ├── assets.py                               # Catálogo de assets, auto-scan recursivo, receitas e starter SFX
│       ├── camera.py                               # Câmera fluida (pan/zoom keyframes, crop_x_anchor, shake, bw_flash)
│       ├── builder.py                              # Montagem FFmpeg multi-input (SFX, música+ducking, overlay, split, ass)
│       ├── subtitles.py                            # Gerador de legendas .ass para Shorts (9:16) e Desktop (16:9)
│       ├── compiler.py                             # Concatenação lossless de clipes em vídeo único
│       ├── renderer.py                             # Execução NVENC/fallback, receitas e checklist pós-render
│       └── cli.py                                  # Entrada CLI (--preset, --recipe, --compile, --scan-assets)
│
└── tests/
    ├── test_analyzer.py                            # Testes unitários com áudio sintético
    └── test_clip_maker.py                          # Testes unitários dos comandos FFmpeg e validação
├── studio/                                         # Motor visual Remotion (React/TS 1080p60)
│   ├── package.json                                # Dependências Remotion 4.0.545
│   └── src/
│       ├── Root.tsx                                # Registro das composições Remotion
│       └── SwagShort.tsx                           # Composição 9:16 60fps (blur_wide, victor_crop, spring zoom, legendas, SFX)
```

---

## 2. Descrição Detalhada dos Componentes

### 2.1 Raiz e Governança
* [.gitignore](.gitignore): Bloqueia o versionamento acidental de arquivos pesados (`*.mp4`, `*.mkv`, `*.wav`) e caches.
* [AGENTS.md](AGENTS.md): Normas estritas de execução: zero vídeo bruto no LLM, integridade dos arquivos originais e exigência de aceleração NVENC.
* [map.md](map.md): Registro centralizado de arquitetura para alinhamento rápido de contexto.
* [README.md](README.md): Manual de uso do projeto com fluxograma e comandos rápidos.

### 2.2 Skills dos Agentes (`.agents/skills/`)
* [swag-audio-intel/SKILL.md](.agents/skills/swag-audio-intel/SKILL.md):
  * **Responsabilidade:** Extrair áudio da gravação, rodar Whisper com timestamps de palavras, calcular envelope RMS (dB) e classificar picos vocais (grito, riso, interrupção).
  * **Saída esperada:** `data/telemetry/<match_id>_telemetry.json`.
* [swag-curator/SKILL.md](.agents/skills/swag-curator/SKILL.md):
  * **Responsabilidade:** Analisar a telemetria sob as preferências do operador humano (duração curta de 15s-45s vs. narrativa de 1m-5m), calcular margens de respiro (pre-roll e post-roll) e gerar o manifesto final de cortes.
  * **Saída esperada:** `data/telemetry/<match_id>_manifest.json`.
* [swag-clip-maker/SKILL.md](.agents/skills/swag-clip-maker/SKILL.md):
  * **Responsabilidade:** Traduzir os cortes aprovados em comandos exatos de `FFmpeg`, aplicando normalização de áudio, legendas dinâmicas ou cortes sem re-encode (`-c copy`).

### 2.3 Templates e Presets (`templates/`)
* [templates/ffmpeg_presets.json](templates/ffmpeg_presets.json): Catálogo de perfis de renderização contendo filtros de áudio, codecs de vídeo (NVENC), aspect ratios e parâmetros de qualidade (CRF / Bitrate).

### 2.4 Módulos Executáveis (`src/`)
* **`src/audio_intel/`**
  * [extractor.py](src/audio_intel/extractor.py): Resolve o binário FFmpeg (sistema ou `imageio-ffmpeg`) e extrai WAV 16kHz mono priorizando faixa de microfone (`0:a:1`) com fallback para master (`0:a:0`).
  * [analyzer.py](src/audio_intel/analyzer.py): Calcula envelope RMS em dBFS (janelas 500ms / salto 250ms), detecta gritos, silêncio de tensão (clutch) e quedas abruptas (>20 dB em 100ms).
  * [transcriber.py](src/audio_intel/transcriber.py): Executa `faster-whisper` (`cuda/float16` ou `cpu/int8`) e alinha transcrições aos eventos detectados.
  * [cli.py](src/audio_intel/cli.py): Orquestrador CLI que grava `data/telemetry/<match_id>_telemetry.json` e limpa o cache WAV por padrão.
* **`src/clip_maker/`**
  * [builder.py](src/clip_maker/builder.py): Carrega `templates/ffmpeg_presets.json` e monta comandos FFmpeg determinísticos (`-ss` antes de `-i`, `-t` após `-i`, `filter_complex` para blur 9:16, `h264_nvenc` CQ 16, `loudnorm`, fades e queima de `.ass`).
  * [subtitles.py](src/clip_maker/subtitles.py): Gera arquivos `.ass` estilizados com margens seguras para UI do TikTok/Shorts (`9:16`) ou Desktop (`16:9`).
  * [compiler.py](src/clip_maker/compiler.py): Concatena clipes renderizados em um vídeo compilado único via concat demuxer (`-c copy`).
  * [renderer.py](src/clip_maker/renderer.py): Executa os cortes com fallback automático `h264_nvenc` -> `libx264`, integra geração/limpeza de `.ass`, compilação opcional e valida existência, tamanho (`>100KB`) e duração (`+/-0.5s`).
  * [cli.py](src/clip_maker/cli.py): Orquestrador CLI com suporte a `--preset`, `--compile`, `--list-presets` e `--dry-run`.

---

## 3. Contratos de Dados (Interfaces)

### 3.1 Contrato da Telemetria (`telemetry.json`)
Gerado pela skill `swag-audio-intel`:
```json
{
  "source_video_path": "string",
  "match_id": "string",
  "duration_seconds": 1200.0,
  "events": [
    {
      "id": "event_001",
      "timestamp_start": 45.2,
      "timestamp_end": 58.8,
      "peak_rms_db": -5.1,
      "classification": "shout_reaction",
      "transcription": "texto falado aqui",
      "abrupt_silence": false
    }
  ],
  "dialogue_blocks": [
    {
      "id": "dlg_001",
      "timestamp_start": 10.0,
      "timestamp_end": 28.5,
      "duration": 18.5,
      "has_peak_event": false,
      "text": "conversa contínua do grupo em volume normal"
    }
  ]
}
```

### 3.2 Contrato do Manifesto de Corte (`cut_manifest.json`)
Gerado pela skill `swag-curator`:
```json
{
  "source_video_path": "string",
  "match_id": "string",
  "preset_selected": "youtube_highlight_16_9",
  "cuts": [
    {
      "clip_id": "clip_01",
      "timestamp_start": 42.0,
      "timestamp_end": 61.0,
      "duration": 19.0,
      "reason": "Eliminação dupla + reação vocal intensa",
      "target_filename": "clip_01_double_kill.mp4",
      "dialogue_highlight": "texto falado no pico",
      "burn_subtitles": false
    }
  ]
}
```
