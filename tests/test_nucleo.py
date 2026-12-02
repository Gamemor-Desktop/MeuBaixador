from pathlib import Path

import pytest

import motor
import nucleo

MOTOR_FALSO = motor.Motor("binario", ["yt-dlp"], "/x/ffmpeg", "/x/deno")


# ----- links ---------------------------------------------------------------

def test_separa_varios_links_e_ignora_lixo():
    texto = "olha esse https://youtu.be/abc e esse\n<https://www.youtube.com/watch?v=x>, valeu"
    assert nucleo.separar_links(texto) == ["https://youtu.be/abc",
                                           "https://www.youtube.com/watch?v=x"]


def test_completa_link_sem_https_e_remove_repetidos():
    assert nucleo.separar_links("youtu.be/abc youtu.be/abc") == ["https://youtu.be/abc"]


def test_texto_sem_link():
    assert nucleo.separar_links("só texto, nada de link") == []
    assert nucleo.separar_links(None) == []


# ----- opções --------------------------------------------------------------

def test_audio_vai_para_subpasta_e_descricao():
    op = nucleo.Opcoes(Path("dl"), audio=True, kbps="320", playlist=True)
    assert op.pasta_final == Path("dl") / "Audio"
    assert op.descricao == "MP3 320k • Playlist"
    assert nucleo.Opcoes(Path("dl"), qualidade="Melhor").descricao == "MP4 máx."
    assert nucleo.Opcoes(Path("dl"), qualidade="720").pasta_final == Path("dl")


def test_argumentos_video():
    op = nucleo.Opcoes(Path("dl"), qualidade="720", compativel=True, legendas=True)
    a = nucleo.montar_argumentos("https://youtu.be/abc", op, MOTOR_FALSO)
    assert a[0] == "yt-dlp"
    assert a[-2:] == ["--", "https://youtu.be/abc"]      # "--": link nunca vira opção
    assert a[a.index("-S") + 1] == "vcodec:h264,res:720,ext:mp4:m4a"
    assert "--embed-subs" in a and "--no-playlist" in a
    assert a[a.index("--js-runtimes") + 1] == "deno:/x/deno"
    assert a[a.index("--ffmpeg-location") + 1] == "/x/ffmpeg"
    assert "--ignore-config" in a


def test_argumentos_audio_e_playlist():
    op = nucleo.Opcoes(Path("dl"), audio=True, kbps="128", playlist=True, legendas=True)
    a = nucleo.montar_argumentos("u", op, MOTOR_FALSO)
    assert a[a.index("--audio-format") + 1] == "mp3"
    assert a[a.index("--audio-quality") + 1] == "128K"
    assert "--embed-subs" not in a                   # legenda não se aplica a MP3
    assert "--yes-playlist" in a and "--ignore-errors" in a
    assert a[a.index("-P") + 1] == f"home:{Path('dl') / 'Audio'}"


def test_melhor_qualidade_sem_limite():
    op = nucleo.Opcoes(Path("dl"), qualidade="Melhor", compativel=False)
    a = nucleo.montar_argumentos("u", op, MOTOR_FALSO)
    assert a[a.index("-S") + 1] == "res,ext:mp4:m4a"


def test_motor_sem_ffmpeg_e_deno():
    m = motor.Motor("python", ["py", "-m", "yt_dlp"], None, None)
    a = nucleo.montar_argumentos("u", nucleo.Opcoes(Path("dl")), m)
    assert a[:3] == ["py", "-m", "yt_dlp"]
    assert "--ffmpeg-location" not in a and "--js-runtimes" not in a


# ----- saída do yt-dlp ---------------------------------------------------------

@pytest.mark.parametrize("linha,tipo", [
    ('@@P {"status": "downloading", "downloaded_bytes": 10}', "progresso"),
    ('@@Q {"status": "started", "postprocessor": "Merger"}', "etapa"),
    ('@@I {"title": "Vídeo", "id": "x"}', "info"),
    ('@@F "C:\\\\v\\\\a.mp4"\n', "arquivo"),
    ("ERROR: [youtube] x: Video unavailable", "erro"),
    ("WARNING: algo", "aviso"),
    ("[download] qualquer coisa", "texto"),
    ("@@P {quebrado", "texto"),
])
def test_interpretar_linha(linha, tipo):
    assert nucleo.interpretar_linha(linha)[0] == tipo


def test_interpretar_dados():
    assert nucleo.interpretar_linha('@@F "C:\\\\v\\\\a.mp4"')[1] == "C:\\v\\a.mp4"
    assert nucleo.interpretar_linha('@@I {"title": "Olá"}')[1] == {"title": "Olá"}


@pytest.mark.parametrize("msg,esperado", [
    ("[youtube] abc: Private video. Sign in if you've been granted access", "Vídeo privado."),
    ("[generic] x: Unable to download webpage: HTTP Error 404: Not Found", "Link não encontrado"),
    ("[youtube] abc123: Algo estranho (caused by Coisa)", "Algo estranho"),
    ("", "Erro desconhecido."),
])
def test_erro_amigavel(msg, esperado):
    assert nucleo.erro_amigavel(msg).startswith(esperado)


def test_formatos_de_numero():
    assert nucleo.fmt_bytes(None) == "?"
    assert nucleo.fmt_bytes(1536) == "1.5 KB"
    assert nucleo.fmt_tempo(65) == "1:05"
    assert nucleo.fmt_tempo(3725) == "1:02:05"
    assert nucleo.fmt_tempo(None) == "?"
