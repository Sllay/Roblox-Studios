# Guia de estilo — Slime.io

- **Direção artística:** manhwa/webtoon da novel — slimes glossy fofos,
  clareira de floresta com luz quente de tarde, cores saturadas e limpas.
- **Sprites:** sheets de 8 direções (N, NE, E, SE, S, SW, W, NW) em
  `~/workspace/imagine_media/slime-animacoes/`; ids de decal em
  `Config.Assets`. Fallback blob colorido com carinha enquanto ids = 0.
- **Cenário:** grama com variação, anel de árvores redondas, flores,
  lago na borda; campo de jogo legível, frutas e slimes destacam.
- **Critérios técnicos:** decor ancorado e sem colisão, materiais
  reutilizados, orçamento pensado para mobile.
- **Direitos:** arte própria do projeto; nenhum asset de terceiros.

## Árvores e props 3D (decisão registrada)
- Catálogos dos outros mapas conferidos: o único asset de árvore é o
  Yasu's Stylized Tree Pack (79689531752352) no mapa-principal, com
  `audit_incomplete_policy_rejected` e `not_imported`; só a Tree_01 foi
  verificada dentro daquele Place via Safe Import. Pela política de
  `docs/ASSET_IMPORT.md` ele NÃO pode ser reusado aqui sem nova
  auditoria/plano revisado, então não foi usado.
- `asset-library/approved/eggydrasil` é árvore própria aprovada, mas em
  GLB/RBXM sem IDs Roblox publicados e pesada (~21k triângulos);
  importar exige upload de MeshParts, fora deste protótipo.
- Resultado: árvores/arbustos/pedras da clareira são Parts estilizadas
  geradas em código (`ArenaBuilder.luau`), mobile-performantes.
- Slimes e frutas são sprites 2.5D (BillboardGui), nunca modelos 3D.
