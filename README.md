# Kyara Studio 3

Central local para Windows 10 e 11 de 64 bits. A Kyara acompanha transmissões do YouTube, lê tabelas de sete prêmios e atualiza o OBS Studio por WebSocket v5. O serviço e a interface se comunicam pelo endereço local do próprio computador.

## Atualizar no Windows

Na central em operação, abra **Atualização** e clique em **Verificar atualizações**. Quando houver uma versão disponível, use **Atualizar e reabrir** durante uma pausa da apuração. A central troca o executável no mesmo caminho e reabre o perfil atual, inclusive quando ele está na pasta do SentinelX.

## Compilar

Use [Go 1.27.5](https://go.dev/dl/) ou mais recente e abra o PowerShell na raiz do projeto.

```powershell
go test ./...
go build -trimpath -buildvcs=false -ldflags="-s -w -H windowsgui" -o Kyara-Studio-3.exe .
.\Kyara-Studio-3.exe
```

A compilação incorpora a interface e o motor. Os arquivos BAT da raiz usam o executável já compilado na mesma pasta. O executável abre a central e prepara o ambiente no perfil do Windows.

O GitHub Actions entrega o executável e o arquivo `SHA512.txt` separadamente. Para conferir uma compilação local, gere o manifesto no diretório do executável.

```powershell
$hash = (Get-FileHash -LiteralPath Kyara-Studio-3.exe -Algorithm SHA512).Hash.ToLowerInvariant()
"$hash  Kyara-Studio-3.exe" | Set-Content -LiteralPath SHA512.txt -Encoding utf8NoBOM
```

## Primeira execução

1. Instale o OBS Studio e o Instalador de Aplicativo do Windows para ter acesso a `winget`.
2. Abra o executável e acompanhe **Leitor da live**. A preparação usa internet para instalar Python 3.11 x64, FFmpeg, Deno, bibliotecas e modelos locais. Quando faltam as bibliotecas do Microsoft Visual C++ x64, instala o pacote oficial pelo winget antes de carregar voz, OCR e OBS; o Windows pode solicitar autorização de administrador. Se necessário, instale FFmpeg separadamente com `winget install --id Gyan.FFmpeg --exact --source winget`.
3. No OBS, ative o servidor WebSocket v5 com autenticação. Na central, em **OBS e ajustes**, confira a porta 4455 e forneça a senha localmente. A opção para lembrar a senha usa a proteção de dados do Windows.
4. Deixe a mesa em **Automático**. Se outro programa já iniciar o OBS, desative a abertura do OBS pela Kyara. O leitor aguarda a conexão e volta a tentar em caso de queda.

## Operação

| Endereço local | Função |
|---|---|
| http://127.0.0.1:18863/ | Central e configurações |
| http://127.0.0.1:18863/tv | Saída automática |
| http://127.0.0.1:18863/tv?rodada=PT | Revisão da PT do dia sem trocar a cena |
| http://127.0.0.1:18863/espera | Espera |
| http://127.0.0.1:18863/resultados | Resultados |

Em telas pequenas, abra **Menu** para escolher uma seção. Em **Agenda**, escolha **Hoje** ou **Amanhã** e use **Ajustar** na rodada desejada. **Remover** desfaz o horário manual e libera a programação automática. Em **OBS e ajustes**, as edições pendentes permanecem durante a troca de seção até salvar ou descartar. A escolha de canal continua imediata.

Em **Resultados**, filtre as rodadas do dia e use **Baixar TXT** para salvar as posições publicadas do filtro atual. O texto inclui horário, prêmio, número, grupo, bicho e origem. Propostas pendentes ficam fora do arquivo. **Ver placar** abre a revisão da rodada em outra aba e mantém a cena do OBS.

Para resolver uma divergência, compare **Publicado** e **Recebido**. **Confirmar** aceita a proposta e **Descartar** mantém o que estava publicado. Para digitar outro valor, use **Conferir** na linha, informe o novo número e marque a opção de correção. Um lançamento manual também resolve a pendência dessa posição. A troca de rodada ou prêmio limpa a edição. Se outra janela mudar o resultado ou a proposta, confira os dados novamente antes de salvar.

Em **Analisar mídias**, escolha um item da central ou solte um arquivo PNG, JPG, WebP, WAV, MP3, MP4 ou WebM. A prévia exibe tamanho, dimensões, proporção, orientação e duração conforme o formato. Em WAV PCM, também pode mostrar canais, taxa de amostragem e profundidade. A leitura auxiliar do cabeçalho WAV usa os primeiros 64 KiB. Arquivos selecionados no computador ficam no navegador. Para colocar uma faixa na transmissão, use **OBS e ajustes → Música da espera**.

O OBS recebe a saída gráfica em fontes Navegador. A fonte de texto GDI+ `Texto_Resultado` recebe o prêmio mais recente. Ao criar essa fonte, a Kyara a mantém oculta para evitar sobreposição ao placar. A central não inicia uma transmissão pública.

Na **Mesa de transmissão**, a agenda mostra quantas apurações de hoje terminaram. Cada dupla conta uma vez. **Parciais** exibe linhas com pelo menos uma posição publicada e alguma por preencher. **Próximas** mostra os horários futuros sem posições publicadas. Clique na linha com resultados para conferir o placar em outra aba. Quando a live identifica uma dupla diferente da grade, a Mesa e a revisão mostram as duas rodadas reconhecidas juntas.

O painel aguarda a resposta da central ao pausar ou retomar o leitor. Quando perde a conexão, sinaliza a falha e desativa os comandos de cena e do leitor. A prévia informa a cena escolhida pela Kyara. Confira a cena efetivamente exibida pelo OBS em **Leitor da live**.

A faixa inferior do Programa exibe os primeiros prêmios publicados no dia, com horário, rodada, número e bicho. A faixa começa pelos registros mais recentes e passa pelos demais quando a lista excede a largura disponível. Durante a apuração, o Programa consulta os resultados em intervalos mais curtos.

Com **Abrir OBS automaticamente** ativo, um OBS oficial extraído em `OBS PORTATIL` dentro do perfil da Kyara tem abertura própria. A central mantém a porta do WebSocket configurada em **OBS e ajustes** e abre essa cópia também quando outro OBS está em execução. Um caminho diferente indicado em `OBS_EXECUTAVEL` continua tendo preferência.

- Na abertura, o OBS e os portais podem conectar enquanto o OCR carrega. A Kyara inicia a consulta dos catálogos e do histórico depois que o modelo está pronto. No Windows, as consultas da agenda e as gravações usam prioridade de processamento reduzida.
- As primeiras consultas de vídeo incluem o canal preferencial e os canais que anunciaram a dupla atual. Durante a preparação, a apuração ou uma live fora de horário, a Kyara interrompe as consultas de gravações e retoma a fila depois. A última conferência identifica a gravação quando a leitura veio de arquivo.
- A agenda consulta seis canais, incluindo o Xerifão como sexta opção no painel. A data e o horário vêm dos títulos quando disponíveis. Horários de reserva aparecem como estimativas. Os ajustes manuais têm prioridade.
- Em **Agenda**, escolha **Hoje** ou **Amanhã**. Procure pela sigla ou pelo horário de Brasília e filtre por canal, estimativa ou ajuste manual. Clique em **Editar** para preencher o formulário ou em **Nova rodada** para criar um horário. No celular, **Voltar à lista** preserva a edição.
- **Remover ajuste manual** devolve a prioridade ao anúncio mais recente do canal ou à estimativa disponível. Os resultados publicados permanecem no placar. Se outra janela mudar a rodada, a central protege a alteração mais recente. **Carregar horário atual** substitui o horário digitado pelo da central. Confira-o antes de editar novamente.
- Quando o dia muda, a edição de amanhã permanece vinculada à mesma data. Se a data já passou, a Agenda guarda os campos e pede que você escolha um dia antes de salvar. Se a central não confirmar uma gravação, confira a lista após a reconexão antes de repetir o comando.
- A agenda programa a preparação da cena. Quando o leitor valida os prêmios de uma live, a cena automática mostra as rodadas reconhecidas no quadro, inclusive se a divulgação começar antes, atrasar ou aparecer fora da grade.
- Na live, cada tabela entrega suas posições validadas à central antes de examinar as outras tabelas do quadro. O primeiro prêmio pode ser publicado sozinho; as demais posições entram conforme são reconhecidas, sem aguardar as sete premiações, a outra metade da dupla ou o horário da agenda. O áudio não bloqueia uma leitura visual de alta confiança.
- O leitor consulta os canais em paralelo. Se houver um vídeo anunciado para a dupla em preparação ou uma conexão recente interrompida, pode tentar primeiro o vídeo específico. A URL `/live` do canal continua disponível quando o anúncio falha. Fora dessa situação, consulta primeiro o canal e usa o anúncio como reserva. A captura só começa quando o YouTube confirma que o vídeo está ao vivo. A Kyara alterna entre anúncios da mesma data e mantém a validação da rodada pelo quadro.
- A captura atualiza a imagem do Leitor mesmo durante uma leitura demorada. Em HLS, a prévia e o OCR começam no segmento mais recente disponível da mesma transmissão. O painel sinaliza quando o último quadro fica atrasado. Numa interrupção da live, a Kyara tenta retomar o mesmo vídeo antes de procurar outro canal. O CanalFelicidadeJB fica disponível para captura quando escolhido como preferencial.
- No Windows, a captura e a prévia rodam em um processo próprio. O OCR recebe o quadro mais recente por memória compartilhada, sem acumular imagens antigas. A captura também entrega os blocos de áudio de três segundos. Use `CAPTURA_ISOLADA=False` em `config.py` para diagnosticar a captura no processo principal.
- Consultas canceladas, vencidas ou encerradas por reinício eliminam também os subprocessos de Python, yt-dlp e Deno no Windows. Isso evita manter consultas de canais antigos consumindo recursos após a troca.
- Na live, o leitor valida data, rodada, posição e grupo. Uma leitura visual de alta confiança basta. A partir de 90% de confiança, três quadros consistentes confirmam a posição. Leituras abaixo desse patamar precisam da confirmação por voz. Um título genérico exige que a imagem identifique a data e a rodada. Cada posição validada segue para a central de imediato. A primeira posição pode ativar a rodada no Programa no mesmo pedido. Se o portal publicar antes, a leitura da live confirma o número e a origem da publicação inicial fica registrada.
- Quando falta um prêmio ou um campo está pouco legível, a Kyara relê apenas os recortes necessários com ampliação e ajuste de contraste. Com o Tesseract portátil e o modelo inglês disponíveis no perfil, o OCR de reserva relê dígitos que o PaddleOCR ainda não resolveu. Os prêmios recuperados precisam de três quadros consistentes ou da confirmação por voz. Confira a disponibilidade em **OCR de reserva** no Leitor da live.
- A leitura evita enviar campos numéricos brancos ao modelo e reaproveita células de alta confiança que mantêm o desenho e o contraste. Os cabeçalhos só são reaproveitados quando seus pixels são idênticos. Mudanças de data, número ou contraste e leituras incertas continuam passando pela inferência. O cache é limitado e fica apenas na memória do leitor.
- No Rio e na LOOK, o leitor só aceita a centena do 7º prêmio quando lê as duas primeiras milhares completas e o 7º no mesmo quadro. Para conferir a centena, multiplica as duas milhares, descarta os três últimos algarismos e compara os três seguintes, preservando zeros à esquerda. A central também exige os dois primeiros prêmios da mesma rodada. A verificação nunca cria um número ausente. A Federal mantém a regra própria.
- Para Rio e LOOK, a primeira página válida pode preencher cada posição. Se um 6º ou 7º provisório do OCR divergir dos primeiros prêmios, uma nova leitura válida do OCR ou de um portal que confira com a rodada pode corrigi-lo, preservando a hora da primeira publicação. As demais divergências vão para revisão. As páginas são de terceiros, com disponibilidade e precisão variáveis. O leitor dá prioridade a uma Federal pendente quando encontra uma transmissão da Federal no ar.
- Os palpites são locais. O BINGO exige o primeiro prêmio e um registro feito antes da primeira publicação da rodada. A conferência identifica acertos tardios e considera até cinco prêmios da Federal.

### Capturas locais no Guardian

Em **Kyara Guardian → Programa do OBS**, confira a última cena observada, os horários e a origem dos prêmios. A central confirma o retorno do OBS ao trocar a cena. O registro de mudanças do Programa fica no `central.log`. Uma confirmação de GDI+ refere-se ao texto da fonte. A imagem do Programa mostra a composição local. Os indicadores de transmissão e gravação descrevem o estado do OBS naquele momento.

Com leitor, modo automático e troca de cenas ativos, após oito segundos de placar completo a Kyara pede uma imagem da cena **Kyara 3 | Resultados**. A fonte Navegador da Kyara precisa estar habilitada. A captura usa uma conexão separada, descarta imagens vazias e tenta de novo em caso de falha. A pasta `guardian-programa` do perfil mantém as 30 capturas mais recentes e seus relatórios JSON. O painel confere o SHA-256 da imagem antes de abri-la. Os arquivos ficam no computador e a imagem pode incluir os elementos visíveis na cena, inclusive os palpites exibidos.

O relatório associa o canal às posições lidas na live até aquele instante. Um número recebido primeiro do portal mantém essa origem mesmo quando confirmado depois pelo OCR. Quando a confirmação da live chega depois da foto, a Kyara volta a capturar o placar após oito segundos sem mudanças nas leituras, sem republicar o prêmio. O teste de reprise no Windows também confere os números diretamente nos pixels da captura automática.

## Configuração e privacidade

O perfil padrão fica em `%LOCALAPPDATA%\KyaraStudio3`. Uma instalação preparada anteriormente pode reutilizar a pasta já existente. Configure o OBS pela interface ou pela variável de ambiente `OBS_WEBSOCKET_PASSWORD`. Mantenha dados pessoais, credenciais e perfis fora do repositório. Não publique o servidor local na internet.

Para leitura de outro placar, edite o arquivo `motor\config.py` do perfil ativo. Defina `MODO_PLACAR = True`, ajuste `URL_LIVE`, `PADRAO` e `RECORTE = (X, Y, largura, altura)` e reinicie o leitor. Com `RECORTE = None`, execute `venv\Scripts\python.exe selecionar_area.py` na pasta do motor. O padrão inicial aceita, por exemplo, “Placar 2 x 1”. Para a leitura normal do Rio e da LOOK, mantenha o modo de placar genérico desativado e o quadro inteiro.

Em **Leitor da live**, aguarde o quadro do canal preferencial. Arraste sobre a imagem ou preencha **Esquerda**, **Topo**, **Largura** e **Altura** em porcentagem. A largura e a altura precisam ter pelo menos 3% cada. O painel mostra o tamanho em pixels. Confira a área em amarelo e use **Aplicar recorte** para salvar. O contorno verde indica o recorte salvo. **Descartar edição** cancela o rascunho e **Restaurar padrão** volta ao quadro inteiro.

Se outra janela salvar um recorte, use **Carregar recorte atual** antes de editar novamente. Uma interrupção breve da conexão preserva o rascunho para a mesma captura. Uma troca de captura exige nova seleção. Também é possível executar `venv\Scripts\python.exe selecionar_area.py --aplicar` na pasta do motor com a central aberta. Reabra o seletor se o canal ou o recorte mudar.

Em **Resultados**, confira a rodada e a posição antes de corrigir um número. Se a rodada sair da agenda, a central bloqueia o envio pelo painel até você selecionar uma rodada. Selecionar a rodada original recupera a digitação. Escolher outra limpa o campo. Após uma desconexão, confira novamente o número publicado antes de autorizar a correção.

## Espera e apuração

Após cinco segundos sem receber o estado da central, a saída exibe **Sem conexão**, interrompe o vídeo e o áudio e retira os resultados e palpites da tela. Quando a central responde novamente, a saída retoma a cena atual. O painel mostra a desconexão e impede o envio de ajustes da Agenda até voltar a receber dados.

A preparação automática da dupla começa dez minutos antes do primeiro horário. A mesa, a prévia, o Guardian e o Programa agrupam Rio e LOOK com até dez minutos de diferença. Os dois cartões aparecem juntos desde o início da preparação. A contagem segue o primeiro horário. O segundo não desativa um atalho manual usado na mesma preparação. A janela termina trinta minutos depois do último horário da dupla, quando o placar completo libera a cena de espera. Uma apuração incompleta continua visível enquanto estiver no ar. Com a live ainda ativa, um último prêmio divulgado no fim ou depois da janela mantém o placar por trinta segundos após a publicação. Os atalhos Espera e Resultados são temporários. A próxima preparação ativa o automático novamente. Fora da janela, Resultados mostra a última rodada publicada hoje ou, na ausência de resultados, a próxima. A consulta de uma rodada na agenda abre uma prévia separada.

Na espera, a tela alterna a cada dez segundos entre os cinco grupos mais atrasados do Rio e da LOOK. A referência é o [Bicho Certo](https://bichocerto.com/atrasados/), modalidade 1º prêmio no geral, em dias corridos. Cada praça é consultada a cada três minutos. Uma falha gera nova tentativa em um minuto. Uma lista completa vale por até dez minutos e expira à meia-noite. Quando a referência está indisponível, a tela identifica a base local e conta rodadas desde a última aparição do grupo em primeiro lugar na mesma praça. O arquivo local cobre os 30 dias anteriores e a central inclui o dia atual. Os dados vêm de páginas públicas e podem ter lacunas. O sinal ≥ indica o limite inferior quando o grupo não apareceu na amostra de pelo menos 25 rodadas. A Federal fica fora dessa conta. A faixa inferior passa pelos primeiros colocados de hoje a cada oito segundos. A apuração mantém os sete prêmios completos.

Se houver palpites de grupo registrados no dia, o rodapé da espera mostra os bichos cadastrados. Os vencedores de primeiro prêmio continuam na faixa de resultados de hoje.

Em **Resultados**, filtre por rodada ou busque número, animal, origem ou sigla. As pendências de conferência continuam visíveis com filtros ativos. **Conferir** seleciona a rodada e o prêmio no formulário sem publicar. Para substituir um número, confira o valor exibido e marque **Corrigir posição já publicada**. A seleção é desmarcada se a rodada, o prêmio ou o número publicado mudar. Se outra janela corrigir a posição antes do envio, confira o novo valor.

O quadro da rodada indica as posições livres, publicadas e em revisão. Escolha uma posição no quadro ou use **Próxima posição livre**. Com **Avançar após publicar** marcado, cada nova posição confirmada pela central leva à próxima vaga, pulando as pendências. O envio de cada número exige confirmação pelo operador. **Baixar CSV** exporta as posições publicadas que correspondem aos filtros. Ao importar em uma planilha, escolha o tipo Texto para a coluna Número para preservar os zeros à esquerda.

Em **Meus palpites**, digite ou cole uma lista ou roteiro para salvar, exibir e conferir automaticamente. São reconhecidos milhar, centena, dezena, grupo ou nome do animal, dupla e terno de dezenas, dupla de passe e terno de grupos. Use, por exemplo, `0784`, `087`, `G22`, `Tigre`, `02 + 22`, `TG 02-07-25`, `Dupla de passe 02-22` ou `Milhar e centena 0784`. Sem destino, o palpite vale para as extrações do dia. Use `RIO`, `LOOK`, `FEDERAL`, uma rodada como `PT` ou um horário como `LOOK 09:20` para restringir os itens. O cabeçalho `RIO e LOOK` aplica cada palpite da seção às duas praças. Uma linha em branco encerra a seção.

Fotos JPG, PNG ou WebP, PDFs e TXTs em UTF-8 ou UTF-16 entram na lista assim que a leitura local termina. Escolha os arquivos, solte-os na área indicada ou cole uma imagem. Cada arquivo aceita até 12 MB e o PDF pode ter até 15 páginas. A lista aceita até 500 palpites e 50 mil caracteres. O painel mostra todos os itens reconhecidos, descarta repetidos e identifica linhas sem leitura. Texto livre, arquivos e dados de contato ficam fora da transmissão; fotos dependem da nitidez e precisam de conferência. O placar continua mostrando até quatro palpites por página a cada 12 segundos.

Edite o texto para alterar ou remover itens. Ao recarregar a aba, a central recupera o rascunho local e tenta salvá-lo quando a conexão volta. **Baixar texto** salva uma cópia do campo, inclusive de trechos ainda em edição. Se houver rascunhos de outras janelas no mesmo navegador, use **Outros rascunhos de hoje** para baixar o TXT correspondente e revisar antes de importar. O histórico guarda até 100 revisões do dia. Restaurar um item removido registra um novo horário de cadastro.

Em **Analisar mídias → Verificação dos arquivos do perfil**, confira as 25 ilustrações, os vídeos da espera e dos resultados, a faixa de espera e o alerta de BINGO. A tela usa a mesma seleção de arquivos da saída. Ao abrir, carrega cada imagem e verifica se o navegador consegue ler o início dos vídeos e áudios, sem emitir som. Arquivos opcionais ausentes ficam fora da contagem. Use **Verificar novamente** após substituir um arquivo no perfil. O diagnóstico completo por linha de comando está em [Testes](#testes).

Se a leitura da mídia falhar na transmissão, a central aguarda cinco segundos antes de tentar recarregar o vídeo ou a faixa de espera na cena ativa. Ao pausar a exibição, o rodapé também deixa de mostrar os palpites.

Use **Áudio da espera** na Mesa para ir a **OBS e ajustes → Música da espera**. O atalho indica o volume configurado, inclusive quando a faixa está em pausa durante uma apuração. Escolha um MP3 ou WAV de até 48 MB. O navegador verifica o início sem emitir som. A central confere a estrutura do arquivo antes de substituir a faixa salva.

Após **Adicionar faixa**, confira a prévia local em **Ouvir aqui**, ajuste o volume, marque **Tocar na espera do OBS** e use **Salvar áudio**. A faixa fica no perfil local e o OBS reproduz o áudio pela fonte Navegador da Kyara. Cada nova faixa começa desativada. Se outra janela mudar a faixa ou os ajustes enquanto você edita, **Carregar ajustes atuais** descarta a seleção e as alterações locais para mostrar o estado salvo.

Em **BINGO e acertos**, escolha **Todos**, **BINGO**, **Outros acertos** ou **Tardios**. Combine a rodada com uma busca por número, palpite ou bicho. Os contadores acompanham a busca e a rodada. Clique em uma linha para comparar o horário de cadastro com a primeira publicação e conferir os números de cada prêmio. **Baixar TXT** inclui todas as páginas do filtro atual, sem o texto livre do editor.

O BINGO exige o 1º prêmio e um cadastro anterior à primeira publicação. Duplas e ternos exigem todas as partes na mesma rodada. O alerta considera a publicação que completa a combinação. Na Federal, a conferência usa os prêmios de 1 a 5. Uma correção mantém o instante da primeira publicação. Para uma posição antiga sem registro de hora, a central usa o horário da rodada.

A central mantém a faixa de espera vigente se a estrutura do novo WAV estiver incompleta. Reimporte o mesmo APK em **Android e visual** para recuperar mídias ausentes ou alteradas. Quando um vídeo de resultados falha temporariamente, a saída tenta recarregá-lo até duas vezes. Se o som de BINGO importado falhar antes de começar, a saída tenta o alerta embutido enquanto o aviso estiver visível.

O vídeo opcional fica em `media/kiara.webm` dentro do perfil ativo, fora do Git e do executável. A reprodução é local, sem áudio e em repetição. Para preparar uma mídia própria com FFmpeg, abra o PowerShell no perfil e execute os comandos abaixo.

```powershell
New-Item -ItemType Directory -Force media
ffmpeg -i video.mp4 -map 0:v:0 -an -vf "scale=624:768:force_original_aspect_ratio=decrease,pad=624:768:(ow-iw)/2:(oh-ih)/2" -c:v libvpx-vp9 -pix_fmt yuv420p -crf 25 -b:v 0 media/kiara.webm
```

## Conferência da leitura

Em **Leitor da live**, **Ao vivo** indica que a sessão atual tem uma imagem recente. Se o quadro faltar ou atingir dez segundos, a central indica **Prévia indisponível** enquanto aguarda outro quadro. A imagem e o aviso voltam automaticamente quando o vídeo retorna. O placar e a leitura do OCR continuam independentes da prévia.

Se o YouTube negar acesso ou limitar consultas, o Leitor mostra **Consulta ao YouTube restrita**. O canal afetado recebe novas tentativas após 15, 30 e até 60 segundos. O intervalo vale na busca e na retomada, com o vídeo em recuperação preservado.

O campo **Última conferência do OCR** registra as posições aceitas na live ou na gravação. A central compara os resultados com os portais do Rio e da LOOK, inclusive quando o OCR publicou primeiro. Uma divergência fica em revisão e preserva o resultado exibido. O motor faz novas tentativas após falhas transitórias. Quando a opção de abrir o OBS está ativa, o leitor volta a tentar abri-lo quando a conexão local é recusada.

No Canal Felicidade, o leitor identifica a data no quadro e distingue as tabelas do Rio e da LOOK quando se alternam no mesmo espaço. No Bom Palpite, quando falta o horário na tabela, o leitor exige um anúncio datado para a mesma rodada, o mesmo horário e o cabeçalho da praça. O recorte manual fica restrito ao canal preferencial. Quando faltam posições, o leitor também verifica o quadro completo e ignora posições ambíguas.

## Kyara Guardian e atualização

Em **Kyara Guardian**, confira o motor, OBS, OCR, voz, portais e os seis canais. A Federal mostra os prêmios publicados no dia e quantos vieram de OCR ao vivo ou de gravação. O diário do perfil registra transições de estado. **Auditar arquivos** compara os módulos do motor com o conteúdo incorporado no executável. O arquivo personalizável de configuração fica fora dessa conferência. **Baixar diagnóstico** exporta estado e auditoria em JSON.

Em **KIARA GUARDIAN AI**, o Ollama local é o provedor padrão. Consulte os modelos instalados e escolha um componente. A supervisão por regras continua em operação com a IA indisponível.

Para usar o FreeLLMAPI v0.16.91, abra o aplicativo oficial no Windows, mantenha o servidor em `127.0.0.1` e configure um provedor que você usa. Escolha **FreeLLMAPI** no Guardian, informe a porta local e guarde a chave unificada gerada no aplicativo. O Windows protege a chave no perfil com DPAPI. A consulta lista modelos prontos e o assessor envia a observação técnica somente quando você seleciona **Analisar com FreeLLMAPI**. O FreeLLMAPI pode encaminhá-la ao provedor escolhido. A observação omite números dos prêmios, palpites, URLs da live, caminhos e credenciais. As respostas dos modelos são sugestões para conferência. [Versão oficial](https://github.com/tashfeenahmed/freellmapi/releases/tag/v0.16.91)

O quadro **Recuperação automática** acompanha sinais separados do motor, do leitor e do controle do OBS. Após três minutos sem progresso de uma rotina já preparada, solicita ao supervisor o reinício do leitor. A pausa, a troca de canal, o carregamento de modelos e a instalação têm tratamento próprio. A espera por uma live, com a rotina respondendo, não provoca reinício.

A recuperação vem ativada, pode ser desativada no Guardian e mantém a opção no perfil. Cada tentativa é gravada em `guardian-recuperacoes.json` antes de ser solicitada. São permitidas três tentativas por hora, com intervalo mínimo de dez minutos. Durante cinco minutos, o Guardian verifica o novo processo e os sinais do leitor e do OBS. Se havia uma apuração incompleta, também exige um quadro recente do mesmo vídeo. Se o OBS estava conectado ou o controle travou, exige uma nova confirmação da conexão. Reiniciar a central conserva os limites. Um histórico ilegível ou sem permissão de gravação suspende novas ações. O reinício revoga o token do leitor anterior, para que ele limpe suas consultas antes de sair. O supervisor espera a saída confirmada para abrir outro leitor.

Em queda transitória, o Leitor tenta renovar o endereço do vídeo. Se a consulta direta continuar pendente por quatro segundos, consulta também `/live` do canal em uso. Uma demora do YouTube não encerra a apuração. Enquanto faltarem prêmios, só o mesmo ID de vídeo pode retomar a captura. Após a confirmação da rodada completa pela central, o Leitor pode recuperar a próxima rodada identificada no mesmo canal, inclusive pelo anúncio. Se o YouTube confirmar o encerramento do vídeo, a busca normal é retomada. O controle do OBS reconecta à porta do perfil e usa a opção **Abrir OBS automaticamente** quando precisa abrir o aplicativo. As consultas aos portais seguem os intervalos normais. A recuperação de gravações pode repetir até três vezes um vídeo com falha de acesso, com espera de 30, 60 e 120 segundos. Prêmios recuperados mantêm a origem registrada. As capturas do Programa e os registros de OCR ao vivo continuam disponíveis para homologar uma extração.

### API local do Guardian

A API usa o mesmo endereço local da central. As operações de escrita exigem `Origin` igual ao endereço da central e `Content-Type: application/json`, como a própria interface. O botão **Verificar agora** aplica as mesmas regras e limites da rotina automática.

| Rota | Operação |
|---|---|
| `GET /api/guardian/automacao` | Estado, idade dos sinais, limites e histórico das tentativas |
| `POST /api/guardian/automacao` | Salvar `{"Automatic":true}` ou `{"Automatic":false}` |
| `POST /api/guardian/recuperar` | Enviar `{}` para conferir as condições de recuperação agora |
| `GET /api/guardian/freellmapi` | Consultar a porta local e se a chave unificada está cadastrada |
| `PUT /api/guardian/freellmapi` | Guardar porta e chave unificada no perfil do Windows |
| `DELETE /api/guardian/freellmapi` | Remover a configuração do perfil |

O **Laboratório de OCR** lê uma imagem PNG ou JPEG local com o mesmo PaddleOCR da captura. Informe o canal, a rodada, a data, o horário e, se tiver, o gabarito. O ensaio fica fora dos resultados e do OBS.

A **Conferência automática dos resultados** roda na abertura e a cada minuto, mesmo com o painel fechado. Confere hoje e ontem, as sete posições únicas por rodada, grupos, duplicatas, o sexto prêmio, a centena do sétimo no Rio e na LOOK e as duplas Rio + LOOK com até dez minutos de diferença. Rodadas avulsas, inclusive a Federal, são conferidas individualmente. Após quinze minutos do horário da agenda, marca as posições ausentes. A grade de reserva aparece em separado dos horários confirmados.

O dia anterior é fechado na primeira conferência após a meia-noite de Brasília e o fim da tolerância da última rodada da agenda. Uma publicação tardia atualiza o relatório e preserva o horário do fechamento. O Guardian registra prêmios removidos, resultados alterados, perda da origem OCR e mudanças nas duplas confirmadas que já estavam completas. A rotina funciona em leitura e registra as diferenças para conferência.

Para cada dupla completa, o Guardian compara data, horários, números e origens com a captura recente que colocou as duas rodadas na mesma cena do Programa. A disponibilidade da captura é indicada à parte das faltas de resultado. Uma captura anterior a uma correção também é identificada à parte. `GET /api/guardian/resultados` lista hoje e ontem. Use `?dia=AAAA-MM-DD` para consultar um dia anterior salvo em `guardian-resultados.json`. O arquivo é local e conserva o histórico recente de trinta dias. A central precisa estar em execução para conferir. O início automático com o Windows permite retomar ao ligar o PC.

A homologação do GitHub também executa diariamente às 06h45 de Fortaleza, além de cada PR e alteração da branch principal. Falhas da infraestrutura ou de fontes externas são registradas como falhas, sem declarar aprovação automática.

O relatório mostra o total de prêmios publicados por OCR no dia e em cada dupla. Se uma posição perde a origem OCR depois de publicada, a conferência registra a alteração.

Em **Atualização**, a Kyara consulta as versões estáveis do GitHub. Para novas entregas, usa `Kyara-Studio-3.exe` avulso e confere o SHA-256 publicado para esse arquivo. O aplicador confere o SHA-512 antes da troca e valida a reabertura da central. Se o executável novo falhar ao iniciar, tenta restaurar a versão anterior no mesmo caminho.

A transição de uma versão antiga que ainda espera o ZIP usa **Conferir uma atualização recebida**. Selecione `Kyara-Studio-3.exe` e `SHA512.txt` da mesma entrega oficial e confirme a atualização dentro da central. A conferência por SHA-256 continua disponível para comprovantes antigos.

## Testes

Em **Analisar mídias → Mapa do vídeo**, a central gera seis miniaturas de um MP4 ou WebM local. Selecione uma miniatura para ir ao trecho, salvar um quadro PNG ou enviá-lo ao laboratório de OCR. O mapa compara o fim decodificado com a duração lida pelo navegador. Quadros espaçados antes de um fim confirmado são válidos. Se a leitura confirmar apenas uma parte do vídeo, o mapa marca os pontos seguintes como **Sem quadro**.

Em **Homologação**, a central verifica as cenas de ensaio e as mídias do perfil e exporta o resultado em JSON. Sem confirmação dos tempos dos quadros, o teste de vídeo fica **Inconclusivo**. O ensaio por amostragem mantém a cena atual do OBS.

Para executar os testes Go, a análise estática, a compilação nativa, a conferência das mídias e o ensaio no Chromium em sequência, rode `python checks/homologar_painel.py` na raiz do projeto. O comando usa Go com dependências já baixadas, Python, FFmpeg com ffprobe, Node.js, Playwright e Chromium. O relatório em `build/homologacao-painel.json` separa etapas aprovadas, com falha e não executadas. Use `--relatorio caminho.json` para mudar o destino. A automação usa um executável temporário e escolhe uma porta local disponível para cada ensaio. Para comparar dois ensaios em paralelo, escolha um nome de relatório diferente para cada um.

A [homologação do painel](docs/homologacao-painel.md) registra os casos reproduzidos e os limites do ensaio local. O teste `node checks/ui.cjs` usa Playwright e Chromium, abre um perfil temporário na porta 18876 por padrão. Aceita `KYARA_TEST_PORT` para escolher outra porta, `KYARA_EXE` para indicar o executável e `CHROMIUM_BIN` para selecionar um Chromium instalado.

Com o FFmpeg e o ffprobe no PATH, rode os comandos abaixo na raiz do projeto. O diagnóstico sem argumentos verifica as mídias incluídas no repositório. Para verificar arquivos particulares, passe os caminhos locais. A ferramenta lê e decodifica os arquivos sem enviá-los ou alterar o perfil. Um erro de leitura ou limite excedido gera código de saída 1. Avisos de resolução ou áudio no vídeo da espera são informativos.

```powershell
python checks/media.py
python checks/media.py "C:\caminho\kiara.webm" "C:\caminho\faixa.mp3"
python checks/media_test.py -v
```

Na nuvem Linux preparada para o projeto, execute `python3 checks/homologar_cloud.py` na raiz. O script compila a central, verifica Go e HTTP e roda a interface no Chromium e as suítes Python com OCR sintético e OBS simulado. Também usa FFmpeg para decodificar as 25 ilustrações, o alerta e o recorte de reprise, confere o gabarito e verifica o SHA-256 do recorte. O ensaio de interface usa a porta local 18876 e um perfil descartável. Cada execução cria `relatorio.txt`, `homologacao.html`, capturas e logs em `build/homologacao-*/`. O HTML abre offline e identifica etapas com falha e testes ignorados. O script retorna código 1 se alguma etapa falhar. A captura simulada inclui parada do produtor, quadro incompleto e cancelamento. O encerramento de processos filhos é testado no Windows.

Para incluir os modelos do leitor no mesmo relatório, execute `python3 checks/homologar_cloud.py --modelos-reais`. Na primeira execução, o ambiente precisa das dependências de `motor/requirements.txt` e de acesso aos pesos do PaddleOCR e do Whisper. O ensaio usa áudio de teste em português, silêncio e tabelas dos seis canais. O resultado aparece nos registros **voz** e **ocr**. O teste de OBS desta rotina usa um servidor simulado. O ensaio de Windows abaixo usa o OBS Portátil.

Para os testes Python em desenvolvimento, use um ambiente virtual separado com Python 3.11. O servidor de ensaio do OBS usa o pacote de desenvolvimento websockets.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r motor\requirements.txt "websockets>=14,<17"
.\.venv\Scripts\python.exe checks\look_test.py
.\.venv\Scripts\python.exe checks\rio_test.py
.\.venv\Scripts\python.exe checks\history_test.py
.\.venv\Scripts\python.exe checks\process_test.py
.\.venv\Scripts\python.exe checks\reader_test.py
.\.venv\Scripts\python.exe checks\ocr_test.py
.\.venv\Scripts\python.exe checks\obs_test.py
```

Os utilitários de validação da raiz usam o perfil instalado. `VALIDAR_WINDOWS_OBS.bat` confere conexão e estado da fonte. `VALIDAR_VOZ.bat` verifica três segundos de silêncio e a leitura de 4321 em uma amostra de fala sintética em português. A conferência combina essa leitura com um resultado visual de teste e rejeita 4320. `VALIDAR_30_MINUTOS.bat` faz amostragens periódicas da central durante meia hora. Esses testes não confirmam a disponibilidade de fontes externas em sorteios futuros.

O ensaio do OCR usa quadros sintéticos dos seis layouts e verifica a captura por FFmpeg de um vídeo sem áudio. Com o ambiente do leitor e o modelo de OCR disponíveis, execute `checks/ocr_test.py --real` para repetir as leituras com PaddleOCR. O GitHub Actions fornece o executável que passou pela homologação, acompanhado de `SHA512.txt`.

### Reprise de uma extração com falha de conexão

O [registro de homologação de OCR e OBS](HOMOLOGACAO-OCR-OBS.md) reúne a especificação original e as evidências aprovadas.

A homologação no Windows reproduz recortes de um quadro real da Federal e da LOOK 18 de 23/12/2026, sem áudio. O gabarito e o SHA-256 do quadro de origem ficam em `checks/fixtures/reprise`. A data da gravação é usada pela central descartável do ensaio. O leitor consulta um anúncio de ensaio e recebe vídeo pelo FFmpeg, sem consultar portais nem publicar na instalação de produção.

O Toxiproxy interrompe as conexões de vídeo, da central e do WebSocket. A consulta direta ao vídeo fica bloqueada no ensaio. A rota simulada `/live` devolve o mesmo ID, e o relatório mede o tempo entre a liberação do sinal e a primeira prévia válida de uma nova sessão. O ensaio exige que **Ao vivo** desapareça com a perda da prévia e volte junto com a imagem de uma nova sessão. Ele verifica a retomada pelo próprio leitor, conta as publicações recebidas pela central e relê a imagem do Programa do OBS Portátil. O GitHub Actions guarda `relatorio.json` e `programa.png` no artefato da reprise.

Para repetir em um Windows com Go, FFmpeg e o ambiente Python do leitor, defina `KYARA_REPLAY_OBS_ZIP` com o caminho do [ZIP oficial do OBS 33.0.1](https://github.com/obsproject/obs-studio/releases/tag/33.0.1), `KYARA_REPLAY_TOXIPROXY` com o [executável do Toxiproxy 2.13.0](https://github.com/Shopify/toxiproxy/releases/tag/v2.13.0) e `KYARA_REPLAY_OUTPUT` com a pasta de saída. Defina `KYARA_REPLAY_PYTHON` se o Python do leitor não for o comando `python` do terminal.

```powershell
go test -run '^TestRepriseComToxiproxy$' -count=1 -v -timeout=9m .
```

### Android e visual

Na aba **Android e visual**, ative a conexão e gere um código para o endereço do PC no Wi-Fi ou no Tailscale. No Android, use **Central → Conectar ao PC**. O código vence após cinco minutos e só vale para um pareamento. Depois disso, os aparelhos se reconectam enquanto a central estiver disponível. Se o Windows pedir acesso à rede para a Kyara, permita somente na rede privada. O painel do PC permite revogar cada aparelho.

O Android usa os resultados publicados pela central, inclusive rodadas parciais, e a mesma lista de **Meus palpites**. O histórico consulta os resultados salvos no perfil. A edição detecta mudanças feitas no PC desde que o texto foi carregado. O menu **Central** confirma ações na exibição e mostra o estado informado pelo OCR e pelo OBS.

Quando o PC estiver desligado, fora da rede ou ainda sem pareamento, o Android consulta o mesmo servidor público no Render usado pelos APKs anteriores. As abas **Ao vivo**, **Agenda** e **Histórico** mostram os dados que o servidor disponibiliza, com a origem e a data de cada rodada. O app volta automaticamente aos dados da central quando reencontra o PC pareado. Os comandos do OBS e a edição de palpites usam a conexão privada com o PC.

Na mesma aba do PC, selecione um dos APKs da Kiara para importar vídeos, ilustrações e áudio para o perfil. As vinhetas podem ser assistidas em prévia. O vídeo da espera e as ilustrações entram na saída ao ativar as mídias importadas. O áudio original na espera tem uma opção própria e funciona quando não há uma faixa carregada na configuração de música.

O código está em `android/`. O APK público usa a interface nativa da Kyara Studio 3 e roda no Android 8.0 ou mais recente. O pareamento requer a versão da central do Windows que inclui a aba **Android e visual**.

Para compilar, use a plataforma Android 35, os Build Tools 35, Java e um certificado próprio de assinatura. Configure as variáveis indicadas em [android/build.sh](android/build.sh) e execute `bash android/build.sh caminho/Kyara-Studio-3.apk`. Para incluir mídias de um APK original em um build de uso privado, informe seu caminho antes do arquivo de saída. Os APKs, as mídias particulares e as chaves de assinatura ficam fora do código-fonte.
