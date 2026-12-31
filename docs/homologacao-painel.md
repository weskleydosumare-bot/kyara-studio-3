# Homologação local da Kyara Studio 3

A quinta etapa usou a Kyara Studio 3.0.8, revisão `a754198`, com as alterações acumuladas das cinco etapas. O foco desta rodada foi a seleção da área de leitura e a segurança da publicação de resultados. A central rodou no Linux com Go 1.27.5, em modo manual e com perfis descartáveis. Os envios de resultados usaram dados de ensaio. O Leitor exibiu o quadro estático de reprise do repositório, sem conexão com uma live.

## Falhas reproduzidas e correções

| Caso | Comportamento observado | Verificação após a correção |
| --- | --- | --- |
| Colar uma seção com o cabeçalho `RIO e LOOK` em Meus palpites | O exemplo de regressão gerava 6 registros e perdia 4 de LOOK. | As mesmas linhas com destinos explícitos e com cabeçalho geraram os mesmos 10 itens. A linha em branco encerrou a seção. |
| Marcar a correção e trocar o prêmio ou a rodada | A autorização continuava marcada para uma posição diferente. | O formulário desmarca a opção quando o alvo ou o valor publicado muda e a desativa para posições vazias. |
| Corrigir o mesmo número em duas janelas | Uma correção com o valor antigo ainda retornava HTTP 200 e substituía o número mais recente. | A central recusou a segunda alteração com HTTP 409. Uma nova correção com o valor atualizado foi aceita. |
| Usar a barra lateral a 1024 × 600 | O fim do botão de encerramento ficava a 712 px do topo, sem rolagem na barra fixa. | Os comandos continuam acessíveis por rolagem mesmo nas janelas baixas. |
| Abrir a Mesa a 390 × 844 | O salto para a seção deslocava o cabeçalho para fora da tela. As últimas abas exigiam rolagem horizontal. | A tela começa no topo e o menu abre todas as seções. A tecla Escape fecha o menu. |
| Confirmar ou descartar uma pendência já substituída em outra janela | Uma ação sobre `0042` podia publicar ou descartar a nova leitura `5678`. | A central respondeu HTTP 409, manteve o resultado anterior e preservou a nova pendência. |
| Captura iniciada durante uma consulta ao arquivo LOOK | O leitor não recebia o identificador da prévia. O arquivo gravava sete prêmios de ontem durante a live. | A central informou a prévia ao motor, recusou o lote durante a captura e o aceitou após o encerramento. |
| Pausar a exibição durante a espera | Os palpites continuavam visíveis no rodapé. | O texto desapareceu na pausa e voltou ao retomar. |
| Trocar o APK com a prévia selecionada | O vídeo do pacote anterior ficava aberto mesmo após sumir da lista. | Uma mudança de pacote troca a URL da prévia. A remoção do vídeo fecha a prévia. |
| Interromper a primeira leitura do áudio de espera ou do vídeo dos resultados | Após a falha, o navegador permanecia parado, com uma única solicitação. | No Chromium com OBS simulado, ambos voltaram a tocar na segunda tentativa. |
| Atravessar a meia-noite com a Agenda aberta | Uma edição para 31/12 mudou de data sem aviso e teria enviado o horário para 01/01. | O formulário conservou a sigla e o horário, exigiu nova data e manteve a edição de amanhã vinculada ao dia correto. |
| Editar ou remover um horário em janelas diferentes | Uma janela antiga podia substituir ou apagar um ajuste mais recente. | A segunda edição apareceu com aviso de conflito. A central recusou a gravação desatualizada com HTTP 409. |
| Receber anúncios durante um ajuste manual | A substituição manual descartava o anúncio do canal. Retirar o ajuste de uma rodada com resultados podia fazê-la reaparecer como manual. | A central recuperou o último horário e vídeo anunciados, inclusive após reiniciar. Os resultados existentes foram preservados. |
| Falhar ao salvar o horário no perfil | A agenda em memória podia divergir do arquivo após falha de escrita. | Nos casos de inclusão, alteração e remoção, o estado anterior permaneceu intacto. |
| Deixar uma gravação pendente | As consultas de estado do painel pararam durante o envio. | O painel continuou consultando a central, preservou o formulário e avisou após 12 segundos sem confirmação. Houve um único envio. |
| Interromper as respostas da central durante a transmissão | Após 6,2 segundos, vídeo e áudio ainda tocavam e os palpites continuavam visíveis. | Após cinco segundos sem atualização, as duas cenas pararam a reprodução e limparam o placar, o rodapé e os avisos. A reconexão exibiu os novos dados. |
| Clicar duas vezes em Pausar leitor | A central recebeu dois comandos de alternância e voltou a ativar o leitor. | A Mesa enviou um único pedido de pausa. Mesmo repetido na API, o comando manteve o leitor pausado. A falha de escrita preservou a captura em curso. |
| Perder a conexão na Mesa | Os comandos de cena e do leitor continuaram ativos, e a tela estreita escondia o nome da cena. | Os comandos foram bloqueados até o retorno da central. O painel passou a mostrar a cena, a pausa da exibição e a desconexão também no celular. |
| Contar uma posição repetida | A dupla aparentava ter 14/14 com uma posição ainda vazia. | A Mesa exibiu 13/14 e a Agenda exibiu 6/7 para a rodada incompleta. A posição ausente completou a apuração. |
| Revisar uma dupla fora do horário da grade | A revisão podia separar a Federal da LOOK reconhecida na live ou associá-la à PTN. Uma divulgação antecipada podia mostrar uma contagem regressiva. | As duas revisões abriram o par correto. Os resultados publicados antes do horário passaram a definir a situação da revisão. |
| Substituir uma faixa por um WAV de 12 bytes | O cabeçalho sozinho recebia HTTP 200 e a faixa anterior era perdida. | O painel bloqueou a seleção inválida. A API recusou WAV e MP3 truncados com HTTP 415 e manteve o áudio salvo. |
| Alterar áudio em duas janelas | Um envio lento, um ajuste antigo ou uma remoção podiam atingir a nova faixa. | A central preservou a faixa atual e respondeu HTTP 409. O formulário manteve o volume em edição até o operador carregar os ajustes salvos. |
| Remover uma faixa durante a leitura | A primeira tentativa de exclusão podia falhar e deixar um arquivo no perfil. | Com a exclusão temporariamente bloqueada, a leitura parcial terminou em HTTP 206 e a nova tentativa removeu o arquivo. O bloqueio foi simulado em Linux. |
| Rever a lista de canais após separar o código da Mesa | O primeiro ensaio integrado da quarta etapa encontrou a lista vazia em OBS e ajustes. | A atualização da lista foi restaurada. O teste confere os seis links, as seis opções e a preservação do formulário ao trocar de canal. |
| Salvar configurações do OBS em modo de ensaio | A central aceitava a alteração da inicialização e saía do estado “Ensaio local”. No Windows, chamava a rotina de escrita no Registro. | O painel desativa a opção em modo manual. O servidor preservou as duas configurações iniciais possíveis e salvou os demais ajustes do perfil temporário. A escrita nativa no Registro não foi executada no Linux. |
| Arrastar uma área de 5 × 5 px no Leitor | O botão permitia enviar uma seleção abaixo do mínimo aceito pela central. | O painel exige 3% em cada dimensão, indica quando a seleção sai do quadro e bloqueia o envio inválido. |
| Restaurar o quadro inteiro com a gravação indisponível | A marcação desaparecia da tela mesmo após a recusa da central. | A seleção salva permanece visível. A tela indica que faltou confirmação. |
| Perder a conexão durante o ajuste | A imagem antiga e os comandos continuavam ativos. | A prévia desaparece e os comandos ficam desativados. O rascunho volta na reconexão com a mesma captura. A troca de captura durante o gesto cancela a edição. |
| Salvar ou restaurar uma área desatualizada | Uma janela podia sobrescrever o ajuste feito em outra. | O painel oferece carregar o ajuste atual e a API rejeita a versão antiga com HTTP 409. |
| Editar só a largura de um recorte com alta precisão | O valor da esquerda mudava de 0,05049124 para 0,05. | A edição preserva os demais valores originais, mesmo quando as porcentagens aparecem arredondadas. |
| Pedir reinício do motor em modo manual | A central confirmava o reinício apesar de não executar o motor nesse modo. | O botão explica a limitação e a API recusa a ação. O reinício continua disponível em modo normal. |
| Remover a rodada EXTRA com 0044 em edição | A primeira rodada da agenda podia receber o número de EXTRA. | A tela exige uma nova seleção e só mantém 0044 se o operador voltar à mesma posição. |
| Perder a conexão ou receber uma atualização durante a correção | A autorização de substituição podia continuar marcada. Uma resposta atrasada apagava a digitação seguinte. | O painel bloqueia publicação e pendências durante a falha. Exige nova conferência e conserva a nova edição. |
| Forçar falha ao gravar o perfil | O painel podia mostrar um resultado recusado ou perder uma pendência sem salvar. | Sete cenários cobriram publicação, correção, aprovação, descarte, leitura, divergência e reparo por OCR. Após HTTP 409, o perfil e o painel coincidiram. A repetição após liberar a gravação retornou HTTP 200. |

A busca por número, nome do animal, origem e rodada é local. O ensaio combinou busca sem acentos com o filtro de rodada, confirmou que uma pendência continuava visível mesmo com zero resultados e verificou que **Conferir** não publica. O painel envia o número observado em `ExpectedNumber` para proteger correções manuais. Ao confirmar ou descartar uma pendência, envia também `Result.Number` com os zeros iniciais. Clientes antigos que omitem esses campos mantêm o comportamento anterior.

O painel envia em `ExpectedSlot` a data, a sigla, o horário e a origem que o operador viu ao iniciar o ajuste. Um objeto vazio indica uma rodada ainda inexistente. Clientes antigos podem omitir esse campo, mas não recebem a proteção contra edição concorrente. A central mantém o anúncio e o ajuste manual no perfil e entrega apenas o horário vigente ao painel, ao leitor e ao Android.

O comando `power` aceita o estado desejado em `Running`. A proteção de áudio compara a faixa, o volume e a ativação em `ExpectedMusic`. O envio de um arquivo usa o parâmetro `esperado` para identificar a faixa em substituição. Clientes antigos sem esses campos mantêm o comportamento anterior.

O painel e o seletor Python enviam em `ExpectedCrop` os quatro valores originais do recorte, inclusive na restauração do quadro inteiro. A central verifica também `CaptureID` e `PreviewID`. Clientes que omitem `ExpectedCrop` mantêm a compatibilidade e podem sobrescrever um recorte mais recente da mesma captura.

## Verificações executadas

- Go passou em 94 testes principais. O detector de condições de corrida e o `go vet` passaram. A suíte pulou o servidor de ensaio Android e a reprise com Toxiproxy e OBS Portátil.
- O Chromium verificou o Leitor em 320, 390, 768, 901, 1024 e 1366 px. As respostas de imagem, falha de gravação, alteração por outra janela e desconexão foram simuladas. A API Go também passou por conflitos e bloqueios reais do arquivo temporário em perfis descartáveis. O seletor Python foi testado com a interface simulada.
- O ensaio da Agenda cobriu 320, 390, 768, 901, 1024, 1162 e 1366 px, criação e remoção em perfil descartável, duas janelas e virada de data simulada. As falhas de conexão foram simuladas nas respostas HTTP da central.
- O Chromium testou o painel a 320, 390, 768, 1024 e 1366 px de largura e a saída em três resoluções. A suíte passou sem vídeo privado e com um WebM sintético silencioso VP9 de 624 × 768 e 12 segundos. Incluiu recuperação da prévia, Guardian, palpites, alternância da mesa, áudio de espera e repetição do vídeo.
- Na Mesa, o Chromium verificou os filtros, o ensaio local, o atalho de áudio e a recuperação dos comandos. O teste de áudio abriu duas abas, simulou falha na primeira tentativa de prévia e verificou a troca de faixa. Um MP3 silencioso também passou pela importação e reprodução. A verificação inicial de MP3 e WAV não garante a integridade de toda a gravação.
- O diagnóstico local decodificou 25 ilustrações PNG, um quadro de reprise PNG de 640 × 360, um ícone multirresolução e o efeito WAV estéreo de 48 kHz e 1,6 s. Os 28 arquivos passaram e os seis testes do diagnóstico também. O vídeo privado de espera não integra o repositório.
- A nova tela **Mídias** leu 27 arquivos no perfil de ensaio, incluindo as 25 imagens da saída, o alerta e o vídeo sintético. Um vídeo inválido e uma ilustração indisponível foram sinalizados. O botão **Verificar novamente** confirmou a recuperação. O diagnóstico da tela verifica apenas o início dos vídeos e áudios.
- Os ensaios Python de LOOK, arquivo LOOK do dia anterior, Rio, histórico, leitor e OBS simulado passaram. Também passaram os 37 testes de OCR sem modelo real e os seis testes da rotina diária de resultados. Na 3.0.8, o ensaio de captura isolada verificou escrita parcial, último quadro íntegro, vídeo parado, progresso e cancelamento. O teste do leitor confirmou que a troca de vídeo aguarda um quadro recente e entrega esse quadro ao OCR. A verificação da árvore de processos é exclusiva do Windows.
- O teste Java `RenderFeedTest` passou com Java 21 e a biblioteca JSON conferida pelo checksum do workflow Android. Verificou histórico, posições parciais, retiradas, conflitos e horário de Brasília. O ensaio da API móvel em Go passou com pareamento e revogação simulados. A máquina não tem SDK Android nem aceleração KVM para o emulador.
- A compilação cruzada gerou um executável gráfico Windows x64. Não houve instalação, transmissão real nem publicação de versão.

## Como repetir

Na raiz do repositório, com as dependências já instaladas, `python checks/homologar_painel.py` executa o fluxo local e salva um JSON em `build/homologacao-painel.json`. O programa escolhe uma porta local disponível e usa um perfil isolado em cada execução. Retorna código 1 se alguma etapa falhar ou precisar ser pulada. Os testes condicionais do Go ficam listados separadamente. O relatório pode incluir caminhos locais e mensagens dos programas. Revise o conteúdo antes de compartilhá-lo.

Para repetir etapas individuais no Linux, incluindo a verificação de concorrência, os testes do diagnóstico e a compilação cruzada, use os comandos abaixo.

```sh
go test -count=1 ./...
go test -race -count=1 ./...
go vet ./...
python checks/media.py
python checks/media_test.py -v
go build -o /tmp/kyara-ensaio .
KYARA_EXE=/tmp/kyara-ensaio CHROMIUM_BIN=/usr/bin/chromium node checks/ui.cjs
GOOS=windows GOARCH=amd64 go build -trimpath -buildvcs=false -ldflags="-s -w -H windowsgui" -o /tmp/Kyara-Studio-3.exe .
```

Ajuste `CHROMIUM_BIN` ao navegador local ou omita a variável para usar o Chromium do Playwright. Para incluir o vídeo de espera, defina `KYARA_VIDEO` com o caminho de um WebM local. A suíte copia o arquivo para seu perfil temporário. O README descreve a preparação do motor e os comandos de teste no Windows.

## Antes da distribuição

Execute a homologação Windows com o instalador, OBS Portátil, reprise com falha de conexão, PaddleOCR e voz reais. Confira o pareamento em Android, a fonte da transmissão e as mídias do perfil do operador. A verificação local de mídia testa decodificação e alguns limites do aplicativo. A composição real depende da fonte do OBS e dos codecs do computador de destino.
