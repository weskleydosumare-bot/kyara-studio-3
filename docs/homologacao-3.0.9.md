# Kyara Studio 3.0.9 · Registro de homologação

A revisão local integra a versão 3.0.8 da branch principal, commit `a754198`. O serviço local, a interface e o motor continuam em Go, JavaScript e Python. Esta rodada complementa o [registro da 3.0.7](homologacao-3.0.7.md).

## O que mudou para o operador

- Em **BINGO e acertos**, selecione a classificação, filtre por rodada e busque por texto ou número. Abra uma linha para conferir os horários e todas as posições de uma combinação. O TXT contém os registros de todas as páginas do filtro.
- Em **Meus palpites**, o rascunho da aba sobrevive à recarga mesmo quando a rede falha. **Baixar texto** inclui o texto livre do editor. As cópias de outras janelas do mesmo navegador ficam em **Outros rascunhos de hoje** enquanto estiverem pendentes. Revise uma cópia antes de compartilhá-la.
- Em **OBS e ajustes**, o volume da prévia acompanha alterações de outra janela quando o operador não está editando esse campo. Após falha de rede, a música de espera tenta carregar outra vez.

## Ocorrências e verificações

| Área | Falha reproduzida | Comportamento verificado após o ajuste |
|---|---|---|
| Rascunhos | Sair de uma aba sem alterações apagava o único rascunho local de outra aba. | Duas abas sem rede recuperaram textos diferentes ao recarregar. Desfazer em uma manteve a outra intacta. |
| Entrada manual | Trocar a rodada mantinha o número digitado para o destino anterior. | O número e os grupos selecionados são limpos na troca de destino e na mudança de dia. |
| Horário de cadastro | Corrigir uma posição antiga sem horário podia promover um registro tardio a BINGO. Uma primeira publicação também podia herdar a hora informada pelo cliente. | A correção mantém a referência original. A primeira publicação usa o relógio da central. Na falta dos dois registros em perfis antigos, vale a hora da rodada. |
| Combinações | Uma posição de arquivo podia gerar BINGO combinado. O painel mostrava só um prêmio da dupla ou do terno. | A conferência aplica a mesma regra de arquivo aos acertos simples e combinados e informa os índices dos prêmios participantes. |
| Alerta na saída | Uma dupla concluída 20 segundos depois do primeiro prêmio não acionava o alerta. | O relógio usa a última posição necessária. Remover o acerto da conferência interrompe a exibição. |
| Música de espera | Um pedido antigo podia remover a faixa recém-trocada. A prévia mantinha o volume antigo. Uma interrupção parava a reprodução. | A central rejeita a referência antiga com HTTP 409. O navegador acompanha a faixa e o volume atuais e volta a tocar depois de uma falha de leitura. |
| Importação de áudio | WAV vazio ou truncado e MP3 com apenas uma etiqueta ID3 podiam substituir uma faixa válida. | O servidor rejeita os exemplos com HTTP 415 e conserva a faixa anterior. A verificação cobre a estrutura e os tamanhos declarados. |
| Troca de vídeo | O leitor assumia um vídeo antes de a central confirmar o primeiro quadro. Após uma falha de comunicação, o quadro vencido deixava a retomada presa ao vídeo incorreto. | O leitor só troca após confirmação. A simulação cobre a expiração do quadro e a repetição bem-sucedida do registro com entrega ao OCR. |

## Ensaio na central

Usei um perfil descartável em modo manual e uma rodada PT com horário de ensaio. Cadastrei `22 + 84`, `G21` e `Dezena 22`. Publiquei `2084` e `0022`, depois registrei a milhar `2084`. A tela e o TXT mostraram dois BINGOs, um acerto comum e um registro tardio. O TXT manteve os zeros iniciais. Os dados foram criados para o teste.

Os cenários do Chromium em [conferencia.cjs](../checks/conferencia.cjs) usam respostas controladas para comparar seis larguras de tela, de 320 a 1440 px, e reproduzir mudanças de horário. O [teste da música](../checks/music.cjs) usa áudio de silêncio e simula a presença do OBS. A análise de mídia inclui ilustrações, recorte da reprise, alerta WAV e vídeo WebM sintético sem áudio.

## Repetição e limites

Execute `python3 checks/homologar_cloud.py` na raiz do ambiente preparado. Abra `homologacao.html` na nova pasta de `build/homologacao-*/` para ver resultados, capturas, falhas e etapas ignoradas. Os registros completos ficam na mesma pasta.

## Ensaios no Windows e no Android

| Ocorrência | Correção e repetição |
|---|---|
| A queda do WebSocket aparecia como problema nas fontes do OBS. | A central informa a interrupção da conexão e tenta reconectar. A reprise no Windows usa Toxiproxy e confere as duas rodadas no Programa contra o gabarito. |
| O Whisper transcrevia quatro dígitos como `4-3-2-1` e a central descartava a leitura. Uma fala atrasada podia confirmar um número que já tinha mudado de posição ou saído da tela. | A leitura separa a posição dos dígitos. A voz só confirma o número que permanece na mesma posição. A fala sintética em português confirma `4321` e rejeita `4320`. Os testes também cobrem silêncio, datas e horários. |
| O Android podia exibir uma cópia antiga de uma rodada retirada. A checagem da tela podia aceitar um número igual de outro dia. | O aplicativo descarta a rodada retirada pelas chaves da coleta. O ensaio confere o título, a data e a posição do prêmio no mesmo cartão. |

O primeiro ensaio de Windows da branch completou 14 publicações OCR sem duplicação. O OBS Portátil 33.0.1 exibiu os 14 prêmios e a prévia voltou em 12,33 segundos. A segunda execução, da revisão `bcf409e`, aprovou a reprise no OBS e o fluxo Android, com pareamento, reconexão, histórico e retirada de acesso. A etapa antiga de desinstalação retornou código 1 no Windows. O fluxo de atualização passou a testar a troca do executável dentro da central. [Primeira execução Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/52967871557) · [Falha da desinstalação](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/52968616995) · [Android](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/52968617168)

## Atualização direta da central

No Windows Server 2025 do GitHub Actions, a Kyara 3.0.9 foi iniciada com um perfil de ensaio na estrutura do SentinelX. A apuração estava pausada. O teste conferiu o processo e a porta da central, recusou um SHA-512 divergente e provocou uma falha de abertura. O aplicador restaurou a 3.0.9 na mesma pasta e porta.

O segundo envio aplicou a 3.0.10 pela API da central. A nova versão reabriu com o mesmo perfil, as mesmas preferências de OBS e o prêmio de teste `0078`. O executável anterior ficou disponível para recuperação. A versão ativa foi confirmada pelo PID dono da porta local. [Execução no Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53012952226)

Na revisão `d545b80`, a troca e a recuperação passaram novamente. A reprise com OBS Portátil 33.0.1 e Toxiproxy 2.13.0 recuperou a prévia em 10,22 segundos e publicou os 14 prêmios sem duplicação. Uma nova leitura com PaddleOCR conferiu os 14 números no PNG do Programa. Os ensaios de voz com fala em português e silêncio e de OCR nos seis canais também passaram. [Repetição no Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53013728717)

Na branch de homologação, as próximas entregas usam `Kyara-Studio-3.exe` avulso e `SHA512.txt`. O fluxo confere os resumos antes de trocar o executável e conserva a leitura de publicações antigas para a transição. Para repetir apenas a atualização no GitHub, execute o fluxo **Homologação da Kyara no Windows** com a opção **Testar a troca direta do executável e a preservação do perfil no Windows**.

O ensaio cobre um perfil descartável com o leitor em pausa. A versão em execução no PC de operação depende de uma consulta no próprio Windows, pelo SentinelX. O diagnóstico `checks/localizar_kyara.ps1` consulta apenas a central local e informa a versão, a porta, o PID, o tipo de perfil e o resultado da consulta.

## Integração na 3.0.11

A integração parte da `main` em `5a45270` e preserva as mudanças do painel do PR 63. O ensaio de atualização direta trocou a 3.0.10 pela 3.0.11 no mesmo perfil de teste do SentinelX. Conferiu a porta, os ajustes e o prêmio de teste. Também confirmou a restauração da 3.0.10 após uma falha de abertura. [Ensaio de atualização no Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53029891400)

A reprise com OBS e Toxiproxy e a repetição do Android passaram. No Chromium, foram repetidos os casos de rascunho quando a rodada sai da agenda, foco do horário em telas de 320 px e troca da música entre duas janelas. [Reprise no Windows](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53029012172) · [Emulador Android](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/runs/53029015428)
