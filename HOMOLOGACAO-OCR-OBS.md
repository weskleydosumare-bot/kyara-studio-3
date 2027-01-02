# Homologação de OCR e OBS · Kyara Studio 3

**Estado registrado em 02/01/2027: aprovado para o fluxo de leitura dos resultados e exibição no Programa do OBS, nas condições observadas.** Esta aprovação não deve ser reiniciada a cada atualização do Leitor. Uma nova revisão exige uma checagem de regressão, sem apagar as evidências anteriores.

## Projeto original aprovado

A especificação original fornecida pelo operador prevê um monitor em segundo plano no Windows, com o OBS iniciado pela central ou por outro programa. O monitor aguarda o WebSocket v5 do OBS e consulta a URL `/live` do canal a cada 15 segundos enquanto aguarda o início. A captura por yt-dlp e FFmpeg fornece o quadro ao recorte do OpenCV e ao PaddleOCR. A transcrição local usa faster-whisper com blocos de 3 segundos. Um resultado pode ser publicado por OCR de alta confiança ou pela concordância entre OCR e voz. Cada posição validada é enviada uma vez à fonte GDI+ `Texto_Resultado`. [Implementação inicial](https://github.com/weskleydosumare-bot/kyara-studio-3/tree/7896f9d/motor)

## Evidências

| Área | O que foi observado | Alcance da evidência |
| --- | --- | --- |
| OCR em resultados reais | A leitura da Federal e da LOOK em 23/12/2026 foi conferida no acompanhamento operacional. Em 02/01/2027, o Guardian registrou origem OCR em 13 prêmios das rodadas das 09h20: sete da LOOK 09 e seis da PPT. Ambas terminaram com sete posições únicas. | Confirma leitura útil do OCR em apurações observadas. Os demais prêmios podem ter sido recebidos primeiro por outra fonte. |
| Leitor → Programa do OBS | As capturas da apuração de 29/12/2026 mostram posições aparecendo no Leitor e depois na cena **Kyara 3 \| Resultados** do Programa do OBS, até o placar completo. Em 02/01/2027, uma imagem do Programa guardada no perfil local mostrou PTM e LOOK 11 com sete posições cada. | Confirma a composição no Programa real. A origem das posições de 02/01 às 11h20 foi o portal; essa imagem não é apresentada como prova de OCR nessa rodada. |
| Reprise automatizada | O ensaio de recuperação confirmou 14 publicações únicas de OCR e as 14 posições no Programa do OBS Portátil. A execução da v3.0.17 aprovou a reprise, os testes Windows e a atualização direta. [PR #24](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/24) · [Execução da v3.0.17](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53310167860) · [Como reproduzir](README.md#reprise-de-uma-extra%C3%A7%C3%A3o-com-falha-de-conex%C3%A3o) | A reprise verifica o comportamento nas condições do ensaio. Uma queda espontânea em live pública exige evidência própria. |

As imagens de operação, os relatórios locais e os ajustes do OBS permanecem no computador do operador. Este repositório publica o registro e os testes reproduzíveis, sem copiar mídia pessoal, palpites ou credenciais.

## Histórico da aprovação no GitHub

- Em 26/12/2026, a leitura automática passou a cobrir os seis formatos de canal, a confirmação das posições e a publicação no OBS. [PR #6](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/6)
- Em 28/12/2026, a reprise de Federal e LOOK aprovou a retomada do Leitor com Toxiproxy, PaddleOCR e OBS Portátil. O ensaio conferiu a origem OCR por posição e gerou o PNG do Programa. [PR #24](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/24) · [Execução Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/52232755042)
- O ensaio da revisão `d545b80` confirmou novamente 14 publicações pelo OCR sem duplicação. O PaddleOCR releu as 14 posições no PNG do Programa do OBS Portátil. A troca direta do executável e a recuperação após falha de abertura passaram na mesma execução. [Repetição aprovada](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53013728717)
- As versões 3.0.14 a 3.0.17 passaram pelas verificações Windows da `main` com a reprise de extração e a atualização direta. [3.0.14](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53052562936) · [3.0.15](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53303109525) · [3.0.16](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53304387621) · [3.0.17](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53310167860)

## Lives inéditas

Cada live é inédita na data e no horário em que começa. Identifique a ocorrência pelo canal, pelo ID do vídeo e pela data e hora do início em Brasília. Uma nova live usa um novo ID. As rodadas exibidas na mesma transmissão conservam suas identidades e seus horários.

Uma reconexão ao mesmo ID continua a live em andamento e preserva as posições já publicadas. Uma gravação pertence à ocorrência original. A reprise de ensaio serve à regressão, com a origem do material identificada.

Quando o YouTube confirma o encerramento, o Leitor registra o ID no perfil e o exclui das próximas buscas de live, inclusive após reabrir a central. O vídeo gravado permanece disponível para conferência como arquivo. [Teste de regressão do Leitor](checks/reader_test.py)

Depois de concluir a rodada, o Leitor dá prioridade ao novo vídeo público confirmado para a próxima rodada do mesmo canal.

Na prova de uma live, confira a origem da primeira publicação de cada prêmio e a captura original do Programa do OBS. A confirmação posterior pelo OCR preserva a origem inicial da posição.

## Intervalo obrigatório no Programa do OBS

A regra **«0.3 é obrigação»** exige que, durante a apuração, a fonte ativa do Programa agende a próxima consulta à central **300 ms (0,3 s)** após a resposta anterior. A duração do reconhecimento e da requisição é medida à parte. [Registro dos 300 ms no PR #39](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/39) · [Integração na `main` pelo PR #41](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/41) · [Teste de regressão](checks/ui.cjs)

## Verificação de regressão para atualizações

Use a aprovação registrada acima como base para cada atualização. Na revisão da `main` que fornece o executável, confira o OCR nos seis canais, o intervalo do Programa no Chromium, as 14 posições únicas e a imagem do Programa do OBS Portátil na reprise com falha de conexão, e a atualização direta no mesmo perfil.

O fluxo de publicação exige que essas etapas tenham sido concluídas com sucesso no GitHub Actions. Uma etapa ausente, ignorada ou com falha bloqueia a entrega oficial mesmo quando a tarefa aparece como aprovada. [Fluxo de homologação](.github/workflows/homologacao.yml) · [Verificação da publicação](.github/scripts/publicar-windows.sh)

## Conferência diária da operação

O Guardian confere hoje e ontem a cada minuto e fecha o dia anterior após o fim da tolerância da última rodada, no horário de Brasília. O relatório separa ausências em horários confirmados das estimativas. Ele acompanha as duplas por horário, registra alterações em duplas já completas e compara as posições publicadas com as capturas disponíveis do Programa. Os ensaios usam um perfil descartável para verificar o fechamento, a reabertura, os resultados tardios e a divergência com a captura. [Testes da conferência diária](checks/verification_test.go)

## Revisão instalada e limites

A revisão [`ca83f61`](https://github.com/weskleydosumare-bot/kyara-studio-3/commit/ca83f6197546ea00c9a23d93cbfdda413f945829), entregue como [v3.0.17](https://github.com/weskleydosumare-bot/kyara-studio-3/releases/tag/v3.0.17), foi conferida no mesmo perfil Windows pelo SHA-512 do executável. O [PR #72](https://github.com/weskleydosumare-bot/kyara-studio-3/pull/72) mudou a seleção e a retomada do vídeo no Leitor, o teste dessa lógica e o número da versão; não editou os módulos de OCR nem de OBS. A homologação funcional acima permanece registrada. A observação de uma live na 3.0.17 serve para detectar regressões.

**Verificações ainda separadas desta aprovação:** medir de forma contínua o intervalo entre a primeira leitura de cada prêmio e sua imagem no Programa da 3.0.17; observar a recuperação do *mesmo ID de vídeo* após uma queda espontânea; e conferir uma transmissão pública e seu áudio de saída. Uma cena correta no Programa não prova que uma transmissão pública foi iniciada. Não se deve simular sorteios como se fossem apurações reais nem declarar uma queda recuperada quando não houve queda.
