# Slime.io

Jogo .io 2.5D de slimes fofos numa clareira de floresta, estilo manhwa.
Protótipo jogável local; nada publicado. Design completo em `GDD.md`.

## Estrutura
- `game/places/main/src/ReplicatedStorage/Config.luau` — balanceamento,
  frutas, títulos, skins, produtos e ids de sprite (placeholders = 0).
- `game/places/main/src/ServerScriptService/ArenaBuilder.luau` — clareira
  (grama, lago, anel de árvores, Bosque Seguro) gerada em código.
- `game/places/main/src/ServerScriptService/GameServer.luau` — simulação
  autoritativa: movimento, comer frutas/jogadores, dividir/ejetar,
  eventos, ranking, títulos/DataStore, revive pago (máx. 3/partida).
- `game/places/main/src/StarterPlayer/StarterPlayerScripts/ClientBoot.client.luau`
  — câmera 2.5D, lobby, HUD, tela de morte, loja de skins, sprites 8
  direções com fallback blob.

## Próximos passos do Badking para testar no celular
1. Subir os sprites como decal no Roblox (Create > Decals):
   - `game/assets/slime/slime-walk-8direcoes-sheet.png` -> `Config.Assets.WalkSheetId`
   - `game/assets/slime/slime-idle-8direcoes-sheet.png` -> `Config.Assets.IdleSheetId`
   - `game/assets/slime/slime-jump-8direcoes-sheet.png` -> `Config.Assets.JumpSheetId`
   - `game/assets/fruits/*.png` (morango, laranja, uva, melancia,
     fruta-dourada) -> `Config.Assets.FruitSpriteIds`
   - `game/assets/cenario/*.png` (arvore, pinheiro, arbusto, flores,
     pedra) -> `Config.Assets.ScenerySpriteIds`
   (sem isso o jogo roda com blob colorido + emoji de fallback.)
2. Publicação decidida: reusar o Place staging antigo do Light in the
   Abyss (universe 10769712427, place 85688010648427), já transferido
   para `deploy.targets.json` deste jogo (e removido do Abyss, pois o
   validador exige Place ID único). Dispatch do workflow publish.yml na
   main com game=slime-io, place=main, environment=staging e as duas
   confirmações. O baseline de Scene Sync do Place foi copiado junto.
3. Criar os developer products (revive pago + skins) e preencher os ids
   em `Config.PaidRespawnProductId` e `Config.Skins[].productId`.
4. Publicar pelo workflow manual do repo (um Place por vez, com
   confirmação) e testar no celular. DataStore só persiste em Place
   publicado com API access ligado; no Studio o jogo roda sem salvar.

## Validação local
```sh
python tools/workspace.py validate
python tools/script_quality.py
python tools/workspace.py build --game slime-io --place main
```
