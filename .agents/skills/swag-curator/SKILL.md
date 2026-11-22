---
name: swag-curator
description: Analisa a telemetria gerada por swag-audio-intel, correlaciona falas, risos e picos de áudio com as preferências do operador e constrói o manifesto final de corte (cut_manifest.json) com timestamps calibrados e margens de contexto.
---

# Skill: swag-curator

Manual operacional para curadoria de jogadas e montagem de narrativas.

## 🎯 Objetivo
Transformar o `telemetry.json` em um plano determinístico de corte (`cut_manifest.json`), selecionando os momentos mais relevantes de acordo com a intenção do operador humano (Shorts ágeis de 15s-45s ou jogadas táticas/narrativas de 1m-5m).

---

## 🧠 Heurísticas de Curadoria

### 1. Margens de Segurança de Corte (Pre-Roll & Post-Roll)
* **Pre-Roll (Antes da Ação):**
  * Para reações de susto ou kill súbito: Iniciar o corte **3 a 5 segundos antes** do pico sonoro para mostrar a aproximação e o posicionamento do jogador.
  * Para narrativas táticas: Iniciar no momento em que a conversa de planejamento começa.
* **Post-Roll (Depois da Ação):**
  * Manter o corte por **2 a 4 segundos após** a fala ou risada cessar para capturar a reação final e o silêncio de alívio.

### 2. Fusão de Eventos Próximos (Anti-Fragmentation)
* Se `evento[N+1].start - evento[N].end < 5.0 segundos`:
  * **Mesclar os dois eventos em um único clipe contínuo.**
  * Evita cortes secos e sensação de vídeo picotado.

### 3. Categorização de Formatos por Intenção

| Formato Desejado | Faixa de Duração | Critério de Seleção no Telemetry |
| :--- | :--- | :--- |
| **Shorts / TikTok / Reels** | 15s a 50s | Picos isolados com `classification: "shout_reaction"` ou `"laughter"` e falas curtas e impactantes. |
| **Jogada Completa (Clutch / Round)** | 1m a 3m | Sequência que se inicia com silêncio tenso (`abrupt_silence`), evolui para comunicação rápida e finaliza em pico de comemoração. |
| **Compilado Cômico** | 2m a 5m | Agrupamento de todos os eventos com `classification: "laughter"` ordenados cronologicamente. |

---

## 📋 Geração do Manifesto (`cut_manifest.json`)

O arquivo deve ser gerado em `data/telemetry/<match_id>_manifest.json`:
```json
{
  "source_video_path": "D:/Videos/OBS/cs2_partida_01.mp4",
  "match_id": "cs2_partida_01",
  "preset_selected": "shorts_vertical_9_16",
  "cuts": [
    {
      "clip_id": "clip_01_defuse_clutch",
      "timestamp_start": 308.0,
      "timestamp_end": 332.0,
      "duration": 24.0,
      "reason": "Reação vocal extrema no defuse com silêncio prévio",
      "target_filename": "cs2_partida_01_clip01_clutch.mp4",
      "dialogue_highlight": "Ele tá no bomb, defusando, mata ele agora!",
      "burn_subtitles": true
    }
  ]
}
```

---

## 🤝 Fluxo de Aprovação com o Operador

1. O agente apresenta a lista de candidatos a corte com título, tempo inicial/final, duração e frase dita.
2. O operador pode:
   * Ajustar o tempo de início ou término de um clipe específico.
   * Descartar clipes que não ache interessante.
   * Solicitar mudança de preset (ex: mudar de `shorts_vertical_9_16` para `youtube_highlight_16_9`).
3. Uma vez validado, o manifesto segue para a skill `swag-clip-maker`.
