# Ledger de decisões — baseline T0-R00

## Requisitos do dono
- Light in the Abyss; exploração vertical, foco em mundo e ambiente antes de gameplay profundo.
- T0 infraestrutura Roblox Studios IA multiagente; T1 primeira metade sistemas globais e segunda camada 1; T2+ camada por temporada.
- Terrain nativo manipulável futuramente, materiais algorítmicos, água natural descendo, props naturais reutilizáveis, versões e checkpoints.
- Corpo quadrado fixo para todos, articulações livres, animações naturais, impactos, escalada, ragdoll, áudio por contato/material. Não aceitar corpos customizados de avatar.
- Reutilizar inventário e packs autorizados, evitar ferramentas duplicadas. Cloud-first; Black Islands única referência de mapa existente.
- Auditoria histórica integral e estado/roadmap persistentes, sem perder contexto.

## Escolhas de engenharia propostas/adotadas como baseline
Gateway CLI/JSON e MCP opcional; SDF/CSG com Terrain nativo; chunks 3D; água híbrida condicionada a laboratório; R15 blocky fixo primeiro candidato condicionado a benchmark; sockets versionados; CAS/manifest/deltas; testes por nível de evidência; One Place preferido, fallback multi-Place; campo de maldição contínuo; respawn em pontos seguros da camada; identidade original. Zonas e agrupamento de RUNs são organização delegada ao agente, não datas/escala finais.

## Questões abertas / critérios para resolver
- Q01: limite real Terrain MaxExtents e precisão vertical/streaming/física; executar probes T0-R07/R08 e cliente R17/R20.
- Q02: escala, diâmetros, profundidades, seed, tamanho de chunk e orçamento; definir por benchmark e macro composição antes de T1B.
- Q03: acesso real a inventário Creator Store, direitos, áudio e packs; R06 cobertura por tipo, sem presumir acesso.
- Q04: backend persistente e custo; R04 comparar storage, restore, quota, autenticação, sem contratar serviço sem autorização.
- Q05: ausência de Studio/cliente gráfico; distinguir M4/M5, explorar host opcional, não bloquear núcleo.
- Q06: rig definitivo e thresholds de impacto/escalada; R15/R16 + cliente.
- Q07: regras exatas maldição, respawn, UI, progressão, morte, dano e futuras interações; T1A protótipo e aprovação.
- Q08: nomes finais de zonas, história, criaturas, faixa etária, modelo de monetização, marca/nome e licenças; não inventar.
- Q09: IDs Roblox staging/production ausentes; provisionamento autorizado mais tarde.
- Q10: relatório auditou arquivos seletivos e docs, não árvore integral nem provas visuais; R01 revalidar baseline de código focado na tarefa; não refazer toda pesquisa.
- Q11: limitações de água nativa e comportamento anômalo da L2; R12 laboratório e regra explícita de fluxo.
- Q12: políticas de deltas persistentes, mundo-base compartilhado versus alterações por servidor, conflitos de jogadores; R17 contratos, implementação de destruição posterior.

## 2026-11-28 — destino de testes informado pelo dono
Light in the Abyss: Universe 10769712427, Place 85688010648427, staging/main, para testes e avaliação por temporada. Q09 parcialmente resolvida; produção sem IDs. Não é comprovação de acesso, publicação, backup ou autorização de gastos. A fonte operacional é deploy.targets.json; WORLD_STATE espelha os IDs e mantém versão desconhecida.

## 2026-11-28 — escopo operacional de agentes
Dono definiu agente único por enquanto e autorizou avanço. Preservar arquitetura multiagente reutilizável, sem requisito de executar segundo LLM na T0. Certificação real de múltiplos agentes fica adiada (issue #35), sem simular PASS. Gates Roblox, backup, engine/cliente e gastos permanecem independentes.

## T1-R01 — candidatos de engenharia reversíveis
Seed 712, voxel 4, chunk 32, halo 8, região 64, superfície Y=0, envelope L1 [-1024,-512,-1024,1024,256,1024], streaming 64/256. Derivados dos fixtures R07/R17 e perfil existente, não dimensões finais do abismo nem conversão da obra. L2+ sem limites; fronteira inferior não autoriza transição. Anchor StartArea/Spawn permanece laboratório, save session-only. Revisar após envelope real e macro layout T1-R05.

Identidade de camadas: IDs internos l1–l7 compatíveis com Spatial Core; displayName L1–L7 somente apresentação. Saves, ownership e manifesto usam IDs canônicos; nenhuma alteração no validador espacial.

## T1-R02 — perfil candidato
Manter R15 blocky abyss-blocky-v1 (15 partes visíveis + root, 15 juntas e 15 sockets), roupa-base via paleta; não afirmar comparação engine/cliente nem aprovar visual. Câmera nativa Classic, zoom 4–22 studs, sem scriptable; resposta local discreta de aterrissagem. Inputs extras agrupados atomicamente e limitados, movimento/nado nativos. Ajustes de UX sujeitos a teste touch/PC real.

## T1-R03 — maldição e persistência provisórias
Sem dano/morte por maldição até calibração real. Tolerância vertical 8 studs por episódio, rearmar após descida de 8 studs; intensidade contínua por profundidade, dose 0–100, estágios 20/45/75, recuperação lenta em chão parado, regiões de alívio opcionais sem coordenadas fabricadas. Dose por vida e não persistida; movimento terrestre reduz no máximo 20%, postura/respiração local discretas. Nenhum desbloqueio automático de camadas, nenhuma punição por teleporte/reset explícito; amostras descontínuas reiniciam referência sem zerar dose (não constitui anticheat certificado). Save v2 com migração explícita lab-v1 -> t1-foundation-v1, apenas l1/lab-start no candidato; DataStore desabilitado até aprovação de target e teste real.

## T1-R04 — candidato ambiental
Bandas provisórias 0/128/512 studs, transição contínua, luz por cliente sem efeitos caros; até 3 loops ambientais, 2 one-shots locais, nenhum asset ID inventado. Telemetria local agregada 30 s, sem PII ou tráfego. HUD discreto de profundidade, modo, stamina de escalada e maldição quando pertinente; orientação no lab sem waypoint global inventado. Pool nativo apenas Studio Play em volume reservado vazio, demais peças estáticas do lab descartáveis; não é terreno L1 nem certificação jogável. R05 substituirá lab conforme plano de macrogeometria.

## T1-R05 — layout provisório
Manter envelope 2048 x 2048, superfície Y=0, profundidade 512, seed 712, resolução 4, chunk 32, halo 2 células. Poço principal alarga em direção à superfície (raio 200 no fundo / 340 em Y128), dois lobos assimétricos, quatro elevações baixas e duas rotas iniciais norte/oeste. Macro rampas largas e vistas verificadas em amostras offline, não garantem jogabilidade; R06 elimina aparência geométrica e completa trajetos. Região central inferior livre reservada para L2, não definida nem acessível por transição. Não gerar tudo em memória, nem tratar desconhecido como ar; sem escrita nativa ou promoção de laboratório.

## T1-R06 — Formações candidatas
Detalhes via operadores geológicos R10; manter macro R05 intacta como ancestral. Conector entre descidas em torno de Y -96 a -119, pilar perfurado no quadrante noroeste, terraços/arco sudeste, ilha suspensa nordeste, caverna leste e saliência sul. Coordenadas e formas são escolhas provisórias sujeitas a inspeção de cliente, não design visual aprovado. Cavidade e ilha não implicam rota acessível; interface L2 segue aberta sem conexão. Material rocha, água/vegetação fora deste escopo.

## T1-R07 — água e materiais candidatos
Não fabricar lago nem cortar maciço para forçar água. Canais candidatos selecionados de leitos sólidos completamente suportados, sem cruzar corredores de descida protegidos. Região superficial leste e terraços sudeste são amostras locais; água sem simulação e cascatas apenas descritores. Se não houver queda suportada, a busca falha fechada para revisão. Água quantizada, perfil de umidade derivado dos voxels, lama/grama/ardósia/solo e rocha, sem inventar incidência solar nas regiões com céu fora da cobertura. Lago contido pendente de bacia adequada; nenhuma geometria L2, nenhuma promoção para Place.

## T1-R08 — seleção candidata de vegetação
Reusar catálogo com referências explícitas a mapa-principal, sem confundir revisão de geometria com direitos, acesso no target ou pivô real. Bush_01, Tree_01, Tree_08; chão iluminado com árvores, arbustos em superfícies elegíveis e pequenos candidatos em paredes/tetos de terraços, sem transformar L1 na floresta invertida de L2. Escalas provisórias, espaçamento conservador, margem de 4 studs em células de água e reservas de vista. Luz/cues por zona como metadados, sem IDs fabricados. Props Stone/Stick/Log do S08 aguardam ponte de proveniência/dimensões/pivô, não simular importação. Orçamentos estimados não são FPS medidos.

## T1-R09 — separação de prévia e release
Prévia isolada no Studio, não alterar o Place oficial nem gerar dados falsos de Terrain. Trecho contínuo norte [-32,-160,-384..32,32,-32], duas ROIs de água separadas, spawn em superfície; limites artificiais de segurança somente na prévia. Não representar os recortes como toda a L1. Dados offline recuperáveis, verificação nativa preparada e não executada. Sem conta/segredo ou autorização de mutação; produção não provisionada. Se faltar runtime real, R09 não é certificação jogável completa e T2 não substitui fechamento dessas lacunas.

## RC01 — cadastro e publicação experimental
IDs são inteiros positivos de comprimento variável; não exigir contagem fixa. Antes de aceitar um novo cadastro staging, execute place_provision.py enroll sem --record para verificar GameId/PlaceId no motor e versão, depois --record apenas se identidade validada; use Scene Sync no alvo exato. HTTP 404 é falha de identidade/acesso, não prova de qual dígito está errado; não adivinhar. RC01 usa autorização explícita do proprietário, baseline v1 template verificada (run 46203911633), preview parcial 188 chunks, sem assets importados ou áudio resolvido, sem DataStore. Adaptação do arquivo separado para boot exclusivo do alvo staging; nenhum bypass do deploy legado. Backup integral imutável v1, readback native unsaved, gate CI e trava de writer antes da única submissão; sem retry de POST/PATCH ou rollback remoto automático. Teste humano ainda necessário.

## T1 reaberta após teste humano
Proprietário rejeitou RC01 como entrega da camada: rampa de rocha e corpo próprio invertido. A preferência atual é R15 padrão Roblox com cabeça arredondada (não rig proprietário), alteração em Run 3. Run 1 materializa toda a geometria no envelope original, não redefine escala ou seed; adiciona rota até -476, galerias e relevo superficial. Rota de L2 reservada, sem conectá-la. Rocha provisória, água/vegetação na Run 2. Proibido chamar CI de prova física. Manter versão 2 staging até Run 4.

## T1-R14 — correção de direção artística após v3
O proprietário rejeitou o visual da versão publicada: aparência de backrooms vertical, faixas repetidas de pedra/grama, água/efeitos planos voltados à câmera, poço vazio e cores lavadas. Os screenshots de 29/11 mostram o cliente aberto em várias profundidades, não provam FPS nem certificação geral. Seu esboço em corte exige entrada inicial alta e quase reta, depois funil irregular com terraços largos em todo o perímetro, descidas curvas apoiadas nas encostas, pilares enraizados e ilhas realmente flutuantes. Pontes construídas ligam parede/cavidade, ilha e pilar; ilhas isoladas podem usar planador futuro. Concept de direção artística foi apresentado, não considerado aprovação final.
Novo envelope candidato 8192 x 8192 x 3584, abertura nominal 6144, profundidade 3072, 512 de entrada. Não é escala definitiva: 3.758.096.384 células densas a 4 studs exigem geração por regiões e sparse/lazy, não ampliar o pipeline denso v3. O blockout analítico usa perfil radial com variação angular de altura e raio, 6 setores lógicos, 5 faixas de terraços, 4 pilares e 6 ilhas, 8 conexões de ponte candidatas. Trilhas são cortes na parede com suporte reservado, não rampas suspensas. A ponte longa é elemento construído, não Terrain. Sem materializar voxels ou publicar antes de revisão visual e de geometria. Paleta viva e iluminação legível; vegetação primitiva só placeholder; sem Beam FaceCamera para cachoeiras finais. Avatar preto observado merece correção separada sem rig proprietário.
