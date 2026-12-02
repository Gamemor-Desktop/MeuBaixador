"""Testes de regressão: cada um reproduz um bug encontrado na bateria de testes."""
import json
import threading
import time
import zipfile
from pathlib import Path

import pytest

import motor
import nucleo

MOTOR_FALSO = motor.Motor("binario", ["yt-dlp"], None, None)


# ----- Bug 1: .exe numa pasta sem permissão de escrita (ex.: Program Files) ----------

def test_dados_vao_para_alternativa_se_pasta_do_app_nao_aceita_escrita(tmp_path, monkeypatch):
    app = tmp_path / "Program Files" / "MeuBaixadorYT"
    app.mkdir(parents=True)
    alternativa = tmp_path / "AppData" / "MeuBaixadorYT"
    monkeypatch.setattr(motor, "_pode_escrever", lambda p: p != app)
    assert motor.escolher_pasta_dados(app, alternativa) == alternativa
    assert alternativa.is_dir()


def test_dados_ficam_ao_lado_do_app_quando_da(tmp_path):
    assert motor.escolher_pasta_dados(tmp_path, tmp_path / "outra") == tmp_path


def test_pode_escrever_de_verdade(tmp_path):
    assert motor._pode_escrever(tmp_path)
    assert not motor._pode_escrever(tmp_path / "nao" / "existe")


# ----- Bug 2: preparo interrompido deixava um ffmpeg.exe sem as DLLs ------------------

def _zip_ffmpeg(caminho):
    with zipfile.ZipFile(caminho, "w") as z:
        for nome in ("avcodec.dll", "ffmpeg.exe", "ffprobe.exe", "swscale.dll"):
            z.writestr(f"ff/bin/{nome}", nome)


def test_extracao_interrompida_nao_deixa_motor_pela_metade(tmp_path, monkeypatch):
    z = tmp_path / "ff.zip"
    _zip_ffmpeg(z)
    pasta = tmp_path / "motor"
    pasta.mkdir()
    original, copiados = motor._copiar_membro, []

    def falha_no_terceiro(zf, info, alvo):
        if len(copiados) == 2:
            raise OSError("disco cheio")
        copiados.append(info.filename)
        original(zf, info, alvo)

    monkeypatch.setattr(motor, "_copiar_membro", falha_no_terceiro)
    with pytest.raises(OSError):
        motor._extrair(z, "bin", pasta)
    assert list(pasta.iterdir()) == []          # nada pela metade, nem temporários


def test_executavel_principal_e_o_ultimo_a_aparecer(tmp_path, monkeypatch):
    z = tmp_path / "ff.zip"
    _zip_ffmpeg(z)
    pasta = tmp_path / "motor"
    pasta.mkdir()
    ordem = []
    original = motor._mover

    def registra(origem, destino):
        ordem.append(Path(destino).name)
        original(origem, destino)

    monkeypatch.setattr(motor, "_mover", registra)
    motor._extrair(z, "bin", pasta, principal="ffmpeg.exe")
    assert ordem[-1] == "ffmpeg.exe"
    assert sorted(ordem) == ["avcodec.dll", "ffmpeg.exe", "ffprobe.exe", "swscale.dll"]


def test_limpa_temporarios_de_um_preparo_que_caiu(tmp_path, monkeypatch):
    monkeypatch.setattr(motor, "PASTA_MOTOR", tmp_path)
    (tmp_path / ".baixando-abc").mkdir()
    (tmp_path / ".baixando-abc" / "deno.zip").write_bytes(b"x")
    (tmp_path / "yt-dlp.exe").write_bytes(b"ok")
    motor.limpar_temporarios()
    assert [p.name for p in tmp_path.iterdir()] == ["yt-dlp.exe"]


# ----- Bug 3: atualização do motor no meio de um download -----------------------------

def test_atualizacao_automatica_pula_se_o_motor_esta_em_uso(monkeypatch):
    chamado = []
    monkeypatch.setattr(motor, "_rodar", lambda *a, **k: chamado.append(a))
    with motor.TRAVA:
        ok, msg = motor.atualizar(MOTOR_FALSO, esperar=False)
    assert not ok and "uso" in msg
    assert chamado == []


def test_download_espera_a_atualizacao_terminar(monkeypatch):
    eventos = []
    exe = nucleo.Execucao("https://youtu.be/x", nucleo.Opcoes(Path("dl")), MOTOR_FALSO,
                          lambda t, d: eventos.append(t))
    abriu = threading.Event()

    class ProcFalso:
        stdout = iter(())

        def wait(self):
            return 0

    def abrir(args):
        abriu.set()
        return ProcFalso()

    monkeypatch.setattr(motor, "abrir_processo", abrir)
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: None)
    motor.TRAVA.acquire()
    t = threading.Thread(target=exe.rodar)
    t.start()
    time.sleep(0.8)
    assert not abriu.is_set()            # ficou esperando a atualização
    assert "aguardando" in eventos
    motor.TRAVA.release()
    t.join(5)
    assert abriu.is_set()


def test_cancelar_enquanto_espera_a_atualizacao(monkeypatch):
    exe = nucleo.Execucao("https://youtu.be/x", nucleo.Opcoes(Path("dl")), MOTOR_FALSO)
    monkeypatch.setattr(motor, "abrir_processo", lambda a: pytest.fail("não devia abrir"))
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: None)
    with motor.TRAVA:
        threading.Timer(0.3, exe.cancelar).start()
        r = exe.rodar()
    assert r.cancelado


def test_cancelar_antes_de_comecar_nao_abre_processo(monkeypatch):
    exe = nucleo.Execucao("https://youtu.be/x", nucleo.Opcoes(Path("dl")), MOTOR_FALSO)
    monkeypatch.setattr(motor, "abrir_processo", lambda a: pytest.fail("não devia abrir"))
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: None)
    exe.cancelar()
    assert exe.rodar().cancelado


# ----- Bug 4: link de playlist pura com a chave "playlist" desligada --------------------

@pytest.mark.parametrize("url,pura", [
    ("https://www.youtube.com/playlist?list=PL123", True),
    ("https://music.youtube.com/playlist?list=OLAK5", True),
    ("https://www.youtube.com/watch?v=abc&list=PL123", False),   # vídeo dentro da lista
    ("https://youtu.be/abc?list=PL123", False),
    ("https://www.youtube.com/watch?v=abc", False),
    ("https://www.youtube.com/shorts/abc", False),
])
def test_detecta_playlist_pura(url, pura):
    assert nucleo.eh_playlist_pura(url) is pura


def test_playlist_pura_liga_o_modo_playlist_com_aviso():
    op = nucleo.Opcoes(Path("dl"), playlist=False)
    novo, aviso = nucleo.ajustar_opcoes("https://www.youtube.com/playlist?list=PL1", op)
    assert novo.playlist and aviso
    assert op.playlist is False                 # não altera as opções do painel
    mesmo, aviso2 = nucleo.ajustar_opcoes("https://youtu.be/x", op)
    assert mesmo is op and aviso2 is None


# ----- Bug 5: mensagens de erro enganosas + legenda que derrubava o download -----------

@pytest.mark.parametrize("msg,esperado", [
    ("[youtube] a: Unable to download video subtitles for 'pt': HTTP Error 429", "legenda"),
    ("[youtube] a: Unable to download webpage: HTTP Error 429: Too Many Requests", "429"),
    ("[youtube] a: Requested format is not available", "Formato"),
    ("[youtube] a: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>",
     "internet"),
    ("[youtube] a: Unable to download webpage: timed out", "internet"),
    ("ERROR: unable to write data: [Errno 28] No space left on device", "Disco cheio"),
    ("ERROR: unable to open for writing: [Errno 13] Permission denied", "permissão"),
])
def test_erros_especificos(msg, esperado):
    assert esperado.lower() in nucleo.erro_amigavel(msg).lower()


def test_falha_na_legenda_nao_derruba_o_video():
    op = nucleo.Opcoes(Path("dl"), legendas=True)
    a = nucleo.montar_argumentos("u", op, MOTOR_FALSO)
    assert "--ignore-errors" in a


# ----- Bug 6: duas janelas do app abertas ao mesmo tempo -------------------------------

def test_so_uma_instancia(tmp_path):
    a = nucleo.TravaInstancia(tmp_path / "instancia.lock")
    b = nucleo.TravaInstancia(tmp_path / "instancia.lock")
    assert a.adquirir()
    assert not b.adquirir()
    a.liberar()
    assert b.adquirir()
    b.liberar()


# ----- Bug 7: arquivos .part ficavam para sempre ao remover um item cancelado ----------

def test_limpa_parciais_so_do_video_certo(tmp_path):
    nomes = ["Vídeo [abc123].mp4.part", "Vídeo [abc123].f137.mp4", "Vídeo [abc123].mp4.ytdl",
             "Vídeo [abc123].f251.webm.part", "Vídeo [abc123].mp4",        # este está pronto
             "Outro [zzz999].mp4.part", "notas [abc123].txt"]
    for n in nomes:
        (tmp_path / n).write_bytes(b"x")
    (tmp_path / "Playlist").mkdir()
    (tmp_path / "Playlist" / "001 - V [abc123].mp4.part").write_bytes(b"x")
    apagados = nucleo.limpar_parciais(tmp_path, {"abc123"})
    assert sorted(p.name for p in apagados) == sorted([
        "Vídeo [abc123].mp4.part", "Vídeo [abc123].f137.mp4", "Vídeo [abc123].mp4.ytdl",
        "Vídeo [abc123].f251.webm.part", "001 - V [abc123].mp4.part"])
    restantes = sorted(p.name for p in tmp_path.iterdir() if p.is_file())
    assert restantes == ["Outro [zzz999].mp4.part", "Vídeo [abc123].mp4", "notas [abc123].txt"]


def test_limpa_parciais_sem_ids_nao_apaga_nada(tmp_path):
    (tmp_path / "x [a].mp4.part").write_bytes(b"x")
    assert nucleo.limpar_parciais(tmp_path, set()) == []
    assert nucleo.limpar_parciais(tmp_path / "nao-existe", {"a"}) == []


# ----- Pasta vazia ou inválida ---------------------------------------------------------

@pytest.mark.parametrize("texto", ["", "   ", "pasta/relativa", "."])
def test_pasta_invalida_volta_para_o_padrao(texto):
    assert nucleo.pasta_valida(texto) == nucleo.PASTA_PADRAO


def test_pasta_com_acento_e_espaco(tmp_path):
    p = tmp_path / "João" / "Meus Vídeos"
    assert nucleo.pasta_valida(str(p)) == p
    a = nucleo.montar_argumentos("u", nucleo.Opcoes(p), MOTOR_FALSO)
    assert a[a.index("-P") + 1] == f"home:{p}"


# ----- config.json estragado ou com valores fora do esperado ---------------------------

PADRAO = {"modo": "Vídeo", "qualidade": "1080", "kbps": "192", "auto": True,
          "pasta": "/x", "ultima_verificacao": 0}


def test_config_ruim_volta_para_o_padrao(tmp_path):
    arq = tmp_path / "config.json"
    arq.write_text(json.dumps({"modo": "Banana", "qualidade": "999", "kbps": 5, "auto": "sim",
                               "pasta": 42, "ultima_verificacao": "ontem", "extra": 1}),
                   encoding="utf-8")
    cfg = nucleo.carregar_config(arq, PADRAO)
    for chave in PADRAO:
        assert cfg[chave] == PADRAO[chave], chave


def test_config_boa_e_mantida(tmp_path):
    arq = tmp_path / "config.json"
    bom = {"modo": "Áudio", "qualidade": "720", "kbps": "320", "auto": False, "pasta": "/y",
           "ultima_verificacao": 123.5}
    arq.write_text(json.dumps(bom), encoding="utf-8")
    assert nucleo.carregar_config(arq, PADRAO) == bom


@pytest.mark.parametrize("conteudo", [None, "", "{quebrado", "[1, 2]"])
def test_config_ausente_ou_invalida(tmp_path, conteudo):
    arq = tmp_path / "config.json"
    if conteudo is not None:
        arq.write_text(conteudo, encoding="utf-8")
    assert nucleo.carregar_config(arq, PADRAO) == PADRAO


# ----- Links do jeito que as pessoas colam ---------------------------------------------

@pytest.mark.parametrize("texto,esperado", [
    ("https://www.youtube.com/shorts/abc123", ["https://www.youtube.com/shorts/abc123"]),
    ("https://youtu.be/abc?si=XyZ&t=30", ["https://youtu.be/abc?si=XyZ&t=30"]),
    ("music.youtube.com/watch?v=abc", ["https://music.youtube.com/watch?v=abc"]),
    ("{https://youtu.be/a}", ["https://youtu.be/a"]),                # arrastado do navegador
    ("  https://youtu.be/a\r\n\thttps://youtu.be/b  ", ["https://youtu.be/a", "https://youtu.be/b"]),
    ("ftp://youtu.be/a javascript:alert(1)", []),
])
def test_links_colados(texto, esperado):
    assert nucleo.separar_links(texto) == esperado


def test_cinquenta_links_de_uma_vez():
    texto = "\n".join(f"https://youtu.be/v{i}" for i in range(50))
    assert len(nucleo.separar_links(texto)) == 50
