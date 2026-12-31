# Fala para teste do leitor

O arquivo `4321.wav` contém a frase “Quatro três dois um.” sintetizada
localmente em português brasileiro. O áudio tem três segundos, um canal,
16.000 amostras por segundo e PCM de 16 bits. O teste usa a gravação pronta.

A frase e a amostra foram criadas para os testes deste projeto.
A síntese usa [eSpeak NG](https://github.com/espeak-ng/espeak-ng) 1.52.0
(GPL-3.0 ou posterior) e a conversão usa FFmpeg 7.1.5. A amostra não
contém música nem gravação de uma pessoa. Nenhum dos dois programas
é redistribuído nesta pasta.

Para gerar novamente no diretório da amostra, execute os comandos abaixo.

```sh
espeak-ng -v pt-br -s 145 -w fala.wav 'Quatro três dois um.'
ffmpeg -i fala.wav -af 'aresample=16000,adelay=150:all=1,apad=whole_len=48000' -t 3 -ar 16000 -ac 1 -c:a pcm_s16le -bitexact 4321.wav
```

SHA-256 da amostra usada na homologação

```text
68d09203008d202dc6a83a51ecf15855143d6e106f07031d32ea0b84f92f58c2
```
