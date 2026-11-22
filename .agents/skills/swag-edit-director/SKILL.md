---
name: swag-edit-director
description: Direção criativa de edição: consulta assets/catalog.json e templates/edit_recipes.json para enriquecer o cut_manifest.json com receitas (9:16 Shorts/TikTok ou Desktop), cues de SFX, trilha de fundo, overlays/chroma-key e split-screen b-roll.
---

# Skill: swag-edit-director

Manual operacional para transformar cortes brutos em edições prontas para publicação usando o kit de assets local.

## 🎯 Objetivo
Ler os assets disponíveis em `assets/catalog.json` e aplicar receitas de `templates/edit_recipes.json` sobre o `cut_manifest.json` sem inventar arquivos inexistentes.

---

## 🛠️ Protocolo de Direção Criativa

1. **Inspecionar Inventário Real:**
   * Ler `assets/catalog.json` (ou rodar `uv run python -m src.clip_maker.cli --scan-assets` para indexar arquivos novos adicionados em `assets/{sfx,music,overlays,broll}`).
   * Nunca referenciar um asset que não exista no disco.

2. **Escolher Receita por Categoria do Clipe:**
   * `group_banter` (Resenha/Piadas) → `shorts_banter_podcast` (9:16 blur bg + legendas `.ass` + trilha baixa `-26 dB` se houver música em `assets/music/`).
   * `gameplay_action` (Teamfight/Jogada) → `shorts_action_hype` ou `youtube_montage_clean`.
   * Retenção visual extra (TikTok/Shorts) → `shorts_split_retention` (exige um `split_broll` em `assets/broll/`).

3. **Inserção de Cues de SFX, Música e Overlays no Manifesto:**
   Cada corte em `cuts[]` no `cut_manifest.json` aceita os campos opcionais:
   ```json
   {
     "clip_id": "banter_01_numero_primo",
     "category": "group_banter",
     "recipe": "shorts_banter_podcast",
     "timestamp_start": 365.0,
     "timestamp_end": 429.0,
     "target_filename": "banter_01_shorts.mp4",
     "dialogue_highlight": "o matemático lá com Claude descobriu o próximo número primo... vale 1 milhão",
     "burn_subtitles": true,
     "sfx_cues": [
       {"asset": "sfx_boom", "at_sec": 14.5, "volume_db": -6.0}
     ],
     "bg_music": {
       "asset": "music_lofi_01",
       "volume_db": -26.0
     },
     "overlays": [
       {
         "asset": "overlay_meme_01",
         "at_sec": 14.2,
         "duration_sec": 2.5,
         "chroma_key": "0x00ff00",
         "position": "bottom_center",
         "scale_width": 480
       }
     ],
     "split_broll": "broll_parkour_01"
   }
   ```

---

## ⚠️ Regras de Bom Senso Editorial
* **Menos é mais:** no máximo 1 SFX a cada 10–15 segundos; nunca sobrepor SFX durante uma frase importante em volume alto (`volume_db <= -6.0`).
* **Trilha de fundo (`bg_music`):** manter entre `-24 dB` e `-30 dB` para nunca competir com a voz do grupo.
* **Respeitar limites de `AGENTS.md`:** arquivos em `assets/` e gravações originais são sempre `read-only`.
