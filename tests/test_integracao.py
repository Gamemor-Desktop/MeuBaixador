"""Download de verdade, sem internet: um servidor HTTP local serve um vídeo gerado
pelo ffmpeg. Roda com o motor Python (requirements-motor.txt)."""
import functools
import http.server
import subprocess
import threading
from pathlib import Path

import pytest

import motor
import nucleo

m = motor.localizar()
pytestmark = pytest.mark.skipif(m is None or not m.ffmpeg,
                                reason="motor (yt-dlp + ffmpeg) não instalado")


@pytest.fixture(scope="module")
def servidor(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("site")
    subprocess.run([m.ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=320x240:rate=25", "-f", "lavfi",
                    "-i", "sine=frequency=440", "-t", "2", "-c:v", "libx264",
                    "-c:a", "aac", "-shortest", str(pasta / "clipe.mp4")], check=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(pasta))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def _rodar(url, op):
    eventos = []
    r = nucleo.Execucao(url, op, m, lambda t, d: eventos.append(t)).rodar()
    return r, eventos


def test_baixa_video(servidor, tmp_path):
    r, eventos = _rodar(f"{servidor}/clipe.mp4", nucleo.Opcoes(tmp_path))
    assert r.codigo == 0 and not r.erros
    assert len(r.arquivos) == 1 and Path(r.arquivos[0]).suffix == ".mp4"
    assert Path(r.arquivos[0]).exists()
    assert "info" in eventos and "progresso" in eventos and "arquivo" in eventos


def test_baixa_audio_em_subpasta(servidor, tmp_path):
    r, _ = _rodar(f"{servidor}/clipe.mp4", nucleo.Opcoes(tmp_path, audio=True))
    arquivo = Path(r.arquivos[0])
    assert arquivo.suffix == ".mp3" and arquivo.parent == tmp_path / "Audio"


def test_link_inexistente_vira_erro_amigavel(servidor, tmp_path):
    r, _ = _rodar(f"{servidor}/nao-existe.mp4", nucleo.Opcoes(tmp_path))
    assert r.codigo != 0 and not r.arquivos
    assert nucleo.erro_amigavel(r.erros[-1]) == "Link não encontrado (erro 404)."
