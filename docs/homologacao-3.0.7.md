# Kyara Studio 3.0.7 · Homologação local

Revisão de desenvolvimento integrada à base `b6c9cc0` da versão 3.0.6. Os ensaios usaram Linux, Chromium, perfis descartáveis e o modo manual da central. As posições exibidas nas capturas são exemplos. A transmissão e o perfil do operador ficaram fora do ensaio.

## Ocorrências reproduzidas e corrigidas

| Situação | Efeito observado antes da correção | Verificação da correção |
|---|---|---|
| Trocar a rodada, o prêmio ou o dia durante uma correção | Número e autorização passavam para outra posição. | O formulário limpa ambos e exige nova seleção quando a rodada sai da agenda. |
| Confirmar ou descartar em uma janela desatualizada | O pedido identificava só a posição. Outra proposta podia ser afetada. | A central compara os números publicados e propostos com os exibidos. Havendo divergência, responde HTTP 409 e preserva os dados atuais. |
| Falha de escrita em `estudio.json.tmp` | Alterações podiam aparecer na central apesar da falha de gravação. | Dez simulações verificaram o estado anterior e a nova tentativa. No Chromium, o valor 0044 sobreviveu à reabertura e à falha. Na repetição, 0088 foi persistido. |
| Recuperar resultados históricos da LOOK durante uma captura | O motor não recebia o identificador da prévia e a central aceitava o lote durante a captura. | O motor recebe o estado atual. A central rejeita o lote durante a prévia e aceita as sete posições após o término. |
| Abrir mídia inválida | A prévia mantinha uma URL temporária ativa. O navegador aceitava um cabeçalho de WAV sem amostras. | O painel libera a seleção e a URL em caso de erro. O teste usa PNG inválido e os primeiros 44 bytes do alerta. |

A revisão também conserva as correções da rodada anterior. A voz atrasada precisa corresponder à soma do quadro atual. Uma retirada no Render impede o retorno de uma cópia antiga. A reimportação do APK repara mídia ausente ou danificada. Alterações de OBS em edição permanecem ao trocar de seção.

## Evidências e reprodução

- Na raiz do ambiente preparado, execute `python3 checks/homologar_cloud.py`. Cada execução grava os logs em `build/homologacao-*/`. As rotas `/`, `/tv` e `/api/state` responderam HTTP 200.
- Consulte [testes das ações](../result_actions_test.go) e [cenários do Chromium](../checks/ui.cjs). A simulação de mudança de dia usa respostas controladas. No ensaio adicional de duas janelas, uma manteve uma leitura antiga e ambas enviaram ações à central real. A primeira gravação prevaleceu.
- O painel de resultados foi verificado em 320, 390, 768, 901, 1024 e 1440 px. O TXT filtrado conservou zeros iniciais e excluiu propostas pendentes.
- FFmpeg decodificou 25 ilustrações, o recorte de reprise de 640 × 360 e o alerta estéreo PCM de 1,6 s, 48 kHz, 16 bits. O pico do alerta foi de −2,9 dBFS. O SHA-256 verificado identifica o recorte versionado. O quadro original e o vídeo privado de espera não fazem parte do repositório. O Chromium usou WebM sintético sem áudio.
- Também passaram `go test -race -count=1 ./...`, `go vet ./...` e o teste Java `RenderFeedTest`. A compilação cruzada gerou o executável gráfico e o binário dos testes para Windows x64.

## Antes de distribuir

1. Validar a instalação e a reabertura em Windows 10 ou 11 x64. Executar o fluxo Windows do projeto com OBS Portátil, Toxiproxy, reconhecimento de voz e PaddleOCR real. Usar uma cópia das mídias do operador para conferir reprodução e sincronismo.
2. Rodar o cliente Android em dispositivo ou emulador contra o servidor descartável e validar o feed de homologação do Render. O teste Java cobre o contrato de dados.
3. Repetir o ensaio de duas janelas após a instalação e conferir o TXT exportado. Se houver dados reais no computador, usar um perfil de ensaio separado.

O ZIP local contém o EXE e seu SHA-512 para ensaio. A publicação do instalador e do atualizador pelo GitHub permanece pendente.
