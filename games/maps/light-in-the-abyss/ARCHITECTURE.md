# Arquitetura local — Light in the Abyss

Status: planejada (não implementação). A arquitetura raiz do Roblox Studios IA permanece canônica; este mapa apenas consome suas capacidades compartilhadas. T0-R00 está documentada na auditoria integral.

## Limites e serviços
- Autoria: Gateway CLI/JSON, descoberta por intenção/efeito/schema, contexto mínimo, planos tipados, DAG, locks e receipts. MCP opcional. Estender capacidades existentes, não duplicar.
- Persistência de engenharia: Git para receitas, schemas, manifestos e hashes; CAS/object storage versionado para chunks/snapshots grandes, backend a escolher e validar. Actions artifacts temporários. Snapshot estrutural não é backup. Restore com digest e verificação independente.
- Spatial Core: coordenada lógica 3D, transform por Place, World/Layer/Region/Structure/Chunk, density/SDF/CSG, halo, ownership de fronteiras, PRNG determinístico cross-language, patches e invalidação localizada. Index 2.5D atual preservado para consumidores existentes. Voxel compiler escreve canais nativos 4 studs em regiões alinhadas com readback.
- Environment: geologia, material field, hydrology graph, prop support graph, luz/bioma/umidade/exposição, composição/landmarks, áudio por zona. Alteração de material não modifica occupancy; geometria invalida suporte/navegação/água/spawn localmente.
- Asset Registry: IDs, origem, direitos, dependências, fingerprints, evidência visual, perfil de ancoragem/custo e tags, busca global; safe import staging; inventário adquirido parcial, sem promessa de cobertura total.
- Observatory: cortes ortogonais e verticais, mapas voxel/material/depth, projeção offline, diff e evidência tipada. Preview não é render; runtime visual/physics/audio/mobile separados.
- Runtime compartilhado: streaming nativo + ativação 3D servidor, grupos de jogadores distantes, limites de orçamento por região e camada. Navegação multimodal, spawn safety, versioned saves/deltas, migração, validação de remotes, autoridade servidor.
- Character: rig blocky fixo, animação por Animator/camadas, IK, queda/impacto, escalada, ragdoll, material footsteps, sockets. Fábrica e validadores em plataforma; perfil, clips, parâmetros e feedback do jogo em T1A.
- CurseField: contrato de amostragem e exposição acumulada separado de feedback visual; comportamento original do jogo calibrado em T1A e por camada.
- Segurança: read-only e staging-write separados, produção e gastos exigem gates próprios. Nenhuma credencial em Git. Sem executar scripts de packs.
- Place: local template main apenas, staging designado pelo dono em deploy.targets.json; identidade/acesso e baseline remotos ainda não verificados. Produção não configurada. Preferir continuidade de um Place até benchmark; alternativa multi-Place com transições explícitas e estado compartilhado dentro da experiência.

## Contratos a implementar (nomes ilustrativos, não comandos disponíveis)
CapabilitySpec, TypedPlan, JobReceipt, EvidenceRef, ProjectContext, WorldManifest, WorldChunk, StructureRef, MaterialField, HydroGraph, SurfacePoint, PropInstance, AssetRef, RigProfile, MotionClip, FootstepProfile, ZoneProfile, LayerBoundary, SpawnAnchor, PlayerSave, TerrainDelta, MigrationReceipt.
Todos versionados, com validação, efeitos declarados, owner, invariantes e migração. O estado do projeto não é prova de estado Roblox remoto. Dados de usuário/segredos ficam fora de Git.

## Dependências
Registry → Gateway → Transactions → Evidence/CAS → Context/Assets → Spatial Core → Terrain Compiler/Observatory → Geology/Materials/Hydrology → Props/Composition → Runtime. Character/Motion podem avançar depois do Gateway em paralelo lógico com mundo, sem writers concorrentes. Integração final testa geração, edição local, readback, restore e handoff. Consulte backlog da T0 para dependências detalhadas.

## T1-R01 — fundação do jogo
Perfil global WorldManifest/WorldCoordinates consumido pelo RuntimeProfile e RegionRuntime existentes; profundidade assinada em studs (surfaceY - Y), limites semiabertos XYZ, ownership por floor, L1 candidata e L2+ reservadas sem escala inventada. Seed 712 e chunk 32 studs retomam fixture R07; envelope de teste contido no benchmark R17, não certificado. Scene Sync e envelope probe continuam os únicos caminhos de observação remota. Sem geração/publicação nesta RUN.

## T1-R02 — integração de personagem
Rig R15 blocky fixo reutilizado; roupas-base via paletas internas (sem asset externo). CharacterControls coordena inputs e leases; MotionServer recebe snapshot atômico, mantém autoridade de contato e física. Câmera Classic nativa com limites de zoom e feedback local de aterrissagem por CameraOffset amortecido. Controles de movimento/nado nativos, ações extras CAS touch/PC/gamepad, reset ao perder foco, menu, troca de personagem. Motor e cliente não certificados.

## T1-R03 — Survival
RuntimeService conserva única sessão, lease/fencing R17 e spawn com suporte, espaço e reserva. SurvivalPolicy adiciona validação da identidade de camada/âncora e exposição por episódio de ascensão, intensidade contínua em profundidade e alívio espacial opcional. Servidor amostra root real, rejeita descontinuidades, não aceita RemoteEvent de exposição/progresso. Atributos replicados de estágio/intensidade alimentam postura e velocidade; sem dano ou morte artificial por maldição no candidato. Reinício por vida, não persiste dose. Save lógico por anchor/version; DataStore permanece session-only.

## T1-R04 — experiência ambiental
ExplorationPolicy reutiliza contrato RGB/fog/brightness/audioCues da composição R14 em bandas de profundidade candidatas, interpoladas continuamente; cliente local aplica iluminação e mistura limitada de cues aprovados. MotionMode/DepthStuds/CurseStage existentes alimentam interface mínima. Telemetria local por janela (frame ms médio, p95 aproximado, >33 ms, estados, tempo) sem RemoteEvent. Laboratório separado do mundo sem geração L1; pool Terrain somente Studio Play com verificação de volume vazio, sem escrita persistente. Nenhuma certificação visual/áudio/runtime real.

## T1-R05 — macrogeometria L1
Fonte canônica: docs/l1/macro-world.json (Spatial Core CSG), macro-plan.json (rotas/vista/interface/ROIs), macro-materials.json (rocha provisória). Continental mass, quatro elevações, poço principal e dois lobos, duas descidas iniciais. Geração lazy por chunk e observatory em ROIs limitadas; nenhuma equivalência entre cobertura parcial e terreno integral. Interface L2 é abertura reservada, não conexão implementada. Lab R04 permanece no Place candidato, sem publish. R06 refina geologia, conexão e relevo, R07 materiais/água.

## T1-R06 — Geologia detalhada L1
Macro R05 preservada como baseline imutável; recipes R10 em docs/l1/detail-recipes.json e detail-plan.json geram campo composto e mapa de invalidação local. Conexão norte-oeste, pilar perfurado, terraços, ilha, arco, caverna e saliência. Probes de sólidos/ar, suporte/clearance amostrados, regressão das rotas/vista/interface R05 sobre campo detalhado, pacotes e observatory em ROIs limitadas. R07 deve consumir campo composto e não macro isolada. Sem materialização nativa ou certificação de física.

## T1-R07 — hidrologia e materiais L1
docs/l1/water-search.json seleciona leitos no campo composto R06, não corta nem nivela terreno. Uma rota de âncoras explícitas e uma busca determinística por maior queda suportada, com cobertura completa de cada ROI. R12 aplica líquido apenas em ar suportado, descreve cascata sem voxels suspensos; R11 deriva umidade, normal, profundidade de superfície e luz conhecida, pinta sólidos sem alterar ocupação. Preserve patches inversíveis, manifests e imagens de inspeção, contagem de desconhecidos. Lago aguardando bacia certificada; nenhuma simulação física/mesh de cascata ou Terrain nativo aplicado. R08 consome pacotes finais e campo composto.

## T1-R08 — ecologia e composição L1
Consome pacotes finais R07 publicados pela mesma execução CI, verifica recibo, identidade, hashes de volume e campo composto. R13/R14 planejam vegetação com chaves reais de Bush_01/Tree_01/Tree_08 do Black Islands, suporte completo e envelope seco, exclusões por água, rota e vista. Candidatos em chão/parede/teto, densidade e escala limitadas, orçamento por zona. Vistas locais escolhidas entre células conhecidas e revalidadas com props. Perfis atmosféricos e cues sem assets, não aplicados ao cliente. Stone/Stick/Log aguardam ponte de catálogo e auditoria de contato; nenhum import autorizado. Sem cobertura integral ou publicação.

## T1-R09 — certificação e prévia isolada L1
CI encadeia artefatos R05/R06/R07/R08 e release R18 no mesmo checkout. Verifica receipts, fontes, pacotes, volume e placements; CAS guarda baseline seco e estado final real dos recortes (não backup remoto), exporta/importa/restaura em store independente. Gera Place separado Studio Play-only a partir do build R18, com módulos de dados de voxel RLE, descida norte contínua e regiões R07, spawn reposicionado, laboratório removido, barreiras de borda de prévia; escrita nativa somente sessão Studio, preflight ar, readback e restauração em falha, boot interrompido em live ou erro. Nenhum import asset. Build oficial R18 não passa a ser autoritativo; prévia não é mapa integral nem publish. Política registra gates não satisfeitos.
