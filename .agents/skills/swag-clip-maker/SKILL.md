---
name: swag-clip-maker
description: Converte o cut_manifest.json aprovado em comandos determinísticos do FFmpeg, aplica presets de renderização (NVENC, loudnorm, crops verticais para Shorts e queima de legendas) e valida a integridade dos clipes finais em data/output/.
---

# Skill: swag-clip-maker

Manual operacional para renderização automatizada e montagem de clipes com aceleração por hardware.

## 🎯 Objetivo
Executar as diretrizes aprovadas no `cut_manifest.json` utilizando a engine do `FFmpeg` com máxima eficiência de GPU e garantia de qualidade de áudio e imagem.

---

## ⚙️ Regras de Composição de Comandos FFmpeg

### 1. Parâmetros Críticos de Performance
* **Posicionamento de Busca (`-ss`):**
  * Colocar `-ss <timestamp>` **antes** de `-i` para ativação do fast seeking (busca rápida por keyframes).
  * Colocar `-to <timestamp>` após o `-i` para corte de alta precisão.
* **Aceleração por Hardware:**
  * Priorizar `-c:v h264_nvenc` para placas NVIDIA (`-preset p6 -tune hq`).
  * Em caso de ausência de GPU dedicada, fazer fallback suave para `-c:v libx264 -preset fast -crf 20`.

### 2. Normalização Obrigatória de Áudio
Para evitar que sussurros fiquem inaudíveis ou gritos estourem o som do espectador:
* Inserir o filtro `-af loudnorm=I=-14:LRA=7:TP=-1.5` em todas as renderizações que não forem `-c copy`.

---

## 🎬 Construção de Comandos por Preset

### Preset A: Corte Lossless Rápido (Zero re-encode)
```bash
ffmpeg -y -ss 308.0 -to 332.0 -i "D:/Videos/OBS/gameplay.mp4" -c copy -avoid_negative_ts make_zero "data/output/clip_01_lossless.mp4"
```

### Preset B: Shorts Vertical 9:16 com Normalização de Som
Corta no centro (mira do jogador), redimensiona para 1080x1920 e nivela o áudio:
```bash
ffmpeg -y -ss 308.0 -to 332.0 -i "D:/Videos/OBS/gameplay.mp4" \
  -vf "crop=ih*(9/16):ih:(iw-ow)/2:0,scale=1080:1920" \
  -c:v h264_nvenc -preset p6 -pix_fmt yuv420p \
  -af "loudnorm=I=-14:LRA=7:TP=-1.5" \
  -c:a aac -b:a 192k \
  "data/output/clip_01_shorts.mp4"
```

### Preset C: YouTube Highlight 16:9 com Transição Suave (Fade)
```bash
ffmpeg -y -ss 308.0 -to 332.0 -i "D:/Videos/OBS/gameplay.mp4" \
  -vf "fade=t=in:st=0:d=0.5,fade=t=out:st=23.5:d=0.5" \
  -af "afade=t=in:st=0:d=0.5,afade=t=out:st=23.5:d=0.5,loudnorm=I=-14:LRA=7:TP=-1.5" \
  -c:v h264_nvenc -preset p6 -pix_fmt yuv420p \
  -c:a aac -b:a 256k \
  "data/output/clip_01_highlight.mp4"
```

---

## 🔍 Checklist de Validação Pós-Render

Após a execução do processo `FFmpeg`:
1. **Verificação de Existência:** Checar se o arquivo foi criado em `data/output/`.
2. **Checagem de Tamanho:** Confirmar que o arquivo gerado tem tamanho maior que zero bytes (`size > 100KB`).
3. **Checagem de Duração:** Inspecionar via `ffprobe` se a duração do arquivo bate com a duração requisitada no manifesto (+/- 0.5s).
4. **Alerta de Falha:** Se o código de saída for diferente de 0, reportar o erro bruto retornado pelo terminal para depuração imediata.
