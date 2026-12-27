# Arquitetura — Slime.io

Código publicável em `game/places/main/src/`, compilado por Rojo.

- **Servidor autoritativo** (`GameServer.luau`): simulação em Heartbeat;
  cliente envia só intenção via RemoteEvent `Input` (direção, dividir,
  ejetar, botões). Estado replicado por Parts em `Workspace/Slimes` e
  `Workspace/Fruits` com Attributes (Mass, DirAngle, Moving, Title,
  SkinId, Emoji) e RemoteEvent `State` (Profile, Spawned, Died,
  Leaderboard, Safe, Event, TitleUnlocked).
- **Arena** (`ArenaBuilder.luau`): clareira determinística gerada em
  código no boot; decor ancorado, sem colisão, concentrado nas bordas.
- **Cliente** (`ClientBoot.client.luau`): câmera scriptável inclinada,
  lobby/HUD/morte/loja em ScreenGui, renderização BillboardGui das
  sheets de 8 direções ou fallback blob com carinha + sombra.
- **Persistência**: DataStore `SlimeIO_v1` (pcall; sem DataStore o jogo
  roda com perfil em memória). Salva melhor massa, título derivado,
  skin equipada e skins compradas.
- **Monetização**: MarketplaceService ProcessReceipt no servidor;
  revive pago restaura a massa da morte, máximo 3 por sessão de partida
  (contador só no servidor, zera ao sair e voltar). Ids placeholder 0
  nunca cobram.
- **Desempenho**: ~230 frutas + decor de bordas; sem física de colisão
  nos corpos (movimento calculado), materiais compartilhados.
