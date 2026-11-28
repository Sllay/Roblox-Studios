# Capability Registry v2 — T0-R01

Registro canônico único em tools/capabilities.json (schemaVersion 2). capabilities.py preserva o formato legado v1 por padrão e load() retorna projeção dos sete campos legados. --v2 expõe contratos. Nenhum comando deste módulo executa ferramentas Roblox ou publica.

## Consultas
```sh
python tools/capabilities.py --discover "pintar o terreno" --project light-in-the-abyss --effect terrain.material --forbid-effect terrain.occupancy --forbid-effect terrain.liquid --allow-staging
python tools/capabilities.py --discover "criar um riacho" --project light-in-the-abyss
python tools/capabilities.py --v2 --id terrain.paint
python tools/capabilities.py --gap "gerar floresta volumétrica" --project light-in-the-abyss
python tools/capabilities.py --inventory-query "terrain"
python tools/capabilities.py --inventory
python tools/capabilities.py --guard
python tools/capabilities.py --id terrain.paint --validate-request request.json
```

Resultado discovery contém score, motivos, blockers, dependencyOrder, capability e executionAuthorized=false. Matching lexical determinístico normaliza acentos/case, usa alias inteiro e overlap de tokens; não é interpretação completa de linguagem natural. Efeitos obrigatórios/proibidos devem ser declarados explicitamente pelo agente; não inferimos negação automaticamente. --allow-staging apenas seleciona contexto de descoberta, nunca concede permissão. Escopo any significa candidato não pinado a um slug conhecido no cadastro, não prova de compatibilidade universal. legacy exige revisão; historical bloqueia reutilização; mapa-principal limita piloto. Dependência em escopo antigo exige review. planned não é executável.

## Contrato
id, entry, mode, status, purpose, requires e produces preservam identidade histórica. contract acrescenta version, intentKey, aliases, scope, limitations, effects, forbiddenEffects, permissions, approvalRequired, binding, inputKind, inputSchema, outputSchema, components, workflows e reuseReview. Efeitos descrevem mutações declaradas (não uma prova de que a implementação não tem outras); permissões são políticas, não escopos OAuth concedidos. typed_request descreve o envelope de solicitação de comandos inspecionados, não a linha de comando e não substitui validação nativa. unbound representa entrada ainda não adaptada. outputSchema é envelope de evidência alvo para R02/R03, não promete que CLIs legadas já o emitem. O validador suporta subconjunto JSON Schema (object/array/string/integer/boolean, enum, minimum, required, additionalProperties=false). Binding manual/library/planned não é adaptador executável. R02 fará dispatch por allowlist explícita com operação/argumentos/scope verificados, nunca executar string retornada pela busca. R03 transações e idempotência. 

## Inventário e guard
Baseline T0-R00: 457 arquivos observados por tree do Git, em tools/ com extensões de código reconhecidas e .github/workflows/*.yml/*.yaml. Entradas registradas e componentes/workflows têm owner único. Caminhos anteriores sem contrato são historical_unclassified (leads, não aprovados nem certificados). Arquivos novos rastreados dentro do escopo devem ter owner, caso contrário --guard falha. Não ampliar a baseline para silenciar falhas. Revisão de PR protege baseline e próprio gate; não é sandbox nem detector semântico universal de duplicação. IDs e intentKeys repetidos, entradas repetidas e aliases conflitantes sem reuseReview explícito falham. Antes de introduzir capability, registre comparação com existente e justificativa. CI do monorepo roda guard + testes; não adicionamos workflow paralelo.

## Evidências e limites
Base do catálogo original: 41 registros observados, ampliados para 63; estados históricos mantidos. Inventário de caminhos não representa auditoria individual de todos os scripts. Pipelines legados complexos permanecem manuais/sem binding. Ferramentas não registradas de publicação, provisionamento e commerce não são habilitadas por esta RUN. Sem Place novo, sem chaves, sem gasto, sem cliente gráfico. Este componente é offline; não precisa de runtime visual. Validação final depende da CI do commit. R02 só deve começar após aprovação.

Exemplo de pintura no Light in the Abyss: a descoberta identifica terrain.paint, mas retorna dependency_scope_review:quality.gate até revisão do gate legado. Encontrar a ferramenta não implica prontidão para aplicar. O gate contém código específico de mapa-principal e entre-reinos, portanto a revisão não deve ser ignorada.
