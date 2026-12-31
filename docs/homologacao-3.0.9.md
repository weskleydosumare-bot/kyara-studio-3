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

Antes da distribuição, execute a homologação nativa de Windows x64 com instalação, reabertura, encerramento da árvore de processos, OBS Portátil, Toxiproxy, voz, PaddleOCR e mídias do operador. Repita o fluxo Android com o servidor de teste e um emulador ou aparelho. A compilação cruzada e os testes Java do contrato do Render cobrem apenas parte dessas integrações.
