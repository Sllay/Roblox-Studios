# Agent Gateway — T0-R02

Interface offline para qualquer agente: JSON por stdin/arquivo e stdout, sem shell, sem serviço pago e sem chave Roblox. Reutiliza o Registry v2, workspace, visual_lookup e scene_query. Nenhum dispatch dinâmico via entry do catálogo. Um plano é uma única ação explícita; dependencyOrder indica pré-requisitos, não dispara operações dependentes. DAG multi-step, autorização de writes, locks, retry e recibos duráveis pertencem à R03. 

## CLI / protocolo
```sh
printf '%s' '{"project":"light-in-the-abyss","intent":"validar workspace"}' | python tools/agent_gateway.py discover -
printf '%s' '{"schemaVersion":1,"project":"light-in-the-abyss","intent":"validar workspace","capabilityId":"project.workspace","arguments":{"operation":"validate"}}' | python tools/agent_gateway.py plan - > plan.json
python tools/agent_gateway.py execute plan.json
```
Arquivos de plano são locais e opcionais; o gateway não grava por conta própria. Transporte genérico: `python tools/agent_gateway.py request -`, envelope `{"schemaVersion":1,"method":"discover|plan|execute","params":{...}}` (escolher um method). Usa a mesma função handle para futuro adaptador MCP. MCP real continua planejado e não certificado; não criar protocolo fictício nem instalar dependências para simular integração.

## Política / contratos
Plano vincula request, versão de contrato, digest do registry, ordem de dependências, fontes/input local e blockers. Executor recalcula o plano inteiro, recusa alteração ou mudança de evidência, valida schema e usa allowlist fixa de funções Python; não usa eval, shell ou comandos vindos do usuário. Digest é integridade/detecção de mudança, não assinatura/autorização. Dados carregados na preparação são usados no adapter; não há garantias transacionais contra modificações concorrentes de código (R03). Limites: 256 KiB request/plano, 2 MiB resultado, campos fechados, chaves JSON duplicadas recusadas, game/pack explícitos. Exit 0 observado/descoberto, 3 bloqueado, 2 erro. A saída inclui remoteMutationAuthorized=false em todos os casos de execução, status observed/blocked/failed, evidence refs e receiptDigest quando há plano válido. Não confundir receipt de observação com publicação.

| Capability | Operações aceitas | Pré-requisitos |
|---|---|---|
| project.workspace | list / validate | workspace local válido; resultado limitado ao projeto |
| agent.capability_registry | discover | catálogo v2 |
| asset.visual | lookup | game, pack, query explícitos, ficha local correspondente |
| scene.query | query | target configurado, baseline local com IDs e digest íntegros; não chama Scene Sync remoto |
Os demais IDs continuam descobríveis, mas execução retorna blocked/no_reviewed_gateway_adapter. Writers offline como scaffold/catalog e build não são habilitados ainda. Mesmo allow-staging no Registry não concede permissão. Gateway não substitui CLIs legadas; bindings gateway_readonly representam apenas o subconjunto de operações descritas. A leitura de outros projetos não é presumida: selecionar projeto explicitamente. Biblioteca global R06.

## Dependências e limites
MCP adapter é opcional; CLI/JSON é o transporte primário e testável. Não há host Studio, credenciais novas ou Roblox writes. Certificação do núcleo local depende da CI. R03 acrescentará autorização, transações e journal/recovery antes de permitir writes; R04 storage/evidence persistente; R05 contexto. A metadata de Registry ainda não equivale a semântica geral de efeitos. Testes cobrem casos positivos e negativos, integridade, projeto, escopo, operações bloqueadas, CLI e reutilização de filtros existentes.

R03: use docs/AGENT_JOURNAL.md para persistência/DAG/locks de planos read-only. Writers remotos não estão habilitados; não tratar journal local como autorização ou lock distribuído.
