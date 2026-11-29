# Roadmap executável — v0.1

Não substituir a auditoria histórica. A numeração T0-R00 a R20 da auditoria é estável para rastreabilidade; zonas agrupam RUNs relacionadas em entregas grandes. Não criar micro-RUNs para prolongar trabalho. Checkpoints internos servem apenas para recuperação; testes focados no que mudou, bateria integrada ao fechar zona, regressão completa em R20. Corrigir falhas no mesmo escopo antes de avançar. T0 significa plataforma completa no escopo aprovado, não jogo completo nem M5 falso.

## T0 — Roblox Studios IA (infraestrutura compartilhada)
| Zona | RUNs originais | Entrega verificável |
|---|---|---|
| Z00 Baseline | R00 | Auditoria congelada, estado e plano. Fechamento documental separado de certificação técnica. |
| Z01 Control plane | R01–R05 | Registry v2, gateway, transações, persistência/restore, contexto e handoff; fixture com retry/lock/stale baseline. |
| Z02 Assets + Spatial | R06–R09 | Asset Intelligence, núcleo 3D, compilador Terrain, observatório. Probe vertical cedo (MaxExtents/limites de chamada, posição, precisão, queda, disponibilidade física); roundtrip e seams. |
| Z03 World production | R10–R14 | Operadores, materiais, hidrologia, props em superfícies 3D, composição/atmosfera; editar região e reconciliar dependências. |
| Z04 Character + Runtime | R15–R17 | Rig fixo candidato, motion/IK/climb/ragdoll/áudio, streaming, multiplayer, persistência/deltas; contratos de futuras mecânicas. |
| Z05 Release + Certification | R18–R20 | Build/staging/rollback, gates, agentes independentes e mundo-lab integrado. Restore por digest e handoff obrigatório. |

R15 pode desenvolver-se em paralelo lógico após R02, R16 após R15; merges com lock e integração em Z04. R06 depende R02–R05, R07 depende R04; R18 não substitui segurança já obrigatória nas anteriores. Não alterar IDs de RUN para encurtar relatório. Não recomeçar plataforma; generalizar tools/ e packages/ com regressão de consumidores, incluindo Black Islands quando necessário.

**Primeira ação (T0-R01):** inspecionar o HEAD atualizado, ler AGENTS raiz, NEXT_STEPS, capabilities.py/json, schemas, testes e workflows existentes; levantar IDs atuais e lacunas contra auditoria; implementar Registry v2 com aliases/intents/effects/forbiddenEffects, schemas/inputs/outputs/permissions, dependências, versões e testes de descoberta/compatibilidade; manter catálogo anterior compatível; registrar novas capacidades, casos negativos, evidências, atualização de backlog e próxima RUN. Não criar gateway paralelo nem reescrever geradores. Começar por implementação real, não nova auditoria geral. Em R02, gateway usa Registry v2, CLI/JSON com planner/executor e MCP opcional; R03 transações e retomada.

T0 gates: M3 para integração, M4 para capacidades de engine verificáveis, M5 somente com cliente real quando aplicável. Para capacidades sem runtime, evidência de máximo aplicável; bloqueios runtime explícitos não equivalem a PASS. Mínimos: fixture volumétrico com terraços, pilar, arco, rio/cascata/lago, cavernas empilhadas, teto, flora invertida, escalada; testes de precisão, throughput, chunk seam, water profile, suporte, assets, rig/markers, streaming e restore; comparação entre agentes sem chat. Fechar núcleo cloud sem inventar render; manter gate M5 aberto e impedir promoção que dependa dele. Escopo comercial: contratos de passes/produtos/analytics/anúncios com permissões segregadas, não gastos.

## T1 — Primeira camada + sistemas globais
T1A (primeira metade, sistemas do jogo, não ferramentas duplicadas):
| Zona | RUN | Entrega |
|---|---|---|
| A01 | T1-R01 | Instanciar world manifest, coordenadas/depth/layer registry, seed, limites, baseline de staging, perfil de render/streaming e serviços compartilhados. Escolher escala com resultados T0, sem inventar IDs. |
| A02 | T1-R02 | Personagem blocky fixo definitivo, motion stack, toque/PC, câmera, escalada, aterrissagem e ragdoll, sockets/roupas base; testes por rig/contato/impacto. |
| A03 | T1-R03 | Spawn seguro, save/versionamento/migração, morte/respawn, campo ambiental e exposição à ascensão, feedback corporal, segurança servidor. |
| A04 | T1-R04 | Áudio material/ambiente, iluminação/transições, perfil de navegação/nado, telemetria e fatia vertical jogável com gates reais. |

T1B (segunda metade, L1):
| Zona | RUN | Entrega |
|---|---|---|
| B01 / L1-Z01 | T1-R05 | Macro layout da superfície, borda aberta, eixo, rotas, vistas, limites e conexão futura L2; aprovação de composição por evidência. |
| B02 / L1-Z02/03 | T1-R06 | Terraços/rampas, pilares perfurados, ilhas suspensas, arcos/cavidades e caminhos interligados; validação de geometria e travessia. |
| B03 / L1-Z04 | T1-R07 | Hidrografia, materiais, solo/rocha, nascentes/rios/cascatas, iluminação/exposição; sem escavações artificiais ou água sem suporte. |
| B04 / L1-Z05 | T1-R08 | Vegetação, props, landmarks, áudio, zonas seguras, composição e polimento; reuso de assets, budgets, rotas e conexão L2. |
| B05 | T1-R09 | Certificação integrada de L1, cliente mobile quando disponível, regressão, world version, restore, staging autorizado, checkpoint de fechamento. |

Nenhuma camada considerada pronta sem geometria, rotas, água/materiais, composição, props, luz, áudio, integração de sistemas globais, performance e transição futura avaliados. Caso M5 não disponível, status provisório, sem declarar conclusão visual. Fauna, combate, crafting e monetização fora deste fechamento ambiental salvo decisão explícita.

## T2+ — Uma camada por temporada
| Temporada | Zonas de conteúdo iniciais |
|---|---|
| T2 / L2 | Z01 floresta normal; Z02 câmaras/laterais; Z03 floresta invertida; Z04 água/vento/luz/rotas; Z05 integração e transição L3 |
| T3 / L3 | Z01 eixo e falésia; Z02 grafo de cavernas; Z03 rotas verticais/saídas; Z04 ambientes e conexão L4; Z05 certificação |
| T4 / L4 | Z01 macro relevo; Z02 vegetação monumental com reservatórios; Z03 campos floridos; Z04 hidrologia/vapor/iluminação/rotas; Z05 certificação e L5 |
| T5 / L5 | Z01 bacia e mar; Z02 margens/câmaras; Z03 travessias aquáticas; Z04 passagem original L6; Z05 certificação |
| T6 / L6 | Z01 relevo/ruínas originais; Z02 anomalias ambientais; Z03 rotas e iluminação; Z04 integração; Z05 certificação |
| T7+ | A definir a partir de pesquisa e decisão de design, sem bloquear T0/T1 |

A cada temporada: definir contrato de fronteira 3D com camada seguinte, expandir apenas módulos necessários, proteger conteúdo aprovado, registrar alterações e migração de saves. Reutilizar sistemas; não transformar uma zona em reescrita global. Nomes, proporções, budgets e cronograma de calendário são provisórios. Gameplay profundo (fauna/coleta/crafting/progressão) recebe temporadas/fases próprias após bases ambientais; não perder seus contratos.

## Ajuste aprovado — R19
O dono definiu agente único no escopo atual e autorizou avançar para R20 com benchmark offline de processos. A comparação cega de LLMs independentes fica na issue #35 como evolução futura, sem bloquear a temporada. A certificação real de engine/cliente continua separada e obrigatória para as capacidades que a exigem.

## Fechamento T0 — 2026-11-28
R20 passou CI e foi integrada no PR #37. 21/21 RUNs encerradas no escopo offline/documental autorizado; T0 M3, sem afirmar engine M4/cliente M5. T1-R01 inicia contrato de mundo e staging read-only, com escala candidata condicionada a probes e segurança de publicação ainda bloqueada. Ver checkpoint T0-R20 e WORLD_STATE.

## T1 reaberta — avaliação real RC01 v2
RC01 abriu no cliente mobile, mas apresentou rampa isolada, horizonte vazio, placeholders, corpo custom invertido e botões sobrepostos. A cobertura era somente 96.256/50.331.648 células, não L1 concluída. R10 (Run 1) geografia integral; R11 (Run 2) ambiente natural; R12 (Run 3) R15 padrão e jogabilidade/apresentação; R13 (Run 4) otimização, publicação e teste real. Preservar T1-R01..R09 como histórico de infraestrutura, sem considerar temporada concluída. Não publicar nova prévia parcial como L1.

## T1 — Redesign após v3 (não iniciar L2)
R14: concept estrutural, blockout 3D, grafo e revisão. R15 proposta: integração com campo volumétrico regional, terraços/trilhas com prova de suporte e clearance, cavernas, pilares/ilhas e pontes com survey. R16 proposta: hidrologia, material orgânico, vegetação stylized autorizada, luz/cor e comparação visual. R17 proposta: cliente, personagem, desempenho, rollback e staging com autorização. IDs futuros sujeitos ao checkpoint. Preservar sistemas globais e v3 como referência técnica, não resultado artístico aprovado.
