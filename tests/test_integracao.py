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
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    _PASTAS[url] = pasta
    yield url
    httpd.shutdown()


_PASTAS = {}


def servidor_pasta(url):
    return _PASTAS[url]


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


def test_cancelar_no_meio_e_limpar_parciais(servidor, tmp_path, monkeypatch):
    # vídeo maior + velocidade limitada, para dar tempo de cancelar no meio
    pasta_site = Path(servidor_pasta(servidor))
    subprocess.run([m.ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=640x360:rate=25", "-t", "6", "-c:v", "libx264",
                    "-b:v", "1M", str(pasta_site / "grande.mp4")], check=True)
    original = nucleo.montar_argumentos
    monkeypatch.setattr(nucleo, "montar_argumentos",
                        lambda u, o, mm: original(u, o, mm)[:-2] + ["--limit-rate", "60K", "--", u])
    exe = nucleo.Execucao(f"{servidor}/grande.mp4", nucleo.Opcoes(tmp_path), m)
    threading.Timer(2.5, exe.cancelar).start()
    r = exe.rodar()
    assert r.cancelado and not r.arquivos
    assert any(p.name.endswith(".part") for p in tmp_path.iterdir())
    assert nucleo.limpar_parciais(tmp_path, r.ids)
    assert list(tmp_path.iterdir()) == []
