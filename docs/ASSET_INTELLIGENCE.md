# T0-R06 — Asset Intelligence

## Arquitetura
Índice derivado, não banco duplicado. Reutiliza game/assets/catalog.json, visual-reviews/<pack>.json (visual_lookup.lookup), release-manifest.json em asset-library/approved e receipts de uploads S08. Cada entrada tem identidade estável (Roblox asset ID ou pack+selector digest ou release local), observações com source SHA-256, evidências e scope. Reaproveita a biblioteca original sem importar ou publicar. Reuse policy por jogo limita quais outros mapas podem ser lidos; Light in the Abyss referencia somente mapa-principal (Black Islands). Nenhum arquivo de Entre Reinos é lido. Fonte atual de visual: 23 plantas revisadas do pack 79689531752352; 6 auxiliares separados, não candidatos de decoração. Dimensões aproximadas X/Y/Z em studs; estilo, biomas, confiança, mesh/PBR, scripts, revisão e selector são dados observados, não invenção. Upload receipt e release manifest são evidências históricas; hash de arquivo fonte comparado quando dentro do orçamento. Não confundir original próprio com autorização automática de outro jogo.

## Consulta
```sh
python tools/assets/intelligence.py --game light-in-the-abyss
python tools/assets/intelligence.py --game light-in-the-abyss --query pinheiro --biome floresta-coniferas
python tools/assets/intelligence.py --game light-in-the-abyss --query arbusto --max-height 12
python tools/assets/intelligence.py --game light-in-the-abyss --query pedra
```
Gateway capability asset.intelligence: argumentos game, query, biome/style/maxHeight/limit opcionais. Plano prende digest do índice e fontes; executor revalida. Pesquisa com vocabulário curado PT/EN e fichas, não embeddings nem modelo de visão novo. Resultados com conflitos não são resolvidos por escolha silenciosa: preservar observações. Não presumir cor final PBR a partir de miniatura. Filtros de tamanho/bioma/estilo excluem evidência ausente; auxiliares excluídos por padrão. Zero resultados significa falta de candidato no escopo, não falta de asset no Roblox.

## Cobertura de inventário (não certificado ao vivo)
Referências oficiais consultadas:
- https://create.roblox.com/docs/cloud/guides/inventory — categorias documentadas do Inventory API v2: avatar, roupas, compras/recompensas listadas; não promete todos os modelos Creator Store.
- https://create.roblox.com/docs/cloud/reference/features/inventories — GET legado por tipo /v2/users/{userId}/inventory/{assetTypeId}, não recomendado; possibilidade de inventário público.
- https://create.roblox.com/docs/production/creator-store — aquisição de assets no Creator Store é distinta de acesso técnico.
`python tools/assets/owned_inventory.py --user-id USER_ID --type model --type audio --max-pages 5` é probe explícito, paginado, limitado, sem cookies/credenciais, sem redirects, sem compra. Não usar ID de recibo como identidade do operador sem confirmação. Não atribuir cobertura universal mesmo quando cursor termina. Privado/403, 429, 404, schema inesperado, orçamento ou cursor repetido retornam cobertura incompleta. Tipos model/audio/mesh/decal/animation; grupos e inventário autenticado não cobertos. A CLI precisa de teste real autorizado para certificar cobertura. A conta e o alvo de Light in the Abyss não foram consultados nesta RUN. Outputs de probe são evidência externa a revisar; não mesclados automaticamente ao índice persistente. Para asset recém descoberto use discover, access, pack, visual_memory e os catálogos existentes para persistir dados revisados. Nenhuma geração de IDs falsos.

## Gates de segurança
Acesso loadable/audit antigo != direitos atuais ou importação. Todos os resultados retornam importAuthorized=false, fresh audit e rights review obrigatórios; scripts conhecidos bloqueiam candidato, e ausência de scripts observada historicamente não equivale a auditoria atual. Use asset.inventory/asset.access, pack_import.py/asset.code_audit/asset.component_extract existentes, com seleção exata do modelo, auditoria desconectada, verificação de PBR/IDs/dependências e regras de import staging. Nunca executar scripts de terceiros, comprar, mudar permissões ou republicar binários externos. Asset component extraction legado não certificado para novo alvo; não habilitar via metadata. Nenhum Place publicado nesta RUN. Acesso real do novo universo, cobertura privada/grupo, preview texturizado e direitos permanecem pendentes de evidência. Testes CI verificam dados reais já registrados, gateway, filtros, exclusão de auxiliares, prevenção de autorização indevida e probe simulado.
