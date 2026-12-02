"""Regressão da bateria de testes do suporte a vários sites."""
import functools
import http.server
import re
import subprocess
import threading
from pathlib import Path

import pytest

import motor
import nucleo

M = motor.Motor("binario", ["yt-dlp"], None, None)


# ----- A: links de "espelho" que o Discord e o Telegram mostram -------------------------
# Antes: o yt-dlp não reconhece fxtwitter/vxtwitter/ddinstagram etc. e o download falhava.

@pytest.mark.parametrize("colado,esperado", [
    ("https://fxtwitter.com/fulano/status/123", "https://x.com/fulano/status/123"),
    ("https://vxtwitter.com/fulano/status/123", "https://x.com/fulano/status/123"),
    ("https://fixupx.com/fulano/status/123", "https://x.com/fulano/status/123"),
    ("https://fixvx.com/fulano/status/123", "https://x.com/fulano/status/123"),
    ("https://d.fxtwitter.com/fulano/status/123", "https://x.com/fulano/status/123"),
    ("https://nitter.net/fulano/status/123", "https://x.com/fulano/status/123"),
    ("https://www.ddinstagram.com/reel/Cx1/", "https://www.instagram.com/reel/Cx1/"),
    ("https://kkinstagram.com/p/Cx1/", "https://www.instagram.com/p/Cx1/"),
    ("https://vxtiktok.com/@a/video/1", "https://www.tiktok.com/@a/video/1"),
    ("https://tnktok.com/@a/video/1", "https://www.tiktok.com/@a/video/1"),
    ("https://rxddit.com/r/videos/comments/abc/", "https://www.reddit.com/r/videos/comments/abc/"),
    ("https://vxreddit.com/r/videos/comments/abc/", "https://www.reddit.com/r/videos/comments/abc/"),
    ("https://x.com/fulano/status/123", "https://x.com/fulano/status/123"),     # sem mudança
    ("https://box.com/s/abc", "https://box.com/s/abc"),                         # não é espelho
])
def test_links_de_espelho_viram_o_original(colado, esperado):
    assert nucleo.separar_links(colado) == [esperado]


# ----- B: id longo no nome do arquivo ---------------------------------------------------
# Antes: o título era cortado mas o [id] não; em links diretos e sites "genéricos" o id é o
# próprio nome do arquivo, e o download falhava com "File name too long".

def test_id_tambem_e_cortado_no_modelo(tmp_path):
    a = nucleo.montar_argumentos("u", nucleo.Opcoes(tmp_path), M)
    modelo = a[a.index("-o") + 1]
    assert re.search(r"\[%\(id\)\.\d+B\]", modelo)


def test_cortar_bytes_nao_quebra_caractere():
    assert nucleo.cortar_bytes("ação😀", 2) == "a"         # "ç" tem 2 bytes: não cabe inteiro
    assert nucleo.cortar_bytes("ação😀", 3) == "aç"
    assert nucleo.cortar_bytes("ação😀", 4) == "aç"         # "ã" também tem 2
    assert nucleo.cortar_bytes("😀", 3) == ""               # emoji tem 4
    assert nucleo.cortar_bytes("abc", 40) == "abc"


def test_limpar_parciais_acha_id_cortado(tmp_path):
    id_longo = "Legenda enorme " + "palavra " * 20
    cortado = nucleo.cortar_bytes(id_longo, nucleo.BYTES_ID)
    (tmp_path / f"Legenda [{cortado}].mp4.part").write_bytes(b"x")
    (tmp_path / "Outro [zzz].mp4.part").write_bytes(b"x")
    apagados = nucleo.limpar_parciais(tmp_path, {id_longo})
    assert [p.name for p in apagados] == [f"Legenda [{cortado}].mp4.part"]


# ----- C: caminho longo demais no Windows (limite de 260 caracteres) ----------------------
# Antes: pasta funda + subpasta da playlist + título de 100 bytes passava de 260.

def _limites(a):
    modelo = a[a.index("-o") + 1]
    return [int(n) for n in re.findall(r"\.(\d+)B", modelo)]


@pytest.mark.parametrize("pasta", [
    "C:\\Users\\Ana\\Videos\\MeuBaixador",
    "C:\\Users\\Maria Aparecida dos Santos\\OneDrive - Empresa Exemplo Ltda\\Documentos"
    "\\Projetos\\2026\\Clientes\\Material de referência\\Vídeos baixados",
])
@pytest.mark.parametrize("playlist", [False, True])
def test_caminho_completo_cabe_no_limite_do_windows(pasta, playlist):
    op = nucleo.Opcoes(Path(pasta), playlist=playlist, audio=True)
    a = nucleo.montar_argumentos("u", op, M)
    pior = len(str(op.pasta_final)) + 1 + sum(_limites(a)) + nucleo.FOLGA_NOME
    assert pior <= 255
    assert all(n >= 20 for n in _limites(a))      # sempre sobra um nome legível


def test_pasta_curta_mantem_titulo_de_100_bytes(tmp_path):
    a = nucleo.montar_argumentos("u", nucleo.Opcoes(Path("C:\\V")), M)
    assert _limites(a)[0] == 100


# ----- D: mensagens de erro reais do yt-dlp que estavam sem tradução --------------------

@pytest.mark.parametrize("msg,esperado", [
    ("'C:\\x\\cookies.txt' does not look like a Netscape format cookies file", "cookies.txt"),
    ("unable to open for writing: [Errno 36] File name too long: 'x.mp4.part'", "pasta mais curta"),
    ("unable to open for writing: [WinError 206] The filename or extension is too long",
     "pasta mais curta"),
])
def test_mensagens_reais(msg, esperado):
    assert esperado in nucleo.erro_amigavel(msg)


# ----- F: abas do perfil do Instagram -----------------------------------------------------
# Antes: instagram.com/fulano/reels/ não era visto como perfil e baixava tudo sem perguntar.

@pytest.mark.parametrize("url", [
    "https://www.instagram.com/fulano/reels/",
    "https://www.instagram.com/fulano/tagged/",
    "https://www.instagram.com/fulano/?hl=pt-br",
    "https://www.youtube.com/@canal/shorts",
    "https://www.tiktok.com/@fulano/",
])
def test_abas_de_perfil(url):
    assert nucleo.tipo_de_link(url) == "perfil"


@pytest.mark.parametrize("url", [
    "https://www.instagram.com/reels/Cx1/",
    "https://www.instagram.com/fulano/p/Cx1/",
    "https://www.instagram.com/fulano/reel/Cx1/",
    "https://www.instagram.com/stories/fulano/123/",
])
def test_nao_confunde_post_com_perfil(url):
    assert nucleo.tipo_de_link(url) == "video"


# ----- B na prática: download real com título e id enormes --------------------------------

m_real = motor.localizar()


@pytest.mark.skipif(m_real is None or not m_real.ffmpeg, reason="motor não instalado")
def test_download_real_com_nome_enorme(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    nome = "Legenda com acentos çãõéí e emoji 😀🎉 " + "palavra " * 14 + "#fyp"
    subprocess.run([m_real.ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=160x120:rate=10", "-t", "1", "-c:v", "libx264",
                    str(site / f"{nome}.mp4")], check=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        from urllib.parse import quote
        url = f"http://127.0.0.1:{httpd.server_address[1]}/{quote(nome + '.mp4')}"
        r = nucleo.Execucao(url, nucleo.Opcoes(tmp_path / "saida"), m_real).rodar()
    finally:
        httpd.shutdown()
    assert r.codigo == 0 and r.arquivos, r.erros
    arquivo = Path(r.arquivos[0])
    assert arquivo.exists() and len(arquivo.name.encode()) <= 200
    assert "😀" in arquivo.name                    # corta sem estragar emoji/acentos
