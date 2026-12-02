# Componentes de terceiros

## Dentro do `MeuBaixadorYT.exe`

| Componente | Licença |
|---|---|
| [Python](https://www.python.org) | PSF License |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | MIT |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) / tkdnd | MIT / BSD |
| [Pillow](https://python-pillow.org) | MIT-CMU (HPND) |
| Tcl/Tk | BSD-style |

## Baixados pelo app na primeira execução (pasta `motor/`)

Estes programas **não são distribuídos** junto com o MeuBaixadorYT. O app baixa os executáveis oficiais direto dos repositórios de cada projeto:

| Componente | Licença | Origem |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense | `github.com/yt-dlp/yt-dlp/releases` |
| [Deno](https://github.com/denoland/deno) | MIT | `github.com/denoland/deno/releases` |
| [FFmpeg](https://ffmpeg.org) | GPL v3 (build "gpl-shared") | `github.com/yt-dlp/FFmpeg-Builds/releases` |

O código-fonte do FFmpeg está em <https://ffmpeg.org/download.html>, e os scripts que geram esses builds estão em <https://github.com/yt-dlp/FFmpeg-Builds>.

## Pela opção do Python (`requirements-motor.txt`)

| Pacote | Licença |
|---|---|
| yt-dlp (+ yt-dlp-ejs) | Unlicense |
| deno (PyPI) | MIT |
| imageio-ffmpeg | BSD-2 (o binário do FFmpeg que ele traz segue a licença do FFmpeg) |
