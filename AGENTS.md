# Diretrizes do Projeto: swag_edit

Regras e padrões locais para o desenvolvimento e operação do pipeline de automação de vídeo `swag_edit`. Este documento especializa as regras globais e governa a colaboração entre operador humano e agente.

---

## 1. Princípios Absolutos de Arquitetura

1. **Zero Vídeo Bruto no LLM:** 
   - Nunca carregar ou decodificar streams completos de vídeo para envio a modelos de linguagem.
   - Toda extração pesada ocorre localmente via ferramentas nativas (`FFmpeg`, `OpenCV`, `faster-whisper`).
   - Apenas metadados leves (`JSON` de telemetria com timestamps, métricas sonoras e transcrições de áudio) chegam ao contexto do agente.

2. **Desacoplamento por Camadas:**
   - **Camada 1 (Telemetria):** Extração estritamente determinística de áudio, picos de volume e fala.
   - **Camada 2 (Curadoria):** Raciocínio contextual e geração do manifesto de cortes (`cut_manifest.json`).
   - **Camada 3 (Renderização):** Execução do manifesto via `FFmpeg` com templates pré-configurados.

3. **Integridade de Mídia (Segurança Máxima):**
   - Os arquivos de vídeo originais (gravações de gameplay) são estritamente **read-only**.
   - É terminantemente proibido mover, renomear, sobrescrever ou deletar arquivos de vídeo de origem.
   - Todas as saídas de vídeo devem ser geradas em `data/output/` com sufixos identificadores (`_clip01`, `_shorts`, etc.).

4. **Aceleração por Hardware Obrigatória:**
   - Renderizações e encodes via `FFmpeg` devem priorizar encoders de hardware (ex: `h264_nvenc` para GPUs NVIDIA ou `h264_qsv` para Intel).
   - Cortes simples sem filtros ou legendas devem usar stream-copy (`-c copy`) para tempo de execução quase instantâneo.

---

## 2. Padrão de Trabalho do Operador (Humano + Agente)

* **Comunicação:** Direta, técnica, em Português do Brasil.
* **Manifestos como Contrato:** Nenhuma renderização deve iniciar sem um `cut_manifest.json` validado. O operador pode inspecionar, adicionar ou remover cortes do manifesto antes de autorizar a renderização.
* **Sincronia com `map.md`:** Toda criação ou modificação de módulo, script, template ou skill deve ser imediatamente refletida no [map.md](map.md).

---

## 3. Estrutura de Skills do Projeto

As automações e manuais operacionais residem em `.agents/skills/`:
- `swag-audio-intel`: Protocolos de extração sonora, análise de RMS/Pitch e Whisper local.
- `swag-curator`: Regras para identificação de jogadas (curtas vs. narrativas) e montagem de manifestos.
- `swag-clip-maker`: Engenharia de comandos FFmpeg, manipulação de filtros e execução de templates.
