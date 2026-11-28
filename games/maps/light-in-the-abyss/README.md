# Light in the Abyss

Projeto Roblox de exploração vertical, mundo estratificado e direção artística stylized. Status corrente em WORLD_STATE.json; sem mundo gerado ou Place associado.

## Entrada para qualquer agente
1. Leia AGENTS.md e WORLD_STATE.json.
2. Leia GDD.md, ARCHITECTURE.md e ASSET_STYLE_GUIDE.md.
3. Leia docs/ROADMAP.md para a próxima RUN e docs/T0_BACKLOG.json para a rastreabilidade.
4. Consulte docs/audit/T0-R00_AUDIT_2026-11-28.md como baseline histórica, sem reescrevê-la.
5. Consulte docs/CHECKPOINT_PROTOCOL.md e docs/DECISIONS.md antes de editar.

O template do monorepo fornece somente um Place local demonstrativo, não a primeira camada. IDs staging/production permanecem nulos. Nenhum deploy autorizado neste checkpoint. T0 desenvolve a plataforma compartilhada; T1 implementa sistemas globais do jogo e depois a camada 1.

A auditoria foi transcrita do relatório da Pesquisa Aprofundada de 28/11/2026; o texto, tabelas e diagramas foram preservados, com referências convertidas em links Markdown e imagens externas representadas por links de origem. Não é uma exportação byte a byte do widget.

Handoff automatizado: `python tools/project_context.py build --project light-in-the-abyss` (consulte docs/PROJECT_CONTEXT.md na raiz).
