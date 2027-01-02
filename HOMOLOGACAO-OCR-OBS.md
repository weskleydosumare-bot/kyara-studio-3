# Homologação de OCR e OBS · Kyara Studio 3

**Estado registrado em 02/01/2027: aprovado para o fluxo de leitura dos resultados e exibição no Programa do OBS, nas condições observadas.** Esta aprovação não deve ser reiniciada a cada atualização do Leitor. Uma nova revisão exige uma checagem de regressão, sem apagar as evidências anteriores.

## Evidências

| Área | O que foi observado | Alcance da evidência |
| --- | --- | --- |
| OCR em resultados reais | A leitura da Federal e da LOOK em 23/12/2026 foi conferida no acompanhamento operacional. Em 02/01/2027, o Guardian registrou origem OCR em 13 prêmios das rodadas das 09h20: sete da LOOK 09 e seis da PPT. Ambas terminaram com sete posições únicas. | Confirma leitura útil do OCR em apurações observadas. Os demais prêmios podem ter sido recebidos primeiro por outra fonte. |
| Leitor → Programa do OBS | As capturas da apuração de 29/12/2026 mostram posições aparecendo no Leitor e depois na cena **Kyara 3 \| Resultados** do Programa do OBS, até o placar completo. Em 02/01/2027, uma imagem do Programa guardada no perfil local mostrou PTM e LOOK 11 com sete posições cada. | Confirma a composição no Programa real. A origem das posições de 02/01 às 11h20 foi o portal; essa imagem não é apresentada como prova de OCR nessa rodada. |
| Reprise automatizada | A [homologação Windows da `main`](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53310167860) aprovou a reprise de extração com Toxiproxy e OBS Portátil, os testes Windows e a atualização direta. A [documentação da reprise](README.md#reprise-de-uma-extra%C3%A7%C3%A3o-com-falha-de-conex%C3%A3o) explica o quadro, o gabarito e a captura do Programa usados no ensaio. | É um teste reproduzível com vídeo de ensaio; não substitui a observação de uma queda espontânea em live pública. |

As imagens de operação, os relatórios locais e os ajustes do OBS permanecem no computador do operador. Este repositório publica o registro e os testes reproduzíveis, sem copiar mídia pessoal, palpites ou credenciais.

## Histórico da aprovação no GitHub

- Em 26/12/2026, a leitura automática passou a cobrir os seis formatos de canal, a confirmação das posições e a publicação no OBS. [PR #6](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/6)
- Em 28/12/2026, a reprise de Federal e LOOK aprovou a retomada do Leitor com Toxiproxy, PaddleOCR e OBS Portátil. O ensaio conferiu a origem OCR por posição e gerou o PNG do Programa. [PR #24](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/24) · [Execução Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/52232755042)
- O ensaio da revisão `d545b80` confirmou novamente 14 publicações pelo OCR sem duplicação. O PaddleOCR releu as 14 posições no PNG do Programa do OBS Portátil. A troca direta do executável e a recuperação após falha de abertura passaram na mesma execução. [Repetição aprovada](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53013728717)
- As versões 3.0.14, 3.0.16 e 3.0.17 passaram pela homologação Windows da `main` com a reprise de extração e a atualização direta. [3.0.14](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53052562936) · [3.0.16](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53304387621) · [3.0.17](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53310167860)

## Regras de operação e regressão

- Cada rodada tem uma live inédita no canal, na data e no horário anunciados. O Leitor usa o ID para identificar a transmissão. Após uma queda, voltar ao mesmo ID continua a mesma live e mantém a primeira publicação de cada posição. Depois de concluir a rodada, o Leitor dá prioridade ao novo vídeo público confirmado para a próxima rodada do mesmo canal. Gravações e reprises permanecem identificadas como arquivo ou ensaio.
- Durante a apuração, é obrigatório agendar a próxima consulta do Programa à central **300 ms (0,3 s)** após receber a resposta anterior. Esse intervalo pertence à atualização da imagem do Programa. A duração do reconhecimento e da requisição é medida à parte. [Registro dos 300 ms no PR #39](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/39) · [Integração na `main` pelo PR #41](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/41) · [Teste de regressão](checks/ui.cjs)
- Antes de cada merge, confira a `main` e a revisão testada. A publicação de um executável Windows exige uma execução aprovada da sua revisão na `main`, incluindo testes Windows com OCR nativo, reprise com 14 posições únicas no OBS Portátil e atualização direta. Uma falha interrompe a entrega até a correção e a repetição do teste. [Fluxo de homologação](.github/workflows/homologacao.yml) · [Verificação da publicação](.github/scripts/publicar-windows.sh)

## Revisão instalada e limites

A revisão [`ca83f61`](https://github.com/weskleydosumare-bot/kyara-studio-3/commit/ca83f6197546ea00c9a23d93cbfdda413f945829), entregue como [v3.0.17](https://github.com/weskleydosumare-bot/kyara-studio-3/releases/tag/v3.0.17), foi conferida no mesmo perfil Windows pelo SHA-512 do executável. O [PR #72](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/72) mudou a seleção e a retomada do vídeo no Leitor, o teste dessa lógica e o número da versão; não editou os módulos de OCR nem de OBS. A homologação funcional acima permanece registrada. A observação de uma live na 3.0.17 serve para detectar regressões.

**Verificações ainda separadas desta aprovação:** medir de forma contínua o intervalo entre a primeira leitura de cada prêmio e sua imagem no Programa da 3.0.17; observar a recuperação do *mesmo ID de vídeo* após uma queda espontânea; e conferir uma transmissão pública e seu áudio de saída. Uma cena correta no Programa não prova que uma transmissão pública foi iniciada. Não se deve simular sorteios como se fossem apurações reais nem declarar uma queda recuperada quando não houve queda.
