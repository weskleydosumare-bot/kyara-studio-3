# Kyara Studio 3

Central local para Windows 10 e 11 de 64 bits. A Kyara acompanha transmissões do YouTube, lê tabelas de sete prêmios e atualiza o OBS Studio por WebSocket v5. O serviço e a interface se comunicam pelo endereço local do próprio computador.

## Compilar

Use [Go 1.27.5](https://go.dev/dl/) ou mais recente e abra o PowerShell na raiz do projeto.

```powershell
go test ./...
go build -trimpath -buildvcs=false -ldflags="-s -w -H windowsgui" -o Kyara-Studio-3.exe .
.\Kyara-Studio-3.exe
```

A compilação incorpora a interface e o motor. Os arquivos BAT da raiz usam o executável já compilado na mesma pasta. O executável abre a central e prepara o ambiente no perfil do Windows.

## Primeira execução

1. Instale o OBS Studio e o Instalador de Aplicativo do Windows para ter acesso a `winget`.
2. Abra o executável e acompanhe **Leitor da live**. A preparação usa internet para instalar Python 3.11 x64, FFmpeg, Deno, bibliotecas e modelos locais. Se necessário, instale FFmpeg separadamente com `winget install --id Gyan.FFmpeg --exact --source winget`.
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

O OBS recebe a saída gráfica em fontes Navegador. A fonte de texto GDI+ `Texto_Resultado` recebe o prêmio mais recente. Ao criar essa fonte, a Kyara a mantém oculta para evitar sobreposição ao placar. A central não inicia uma transmissão pública.

- A agenda consulta cinco canais. A data e o horário vêm dos títulos quando disponíveis. Horários de reserva aparecem como estimativas. Os ajustes manuais têm prioridade.
- A cena muda dez minutos antes do horário e volta à espera trinta minutos depois. A busca pelos prêmios pendentes do dia continua.
- O leitor tenta localizar uma live em ciclos de 15 segundos, sujeitos à latência do YouTube. O vídeo passa por FFmpeg, OpenCV e PaddleOCR. O faster-whisper processa blocos de três segundos.
- O leitor confere o cabeçalho e o grupo. Uma leitura visual de alta confiança basta. Leituras mais fracas dependem do áudio.
- Para Rio e LOOK, a primeira página válida pode preencher cada posição. Uma divergência com um prêmio salvo vai para revisão. As páginas são de terceiros, com disponibilidade e precisão variáveis. A Federal depende de uma imagem compatível.
- Os palpites são locais. Grupo dá BINGO no primeiro prêmio. Dezena, centena e milhar valem em qualquer posição compatível.

## Configuração e privacidade

O perfil padrão fica em `%LOCALAPPDATA%\KyaraStudio3`. Uma instalação preparada anteriormente pode reutilizar a pasta já existente. Configure o OBS pela interface ou pela variável de ambiente `OBS_WEBSOCKET_PASSWORD`. Mantenha dados pessoais, credenciais e perfis fora do repositório. Não publique o servidor local na internet.

Para leitura de outro placar, edite o arquivo `motor\config.py` do perfil ativo. Defina `MODO_PLACAR = True`, ajuste `URL_LIVE`, `PADRAO` e `RECORTE = (X, Y, largura, altura)` e reinicie o leitor. Com `RECORTE = None`, execute `venv\Scripts\python.exe selecionar_area.py` na pasta do motor. O padrão inicial aceita, por exemplo, “Placar 2 x 1”. Para a leitura normal do Rio e da LOOK, mantenha o modo de placar genérico desativado e o quadro inteiro.

## Testes

Para os testes Python em desenvolvimento, use um ambiente virtual separado com Python 3.11. O servidor de ensaio do OBS usa o pacote de desenvolvimento websockets.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r motor\requirements.txt "websockets>=14,<17"
.\.venv\Scripts\python.exe checks\look_test.py
.\.venv\Scripts\python.exe checks\rio_test.py
.\.venv\Scripts\python.exe checks\reader_test.py
.\.venv\Scripts\python.exe checks\obs_test.py
```

Os utilitários de validação da raiz usam o perfil instalado. `VALIDAR_WINDOWS_OBS.bat` confere conexão e estado da fonte. `VALIDAR_VOZ.bat` testa o modelo com silêncio. `VALIDAR_30_MINUTOS.bat` faz amostragens periódicas da central durante meia hora. Esses testes não confirmam a disponibilidade de fontes externas em sorteios futuros.
