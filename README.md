# Kyara Studio 3

Central local para Windows 10 e 11 de 64 bits. A Kyara acompanha transmissões do YouTube, lê tabelas de sete prêmios e atualiza o OBS Studio por WebSocket v5. O serviço e a interface se comunicam pelo endereço local do próprio computador.

## Instalar no Windows

Baixe o artefato `kyara-instalador-windows` de uma execução aprovada do [GitHub Actions](https://github.com/weskleydosumare-bot/kyara-studio-3/actions/workflows/homologacao.yml), extraia o ZIP e abra **Kyara-Studio-3-Setup.exe**. O instalador em português cria o atalho **Kyara Studio 3** na Área de Trabalho e no menu Iniciar para o usuário atual.

O instalador reaproveita o perfil registrado no Windows ou os dados já configurados na Kyara, inclusive via SentinelX. O arquivo `SHA512.txt` da pasta instalada identifica o executável em uso. Para atualizar pelo instalador, encerre a central após a apuração e execute o novo pacote. Resultados, preferências e arquivos do OBS Portátil ficam no perfil. O Windows oferece a remoção em **Configurações → Aplicativos**, com preservação dos dados do perfil.

## Compilar

Use [Go 1.27.5](https://go.dev/dl/) ou mais recente e abra o PowerShell na raiz do projeto.

```powershell
go test ./...
go build -trimpath -buildvcs=false -ldflags="-s -w -H windowsgui" -o Kyara-Studio-3.exe .
.\Kyara-Studio-3.exe
```

A compilação incorpora a interface e o motor. Os arquivos BAT da raiz usam o executável já compilado na mesma pasta. O executável abre a central e prepara o ambiente no perfil do Windows.

Para compilar a mesma entrega do GitHub, execute `installer\preparar_tesseract.ps1` no PowerShell com o 7-Zip instalado. Com o executável já compilado, gere o manifesto e rode o compilador Inno Setup 6.4.3. O instalador é gerado em `dist`. [Inno Setup 6.4.3](https://github.com/jrsoftware/issrc/releases/tag/is-6_4_3)

```powershell
$hash = (Get-FileHash -LiteralPath Kyara-Studio-3.exe -Algorithm SHA512).Hash.ToLowerInvariant()
"$hash  Kyara-Studio-3.exe" | Set-Content -LiteralPath SHA512.txt -Encoding utf8NoBOM
ISCC.exe /DReserveOCR=1 installer\Kyara-Studio-3.iss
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
| http://127.0.0.1:18863/#preparo | Conferência da operação e das mídias |
| http://127.0.0.1:18863/#ensaio | Teste local das cenas |
| http://127.0.0.1:18863/tv | Saída automática |
| http://127.0.0.1:18863/tv?rodada=PT | Revisão da PT do dia sem trocar a cena |
| http://127.0.0.1:18863/espera | Espera |
| http://127.0.0.1:18863/resultados | Resultados |

O OBS recebe a saída gráfica em fontes Navegador. A fonte de texto GDI+ `Texto_Resultado` recebe o prêmio mais recente. Ao criar essa fonte, a Kyara a mantém oculta para evitar sobreposição ao placar. A central não inicia uma transmissão pública.

A faixa inferior do Programa exibe os primeiros prêmios publicados no dia, com horário, rodada, número e bicho. A faixa começa pelos registros mais recentes e passa pelos demais quando a lista excede a largura disponível. Durante a apuração, o Programa consulta os resultados em intervalos mais curtos.

Com **Abrir OBS automaticamente** ativo, um OBS oficial extraído em `OBS PORTATIL` dentro do perfil da Kyara tem abertura própria. A central mantém a porta do WebSocket configurada em **OBS e ajustes** e abre essa cópia também quando outro OBS está em execução. Um caminho diferente indicado em `OBS_EXECUTAVEL` continua tendo preferência.

- Na abertura, o OBS e os portais podem conectar enquanto o OCR carrega. A Kyara inicia a consulta dos catálogos e do histórico depois que o modelo está pronto. No Windows, as consultas da agenda e as gravações usam prioridade de processamento reduzida.
- As primeiras consultas de vídeo incluem o canal preferencial e os canais que anunciaram a dupla atual. Durante a preparação, a apuração ou uma live fora de horário, a Kyara interrompe as consultas de gravações e retoma a fila depois. A última conferência identifica a gravação quando a leitura veio de arquivo.
- A agenda consulta seis canais, incluindo o Xerifão como sexta opção no painel. A data e o horário vêm dos títulos quando disponíveis. Horários de reserva aparecem como estimativas. Os ajustes manuais têm prioridade.
- A agenda programa a preparação da cena. Quando o leitor valida os prêmios de uma live, a cena automática mostra as rodadas reconhecidas no quadro, inclusive se a divulgação começar antes, atrasar ou aparecer fora da grade.
- Na live, cada tabela entrega suas posições validadas à central antes de examinar as outras tabelas do quadro. O primeiro prêmio pode ser publicado sozinho; as demais posições entram conforme são reconhecidas, sem aguardar as sete premiações, a outra metade da dupla ou o horário da agenda. O áudio não bloqueia uma leitura visual de alta confiança.
- O leitor consulta os canais em paralelo. Se houver um vídeo anunciado para a dupla em preparação ou uma conexão recente interrompida, pode tentar primeiro o vídeo específico. A URL `/live` do canal continua disponível quando o anúncio falha. Fora dessa situação, consulta primeiro o canal e usa o anúncio como reserva. A captura só começa quando o YouTube confirma que o vídeo está ao vivo. A Kyara alterna entre anúncios da mesma data e mantém a validação da rodada pelo quadro.
- A captura atualiza a imagem do Leitor mesmo durante uma leitura demorada. Em HLS, a prévia e o OCR começam no segmento mais recente disponível da mesma transmissão. O painel sinaliza quando o último quadro fica atrasado. Numa interrupção da live, a Kyara tenta retomar o mesmo vídeo antes de procurar outro canal. O CanalFelicidadeJB fica disponível para captura quando escolhido como preferencial.
- No Windows, a captura e a prévia rodam em um processo próprio. O OCR recebe o quadro mais recente por memória compartilhada, sem acumular imagens antigas. A captura também entrega os blocos de áudio de três segundos. Use `CAPTURA_ISOLADA=False` em `config.py` para diagnosticar a captura no processo principal.
- Consultas canceladas, vencidas ou encerradas por reinício eliminam também os subprocessos de Python, yt-dlp e Deno no Windows. Isso evita manter consultas de canais antigos consumindo recursos após a troca.
- Na live, o leitor valida data, rodada, posição e grupo. Uma leitura visual de alta confiança basta. A partir de 90% de confiança, três quadros consistentes confirmam a posição. Leituras abaixo desse patamar precisam da confirmação por voz. Um título genérico exige que a imagem identifique a data e a rodada. Cada posição validada segue para a central de imediato. A primeira posição pode ativar a rodada no Programa no mesmo pedido. Se o portal publicar antes, a leitura da live confirma o número e a origem da publicação inicial fica registrada.
- Quando falta um prêmio ou um campo está pouco legível, a Kyara relê apenas os recortes necessários com ampliação e ajuste de contraste. O instalador oficial acompanha o Tesseract portátil e o modelo inglês. A reserva relê dígitos quando o PaddleOCR ainda não resolveu a célula. Os prêmios recuperados precisam de três quadros consistentes ou da confirmação por voz. Confira a disponibilidade em **OCR de reserva** no Leitor da live.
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

Para escolher um recorte do canal preferencial com a central aberta, use **Leitor da live** ou execute `venv\Scripts\python.exe selecionar_area.py --aplicar` na pasta do motor. O seletor abre a imagem atual do leitor. Se o canal mudar durante a seleção, abra o seletor novamente para usar o novo quadro.

### Agenda e calendário

Em **Agenda**, alterne entre **Hoje** e **Amanhã**. Use a busca para localizar uma rodada, horário ou origem. A lista mantém juntas as duplas Rio e LOOK, inclusive quando a busca encontra apenas uma das duas siglas.

Escolha **Ajustar** para preencher a rodada e o horário atual. **Editar** permite mudar ou remover um ajuste manual. Se alguém alterar o horário em outra janela, cancele a edição desatualizada e selecione a rodada novamente. No celular, **Novo horário** abre o formulário acima da lista.

**Baixar .ics** exporta os eventos exibidos no dia selecionado. Cada dupla começa no primeiro horário e inclui os dois horários na descrição. Se desejar, marque **Lembrar 10 minutos antes** antes de baixar. Importe o arquivo no seu aplicativo de calendário. O arquivo é uma cópia daquele momento e o aviso depende do aplicativo utilizado.

### BINGO e acertos

Abra **BINGO e acertos** para conferir o dia. Os cartões filtram BINGO, outros acertos e registros tardios. A busca aceita o número com zeros à esquerda, o nome do bicho com ou sem acento e a modalidade. Selecione a rodada para restringir a lista e os totais.

Cada linha representa um acerto de um palpite. Uma dupla ou um terno conta uma vez por rodada. Abra a linha para ver todas as posições usadas, a origem dos números e os horários de cadastro e de corte em Brasília. O limite é a primeira publicação de qualquer prêmio da rodada, inclusive se houver correção posterior. Quando o registro coincide com esse instante ou é posterior, fica entre os tardios. Resultados recuperados de arquivo ficam na conferência sem gerar alerta de BINGO.

**Baixar JSON** inclui todos os registros que passam pelos filtros, mesmo os das outras páginas. Durante uma desconexão, a lista e a exportação aguardam a central voltar. O arquivo contém os palpites conferidos e os números publicados. Guarde-o como dados do perfil.

### Antes da live

Abra **Antes da live** para conferir o leitor, a última cena informada pelo OBS, a saída da TV, a agenda de hoje e as pendências dos resultados. Selecione uma linha para abrir a tela correspondente. Em modo manual, o leitor e o OBS ficam marcados como **Ensaio**. A conferência não inicia a transmissão.

O navegador carrega as 25 ilustrações e lê em silêncio o início do som de BINGO, dos vídeos e da música selecionada. A conferência respeita as mídias do APK ativadas em **Android e visual**. Se o arquivo importado estiver faltando ou alterado, reimporte o mesmo APK para restaurá-lo. Uma falha de leitura também pode indicar falta de suporte ao formato no navegador. Para conferir a reprodução completa, acompanhe a saída no OBS.

Use **Verificar agora** depois de corrigir um problema ou substituir um arquivo no computador. Se a configuração mudar ou a central perder a conexão, execute a verificação novamente. **Baixar relatório** salva um JSON local com data, versão, modo e itens verificados, sem nomes de arquivos, identificadores de faixas ou credenciais.

## Espera e apuração

Na mesa, clique em **Testar cenas** ou abra **Ensaio local** no menu. **Executar testes** confere a contagem da espera, os dois placares de sete prêmios e o alerta visual de BINGO com dados de exemplo. O ensaio é silencioso e mantém a saída do OBS e o histórico. Use **Baixar relatório JSON** para guardar a data e o resultado de cada cena. A conexão com o OBS precisa de uma verificação separada.

A preparação automática da dupla começa dez minutos antes do primeiro horário. A mesa, a prévia, o Guardian e o Programa agrupam Rio e LOOK com até dez minutos de diferença. Os dois cartões aparecem juntos desde o início da preparação. A contagem segue o primeiro horário. O segundo não desativa um atalho manual usado na mesma preparação. A janela termina trinta minutos depois do último horário da dupla, quando o placar completo libera a cena de espera. Uma apuração incompleta continua visível enquanto estiver no ar. Com a live ainda ativa, um último prêmio divulgado no fim ou depois da janela mantém o placar por trinta segundos após a publicação. Os atalhos Espera e Resultados são temporários. A próxima preparação ativa o automático novamente. Fora da janela, Resultados mostra a última rodada publicada hoje ou, na ausência de resultados, a próxima. A consulta de uma rodada na agenda abre uma prévia separada.

Na espera, a tela alterna a cada dez segundos entre os cinco grupos mais atrasados do Rio e da LOOK. A referência é o [Bicho Certo](https://bichocerto.com/atrasados/), modalidade 1º prêmio no geral, em dias corridos. Cada praça é consultada a cada três minutos. Uma falha gera nova tentativa em um minuto. Uma lista completa vale por até dez minutos e expira à meia-noite. Quando a referência está indisponível, a tela identifica a base local e conta rodadas desde a última aparição do grupo em primeiro lugar na mesma praça. O arquivo local cobre os 30 dias anteriores e a central inclui o dia atual. Os dados vêm de páginas públicas e podem ter lacunas. O sinal ≥ indica o limite inferior quando o grupo não apareceu na amostra de pelo menos 25 rodadas. A Federal fica fora dessa conta. A faixa inferior passa pelos primeiros colocados de hoje a cada oito segundos. A apuração mantém os sete prêmios completos.

Se houver palpites de grupo registrados no dia, o rodapé da espera mostra os bichos cadastrados. Os vencedores de primeiro prêmio continuam na faixa de resultados de hoje.

Em **Meus palpites**, digite ou cole uma lista ou roteiro para salvar, exibir e conferir automaticamente. São reconhecidos milhar, centena, dezena, grupo ou nome do animal, dupla e terno de dezenas, dupla de passe e terno de grupos. Use, por exemplo, `0784`, `087`, `G22`, `Tigre`, `02 + 22`, `TG 02-07-25`, `Dupla de passe 02-22` ou `Milhar e centena 0784`. Sem destino, o palpite vale para as extrações do dia. Use `RIO`, `LOOK`, `FEDERAL`, uma rodada como `PT` ou um horário como `LOOK 09:20` para restringir os itens. Cabeçalhos definem a seção seguinte; uma linha em branco encerra a seção.

Fotos JPG, PNG ou WebP, PDFs e TXTs em UTF-8 ou UTF-16 entram na lista assim que a leitura local termina. Escolha os arquivos, solte-os na área indicada ou cole uma imagem. Cada arquivo aceita até 12 MB e o PDF pode ter até 15 páginas. A lista aceita até 500 palpites e 50 mil caracteres. O painel mostra todos os itens reconhecidos, descarta repetidos e identifica linhas sem leitura. Texto livre, arquivos e dados de contato ficam fora da transmissão; fotos dependem da nitidez e precisam de conferência. O placar continua mostrando até quatro palpites por página a cada 12 segundos.

Edite o texto para alterar ou remover itens. O rascunho local é retomado após recarregar e novas tentativas de salvamento são automáticas quando a central volta. Edições em duas janelas são reunidas sem apagar adições da outra janela. Há até 100 revisões do dia, com desfazer e restauração; itens restaurados que já haviam sido removidos recebem novo horário de cadastro. A conferência mantém BINGO somente no primeiro prêmio, com cadastro anterior à primeira publicação. Combinações exigem todas as partes na mesma rodada; na Federal são consideradas as posições de 1 a 5. Esta adaptação usa apenas a funcionalidade da aba de referência, no perfil e no aplicativo Studio 3 existentes.

Em **OBS e ajustes → Música da espera**, adicione um MP3 ou WAV de até 48 MB, confira em **Ouvir aqui**, ajuste o volume e marque **Tocar na espera do OBS**. A faixa fica no perfil local e pausa na apuração. O OBS reproduz pelo áudio da fonte Navegador da Kyara. Um navegador comum usa o botão **Ouvir aqui** para a prévia local.

A central mantém a faixa de espera vigente se a estrutura do novo WAV estiver incompleta. Reimporte o mesmo APK em **Android e visual** para recuperar mídias ausentes ou alteradas. Quando um vídeo de resultados falha temporariamente, a saída tenta recarregá-lo até duas vezes. Se o som de BINGO importado falhar antes de começar, a saída tenta o alerta embutido enquanto o aviso estiver visível.

O vídeo opcional fica em `media/kiara.webm` dentro do perfil ativo, fora do Git e do executável. A reprodução é local, sem áudio e em repetição. Para preparar uma mídia própria com FFmpeg, abra o PowerShell no perfil e execute os comandos abaixo.

```powershell
New-Item -ItemType Directory -Force media
ffmpeg -i video.mp4 -map 0:v:0 -an -vf "scale=624:768:force_original_aspect_ratio=decrease,pad=624:768:(ow-iw)/2:(oh-ih)/2" -c:v libvpx-vp9 -pix_fmt yuv420p -crf 25 -b:v 0 media/kiara.webm
```

### Consulta e correção de resultados

Em **Resultados**, escolha **Hoje** ou **Ontem**. Pesquise por número, animal, origem ou horário e use o filtro de rodada. **Exportar JSON** salva as posições visíveis e mantém os zeros à esquerda. A consulta de ontem mostra somente posições já salvas. **Atualizar arquivo** lê novamente o perfil local sem publicar no OBS.

Para corrigir uma posição de hoje, clique em **Revisar**, confira o número publicado, digite o novo e confirme a correção. Trocar de prêmio, rodada ou dia desfaz a confirmação. Se o número mudar em outra janela antes do envio, a central pede nova conferência.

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

A **Conferência automática dos resultados** roda na abertura e a cada minuto, mesmo com o painel fechado. Confere hoje e ontem, as sete posições únicas por rodada, grupos, duplicatas, o sexto prêmio, a centena do sétimo no Rio e na LOOK e as duplas Rio + LOOK com até dez minutos de diferença. A Federal é conferida separadamente. Após quinze minutos do horário da agenda, marca as posições ausentes; horários estimados aparecem em separado, sem tratar a grade de reserva como anúncio confirmado. O relatório também registra prêmios removidos ou alterados desde a leitura anterior, inclusive após reiniciar e na virada do dia. Uma alteração pode ser uma correção autorizada e exige conferência. Esse processo não publica nem substitui resultados. O arquivo local `guardian-resultados.json` retém trinta dias de relatórios, sem palpites ou credenciais. O diagnóstico e `GET /api/guardian/resultados` incluem hoje e ontem. A central precisa estar aberta para conferir; o início automático com o Windows permite retomar após ligar o PC.

A homologação do GitHub também executa diariamente às 06h45 de Fortaleza, além de cada PR e alteração da branch principal. Falhas da infraestrutura ou de fontes externas são registradas como falhas, sem declarar aprovação automática.

O relatório mostra o total de prêmios publicados por OCR no dia e em cada dupla. Se uma posição perde a origem OCR depois de publicada, a conferência registra a alteração.

Em **Atualização**, a Kyara consulta as versões estáveis do GitHub. **Baixar e instalar** fica disponível no Windows quando a publicação oficial inclui `Kyara-Studio-3-Windows.zip` com o executável, `SHA512.txt` e o resumo SHA-256 do ZIP registrado no GitHub. O instalador confere o ZIP e o SHA-512 do executável, mantém uma cópia da versão anterior e reabre a central com o mesmo perfil. Faça a instalação durante uma pausa da apuração.

Para uma entrega do GitHub Actions, selecione `Kyara-Studio-3.exe` e o `SHA512.txt` do mesmo ZIP. A tela confere o executável no navegador e libera **Instalar e reabrir**. A conferência antiga por SHA-256 continua disponível para entregas em formato legado.

## Testes

Em **Analisar mídias → Mapa do vídeo**, a central gera seis miniaturas de um MP4 ou WebM local. Selecione uma miniatura para ir ao trecho, salvar um quadro PNG ou enviá-lo ao laboratório de OCR. O mapa compara o fim decodificado com a duração lida pelo navegador. Quadros espaçados antes de um fim confirmado são válidos. Se a leitura confirmar apenas uma parte do vídeo, o mapa marca os pontos seguintes como **Sem quadro**.

Em **Homologação**, a central verifica as cenas de ensaio e as mídias do perfil e exporta o resultado em JSON. Sem confirmação dos tempos dos quadros, o teste de vídeo fica **Inconclusivo**. O ensaio por amostragem mantém a cena atual do OBS.

Para os testes Python em desenvolvimento, use um ambiente virtual separado com Python 3.11. O servidor de ensaio do OBS usa o pacote de desenvolvimento websockets.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r motor\requirements.txt "websockets>=14,<17"
.\.venv\Scripts\python.exe checks\look_test.py
.\.venv\Scripts\python.exe checks\rio_test.py
.\.venv\Scripts\python.exe checks\history_test.py
.\.venv\Scripts\python.exe checks\archive_look_test.py
.\.venv\Scripts\python.exe checks\reader_test.py
.\.venv\Scripts\python.exe checks\ocr_test.py
.\.venv\Scripts\python.exe checks\obs_test.py
.\.venv\Scripts\python.exe checks\midias_test.py
.\.venv\Scripts\python.exe checks\validar_midias.py
```

O verificador de mídias decodifica as ilustrações, o ícone, o quadro de referência e o som de BINGO. Para conferir também arquivos do seu perfil, acrescente a opção `--video caminho/kiara.webm` ou `--faixa caminho/espera.mp3` ao comando. A faixa também pode ser WAV. Se algum arquivo falhar, o programa informa o nome e encerra com código 1.

Os utilitários de validação da raiz usam o perfil instalado. `VALIDAR_WINDOWS_OBS.bat` confere conexão e estado da fonte. `VALIDAR_VOZ.bat` testa o modelo com silêncio. `VALIDAR_30_MINUTOS.bat` faz amostragens periódicas da central durante meia hora. Esses testes não confirmam a disponibilidade de fontes externas em sorteios futuros.

O ensaio do OCR usa quadros sintéticos dos seis layouts e verifica a captura por FFmpeg de um vídeo sem áudio. Com o ambiente do leitor e o modelo de OCR disponíveis, execute `checks/ocr_test.py --real` para repetir as leituras com PaddleOCR. O GitHub Actions fornece o executável que passou pela homologação, acompanhado de `SHA512.txt`.

### Reprise de uma extração com falha de conexão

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

A central aceita APK de até 12 MiB, com limite de 4 MiB por mídia e 16 MiB no total após a extração. Para limitar o uso de memória, cada PNG pode ter até 16 milhões de pixels. Antes de trocar o pacote, a central decodifica as ilustrações e confere a estrutura dos WAV e MP4. Se a importação falhar, confira os arquivos no pacote de origem e tente novamente.

O código está em `android/`. O APK público usa a interface nativa da Kyara Studio 3 e roda no Android 8.0 ou mais recente. O pareamento requer a versão da central do Windows que inclui a aba **Android e visual**.

Para compilar, use a plataforma Android 35, os Build Tools 35, Java e um certificado próprio de assinatura. Configure as variáveis indicadas em [android/build.sh](android/build.sh) e execute `bash android/build.sh caminho/Kyara-Studio-3.apk`. Para incluir mídias de um APK original em um build de uso privado, informe seu caminho antes do arquivo de saída. Os APKs, as mídias particulares e as chaves de assinatura ficam fora do código-fonte.
