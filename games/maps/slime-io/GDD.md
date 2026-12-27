# GDD — Slime.io

## Visão
Jogo .io estilo Agar.io no Roblox, 2.5D, com slimes fofos no estilo manhwa
da novel. Câmera fixa inclinada, sprites em BillboardGui com 8 direções,
sombra blob sob cada slime. Público mobile e PC, partidas infinitas
enquanto houver jogadores.

## Loop central
1. Lobby sobrevoando a clareira: título persistente, skins, botão Jogar.
2. Nasce no Bosque Seguro (círculo de flores no centro da clareira).
3. Come frutas espalhadas (morango, laranja, uva, maçã, melancia,
   abacaxi; fruta dourada rara vale 250) para crescer.
4. Slimes maiores comem os menores (massa >= 1.15x a da vítima).
5. Dividir o corpo em vários corpinhos com impulso (Espaço/botão) e
   ejetar geleia (E/botão); os corpos se fundem após 12s.
6. Ranking ao vivo dos maiores da partida + HUD de massa.
7. Morreu: renasce do zero grátis, ou revive com o mesmo tamanho pagando
   Robux — no máximo 3 revives pagos por partida (servidor conta).
8. Eventos aleatórios: Chuva de Frutas, Fruta Dourada, Brisa Veloz.

## Bosque Seguro (anti-farm de novato)
- Círculo de flores brilhante com placa no centro da clareira; spawn e
  respawn acontecem dentro dele.
- Quem tem massa total < 120 dentro do círculo não pode ser comido.
- Proteção acaba ao passar de 120 de massa ou após 45s contínuos dentro.
- Fruta dentro do bosque é escassa (85% dos spawns são empurrados para
  fora), então ninguém cresce seguro para sempre.
- HUD mostra "Bosque Seguro: protegido (Xs)" com a contagem.

## Progressão e títulos persistentes
Melhor massa já alcançada salva no DataStore e vira título permanente,
exibido sobre o slime e no lobby: Broto, Guloso (80), Bolota (200),
Tanque (400), Colosso (700), Gigante (1000), Titã (2000),
Rei Slime (4000), Lenda da Clareira (8000).

## Monetização
- Skins cosméticas de slime (loja no lobby; ids de produto placeholder).
- Revive pago no mesmo tamanho, limite 3 por partida.
- Tudo placeholder-safe: produto com id 0 nunca cobra nem quebra.

## Controles
- Joystick virtual (toque/mouse na metade esquerda, origem dinâmica,
  magnitude escala a velocidade) ou WASD/setas: mover.
- Espaço ou botão DIVIDIR: dividir. E ou botão EJETAR: ejetar massa.
- Velocidade cai conforme a massa cresce.

## Cenário
Clareira de floresta em **Terrain nativo voxel** (grade de 4 studs,
WriteVoxelChannels no boot do servidor, heightfield determinístico):
meadow de Grass/LeafyGrass pintado em manchas (ruído determinístico),
caminhos de terra (Ground) do Bosque Seguro ao lago e às bordas,
coração de terra no Bosque Seguro, lago com Water + margem de Sand,
morros de Rock/Grass no anel da borda como limite natural. Árvores,
pinheiros, arbustos, flores e pedras são sprites 2.5D (BillboardGui,
ids em `Config.Assets.ScenerySpriteIds`); com id 0 cada tipo cai para
o prop 3D de Parts equivalente. Luz quente de tarde,
névoa suave. Slimes/frutas são sprites 2.5D; fruta dourada ganha
partículas douradas + PointLight em jogo (sprite sem glow embutido),
com bursts de partículas ao comer/dividir/morrer.
Nota de pipeline: o fluxo de terreno do repo (docs/TERRAIN_BUILDER.md)
materializa regiões em Places existentes via Open Cloud staging; como
este Place é build Rojo completo do zero, o terreno é gerado no boot —
nenhum passo manual no Studio é necessário.

## Escopo do protótipo / limites
- Servidor autoritativo: massa, comer, velocidade, títulos e revives são
  decididos no servidor; cliente só manda intenção.
- Sem bots neste protótipo.
- Sprites dependem de upload de decal (ver README); sem ids, o jogo usa
  blob colorido fofo com carinha, totalmente jogável.
