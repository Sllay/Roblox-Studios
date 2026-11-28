# T0-R08 — Terrain Compiler 3D

Consome World R07; não altera heightfield existente. Cada chunk core 4 studs/cell, XYZ Z fastest. Subamostragem global regular 2³ ou 4³ por voxel, sinal negativo sólido. Material majoritário dos samples sólidos, empate por código estável; regras explícitas de volumes AABB na ordem declarada (última ganha), default Rock no laboratório. Água: união de volumes explícitos somente em samples não sólidos; quantização conservadora com soma <=255 no compilador. Não é solver de hidrologia nem garante correspondência exata com meshing nativo. R11/R12 fornecerão campos materiais/hidrológicos. Material enum Air se solid=0; Water nunca SolidMaterial. Códigos locais estáveis (não enum values), três bytes/cell, ocupação 0..255, digest e manifesto versionado. Readback nativo não presume soma <=255 (canal independente); full solid não contém líquido; custom slots não suportados e materiais desconhecidos falham. Limites de quantização são contrato offline, não tolerância empiricamente certificada.

Halo compilado para comparação, recortado ao mundo; somente core é candidato a patch. Dependências incluem regras locais, features/nodes e config R07. Chunks fora do efeito da edição conservam digest; não gerar todos os chunks. Patch exige mesmo worldId/bounds, digest de baseline integral e lista de diferenças (before/after), índices únicos e ordenados. Aplica/reverte em memória, nunca escreve fora de core, rejeita conflitos/stale/tamper. Mesmo chunk com outra edição exige replanejamento, não merge silencioso. Ausência não implica deleção. Preserve pacote original e novo no CAS R04; patch não equivale a restore integral do Place.

```sh
python tools/terrain_compiler.py compile --spec games/maps/light-in-the-abyss/docs/fixtures/spatial-lab.json --profile games/maps/light-in-the-abyss/docs/fixtures/voxel-lab-profile.json --chunk 0 0 0 > chunk.json
python tools/terrain_compiler.py inspect chunk.json
python tools/terrain_compiler.py patch old.json new.json > patch.json
python tools/terrain_compiler.py apply old.json patch.json > result.json
python tools/terrain_compiler.py reverse result.json patch.json > restored.json
python tools/terrain_compiler.py benchmark --spec games/maps/light-in-the-abyss/docs/fixtures/spatial-lab.json --profile games/maps/light-in-the-abyss/docs/fixtures/voxel-lab-profile.json --chunk 0 0 0 --chunk 1 1 1
```
Benchmark mede perf_counter CPU, voxels/s, payload e pico Python tracemalloc em execução separada, não RAM total, throughput de engine ou mobile. Budget 262144 voxels/packet e 8M operações aproximadas, 16 chunks/benchmark. Fixture não define escala final.

## Probe nativo
Fonte oficial: https://create.roblox.com/docs/reference/engine/classes/Terrain (ReadVoxelChannels/WriteVoxelChannels). Os canais são SolidMaterial, SolidOccupancy, LiquidOccupancy. Água separada; ocupações normalizadas.
```sh
python tools/terrain_native_probe.py --game SLUG --place PLACE --read-version VERSION --journal dist/read-attempt.json --world-id WORLD read --bounds X0 Y0 Z0 X1 Y1 Z1
python tools/terrain_native_probe.py --game SLUG --place PLACE --read-version VERSION --journal dist/roundtrip-attempt.json --world-id WORLD roundtrip --packet chunk.json --confirm-unsaved-lab
```
Resolve somente staging configurado, versão pinada, compila Luau e reusa cloud_tasks com journal exclusivo sem replay. Read retorna packet quantizado de até 4096 células. Roundtrip explícito (não read-only dentro da sessão) exige core+halo de 1 voxel inteiramente vazios, escreve apenas core na sessão isolada, lê canais, compara halo, restaura core e verifica core+halo quantizados, mesmo se tentativa falhar. Sem SavePlaceAsync, sem publicação, sem Terrain:Clear. Python valida identidade, versão, dimensões, canais e comparação <=2/255 de ocupação e material igual. Essa tolerância é gate candidato, não resultado medido. Não aplicar patch persistente até engine roundtrip, Scene Sync, baseline/reconciliação/autorizações e R18; world.restore integral continua planejado. Não repetir POST após timeout. Probe não executado: nenhum Place provisionado para Light in the Abyss. Native custom material slots, físicas e render não certificados. Testes de receipt são simulados; CI offline compara seams, cave/island, occupancy, patch e CAS.
