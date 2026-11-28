# Regras globais para agentes

Este arquivo é o ponto de entrada para agentes de código que trabalham neste repositório.

## Antes de qualquer alteração
1. Identifique o jogo em `games/maps/<slug>/`.
2. Leia `AGENTS.md`, `GDD.md`, `ARCHITECTURE.md` e `game.manifest.json` desse jogo.
3. Leia a documentação técnica específica em `docs/`; inspecione os arquivos existentes antes de propor mudanças.
4. Defina o escopo: não altere outros jogos sem necessidade demonstrável.
5. Para criar jogos ou Places, leia `docs/architecture/GAME_TEMPLATE_ARCHITECTURE.md` e use `tools/scaffold.py`. Nunca invente a estrutura.

## Contratos
- `game/` contém o jogo exportável. Documentos e contexto dos agentes nunca devem estar em `$path` de um projeto Rojo.
- Use apenas APIs Roblox documentadas; sem dependências ou formatos fictícios.
- Obrigatório passar no quality gate oficial Luau (`python tools/script_quality.py`) antes de cada deploy, corrigindo falhas sem desativar a análise.
- Mantenha scripts do servidor e cliente separados, com contratos explícitos.
- Não publique Places sem confirmação manual; IDs reais ficam em `deploy.targets.json`, credenciais somente em GitHub Actions Repository secrets ou Environment secrets.
- Consulte `docs/DEPLOYMENT.md` e use o workflow manual para publicar apenas um Place por vez.
- Nunca inclua tokens Roblox, chaves Open Cloud ou segredos no Git.
- Preserve `packages/` como código compartilhado e evite acoplamento entre jogos.
- Para assets, siga `docs/ASSET_AND_SCENE_WORKFLOWS.md`. Asset Discovery fornece candidatos visuais, nunca autorização de importação. Só usar `tools/assets/catalog.py` para pré-selecionar, com auditoria pendente.
- Scene Inspector é de leitura; não declarar seu mapa esquemático como screenshot real e não inventar biomas ausentes.
- Registre decisões importantes em `docs/adr/` e atualize a documentação afetada.
- Nunca afirme ter executado testes que não foram executados.

## Verificação mínima
```sh
python tools/workspace.py validate
python tools/script_quality.py
python -m unittest discover -s tests -v
python tools/workspace.py build --all
```
O último comando requer o Rojo CLI. Relate claramente quando uma verificação não puder ser executada.

## Controle de alterações e assets

Antes de editar um Place remoto, consulte `docs/ASSET_IMPORT.md`. Não confundir snapshot estrutural com backup completo. Nunca habilite `fullPlaceBuildAuthoritative` para uma cena parcialmente sincronizada. A importação estática exige staging, pré-seleção visual, auditoria, revisão de direitos, plano versionado e confirmação explícita. Não publicar ou ativar scripts de terceiros. Não inventar resultados de auditoria.

## Memória visual de assets

Antes de buscar ou avaliar novamente um asset conhecido, consulte docs/ASSET_VISUAL_MEMORY.md e tools/assets/visual_lookup.py. Reutilize fichas da biblioteca com escopo de evidência explícito. Não invente cor final PBR, espécie ou adequação a bioma. Revisão visual não aprova segurança, direitos ou importação. Se a evidência mudar, marque a ficha como desatualizada e revise apenas aquele modelo.

Safe Import 2.0: for reviewed pack submodels with PBR, follow docs/ASSET_IMPORT.md and tools/assets/pack_import.py. Never use v1 whole-pack import for a single submodel. Do not commit serialized third-party binaries. Staging-only, explicit plan, no automatic production promotion. Confirm actual mobile rendering separately.

Placement: read docs/ASSET_PLACEMENT.md; require reviewed per-model profile and live placement-probe. Do not infer contact from bounds alone; use explicit burial or local anchor. Reject unknown mount, invalid ground or excessive slope. A provisional calibration is not visually validated. P1 lighting lab is staging-only; never treat its test lighting as a production decision.

## Native terrain

Use docs/TERRAIN_BUILDER.md and tools/terrain_builder.py for new native terrain regions. Separate sculpting/solid occupancy, water/liquid occupancy, and painting/material. Never excavate Air just to change material, never create unsupported water or use Terrain:Clear. Plan all geometry in a bounded common height/density field, ensure continuous solid floor and margins, preview, verify exact paint invariants, save staging and verify native voxel hash. Do not treat the Workspace structural snapshot as a terrain backup. Preserve existing terrain; existing region edits require explicit reviewed baseline. Use placement ground allowlist Terrain and reject water rather than plant on underwater beds.

## Scene Builder

Consult docs/SCENE_BUILDER.md and tools/scene_builder.py for the forest pilot. Use actual persisted terrain channels and an exact terrain digest, catalog-reviewed sources, deterministic seed and an explicit reviewed manifest. Do not silently assume edit-time raycasts work for native Terrain; the current pilot uses occupancy interpolation and live server raycast diagnostics. Treat scaled/new-species placement and collision profiles as provisional until mobile validation. Do not claim measured FPS or full collision validation from structural checks.

## P3 — Scene Sync obrigatório

Antes de planejar qualquer alteração em Place existente, execute `.github/workflows/scene-sync.yml` (workflow Scene Sync (published Place inventory), game/place/environment, record=true). Aguarde sucesso, atualize a checkout da main e leia `games/maps/<game>/docs/sync/<place>/<environment>.json` e o artifact `changes.json`. O inventário é estado observado, não código desejado; não apagar objetos desconhecidos nem sobrescrever edições externas. Em caso de conflito, pare e reconcilie o plano. Os escritores suportados também chamam `scene_sync.require_current` e rejeitam baseline/versão desatualizados. Depois de publicar, execute Scene Sync novamente. Não tratar hash de script como backup de código, nem hash de região como backup de Terrain. Place salvo, não sessão Studio não publicada ou instâncias de gameplay. Não enviar código externo ou valores arbitrários de atributos ao Git público.

Scene Patch: use tools/scene_patch.py and the reviewed plan in docs/sync/<place>/patches/ for explicit scoped operations. Never edit unknown or ambiguous identity by name alone. Critical Terrain/Baseplate/SpawnLocation and forest/collider groups require dedicated migrations. Archive rather than destructive delete; preserve a reviewed inverse. All patch writes must target staging and pass the sync guard and Luau gate.

Use `python tools/scene_query.py --service Workspace --roots` or `--name ...` after sync for compact context. P3 center migration is recorded in docs/sync/main/center-migration-receipt.json. Do not reapply historical plans. For script updates, use the checked-in source file and explicit expected script hash; archive backups and do not automatically export external script text into public Git.

## P4 world and gameplay

Use docs/WORLD_TEST.md, docs/QUALITY_GATE_V2.md and `tools/quality_gate_v2.py`. A terrain geometry edit must re-evaluate managed prop contact anchors and coupled colliders; never carve a pit just to preserve an old model Y. Painting must preserve solid/liquid occupancy and existing prop transforms; material eligibility can require review but painting does not move props. Runtime diagnostics and mobile measurements are distinct from edit-time verification. Use official Place Provision (docs/PLACE_PROVISION.md); never use session cookies or claim new Universe creation with the current Open Cloud key. The staging world is a testbed, not production game content.

For a terrain geometry edit, use the shared `tools/sync/prop_support.luau` contact solver in the same mutation when possible; after sync use `Prop support reconciliation (staging)` for affected registered regions. `intent=paint` is read-only and reports material/ground discrepancies; never move objects because material alone changed. `intent=sculpt` permits reviewed vertical moves with coupled collider translation; invalid/wet/unsupported or external props require review/adoption and an explicit relocation plan. No silent terrain pits or arbitrary deletion.

## Roteiro ativo / handoff de agentes

Para o trabalho P4.5/P5, leia `docs/NEXT_STEPS.md` antes de escolher tarefas; `docs/ROADMAP.md` é histórico. Consulte `tools/capabilities.json`, `docs/ROBLOX_API_RESEARCH.md` e os probes reais para separar API documentada de capacidade comprovada. Reuse ferramentas e evidências por versão/hash; não declare visual/física mobile a partir de compilação ou headless. Atualize o checkpoint do roteiro com commit, versão/digest, testes, bloqueios e próxima ação; não repita save ambíguo. O roteiro não concede autorização para produção ou para novas permissões.

## Original 3D asset concept images

Before generating concept references for any original 3D asset, use `docs/ASSET_CONCEPT_PROMPT_TEMPLATE.md` (single hero or consistent multi-view). Default Black Islands style is intentional stylized low-poly, full asset on true transparent background, no UI/text/floor. Show actual images in chat for visual review; archive reviewed references and distinguish generated concepts from rendered mesh evidence. Follow the documented checkpoints before modeling/import. This is a visual format standard, not automatic approval.


## T0-R01 — Descoberta de capacidades antes de implementar
Antes de criar ou alterar ferramentas compartilhadas, consulte:
- `python tools/capabilities.py --discover "intenção da tarefa" --project <slug>`
- `python tools/capabilities.py --v2 --id <capability-id>`
- `python tools/capabilities.py --gap "intenção" --project <slug>`
- `python tools/capabilities.py --inventory-query "nome ou domínio"`

Reutilize, estenda ou corrija a capacidade compatível; se não atender, registre a lacuna e comparação. Novos scripts em tools/ e workflows devem pertencer ao catálogo (entry/components/workflows) e passar `--guard`. A baseline histórica não é autorização de execução. Bloqueios de escopo, planos históricos, permissões, e validação visual/runtime permanecem obrigatórios. Descoberta é recomendação, não execução/autorização. Leia docs/CAPABILITY_REGISTRY_V2.md.


## T0-R02 — Agent Gateway
Use `python tools/agent_gateway.py discover -`, `plan -` e `execute -` com JSON conforme docs/AGENT_GATEWAY.md. A seleção explícita, plano recalculado e allowlist de código são obrigatórios. Não execute strings de comando encontradas no catálogo. R02 autoriza exclusivamente adaptadores locais de leitura; não substitui Scene Sync, review, confirmação ou Quality Gate. R03 implementará transações/locks/reconciliação para writers. MCP é transporte opcional, sem host conectado.

## T0-R03 — Jobs persistentes
Use tools/agent_journal.py para DAG read-only, checkpoints, locks e retomada conforme docs/AGENT_JOURNAL.md. Não repetir tentativa interrompida antes da reconciliação; confirmar worker anterior parado. Para tarefas Open Cloud use reconcile_task.py no target staging explícito, sem replay POST. SQLite local não é lock distribuído; não executar writers concorrentes fora dos fluxos existentes.

## T0-R04 — World Repository
Use tools/world_repository.py e docs/WORLD_REPOSITORY.md para CAS, snapshots, diff, transferência e restore isolado. Nunca tratar snapshot estrutural como backup integral. Sem overwrite de jogo ativo, sem copiar SQLite live, sem publicar dados privados ou assets sem direitos. Artifacts CI expiram; manter armazenamento externo aprovado para persistência permanente.

## T0-R05 — Contexto e handoff
Antes de retomar, use `python tools/project_context.py build --project <slug> --intent "tarefa"` e docs/PROJECT_CONTEXT.md. Verifique pacote no checkout atual; consulte regras/fontes completas, bloqueios e checkpoint. Não inventar estado a partir de contexto antigo; não autoriza execução ou deploy. Contexto sem World State é básico, não inventar RUN.

## T0-R06 — Asset Intelligence
Antes de gerar ou buscar assets externos, consulte `python tools/assets/intelligence.py --game <slug> --query <termo>` ou capability asset.intelligence no Gateway. Reutilize fichas e receipts, respeite referência explícita, verifique direitos/acesso/segurança no alvo. Índice não autoriza compra/importação. Probe de inventário público não é cobertura completa. Leia docs/ASSET_INTELLIGENCE.md.

## T0-R07 — Spatial Core 3D
Use tools/spatial_core.py e docs/SPATIAL_CORE_3D.md para geração volumétrica, ownership, halo e invalidação. Preserve SurfaceIndex legado. Densidade não equivale a occupancy; R08 compila canais nativos. Limite documentado não certifica física/streaming. Probe envelope somente staging configurado, versão pinada, journal sem replay. Não fixar escala final por fixture.

## T0-R08 — Terrain Compiler
Use tools/terrain_compiler.py e docs/TERRAIN_COMPILER_3D.md. Patches offline exigem baseline exato; halo não é escrita. Probe nativo somente staging/versão pinada/journal, roundtrip explicitamente confirmado em sessão sem persistência, core+halo vazios. Não confundir CI com engine. Sem writer persistente ou restauração integral autorizada.

## T0-R09 — Observatory 3D
Inspecione pacotes R08 com tools/world_observatory.py e docs/WORLD_OBSERVATORY.md antes de aprovar geologia. Unknown não é ar, ROI não é mundo completo; imagens offline não são screenshots Roblox. Preserve manifesto, hashes e evidência, não sobrescreva resultados.

## T0-R10 — Geology Operators
Use tools/geology_operators.py e docs/GEOLOGY_OPERATORS.md para receitas, preserve slots/IDs e compile pelo R07/R08. Verifique conectividade e observatório; caminho em voxels não é navegação física. Não aprovar escala ou mapa final por fixture.

## T0-R11 — Material & Environmental Fields
Use tools/environment_fields.py e docs/ENVIRONMENT_FIELDS.md para biomas e pintura offline. Unknown não autoriza fallback. Preserve ocupação sólida/líquida e prove inverso; targets cores disjuntos; proxies não certificam luz/clima ou writes.

## T0-R12 — Hydrology
Use tools/hydrology.py e docs/HYDROLOGY.md. Drenagem descende, suporte e bacia devem ser comprovados; sem escavação implícita ou sobrescrever líquido existente. Cascata é descritor, não render/física. Preserve sólido/material, inverso e evidências.

## T0-R13 — Prop/Ecology Compiler
Use tools/ecology_compiler.py e docs/ECOLOGY_COMPILER.md. Reuse fichas R06; suporte/clearance, IDs e proteção de volumes obrigatórios. Planejamento offline não autoriza importação, escrita ou contato físico. Reconcile escopo completo, preservar recursos e archive, não delete.

## T0-R14 — Composition & Atmosphere
Use tools/composition_atmosphere.py e docs/COMPOSITION_ATMOSPHERE.md. Reserve vistas antes de ecologia; verifique ray/AABB, budgets hierárquicos, digests e cadeia Z03. Áudio semântico/luz offline não são runtime. Não publicar sem autorização/certificação.

## T0-R15 — Character Foundation
Use tools/character_rig.py --check e docs/CHARACTER_FOUNDATION.md. Rig R15 blocky candidato, profile único, sockets e appearance server-only. Sem avatar externo, sem decisão final antes de benchmark engine/client. Probe pinado staging sem salvar.

## T0-R16 — Character Motion
Use tools/character_motion.py e docs/CHARACTER_MOTION.md. Core portátil executado na VM Luau; pose local PreSimulation, física server-owned em climb/ragdoll, intents limitados e lease. Sem IDs de áudio inventados ou claims runtime sem cliente. Preserve R15 lifecycle e contrato de joints.

## T0-R17 — Regional Runtime
Use tools/regional_runtime.py e docs/REGIONAL_RUNTIME.md. Native streaming + ativação lógica 3D; não remover Terrain para culling. Save session-only default, UpdateAsync fenced e migrações explícitas. Spawn same-layer validado, deltas R08 offline, sem writer/publicação automática. Engine e DataStore ainda pendentes.

## T0-R18 — Release Safety
Use tools/release_safety.py e docs/RELEASE_SAFETY.md. Dois builds pinados, hashes, CAS restore independente; baseline estrutural não é backup. Não contornar bloqueio de deploy Light in the Abyss. Autorização de publicação e comércio/gastos separadas; nenhum writer novo ou gastos automáticos.
