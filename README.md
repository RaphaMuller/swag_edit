# swag_edit

Pipeline inteligente e modular para automação de cortes e edição de gameplays, integrando telemetria de áudio local (`FFmpeg`, `faster-whisper`, análise vocal) com curadoria assistida por agentes no chat do Antigravity.

---

## 🎯 Objetivo

Eliminar o trabalho manual de decodificação e varredura visual em vídeos longos de gameplay:
1. Extração rápida de áudio e telemetria (picos de volume, gritos, risos e transcrições com timestamps).
2. Curadoria conversacional no chat: você e o agente decidem o ritmo dos cortes (plays curtas de 30s ou narrativas de até 5min).
3. Renderização determinística via `FFmpeg` com aceleração por hardware (NVENC).

---

## 🏗️ Arquitetura do Fluxo

```
[Gravação de Gameplay (OBS / D:)]
               │
               ▼
   [swag-audio-intel] ─────────── (Extração de áudio, picos dB e Whisper local)
               │
               ▼
     [telemetry.json] ─────────── (Metadados leves enviados ao Chat)
               │
               ▼
      [swag-curator]  ─────────── (Operador + Agente filtram e validam momentos)
               │
               ▼
    [cut_manifest.json] ───────── (Manifesto final com timestamps de corte)
               │
               ▼
    [swag-clip-maker] ─────────── (Execução do render FFmpeg com NVENC)
               │
               ▼
   [data/output/*.mp4] ────────── (Vídeos prontos para publicação)
```

---

## 📂 Organização do Repositório

Consulte o [map.md](map.md) para a descrição minuciosa de cada diretório e contrato de interface.

* **[.agents/skills/](.agents/skills/)**: Conjunto de skills operacionais para o agente Antigravity.
* **[data/](data/)**: Diretório de staging para caches (`cache/`), telemetrias (`telemetry/`) e vídeos renderizados (`output/`).
* **[templates/](templates/)**: Presets configuráveis de renderização (Shorts 9:16, Compilações 16:9, Lossless Copy).
* **[AGENTS.md](AGENTS.md)**: Regras fundamentais de segurança de arquivos e limites de contexto.

---

## ⚡ Pré-requisitos do Sistema

* **Python 3.10+**
* **FFmpeg** instalado e adicionado ao `PATH` do Windows (com suporte a `h264_nvenc` recomendado para GPUs Nvidia).
* **Git** configurado.

---

## 🚀 Como Operar (Fluxo de Trabalho)

1. **Passo 1 (Telemetria):** Indique o caminho do arquivo gravado no chat (ex: `D:/Videos/OBS/partida.mp4`). A skill `swag-audio-intel` extrai o áudio e gera o `telemetry.json`.
2. **Passo 2 (Curadoria):** No chat, solicite o estilo desejado (ex: *"Quero 3 shorts de momentos engraçados e 1 compilado das jogadas mais tensas"*). A skill `swag-curator` formula o `cut_manifest.json`.
3. **Passo 3 (Renderização):** A skill `swag-clip-maker` compõe os comandos FFmpeg e gera os clipes em `data/output/`.
