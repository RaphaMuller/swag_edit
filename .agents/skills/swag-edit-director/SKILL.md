---
name: swag-edit-director
description: Direção criativa de edição: aplica os 4 arquétipos de templates/style_guide.json (resenha, outplay, reacao_espontanea, gameplay_padrao), gera títulos curtos de boas-vindas (2-5 palavras) e seleciona SFX, música em 3 atos e overlays reais de assets/catalog.json.
---

# Skill: swag-edit-director

Manual operacional para dirigir edições com identidade consistente e sem poluir a call do Discord.

## 🎯 Objetivo
Ler `templates/style_guide.json`, `assets/catalog.json` e `templates/edit_recipes.json` para enriquecer o `cut_manifest.json` respeitando os limites fluidos do canal.

---

## 🧭 Os 4 Arquétipos Editoriais (`templates/style_guide.json`)

1. **`resenha` (Papo de Amigos / Discord):**
   * Call 100% protagonista + música leve constante (`-26 dB`) + legendas `.ass` contínuas + SFX sutil só na punchline.
2. **`outplay` (Jogada ou Fake Outplay — Arco em 3 Atos):**
   * **Ato 1 (Buildup):** música entra crescendo (`fade_in_sec: 3.0`) durante o setup da jogada.
   * **Ato 2 (Clímax / Quebra):** `cut_at_sec` corta a música seco no erro ou impacto + dispara SFX (`sfx_boom` ou SFX de falha).
   * **Ato 3 (Respiro Humano):** áudio do Discord liberado 100% com a risada/feedback dos amigos encerrando o corte.
3. **`reacao_espontanea` (Susto / Bug / Momento Inesperado):**
   * Zero música; preserva 100% da naturalidade da call; legenda só na reação.
4. **`gameplay_padrao` (Highlight / Compilado Desktop 16:9):**
   * Qualidade máxima NVENC CQ 16 (`youtube_highlight_16_9` / `clip_with_fade`) e transições limpas.

---

## 🏷️ Regra do Título de Boas-Vindas (`seam_title`)

* O agente **sempre propõe automaticamente** um `seam_title` breve (**2 a 5 palavras**) que funcione como "boas-vindas" discreto na linha divisória do layout `shorts_splash_35_65` sem roubar espaço da tela.
* Exemplos bons: `"Tahm Kench no ARAM"`, `"Papo de Número Primo"`, `"Quando a Ult Falha"`.
* Usar `title_duration_sec: 4.5` (aparece na abertura e some suavemente) ou `null` para manter fixo na divisória.

---

## 📋 Exemplo de Corte Enriquecido (Arco 3 Atos `outplay`)

```json
{
  "clip_id": "outplay_01_mordi_o_errado",
  "archetype": "outplay",
  "timestamp_start": 427.5,
  "timestamp_end": 472.0,
  "target_filename": "outplay_01_mordi_o_errado_9_16.mp4",
  "seam_title": "Era pra Comer o Ryze",
  "title_duration_sec": 4.5,
  "top_splash": "overlays_tahm_kench_splash",
  "dialogue_highlight": "ai mordi o errado... era pra ter comido o Ryze",
  "burn_subtitles": true,
  "bg_music": {
    "asset": "music_hype_buildup",
    "volume_db": -22.0,
    "fade_in_sec": 3.0,
    "cut_at_sec": 24.5
  },
  "sfx_cues": [
    {"asset": "sfx_boom", "at_sec": 24.5, "volume_db": -6.0}
  ]
}
```

---

## ⚠️ Guardrails (Limites Contra Exagero)
* Máximo **2 SFX a cada 30s** (mínimo `8s` entre efeitos).
* Máximo **1 overlay/meme por clipe**; proibido overlay tampando teamfight crítica.
* Nunca referenciar asset que não exista em `assets/catalog.json` (rodar `--scan-assets` após adicionar novos arquivos).
