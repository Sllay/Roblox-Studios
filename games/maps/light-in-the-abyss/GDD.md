# Game Design Document — Light in the Abyss

Versão 0.1.0 | 2026-11-28 | Baseline de design; jogo ainda não implementado.

## 1. Identidade e experiência
Jogo Roblox de exploração vertical em terceira pessoa. Mundo com profundidade e largura monumentais, camadas de ecossistemas e geometrias distintas, sensação de descoberta, perigo na ascensão, beleza ambiental e movimento com peso. Referência conceitual: Made in Abyss (estudar topologia, atmosfera e regras, sem copiar IP/arte/nomes/personagens). Referência de engenharia/estilo: Black Islands (mapa-principal); não copiar o mapa inteiro. Direção visual stylized cartoon, formas naturais, materiais coerentes, iluminação e áudio espacial. Não usar outro mapa como referência sem pedido.

Pilares: exploração e orientação por landmarks; continuidade espacial sempre que certificada; travessia física expressiva; ambiente como sistema, não decoração; identidade visual própria por camada; desempenho mobile e multiplayer; produção versionada, reproduzível e inspecionável.

## 2. Ciclo de jogo
Primeiro objetivo: mundo explorável, não survival/combat completo. Loop inicial: observar, escolher rota, andar/correr, escalar ou descer, nadar quando aplicável, encontrar pontos de interesse e atravessar ambientes. A exploração tem risco de queda, ascensão e respawn. Futuro: coleta, crafting, equipamentos, fauna, progressão e sobrevivência; regras econômicas, monetização, combate, narrativa e lançamento público ainda não definidos. Não preencher lacunas como fatos aprovados.

## 3. Mundo
Terrain nativo Roblox para geologia, resolução voxel 4 studs; autoria por campo de densidade 3D/SDF e operações semânticas (pilares perfurados, terraços, arcos, cavidades, saliências, ilhas suspensas, rampas). A IA parametriza e inspeciona; materialização algorítmica usa geologia, inclinação, exposição, umidade, luz, bioma e distância da água. Materiais nativos e variantes revisadas; grama nativa quando adequada. Props independentes, naturais, com escala, orientação, suporte e distribuição coerentes; vegetação de chão, paredes e tetos, árvores, arbustos, flores, pedras, gravetos e troncos. Prioridade para biblioteca autorizada. Identidades estáveis e perfis de futura interação: coletável, saúde, recurso/tipo/quantidade, respawn e colisão, sem implementar economia agora.

Hidrografia: nascentes e grafo de drenagem seguem topografia; leitos, poças, lagos, rios, cascatas e fluxo lógico. Água Terrain para volumes estáticos; trechos inclinados/cascatas híbridos após laboratório. Não cortar montanhas para nivelar a água; não deixar água flutuando ou costuras artificiais. Regras anômalas (ex.: fluxos ascendentes em zona invertida) são exceções explícitas.

Escala: profundidades da obra são referência narrativa, não conversão em studs. Diâmetro, profundidade, seed, tamanhos de chunks e limites de coordenadas ficam abertos até benchmark T0. Preferir um Place contínuo; alternativa multi-Place somente se envelope, memória ou topologia exigirem, sem fingir teleporte transparente. Streaming nativo combinado com ativação lógica servidor por região e previsão de queda; sem telas entre zonas quando tecnicamente viável. Não supor queda livre da superfície à última camada.

## 4. Camadas e zonas de conteúdo
Nomes abaixo são descrições de trabalho, não nomes oficiais finais. Cada temporada conclui a sua camada em escopo ambiental e de exploração, incluindo transições com a vizinha, rotas, inspeção, testes e orçamento. A superfície integra T1.

| Camada / temporada | Geologia e zonas propostas | Ambiente e travessia |
|---|---|---|
| L1 / T1 | Superfície e borda aberta, terraços em direção ao poço, pilares altos de topo gramado, perfurações, caminhos laterais, ilhas suspensas, rampas e descida final | Céu visível, vento, grama/rochas, rios e quedas, vistas e rotas alternativas |
| L2 / T2 | Floresta superior, encostas, câmaras com solo/teto/parede, região invertida profunda, transição ao grande poço | Vegetação densa em diferentes normais, correntes de ar, iluminação filtrada e possíveis fluxos anômalos |
| L3 / T3 | Poço aproximadamente cilíndrico, paredes verticais, cavernas interconectadas com diferentes altitudes e saídas | Labirinto lateral, rotas escaláveis, risco de queda, conectividade entre cavernas e L4 |
| L4 / T4 | Grandes plantas originais com reservatórios no topo, campos floridos, regiões úmidas, encostas e caminhos para L5 | Contraste de campos e floresta monumental, água, vapor, luz, bioluminescência, vistas em diferentes alturas |
| L5 / T5 | Região muito larga e relativamente pouco profunda, mar subterrâneo, margens e passagem específica para L6 | Navegação aquática e rotas de transição; não presumir eixo aberto |
| L6 / T6 | Relevo tridimensional, ruínas originais, zonas de anomalia e grandes desníveis | Iluminação não convencional, exploração e travessia complexas |
| L7+ / T7+ | Não definido | Pesquisa futura, identidade original, sem inventar cânone |

Zonas L1 propostas: L1-Z01 superfície/borda e vistas; L1-Z02 terraços e rampas; L1-Z03 pilares/ilhas/arcos/cavidades; L1-Z04 bacias/rios/cascatas; L1-Z05 rotas, vegetação, iluminação/áudio e interface L2. Zonas podem se sobrepor espacialmente como responsabilidades de produção; IDs geométricos definitivos após macro layout. Cada zona tem limites 3D, conexões, focal points, regras ambientais, orçamento e baseline próprios. Não gerar todas as camadas de uma vez.

## 5. Personagem e controles
Decisão do proprietário após RC01: usar R15 padrão Roblox (corpo clássico com cabeça arredondada), não rig dedicado ao mapa. Controle de aparência e acessórios será definido na Run 3; não manter o rig custom como solução final. Articulações pescoço, ombros, cotovelos, pulsos, quadris, joelhos, tornozelos; mãos/pés simples, sem dedos complexos. R15 blocky fixo é candidato técnico inicial, rig proprietário somente se benchmark exigir. Roupas, skins, armaduras e equipamentos internos não mudam comprimento de membros nem hierarquia; attachments/sockets versionados. Validar compatibilidade com Humanoid/Animator, AnimationConstraint/Motor6D conforme backend.

Movimento: idle respirando e pequenas variações, caminhar, correr, pular, cair, aterrissar com compressão/impacto proporcional à velocidade anterior ao contato, inclinação, transições suaves, nado nativo quando apropriado, escalada com geometria real/normais e política de materiais, IK de mãos/pés, stamina e validação servidor quando aplicáveis. Ragdoll com gravidade e colisão ambiental controlada, sem despedaçar; estados parciais/finais, remoção segura e respawn. Não confiar na textura de pedregulho como colisão; não permitir escalada exploit. Controles touch e PC, câmera responsiva, ações e UI legíveis; layout/inputs exatos pendentes de protótipo. Animações fonte/curvas/markers versionados; validar vibração, foot sliding, interpenetração e continuidade.

## 6. Áudio e iluminação
Passos por marcador + contato do pé e material real (Grass, Ground, Mud, Rock/Slate, Wood, Sand, Metal, água etc.), variações autorizadas, volume/pitch limitados. Corrida, decolagem/aterrissagem, impactos, escalada, nado e queda possuem perfis. Evitar som de passos quando não há contato. Sons ambientes em zonas e emissores espaciais próximos (água, vento, cavernas, floresta, flora); orçamento, virtualização, transições e mix coerentes. Iluminação por exposição/campo, céu na superfície, luz filtrada, cristais e flora emissiva; fontes móveis/animais no futuro. Evitar luzes excessivas; verificar cliente real.

## 7. Maldição, persistência e morte
Campo ambiental original contínuo com intensidade variável por profundidade/região, exposição acumulada em ascensão e possíveis regiões de baixa intensidade; não aplicar maldição a todo deltaY positivo. Pulo isolado, saltos sucessivos, escalada, teleporte e respawn exigem regras explícitas, calibradas para gameplay. Pressão maior em profundidade, feedback corporal/respiração/postura/fadiga e áudio antes de HUD invasivo; estágios/limiares não definidos. Referência: auditoria seção Force Field, não copiar punições da obra.

Respawn: candidato inicial é ponto seguro validado dentro da camada desbloqueada onde morreu, escolhido entre pontos elegíveis (não coordenada aleatória cega). Validar chão, espaço livre, água, perigo e geometria atual, sem permitir pular progressão. Fallback para ponto anterior seguro; depois cama/saco de dormir e checkpoint opcional. Save registra versão do mundo, camada, posição lógica/ancoragem e versão de schema; safe-resolve em mudanças. Futuras edições de Terrain e coleta guardam deltas autoritativos, identidade de props, volume/material conservado conforme regras futuras e migração. Não implementar mineração, crafting, mobs ou economia completa na T0.

## 8. Qualidade e escopo
T0 certifica infraestrutura compartilhada, mundo-lab e contratos. T1A instancia sistemas globais do jogo e faz fatia jogável técnica; T1B produz e fecha L1. T2+ adicionam camadas com mesmos serviços, sem refazer núcleo. Critérios: mundo coerente e percorrível, sem costuras/props flutuantes, materiais e água coerentes, áudio/animação integrados, save/respawn, desempenho medido e evidência real. Gates offline/engine/runtime distintos. Orçamento FPS, memória, latência, quantidades, alcance e número de jogadores serão definidos por benchmarks, não por promessa. Sem publicação ou monetização sem autorização.
