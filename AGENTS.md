# Trabalho paralelo na Kyara Studio 3

Antes de iniciar ou retomar uma etapa, execute `python checks/conferir_github.py` na raiz. Repita antes de editar uma área que outra conversa esteja alterando, após testes demorados e antes de testar uma atualização, entregar mudanças ou publicar. A consulta usa Git e a CLI autenticada do GitHub. Sem a CLI, consulte a mesma informação pelo conector GitHub e pelo Git.

- Confira o SHA de `origin/main`, a versão de `studio.go`, a última versão publicada e as PRs abertas, inclusive as que têm outra branch como base. Para uma PR citada pelo usuário, consulte também `gh pr view NUMERO --json state,baseRefName,headRefOid,mergedAt,mergeCommit`. Uma PR pode ter sido integrada por squash.
- Compare o pedido com os commits recentes e o conteúdo das PRs relacionadas. Leia os diffs e os testes antes de implementar. Arquivos em comum indicam onde revisar. Uma mesma função pode estar sendo desenvolvida em arquivos diferentes.
- Se a base avançou, preserve as mudanças locais e integre as novidades da principal antes de continuar. Use avanço direto quando possível. Se uma PR ainda estiver aberta, coordene o escopo e teste a combinação em cópia separada. Evite duplicar correções, rebaixar a versão ou incluir uma PR alheia no patch.
- Se o SHA da principal ou de uma PR relevante mudar durante o trabalho, revise o novo diff e repita os testes afetados. Registre a base verificada na entrega. Se a consulta falhar, informe a limitação e distinga a cópia local do estado confirmado no GitHub.

## Atualização da instalação em uso

Localize a central Windows existente. Confirme a versão, a revisão da entrega e o estado da apuração. Faça a atualização no painel **Atualização → Instalar e reabrir**, usando o executável e o SHA-512 da mesma revisão, em uma pausa da apuração. Depois da reabertura, confira a versão e a preservação do perfil, dos resultados e dos ajustes do OBS.

Não gere ZIP, instalador ou uma instalação paralela para atualizar a Kyara. Se a sessão não der acesso à central instalada, informe o acesso pendente e identifique separadamente os testes que passaram no código ou em outro ambiente.

## Homologação de OCR e OBS

Use o [registro de homologação aprovado](HOMOLOGACAO-OCR-OBS.md) como base. Antes de integrar ou publicar uma revisão, confira a regressão de OCR e o intervalo de 300 ms nas consultas do Programa do OBS Portátil durante a apuração. Registre a origem inicial das posições e respeite a identidade de cada live inédita.
