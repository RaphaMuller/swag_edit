# Learnings do Projeto: swag_edit

Regras validadas em testes reais com o operador. Consultar antes de curar ou renderizar novos cortes.

---

## L-001 — Layout Vertical Padrão: Tela Cheia (`9:16`) sem Split `35/65`
* **Contexto:** Teste `showcase_01_chogath_35_65_3atos.mp4` (`2026-11-22`).
* **Regra:** Sem webcam, o split `35/65` desperdiça 35% da tela no topo. Usar **`shorts_vertical_9_16` (tela cheia `1080x1920` sem HUD)** como padrão principal para TikTok/Shorts.

## L-002 — Câmera Sob Gatilho (Zero Tempo Morto) + Zoom no Erro
* **Contexto:** Teste do Cho'Gath (`2026-11-22`).
* **Regra:** Não acompanhar um amigo o clipe inteiro quando nada está acontecendo. Manter câmera estável no POV/luta → iniciar **pan suave `0.8s–1.5s` antes do gatilho** → aplicar **zoom orgânico no exato momento do erro/clímax** → retornar suave ao POV durante a reação da call.

## L-003 — Proibido Loop Artificial de Hooks Musicais Curtos
* **Contexto:** `aura-2.mp3` loopou/cortou de forma perceptível no teste (`2026-11-22`).
* **Regra:** Não esticar hooks musicais curtos em loop por cima de clipes longos; usar faixas de duração compatível (ou aplicar fade-out rápido de `0.2s` no corte da música).

## L-004 — Pre-Roll Longo em MOBA + `dialogue_blocks` para Resenha
* **Contexto:** Comparativo LoL v1 vs v2 (`2026-11-22`).
* **Regra:** Teamfights de LoL exigem `10–15s` de pre-roll antes do pico vocal (pois o grito vem no fim da luta). Conversas do grupo em volume normal devem ser curadas via `dialogue_blocks` (`has_peak_event: false`).

## L-005 — NVENC Qualidade Máxima + Limites Multi-Input no FFmpeg
* **Contexto:** Testes de renderização NVENC (`2026-11-22`).
* **Regra:** Sempre passar `-rc vbr -cq 16 -b:v 0 -preset p7 -tune hq -ar 48000` (sem `-cq`, NVENC cai para ~2 Mbps craquelado). Em multi-input, `-t` deve ir antes do `-i` do vídeo e na saída; cortar música com `volume=0:enable='gt(t,...)'` em vez de `atrim` curto para evitar deadlock no `sidechaincompress`.
