# Instruções locais — Light in the Abyss

As regras do AGENTS.md raiz prevalecem. Este projeto não concede autorização para publicação, gastos, novas permissões ou alteração de outros mapas.

Antes de executar:
- Leia WORLD_STATE.json, GDD.md, ARCHITECTURE.md, docs/ROADMAP.md, docs/T0_BACKLOG.json, backlog da temporada ativa indicado em WORLD_STATE.json, docs/DECISIONS.md e docs/CHECKPOINT_PROTOCOL.md. Consulte a auditoria integral conforme a tarefa.
- Consulte tools/capabilities.json, tools/capabilities.py e docs/NEXT_STEPS.md antes de escrever nova ferramenta. Reuse, estenda ou corrija; nova capacidade exige justificativa registrada, contrato, testes e registro. Não crie segundo pipeline paralelo.
- T0: ferramentas e contratos reutilizáveis em tools/ e packages/; apenas fixtures e documentação específicos neste mapa. Não modifique outros jogos por conveniência. Preserve compatibilidade e teste os consumidores afetados.
- Use Terrain nativo, canais sólidos/líquidos separados, geração 3D determinística, edições regionais com suporte de props reconciliado; nunca Terrain:Clear nem água plana cortando montanhas.
- Reutilize assets autorizados e catalogados antes de criar. Não execute scripts de terceiros nem redistribua binários sem direitos.
- Corpo do jogador R15 padrão Roblox conforme feedback RC01; remover rig dedicado na Run 3, sem importar bundles externos não autorizados.
- Diferencie teste offline, Open Cloud/headless e runtime real. Não declare M5, aparência, FPS, áudio ou física sem evidência apropriada.
- Cada RUN entrega todas as capacidades previstas na sua zona e checkpoint, não apenas fragmentos; micro-checkpoints são internos. Testes focados por alteração, regressão integrada por zona e gate final; não repita baterias caras sem mudança relevante.
- Atualize WORLD_STATE.json e registre receipt com baseline/commit, arquivos, resultados, bloqueios, próxima ação e evidências. Não marque pendências como concluídas sem verificação.
- Sem publicação Roblox, alteração de credenciais ou gasto até autorização aplicável. Scene Sync e procedimentos de staging da raiz continuam obrigatórios.

Contexto estruturado: `python tools/project_context.py build --project light-in-the-abyss --intent "tarefa"`. Consultar fontes e checkpoint; nunca confundir candidato com CI aprovada.

## Resolução autônoma de dependências ambientais
- Primeiro consultar catálogo/reuse policy, releases locais aprovados, hashes e evidências de acesso, direitos e contato específicas do alvo. Nunca presumir licença ou acesso em outro universo. Não pedir nova aquisição ou permissão apenas para continuar um candidato offline.
- Se asset externo não for utilizável, usar alternativa original source-native compatível (ex.: módulo R11), preservando a referência externa como indisponível; recalcular dimensões, suporte, espaço, orçamento e identidade. Não representar alternativa como o modelo original externo, não promover biblioteca nem publicar automaticamente.
- Raízes locais explícitas, posicionamento comprovado offline e prova de contato em sessão com correção limitada e rejeição registrada. Sem falsear certificação do cliente. Se não houver alternativa legítima, marcar bloqueio específico e continuar tarefas independentes. Escalar ao usuário apenas decisões realmente necessárias de direitos, gastos, novas permissões ou produção.
