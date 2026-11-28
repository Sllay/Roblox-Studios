# T0-R04 — Persistent Evidence & World Repository

CAS local em dist/world-repository (ou --store em volume durável). SHA-256 por objeto; manifesto imutável canônico contém project, sourceCommit (informado pelo operador, não atestação de Git), parent, coverage e lista explícita path/role/sha256/size. Sem catálogo paralelo de scene snapshots. O mesmo conteúdo é armazenado uma vez, inclusive entre versões; diff compara arquivos por nome, papel e digest. Nenhum GC automático. Histórias com parent do mesmo projeto, sem ciclos, até 256 versões. Uma snapshot contém apenas os arquivos declarados; não presume captura completa. Canais de terreno e dados de mundo entram como bytes produzidos pelos compiladores futuros. Não inclui licença de assets ou autorização para publicação.

## Uso
```sh
python tools/world_repository.py --store /path/cas snapshot /path/staged-input request.json
python tools/world_repository.py --store /path/cas verify SNAPSHOT_ID --history
python tools/world_repository.py --store /path/cas diff OLD NEW
python tools/world_repository.py --store /path/cas restore SNAPSHOT_ID /path/new-directory
python tools/world_repository.py --store /path/cas export SNAPSHOT_ID transfer.zip
python tools/world_repository.py --store /path/other import transfer.zip --head SNAPSHOT_ID --bundle-sha256 BUNDLE_HASH
python tools/world_repository.py --store /path/cas backup-journal /path/jobs.sqlite3 --project light-in-the-abyss --source-commit COMMIT
```
request.json exemplo: {"schemaVersion":1,"project":"light-in-the-abyss","sourceCommit":"<40 hex do commit>","parent":null,"coverage":"generated_world","files":[{"path":"chunks/0.bin","role":"world"}]}. Fonte é uma árvore explicitamente preparada e quiescente; não copiar repo inteiro, .git, env, secrets ou dados privados. Coverage source_only, structural_only, generated_world, evidence_only ou mixed_offline; não afirma completude do engine. O operador revisa direitos, conteúdo e escopo. Filtro de nomes não é scanner de segredos. Snapshot de arquivos comuns detecta mudança de tamanho/mtime/inode durante leitura, não fornece transação global; parar writers ou materializar checkpoint estável antes. SQLite exige backup nativo, não copiar arquivo live/WAL. Backup verifica integridade, foreign keys, recibos e eventos via Journal; exige um único projeto no banco. Uma restauração de journal com jobs em running mantém locks; reconciliar e confirmar worker anterior parado, nunca iniciar dois journals divergentes.

## Transferência e durabilidade
Export ZIP sem compressão inclui toda a linhagem e objetos deduplicados. Import exige head pinado, opcionalmente hash do ZIP, sem extractall, valida caminhos/entradas/tamanhos/hashes antes de publicar head. Recebimento pode deixar objetos órfãos verificáveis em falha; não publicar head inválido. Prova CI usa artifact transfer em job separado com store vazio e restore comparado. GitHub Actions artifacts expiram e não são armazenamento permanente; não contratar serviço nem adicionar credenciais nesta RUN. Para operação entre execuções futuras, guardar bundle em volume/objeto privado com política de retenção externa, e recuperar por hash. Não guardar mundos grandes/privados em Git público. Backend remoto permanente ainda não configurado. Não compartilhar SQLite WAL por rede; serializar handoff de workers. Limites: 512 MiB por arquivo, 2 GiB por snapshot/bundle de objetos, 20k arquivos, 16 MiB manifesto. Repositório local pressupõe filesystem confiável, hard links e fsync (runner Linux); não é sandbox contra administrador ou processos hostis. Restore cria diretório novo, verifica cada byte, nunca sobrescreve mapas ativos. Restore do Place Roblox permanece planejado, exige native voxel roundtrip, cena, assets, scripts e gates staging. Snapshot estrutural não é backup completo.

Dependência de execução: Pillow==11.3.0 (import indireto do Gateway/Scene Inspector). Os runners produtor e consumidor instalam a mesma versão fixada pela CI principal.
