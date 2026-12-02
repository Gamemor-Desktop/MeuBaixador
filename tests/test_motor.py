import io
import threading
import zipfile
from pathlib import Path

import pytest

import motor


def _zip(caminho: Path, arquivos: dict):
    with zipfile.ZipFile(caminho, "w") as z:
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)


def test_extrai_pasta_bin_do_ffmpeg_sem_ffplay(tmp_path):
    z = tmp_path / "ff.zip"
    _zip(z, {"ffmpeg-x/bin/ffmpeg.exe": b"a", "ffmpeg-x/bin/ffprobe.exe": b"b",
             "ffmpeg-x/bin/ffplay.exe": b"c", "ffmpeg-x/bin/avcodec-63.dll": b"d",
             "ffmpeg-x/doc/leia.txt": b"e"})
    destino = tmp_path / "motor"
    destino.mkdir()
    motor._extrair(z, "bin", destino)
    assert sorted(p.name for p in destino.iterdir()) == ["avcodec-63.dll", "ffmpeg.exe",
                                                         "ffprobe.exe"]


def test_extrai_membro_por_nome(tmp_path):
    z = tmp_path / "deno.zip"
    _zip(z, {"deno.exe": b"deno"})
    motor._extrair(z, ["deno.exe"], tmp_path)
    assert (tmp_path / "deno.exe").read_bytes() == b"deno"


def test_pacote_sem_o_arquivo_esperado(tmp_path):
    z = tmp_path / "ruim.zip"
    _zip(z, {"outro/bin/x.dll": b"1"})
    with pytest.raises(RuntimeError):
        motor._extrair(z, "bin", tmp_path)


class _Resposta(io.BytesIO):
    headers = {"Content-Length": "600000"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_baixar_arquivo_com_progresso_e_cancelamento(tmp_path, monkeypatch):
    monkeypatch.setattr(motor.urllib.request, "urlopen",
                        lambda req, timeout: _Resposta(b"x" * 600000))
    marcas = []
    motor._baixar_arquivo("http://x/a", tmp_path / "a", lambda f, t: marcas.append((f, t)),
                          None, 1)
    assert (tmp_path / "a").stat().st_size == 600000
    assert marcas[-1] == (600000, 600000)

    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(motor.Cancelado):
        motor._baixar_arquivo("http://x/a", tmp_path / "b", lambda f, t: None, cancelar, 1)


def test_localizar_prefere_binarios(tmp_path, monkeypatch):
    monkeypatch.setattr(motor, "PASTA_MOTOR", tmp_path)
    assert motor.faltando() == ["yt-dlp", "deno", "ffmpeg"]
    for nome in ("yt-dlp", "deno", "ffmpeg"):
        (tmp_path / f"{nome}{motor.EXE}").write_bytes(b"")
    m = motor.localizar()
    assert m.modo == "binario"
    assert m.comando == [str(tmp_path / f"yt-dlp{motor.EXE}")]
    assert motor.faltando() == []


def test_urls_sao_https_do_github():
    for url, _, _ in motor.DOWNLOADS.values():
        assert url.startswith("https://github.com/")
