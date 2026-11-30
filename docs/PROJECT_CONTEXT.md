# T0-R05 — Project Context Engine

Contexto derivado, não um segundo banco de memória. Fonte de verdade: Git, AGENTS raiz/local, GDD, arquitetura, manifest, World State, backlog, decisões, checkpoints, Registry, Journal e CAS. Não depende do histórico da conversa, de LLM, de embedding ou de serviço pago.

```sh
python tools/project_context.py build --project light-in-the-abyss --intent "buscar uma árvore" > context.json
python tools/project_context.py verify context.json
python tools/project_context.py --db /path/jobs.sqlite3 --store /path/cas build --project light-in-the-abyss --job JOB_ID --snapshot SNAPSHOT_ID > context.json
python tools/project_context.py --db /path/jobs.sqlite3 --store /path/cas verify context.json
```

Envelope schemaVersion 1, HEAD real, SHA-256 dos arquivos rastreados e digest canônico do pacote. Validação de DAG/status/backlog e consistência World State; modo validate_current_candidate impede interpretar candidato como pronto. readyCandidates é sugestão de dependências, não autorização nem ordem de avanço. Regras raiz/local e GDD/arquitetura/decisões/protocolo/último checkpoint entram integralmente. Roadmap/backlog/auditoria (referência no estado), checkpoints anteriores e Registry permanecem nas fontes canônicas; consulta do catálogo é lexical via R01, inclui blockers e versões. Projetos sem World State/backlog retornam basic_only, sem inventar RUN. Ausência parcial falha. Não navegar por caminhos arbitrários de metadados. O agente deve abrir documentos referenciados antes de editar. Budget em bytes UTF-8, default 256 KiB, máximo 512 KiB, sem truncar silenciosamente regras. O digest não é assinatura; verificação recompõe pacote atual, não concede autoridade.

Journal/CAS são entradas opcionais explícitas (até 16 IDs de cada). Read-only, isolamento de projeto, validação de recibo/chain ou lineage/objetos. Não criar DB/store ausente; não devolver token de fencing, payload de ferramenta ou segredo. Status de job interrompido exige reconciliação R03; context não retoma sozinho. Artifacts expirados não são recuperáveis automaticamente. CI remota apenas registrada nos documentos, não rechecada por este CLI. Alteração de HEAD, fonte, job ou snapshot torna pacote obsoleto; dirty checkout explicitado, fontes verificadas por hash, sem garantia de snapshot atômico de toda árvore. Não usar como prova de estado Roblox. Integração MCP segue opcional.

## Gate Z01
Regressão integrada cria planos reais do Gateway, journal DAG, simula interrupção, faz backup SQLite pelo CAS, export/import para store separado, restaura, carrega contexto com job interrompido, verifica integridade, recupera explicitamente e demonstra que contexto anterior fica obsoleto. Além disso, CI existente mantém teste de transferência entre runners da R04 e regressão geral. É prova automatizada de handoff de dados, não prova de um segundo agente independente (R19). Backend durável externo e writers remotos continuam bloqueados, runtime gráfico não conectado.

## Crescimento do contexto (R15)
O histórico e os recibos da L1 ultrapassaram o orçamento padrão anterior durante o handoff integrado com Journal/CAS. O padrão passa a 256 KiB; o teto de 512 KiB, a falha fechada em orçamento explícito insuficiente e o conteúdo integral obrigatório permanecem. O erro informa tamanho necessário e permitido. O plano de redesign também entra nas fontes verificadas por hash, sem copiar seu conteúdo integral no envelope.
