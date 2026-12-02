"""
O "motor" do MeuBaixador: yt-dlp (faz o download), Deno (o YouTube exige um
interpretador de JavaScript) e ffmpeg (junta áudio e vídeo, converte para MP3).

Há dois jeitos de ter o motor:

* **Binários na pasta `motor/`** — usado pelo .exe. Na primeira execução o app baixa
  os executáveis oficiais do GitHub. O `yt-dlp.exe` se atualiza sozinho (`-U`), então o
  app continua funcionando mesmo quando o YouTube muda, sem precisar de versão nova do app.
* **Pacotes Python** (`requirements-motor.txt`) — usado por quem roda pelo `abrir.bat`.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

if getattr(sys, "frozen", False):  # rodando como .exe do PyInstaller
    PASTA = Path(sys.executable).resolve().parent
else:
    PASTA = Path(__file__).resolve().parent


def _pode_escrever(pasta: Path) -> bool:
    try:
        teste = pasta / f".teste-escrita-{os.getpid()}"
        teste.write_bytes(b"")
        teste.unlink()
        return True
    except OSError:
        return False


def _pasta_alternativa() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "MeuBaixador"


def escolher_pasta_dados(app: Path, alternativa: Path) -> Path:
    """Onde ficam motor/, config.json e o log: ao lado do app (modo portátil) se der para
    escrever lá; senão (ex.: C:\\Program Files) em %LOCALAPPDATA%\\MeuBaixador."""
    if _pode_escrever(app):
        return app
    alternativa.mkdir(parents=True, exist_ok=True)
    return alternativa


PASTA_DADOS = escolher_pasta_dados(PASTA, _pasta_alternativa())
PASTA_MOTOR = PASTA_DADOS / "motor"

# Impede que o yt-dlp seja atualizado (o arquivo trocado) enquanto um download o usa.
TRAVA = threading.Lock()

WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Fontes oficiais de cada componente (só Windows x64).
DOWNLOADS = {
    "yt-dlp": ("https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
               None, 18_000_000),
    "deno": ("https://github.com/denoland/deno/releases/latest/download/"
             "deno-x86_64-pc-windows-msvc.zip", ["deno.exe"], 45_000_000),
    "ffmpeg": ("https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/"
               "ffmpeg-master-latest-win64-gpl-shared.zip", "bin", 95_000_000),
}
NOMES_DOWNLOAD = {"yt-dlp": "yt-dlp (motor de download)", "deno": "Deno (exigido pelo YouTube)",
                  "ffmpeg": "ffmpeg (conversão de áudio e vídeo)"}


class Cancelado(Exception):
    """Preparo do motor cancelado pelo usuário."""


@dataclass
class Motor:
    modo: str                 # "binario" ou "python"
    comando: list[str]        # como chamar o yt-dlp
    ffmpeg: str | None
    deno: str | None


def _binario(nome: str) -> Path:
    return PASTA_MOTOR / f"{nome}{EXE}"


def binarios_prontos() -> bool:
    return all(_binario(n).exists() for n in ("yt-dlp", "deno", "ffmpeg"))


def _python_console() -> str:
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists():
        return str(py.with_name("python.exe"))
    return str(py)


def localizar() -> Motor | None:
    """Acha o motor disponível. None = precisa preparar (baixar os binários)."""
    if binarios_prontos():
        return Motor("binario", [str(_binario("yt-dlp"))],
                     str(_binario("ffmpeg")), str(_binario("deno")))
    if not getattr(sys, "frozen", False) and importlib.util.find_spec("yt_dlp"):
        ffmpeg = deno = None
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg = shutil.which("ffmpeg")
        try:
            import deno as _deno
            deno = _deno.find_deno_bin()
        except Exception:
            deno = shutil.which("deno")
        return Motor("python", [_python_console(), "-m", "yt_dlp"], ffmpeg, deno)
    return None


def pode_preparar() -> bool:
    return WINDOWS


def faltando() -> list[str]:
    return [n for n in DOWNLOADS if not _binario(n).exists()]


def preparar(progresso=None, cancelar=None) -> None:
    """Baixa o que falta para `motor/`. progresso(nome, feito, total) é chamado com frequência."""
    if not pode_preparar():
        raise RuntimeError("O download automático do motor só existe no Windows.")
    PASTA_MOTOR.mkdir(parents=True, exist_ok=True)
    limpar_temporarios()
    with TRAVA:
        for nome in faltando():
            url, membros, estimado = DOWNLOADS[nome]
            tmp = Path(tempfile.mkdtemp(prefix=PREFIXO_TMP, dir=PASTA_MOTOR))
            try:
                destino = tmp / Path(url).name
                _baixar_arquivo(url, destino,
                                lambda f, t, n=nome: progresso and progresso(n, f, t),
                                cancelar, estimado)
                if membros is None:
                    _mover(destino, _binario(nome))
                else:
                    _extrair(destino, membros, PASTA_MOTOR, principal=f"{nome}{EXE}")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


PREFIXO_TMP = ".baixando-"


def limpar_temporarios() -> None:
    """Apaga sobras de um preparo que foi interrompido (app fechado, queda de energia)."""
    if PASTA_MOTOR.is_dir():
        for p in PASTA_MOTOR.iterdir():
            if p.name.startswith(PREFIXO_TMP):
                shutil.rmtree(p, ignore_errors=True)


def _mover(origem, destino) -> None:
    os.replace(origem, destino)


def _baixar_arquivo(url, destino: Path, progresso, cancelar, estimado):
    req = urllib.request.Request(url, headers={"User-Agent": "MeuBaixador"})
    with urllib.request.urlopen(req, timeout=60) as r, open(destino, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0) or estimado
        feito = 0
        while True:
            if cancelar is not None and cancelar.is_set():
                raise Cancelado()
            bloco = r.read(256 * 1024)
            if not bloco:
                break
            f.write(bloco)
            feito += len(bloco)
            progresso(feito, max(total, feito))


def _copiar_membro(z: zipfile.ZipFile, info: zipfile.ZipInfo, alvo: Path) -> None:
    with z.open(info) as origem, open(alvo, "wb") as saida:
        shutil.copyfileobj(origem, saida)


def _extrair(zip_path: Path, membros, pasta: Path, principal: str | None = None):
    """Extrai para uma pasta temporária e só depois move para `pasta`.

    membros: lista de nomes, ou "bin" = tudo da pasta bin/ (exe + DLLs, sem o ffplay).
    O arquivo `principal` (o que localizar() procura) é movido por último: se o processo
    cair no meio, ele não existe e o app sabe que precisa preparar de novo.
    """
    with zipfile.ZipFile(zip_path) as z:
        arquivos = [i for i in z.infolist() if not i.is_dir()]
        if membros == "bin":
            membros = [Path(i.filename).name for i in arquivos
                       if Path(i.filename).parent.name == "bin"
                       and Path(i.filename).name.lower() != "ffplay.exe"]
            if not any(m.lower() == "ffmpeg.exe" for m in membros):
                raise RuntimeError("ffmpeg.exe não veio no pacote baixado.")
        por_nome = {Path(i.filename).name.lower(): i for i in arquivos}
        faltam = [m for m in membros if m.lower() not in por_nome]
        if faltam:
            raise RuntimeError(f"{faltam[0]} não veio no pacote baixado.")
        tmp = Path(tempfile.mkdtemp(prefix=PREFIXO_TMP, dir=pasta))
        try:
            for m in membros:
                _copiar_membro(z, por_nome[m.lower()], tmp / m)
            ordem = sorted(membros, key=lambda m: (principal is not None
                                                   and m.lower() == principal.lower()))
            for m in ordem:
                _mover(tmp / m, pasta / m)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ----- processos -----------------------------------------------------------

def abrir_processo(args: list[str]) -> subprocess.Popen:
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    extra = {"creationflags": SEM_JANELA} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, env=env, text=True, encoding="utf-8",
                            errors="replace", bufsize=1, **extra)


def encerrar(proc: subprocess.Popen) -> None:
    """Mata o processo e os filhos (o yt-dlp.exe oficial abre um processo filho)."""
    if proc.poll() is not None:
        return
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, creationflags=SEM_JANELA)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except Exception:
        proc.kill()


def _rodar(args, timeout=120) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONUTF8="1")
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env=env,
                          creationflags=SEM_JANELA if WINDOWS else 0)


def versao(motor: Motor) -> str:
    try:
        return _rodar([*motor.comando, "--version"], timeout=60).stdout.strip() or "?"
    except Exception:
        return "?"


def atualizar(motor: Motor, esperar: bool = True) -> tuple[bool, str]:
    """Atualiza o yt-dlp (e o Deno). Devolve (ok, mensagem).

    esperar=False (atualização automática): se um download estiver usando o motor,
    desiste na hora em vez de trocar o arquivo no meio do uso.
    """
    if not TRAVA.acquire(blocking=esperar):
        return False, "motor em uso; fica para a próxima"
    try:
        return _atualizar(motor)
    finally:
        TRAVA.release()


def _atualizar(motor: Motor) -> tuple[bool, str]:
    try:
        if motor.modo == "binario":
            r = _rodar([*motor.comando, "-U"], timeout=300)
            if motor.deno:
                _rodar([motor.deno, "upgrade"], timeout=300)  # falha aqui não é grave
        else:
            r = _rodar([motor.comando[0], "-m", "pip", "install", "-U", "-q",
                        "--disable-pip-version-check", "yt-dlp[default,curl-cffi]", "deno"], timeout=600)
    except Exception as e:  # noqa: BLE001
        return False, str(e)
    saida = (r.stdout + r.stderr).strip()
    return r.returncode == 0, saida.splitlines()[-1] if saida else ""
