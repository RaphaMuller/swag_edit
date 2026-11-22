---
name: swag-camera-fx
description: Controle de câmera fluida em tela cheia 9:16 (pan sob gatilho, zoom orgânico no erro/clímax, retorno ao POV), FX de impacto e audio ducking automático (sidechaincompress) no FFmpeg.
---

# Skill: swag-camera-fx

Manual operacional para manter o foco visual equilibrado em jogos multi-personagem (MOBA/LoL) sem tempo morto.

## 🎯 Regra de Ouro de Enquadramento e Ritmo

1. **Tela Cheia Vertical (`shorts_vertical_9_16`):** sem webcam, priorizar 100% da tela vertical (`1080x1920`) sem HUD.
2. **Proibido Perseguição em Tempo Morto:** durante o setup normal, manter a câmera estável no **POV (seu campeão) ou centro da luta** — nunca ficar focando um amigo enquanto nada acontece.
3. **Movimento Sob Gatilho (4 tempos):**
   * **Tempo 1 (Setup):** câmera estável no POV/luta.
   * **Tempo 2 (Antecipação — `0.8s` a `1.5s` antes do gatilho):** pan suave deslocando o foco até o protagonista da cena.
   * **Tempo 3 (Clímax / Erro):** aplicar **zoom orgânico** no segundo exato do erro ou jogada para explicitar a cena de forma engraçada/clara.
   * **Tempo 4 (Respiro):** retornar suavemente para o plano aberto / POV enquanto a call do Discord reage.
4. **Verificação Visual Prévia:** quando a fala for sobre um amigo, sempre extrair keyframes leves (`fps=1/3`) antes de montar `camera_keyframes`.

---

## 🎥 Controles no `cut_manifest.json`

### 1. Deslocamento Rápido (`crop_x_anchor`)
`"left"` (`x = 0.22`) | `"center"` (`x = 0.50`) | `"right"` (`x = 0.80`).

### 2. Pan & Zoom Fluido (`camera_keyframes`)
```json
"camera_keyframes": [
  { "t": 0.0,  "x": 0.50, "y": 0.50, "zoom": 1.00 },
  { "t": 15.2, "x": 0.50, "y": 0.50, "zoom": 1.00 },
  { "t": 16.3, "x": 0.92, "y": 0.50, "zoom": 1.28 },
  { "t": 18.2, "x": 0.55, "y": 0.50, "zoom": 1.00 }
]
```

### 3. FX de Impacto (`fx_cues`)
* `screen_shake`: tremor curto (`0.25–0.4s`) em explosões ou one-shots.
* `bw_flash`: flash preto e branco (`1.0–1.5s`) em falhas cômicas / `fake_outplay`.
* `zoom_punch`: destaque visual rápido sincronizado com SFX `hit_forte`.

### 4. Audio Ducking (`bg_music.ducking: true`)
Ativa `sidechaincompress` usando a voz do Discord como gatilho. Evitar fazer loop de hooks musicais muito curtos; usar faixas com duração compatível ao clipe.
