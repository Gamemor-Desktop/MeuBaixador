# MeuBaixador

[![CI](https://github.com/Gamemor-Desktop/MeuBaixador/actions/workflows/ci.yml/badge.svg)](https://github.com/Gamemor-Desktop/MeuBaixador/actions/workflows/ci.yml)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)

Baixa vídeos (MP4) e músicas (MP3) do **YouTube, Instagram, TikTok, X, Facebook, Vimeo, Reddit** e centenas de outros sites, para assistir e ouvir sem internet, com fila de downloads e playlists. Funciona só no Windows.

**[⬇ Baixar o MeuBaixador.exe](https://github.com/Gamemor-Desktop/MeuBaixador/releases/latest)** (não precisa instalar o Python).

> **Use com responsabilidade.** Baixe só conteúdo seu, com licença livre (Creative Commons, domínio público) ou para uso pessoal onde a lei do seu país permitir. Os termos de uso do YouTube, do Instagram, do TikTok e de outros sites restringem downloads fora dos apps oficiais, e redistribuir conteúdo de terceiros sem autorização pode violar direitos autorais. Este projeto não tem ligação com nenhum desses sites.

## Instalação

### Opção 1: `.exe` (mais fácil)

1. Baixe o `MeuBaixador.exe` na página de [Releases](https://github.com/Gamemor-Desktop/MeuBaixador/releases/latest) e coloque numa pasta sua (ex.: `Documentos\MeuBaixador`).
2. Abra. Na primeira vez, ele baixa o **motor** (cerca de 160 MB, uma vez só) para a pasta `motor`, ao lado do `.exe`.

### Opção 2: pelo Python

1. Instale o **Python 3** pelo python.org. Na primeira tela do instalador, marque **"Add python.exe to PATH"**.
2. Baixe o código (botão **Code → Download ZIP**) e extraia.
3. Dê dois cliques em **`abrir.bat`**. Na primeira vez ele cria um ambiente isolado (`.venv`), instala tudo e abre o app.

## Uso

1. **Escolha as opções** no painel da direita: **Vídeo** (MP4) ou **Áudio** (MP3), qualidade e extras.
2. **Cole o link** no campo do topo (`Ctrl+V` e `Enter`), clique em **Colar**, ou **arraste** o link do navegador para a lista.
3. O download começa sozinho. Os arquivos vão para `Vídeos\MeuBaixador`, e os MP3 ficam na subpasta `Audio`.

A coluna **SITE** da fila mostra de onde vem cada link. Links de **perfil ou canal inteiro** (`tiktok.com/@fulano`, `instagram.com/fulano`, `youtube.com/@canal`) baixam todos os vídeos numa subpasta, e o app pergunta antes, porque pode ser muita coisa.

### Login (Instagram, X, Facebook, Threads)

Esses sites exigem estar logado para a maioria dos vídeos. Em **Configurações → Login nos sites**, escolha:

- **Login do Firefox:** entre no site pelo **Firefox**, uma vez, e pronto. **Chrome e Edge não servem**: desde 2024 eles protegem o login contra outros programas, e nenhum app consegue lê-lo.
- **Arquivo cookies.txt:** exporte os cookies do site com uma extensão como "Get cookies.txt LOCALLY" e clique em **Importar cookies.txt…**. O app guarda uma cópia, e você pode apagar o original. Quando o login expirar, é só exportar de novo.

O login só é usado nesses quatro sites. No YouTube e no TikTok ele não é necessário, e no YouTube costuma até atrapalhar.

### Fila

- Cada link guarda as opções que estavam marcadas quando foi adicionado. Dá para pôr um vídeo em 1080p e o próximo só em MP3.
- **Clique** num item para ver onde foi salvo ou o motivo do erro, na barra de baixo.
- **Dois cliques** abrem a pasta com o arquivo selecionado.
- **Botão direito:** abrir local, copiar link, tentar de novo e remover. A tecla `Delete` também remove.
- **Cancelar** para o download atual. **Baixar fila** continua de onde parou, porque o pedaço já baixado é aproveitado. Se você **remover** um item que não terminou, os arquivos incompletos (`.part`) dele são apagados.
- Um link de **playlist pura** (`youtube.com/playlist?list=…`) sempre baixa a playlist inteira, mesmo com a chave desligada.

### Opções

| Opção | O que faz |
|---|---|
| Qualidade máxima | Limite de resolução. **Melhor** pega o máximo disponível (até 4K). |
| Máx. compatibilidade (H.264) | Prefere o formato que toca em qualquer player, TV ou celular. **Desmarque para 4K**, porque o YouTube só oferece 4K em VP9/AV1. |
| Embutir legendas | Coloca legendas em português e inglês dentro do MP4, quando o vídeo tiver. |
| Baixar a playlist inteira | Baixa tudo numa subpasta com o nome da playlist, com os vídeos numerados. |
| Qualidade do MP3 | 128 a 320 kbps (em **Configurações**). |

### Configurações

O botão **⚙ Configurações** abre:

- Começar a baixar ao adicionar um link e abrir a pasta quando a fila terminar.
- Qualidade do MP3.
- **Login nos sites:** Firefox, arquivo cookies.txt ou nenhum; e **Apagar login salvo**.
- **Motor de download:** versão, **Atualizar agora** e atualização automática diária.
- **Sobre:** versão do app, aviso quando sair uma versão nova, link para reportar problemas e o registro de erros.

O botão **?** mostra de novo a tela de boas-vindas.

## O motor

O MeuBaixador é a interface. Quem faz o trabalho pesado são três programas de código aberto:

| Componente | Para quê | De onde vem |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Faz o download | `yt-dlp.exe` oficial, do GitHub do projeto |
| [Deno](https://deno.com) | O YouTube exige um interpretador de JavaScript | `deno.exe` oficial, do GitHub do projeto |
| [ffmpeg](https://ffmpeg.org) | Junta áudio e vídeo e converte para MP3 | Build do [yt-dlp/FFmpeg-Builds](https://github.com/yt-dlp/FFmpeg-Builds) |

O **`.exe` não traz o motor dentro**: ele baixa os executáveis oficiais na primeira vez que abre. Assim o `.exe` fica pequeno, e o **yt-dlp se atualiza sozinho** (uma vez por dia, se a opção estiver ligada). Quando o YouTube muda e os downloads quebram, normalmente a correção chega sem você precisar baixar uma versão nova do app.

Pelo `abrir.bat`, o motor vem dos pacotes Python em `requirements-motor.txt`.

## Privacidade

O app roda todo no seu computador. Ele não tem conta, não coleta dados e não envia nada a nenhum servidor do projeto. As únicas conexões são:

- Os sites dos vídeos que **você** pede para baixar.
- O **GitHub**, para baixar e atualizar o motor e para ver se existe versão nova do app (uma vez por dia).

**Seu login nos sites** (o do Firefox ou o `cookies.txt` importado) é usado só pelo motor, só nos sites que exigem login, e nunca sai do seu computador nem aparece no registro de erros. O `cookies.txt` importado fica guardado ao lado do programa até você clicar em **Apagar login salvo**. Ele dá acesso à sua conta, então não o compartilhe.

As configurações ficam em `config.json` e os erros em `meubaixador.log`, os dois ao lado do programa (modo portátil). Se a pasta do programa não aceitar gravação, como `C:\Program Files`, eles e o motor vão para `%LOCALAPPDATA%\MeuBaixador`.

## Problemas comuns

- **Um download que funcionava parou de funcionar:** o site mudou alguma coisa. Vá em **Configurações → Atualizar agora**.
- **"O YouTube pediu verificação anti-robô":** acontece depois de muitos downloads seguidos. Espere um pouco e tente de novo.
- **"Este conteúdo exige login" (Instagram, X, Facebook):** configure o login (veja **Login** acima).
- **"Seu login expirou":** entre de novo no site pelo Firefox, ou exporte e importe um `cookies.txt` novo.
- **"Esse post não tem vídeo":** é um post só de fotos.
- **"Vídeo com restrição de idade" ou "privado" no YouTube:** o app não usa login no YouTube, então esses vídeos não baixam.
- **O 4K saiu em 1080p:** desmarque **Máx. compatibilidade (H.264)**.
- **O vídeo não toca na TV ou no celular:** deixe **Máx. compatibilidade (H.264)** marcado.
- **"O MeuBaixador já está aberto":** só uma janela do app funciona por vez. Procure a janela na barra de tarefas.
- **O preparo do motor falhou:** confira a internet e clique em **Tentar de novo**. Se a sua rede bloqueia o GitHub, use a opção do Python.
- **Antivírus ou SmartScreen avisam sobre o `.exe`:** é comum em programas novos feitos com PyInstaller, e mais ainda nos que baixam arquivos. Confira o arquivo `.sha256` do release ou rode pelo `abrir.bat`, onde você vê todo o código.

## Para quem quer mexer no código

- `meubaixador.py` é a interface e `boas_vindas.py` a tela de boas-vindas e preparo do motor.
- `nucleo.py` monta a linha de comando do yt-dlp e lê o progresso. Também funciona sozinho:
  `python nucleo.py URL --audio --pasta D:\Musicas`
- `motor.py` localiza, baixa e atualiza o yt-dlp, o Deno e o ffmpeg. `tema.py` guarda cores, fontes e o ícone.
- Testes: `pip install -r requirements-dev.txt` e depois `python -m pytest`. Os testes de integração baixam de um servidor local e não usam a internet.
- Gerar o `.exe`: `build.bat`. Publicar uma versão: suba o número em `nucleo.VERSAO`, faça o commit e crie a tag (`git tag v1.0.1 && git push --tags`). O GitHub Actions testa, gera o `.exe` e publica o release.

## Licença

[MIT](LICENSE). Os componentes do motor têm licenças próprias: veja [TERCEIROS.md](TERCEIROS.md).

## Contribuindo

Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Bugs e sugestões vão em [Issues](https://github.com/Gamemor-Desktop/MeuBaixador/issues).
