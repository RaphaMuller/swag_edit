---
name: swag-camera-fx
description: Controle de câmera fluida (pan/zoom por keyframes, crop_x_anchor para jogadas fora do centro), FX de impacto (screen_shake, bw_flash, zoom_punch) e audio ducking automático (sidechaincompress) no FFmpeg.
---

# Skill: swag-camera-fx

Manual operacional para manter o foco visual correto em jogos multi-personagem (MOBA/LoL) sem cortes bruscos.

## 🎯 Regra de Ouro de Enquadramento
Antes de aplicar crop vertical (`shorts_splash_35_65` ou `shorts_vertical_9_16`) em uma jogada protagonizada por um amigo na call:
1. Extrair keyframes leves (`fps=1/3`) da janela do corte em `data/cache/`.
2. Verificar onde está o protagonista (`left`, `center`, `right` ou em movimento).
3. Definir `crop_x_anchor` (estático deslocado) **ou** `camera_keyframes` (pan fluido acompanhando a luta).

---

## 🎥 Controles no `cut_manifest.json`

### 1. Deslocamento Rápido (`crop_x_anchor`)
Use quando a ação fica concentrada em um lado da lane:
* `"left"` (`x = 0.22`) | `"center"` (`x = 0.50`) | `"right"` (`x = 0.80`).

### 2. Pan & Zoom Fluido (`camera_keyframes`)
Interpola suavemente entre coordenadas normalizadas `(x, y)` em `[0.0, 1.0]`:
```json
"camera_keyframes": [
  { "t": 0.0,  "x": 0.45, "y": 0.50, "zoom": 1.00 },
  { "t": 22.0, "x": 0.85, "y": 0.50, "zoom": 1.15 },
  { "t": 28.0, "x": 0.72, "y": 0.50, "zoom": 1.00 }
]
```

### 3. FX de Impacto (`fx_cues`)
* `screen_shake`: tremor curto (`0.25–0.4s`) em explosões ou one-shots.
* `bw_flash`: flash preto e branco (`1.0–1.5s`) em falhas cômicas / `fake_outplay`.
* `zoom_punch`: destaque visual rápido sincronizado com SFX `hit_forte`.

### 4. Audio Ducking Automático (`bg_music.ducking: true`)
Ativa `sidechaincompress` usando a voz do Discord como gatilho: a música abaixa automaticamente quando alguém fala e volta nas pausas.
