"""Suporte a vários sites: Instagram, TikTok, X, Facebook etc."""
import json
from pathlib import Path

import pytest

import motor
import nucleo

M = motor.Motor("binario", ["yt-dlp"], None, None)


@pytest.mark.parametrize("url,site", [
    ("https://www.youtube.com/watch?v=abc", "YouTube"),
    ("https://youtu.be/abc", "YouTube"),
    ("https://music.youtube.com/watch?v=abc", "YouTube"),
    ("https://www.instagram.com/reel/Cx1/", "Instagram"),
    ("https://instagram.com/p/Cx1/?igsh=abc", "Instagram"),
    ("https://www.tiktok.com/@fulano/video/123", "TikTok"),
    ("https://vm.tiktok.com/ZMabc/", "TikTok"),
    ("https://x.com/fulano/status/123", "X"),
    ("https://twitter.com/fulano/status/123", "X"),
    ("https://www.facebook.com/watch/?v=123", "Facebook"),
    ("https://fb.watch/abc/", "Facebook"),
    ("https://www.threads.net/@fulano/post/abc", "Threads"),
    ("https://vimeo.com/123", "Vimeo"),
    ("https://www.reddit.com/r/videos/comments/abc/x/", "Reddit"),
    ("https://www.twitch.tv/videos/123", "Twitch"),
    ("https://soundcloud.com/artista/musica", "SoundCloud"),
    ("https://www.dailymotion.com/video/x8", "dailymotion.com"),
    ("http://127.0.0.1:8765/clipe.mp4", "127.0.0.1"),
])
def test_detectar_site(url, site):
    assert nucleo.detectar_site(url) == site


@pytest.mark.parametrize("texto", [
    "instagram.com/reel/abc", "www.instagram.com/p/abc", "tiktok.com/@a/video/1",
    "vm.tiktok.com/ZMabc", "x.com/a/status/1", "twitter.com/a/status/1", "fb.watch/abc",
])
def test_links_sem_https_de_outros_sites(texto):
    assert nucleo.separar_links(texto) == ["https://" + texto]


@pytest.mark.parametrize("url,tipo", [
    ("https://www.youtube.com/watch?v=abc", "video"),
    ("https://www.youtube.com/playlist?list=PL1", "playlist"),
    ("https://www.youtube.com/@canal", "perfil"),
    ("https://www.youtube.com/@canal/videos", "perfil"),
    ("https://www.youtube.com/channel/UC123", "perfil"),
    ("https://www.youtube.com/shorts/abc", "video"),
    ("https://www.tiktok.com/@fulano", "perfil"),
    ("https://www.tiktok.com/@fulano?lang=pt-BR", "perfil"),
    ("https://www.tiktok.com/@fulano/video/123", "video"),
    ("https://vm.tiktok.com/ZMabc/", "video"),
    ("https://www.instagram.com/fulano/", "perfil"),
    ("https://www.instagram.com/reel/Cx1/", "video"),
    ("https://www.instagram.com/p/Cx1/", "video"),
    ("https://www.instagram.com/stories/fulano/123/", "video"),
    ("https://x.com/fulano/status/123", "video"),
    ("https://vimeo.com/123", "video"),
])
def test_tipo_de_link(url, tipo):
    assert nucleo.tipo_de_link(url) == tipo


def test_perfil_liga_modo_playlist_com_aviso():
    op = nucleo.Opcoes(Path("dl"))
    novo, aviso = nucleo.ajustar_opcoes("https://www.tiktok.com/@fulano", op)
    assert novo.playlist and "perfil" in aviso.lower()


# ----- login (cookies) ---------------------------------------------------------------

def _cookies_args(url, op):
    a = nucleo.montar_argumentos(url, op, M)
    if "--cookies-from-browser" in a:
        return ("firefox", a[a.index("--cookies-from-browser") + 1])
    if "--cookies" in a:
        return ("arquivo", a[a.index("--cookies") + 1])
    return None


def test_login_do_firefox_so_nos_sites_que_exigem(tmp_path):
    op = nucleo.Opcoes(tmp_path, login="firefox")
    assert _cookies_args("https://www.instagram.com/reel/a/", op) == ("firefox", "firefox")
    assert _cookies_args("https://x.com/a/status/1", op) == ("firefox", "firefox")
    # YouTube e TikTok funcionam sem login; mandar cookies ali só atrapalha
    assert _cookies_args("https://youtu.be/a", op) is None
    assert _cookies_args("https://www.tiktok.com/@a/video/1", op) is None


def test_login_por_arquivo(tmp_path):
    arq = tmp_path / "cookies.txt"
    arq.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    op = nucleo.Opcoes(tmp_path, login="arquivo", cookies=arq)
    assert _cookies_args("https://www.instagram.com/p/a/", op) == ("arquivo", str(arq))


def test_login_por_arquivo_que_sumiu_nao_quebra(tmp_path):
    op = nucleo.Opcoes(tmp_path, login="arquivo", cookies=tmp_path / "nao-existe.txt")
    assert _cookies_args("https://www.instagram.com/p/a/", op) is None


def test_sem_login(tmp_path):
    assert _cookies_args("https://www.instagram.com/p/a/", nucleo.Opcoes(tmp_path)) is None


def test_validar_cookies_txt(tmp_path):
    bom = tmp_path / "bom.txt"
    bom.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tx\n",
                   encoding="utf-8")
    ruim = tmp_path / "ruim.txt"
    ruim.write_text("isso não é um arquivo de cookies", encoding="utf-8")
    assert nucleo.validar_cookies(bom) is None
    assert nucleo.validar_cookies(ruim)
    assert nucleo.validar_cookies(tmp_path / "nao-existe.txt")


# ----- nomes de arquivo ----------------------------------------------------------------

def test_titulo_longo_e_cortado_no_nome_do_arquivo(tmp_path):
    # Legendas do TikTok/Instagram viram o "título" e passavam do limite do Windows.
    # Pasta curta e fixa: com pastas fundas o limite encolhe de propósito (outro teste).
    a = nucleo.montar_argumentos("https://www.tiktok.com/@a/video/1",
                                 nucleo.Opcoes(Path("C:\\V")), M)
    modelo = a[a.index("-o") + 1]
    assert "%(title).100B" in modelo and f"[%(id).{nucleo.BYTES_ID}B]" in modelo


# ----- erros dos outros sites -------------------------------------------------------------

@pytest.mark.parametrize("msg,esperado", [
    ("[Instagram] Cx1: Requested content is not available, rate-limit reached or login "
     "required. Use --cookies", "login"),
    ("[Instagram] Cx1: The extractor is attempting impersonation, but no impersonate target "
     "is available", "componente"),
    ("could not find firefox cookies database in C:\\Users\\x", "Firefox"),
    ("[Instagram] Cx1: There is no video in this post", "só fotos"),
    ("[TikTok] 123: Your IP address is blocked from accessing this post", "bloqueou"),
    ("[youtube] a: Unable to download webpage: HTTP Error 429: Too Many Requests", "429"),
])
def test_erros_de_outros_sites(msg, esperado):
    assert esperado.lower() in nucleo.erro_amigavel(msg).lower()


def test_config_de_login_validada(tmp_path):
    padrao = {"login": "nenhum"}
    arq = tmp_path / "config.json"
    arq.write_text(json.dumps({"login": "chrome"}), encoding="utf-8")
    assert nucleo.carregar_config(arq, padrao)["login"] == "nenhum"
    arq.write_text(json.dumps({"login": "firefox"}), encoding="utf-8")
    assert nucleo.carregar_config(arq, padrao)["login"] == "firefox"


def test_motor_python_inclui_imitacao_de_navegador():
    texto = (Path(__file__).parent.parent / "requirements-motor.txt").read_text(encoding="utf-8")
    assert "curl-cffi" in texto
