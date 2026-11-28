# Protocolo de execução e checkpoint

Fonte histórica: auditoria T0-R00 imutável. Fonte de intenção: GDD/decisões. Fonte de planejamento: roadmap/backlog. Fonte do estado corrente: WORLD_STATE.json. Estado observado Roblox só por evidência Scene Sync/readback; nunca confundir documento com estado remoto.

## Cada RUN
1. Leia contexto mínimo, HEAD, catálogo, dependências e última evidência. Resolva requisitos e preserve escopo; classifique reutilizar/estender/corrigir/consolidar/criar/bloqueado. Registre gap se necessário.
2. Defina baseline e plano tipado com efeitos, invariantes, critérios de aceite, dependências, permissões e orçamento. Evite writes concorrentes; reconcilie timeout antes de retry.
3. Execute o escopo completo; checkpoints internos registram retomada, não encerram RUN. Use testes focados em mudança e negativos; reaproveite resultados se input digest igual. No fechamento da zona, integração e regressão relevante; na certificação R20, bateria geral. Não adiar falha essencial.
4. Registre receipt em docs/checkpoints/<RUN>.md (ou registro compartilhado referenciado): data, agente/modelo quando conhecido, parent/commit, versão/hash de entradas e saídas, arquivos, capability IDs, testes/comandos e resultados reais, evidências persistentes, bloqueios, riscos, decisões, próxima ação, rollback e status.
5. Atualize WORLD_STATE.json e backlog da temporada ativa (preservar T0_BACKLOG.json histórico), GDD/decisões quando a intenção mudar. Commit pequeno e revisável no Git. Não apagar evidência anterior nem marcar sucesso só porque código existe.
6. Para staging/produção, siga AGENTS raiz, Scene Sync, permissões e confirmação aplicável. Não armazenar secrets nem dados de jogadores no Git.

Estados: pending, in_progress, blocked, failed, verified_offline, verified_engine, verified_runtime, complete_documental, complete. M0–M5 exatamente conforme auditoria (M0 conceito, M1 contrato, M2 implementação, M3 integração, M4 engine, M5 runtime). Não atribuir maturidade sem prova. Capacidade sem aspecto runtime declara runtimeNotApplicable e evidência máxima aplicável. Se bloqueada, registre causa, o que foi testado, próximo probe, critério de desbloqueio; não simule PASS. Handoff deve permitir segundo agente retomar sem chat. World state separa progresso de engenharia, mundo gerado e publicação real.
