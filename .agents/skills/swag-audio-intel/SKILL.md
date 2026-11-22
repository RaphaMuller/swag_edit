---
name: swag-audio-intel
description: Extrai faixas de áudio de gameplays com FFmpeg, detecta picos sonoros em dB (RMS), analisa dinâmica vocal (gritos, risadas, silêncios abruptos) e executa transcrição local com faster-whisper gerando o manifesto telemetry.json.
---

# Skill: swag-audio-intel

Manual operacional para extração de telemetria sonora e verbal sem decodificação de imagem.

## 🎯 Objetivo
Transformar uma gravação pesada de gameplay em um relatório leve de dados temporais (`telemetry.json`), identificando onde ocorreram reações emocionais intensas e o que foi dito em cada momento.

---

## 🛠️ Procedimento Operacional

### 1. Extração do Áudio Bruto (Isolamento da Faixa)
Se a gravação do OBS tiver múltiplas faixas de áudio:
* **Faixa 1 (`0:a:0`):** Áudio do jogo / Desktop.
* **Faixa 2 (`0:a:1`):** Microfone do jogador.

Comando para extração otimizada para análise (16kHz, mono, PCM 16-bit):
```bash
ffmpeg -y -i "<source_video.mp4>" -map 0:a:1? -map 0:a:0 -ac 1 -ar 16000 "data/cache/<match_id>_mic.wav"
```
*(Se houver faixa dedicada de mic, extrai ela; caso contrário, faz fallback para a faixa master).*

---

### 2. Análise de Picos Sonoros e Dinâmica Vocal (Python)
Utilizando `librosa` ou `scipy`:
1. **Janelamento:** Janelas de 500ms com salto de 250ms.
2. **Cálculo de RMS (Root Mean Square):** Converter amplitude para dBFS (`20 * log10(rms)`).
3. **Detecção de Picos:**
   * **Limiar Alto (Grito/Reação):** `RMS > -10 dBFS`.
   * **Limiar Médio (Conversa animada/Risada):** `-18 dBFS < RMS <= -10 dBFS`.
   * **Silêncio/Tensão (Clutch):** `RMS < -35 dBFS` por mais de 4 segundos contínuos antes de um pico.
4. **Corte Abrupto de Fala:** Queda de energia superior a 20 dB em menos de 100ms após fala contínua (sinal de morte súbita ou susto).

---

### 3. Transcrição com `faster-whisper`
1. Carregar modelo local:
   * **GPU recomendada:** Modelo `small` ou `medium` com `compute_type="float16"`.
   * **CPU fallback:** Modelo `base` com `compute_type="int8"`.
2. Habilitar `word_timestamps=True` para obter o tempo exato de cada palavra.
3. Alinhar segmentos de texto aos intervalos onde foram detectados picos de áudio.

---

### 4. Geração do Contrato (`telemetry.json`)
Salvar em `data/telemetry/<match_id>_telemetry.json`:
```json
{
  "source_video_path": "D:/Videos/OBS/cs2_partida_01.mp4",
  "match_id": "cs2_partida_01",
  "duration_seconds": 2145.0,
  "events": [
    {
      "id": "evt_001",
      "timestamp_start": 312.4,
      "timestamp_end": 328.0,
      "peak_rms_db": -5.4,
      "classification": "shout_reaction",
      "transcription": "Ele tá no bomb, defusando, mata ele agora!",
      "abrupt_silence": true
    },
    {
      "id": "evt_002",
      "timestamp_start": 740.0,
      "timestamp_end": 755.2,
      "peak_rms_db": -12.1,
      "classification": "laughter",
      "transcription": "Mano olha como aquele cara morreu kkkkk",
      "abrupt_silence": false
    }
  ]
}
```

---

## ⚠️ Regras de Segurança
* Nunca commitar arquivos `.wav` gerados em `data/cache/`.
* Limpar o arquivo `.wav` temporário após a geração do `telemetry.json` se o espaço em disco for crítico.
