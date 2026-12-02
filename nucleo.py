"""
Lógica do MeuBaixadorYT sem interface: monta a linha de comando do yt-dlp, roda o
download e interpreta o progresso. Também funciona sozinho pela linha de comando:

    python nucleo.py URL [URL ...] [--audio] [--qualidade 1080] [--pasta D:\\Videos]
                     [--playlist] [--legendas] [--compativel] [--kbps 192]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import motor

VERSAO = "1.0.0"
REPOSITORIO = "Gamemor-Desktop/MeuBaixadorYT"

PASTA_PADRAO = Path.home() / "Videos" / "MeuBaixadorYT"
QUALIDADES = ["Melhor", "2160", "1440", "1080", "720", "480", "360"]
KBPS = ["128", "192", "256", "320"]

# Marcadores que o yt-dlp imprime e que lemos de volta
_P, _Q, _I, _F = "@@P ", "@@Q ", "@@I ", "@@F "


# ----- links ---------------------------------------------------------------

def parecer_link(texto: str) -> bool:
    t = texto.strip().lower()
    return t.startswith(("http://", "https://", "www.", "youtu.be/", "youtube.com/",
                         "m.youtube.com/", "music.youtube.com/"))


def separar_links(texto: str) -> list[str]:
    """Extrai os links de um texto colado (vários por linha, com lixo em volta)."""
    links = []
    for parte in (texto or "").split():
        parte = parte.strip("<>\"'{}()[],;")
        if parecer_link(parte):
            link = parte if "://" in parte else "https://" + parte
            if link not in links:
                links.append(link)
    return links


# ----- opções --------------------------------------------------------------

@dataclass
class Opcoes:
    pasta: Path
    audio: bool = False
    qualidade: str = "1080"
    playlist: bool = False
    legendas: bool = False
    compativel: bool = True
    kbps: str = "192"

    @property
    def pasta_final(self) -> Path:
        # MP3 vai para a subpasta "Audio": a conversão apaga o arquivo baixado, e assim
        # ela nunca apaga um MP4 de mesmo nome baixado antes.
        return self.pasta / "Audio" if self.audio else self.pasta

    @property
    def descricao(self) -> str:
        if self.audio:
            txt = f"MP3 {self.kbps}k"
        else:
            txt = "MP4 máx." if self.qualidade == "Melhor" else f"MP4 {self.qualidade}p"
        return txt + (" • Playlist" if self.playlist else "")


def montar_argumentos(url: str, op: Opcoes, m: motor.Motor) -> list[str]:
    if op.playlist:
        modelo = "%(playlist_title|Playlist)s/%(playlist_index|0)03d - %(title)s [%(id)s].%(ext)s"
    else:
        modelo = "%(title)s [%(id)s].%(ext)s"
    a = [*m.comando, "--ignore-config", "--color", "never", "--newline", "--progress",
         "--no-simulate", "--progress-delta", "0.3",
         "--progress-template",
         _P + "%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j",
         "--progress-template", "postprocess:" + _Q + "%(progress.{status,postprocessor})j",
         "--print", "before_dl:" + _I + "%(.{title,id,playlist_index,n_entries,playlist_title})j",
         "--print", "after_move:" + _F + "%(filepath)j",
         "-P", f"home:{op.pasta_final}", "-o", modelo,
         "--windows-filenames", "--retries", "10", "--fragment-retries", "10",
         "--concurrent-fragments", "4",
         "--yes-playlist" if op.playlist else "--no-playlist"]
    if op.playlist:
        a.append("--ignore-errors")  # um vídeo indisponível não derruba a playlist
    if m.ffmpeg:
        a += ["--ffmpeg-location", m.ffmpeg]
    if m.deno:
        a += ["--js-runtimes", f"deno:{m.deno}"]
    if op.audio:
        a += ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", f"{op.kbps}K"]
    else:
        ordem = (["vcodec:h264"] if op.compativel else [])
        ordem += ["res" if op.qualidade == "Melhor" else f"res:{op.qualidade}", "ext:mp4:m4a"]
        a += ["-f", "bv*+ba/b", "-S", ",".join(ordem), "--merge-output-format", "mp4"]
        if op.legendas:
            a += ["--write-subs", "--sub-langs", "pt.*,en.*", "--embed-subs"]
    a += ["--embed-metadata", "--", url]
    return a


# ----- leitura da saída ------------------------------------------------------

def interpretar_linha(linha: str):
    """Transforma uma linha da saída do yt-dlp em (tipo, dados).

    Tipos: "progresso", "etapa", "info", "arquivo", "erro", "aviso", "texto".
    """
    linha = linha.rstrip("\r\n")
    for marca, tipo in ((_P, "progresso"), (_Q, "etapa"), (_I, "info"), (_F, "arquivo")):
        if linha.startswith(marca):
            try:
                return tipo, json.loads(linha[len(marca):])
            except ValueError:
                return "texto", linha
    if linha.startswith("ERROR:"):
        return "erro", linha[6:].strip()
    if linha.startswith("WARNING:"):
        return "aviso", linha[8:].strip()
    return "texto", linha


_ERROS_CONHECIDOS = [
    ("Private video", "Vídeo privado."),
    ("Sign in to confirm your age", "Vídeo com restrição de idade (o YouTube exige login)."),
    ("Sign in to confirm you", "O YouTube pediu verificação anti-robô. Espere um pouco e "
                               "tente de novo, ou atualize o motor."),
    ("members-only", "Vídeo exclusivo para membros do canal."),
    ("This live event will begin", "A live ainda não começou."),
    ("Video unavailable", "Vídeo indisponível (removido ou bloqueado na sua região)."),
    ("Unsupported URL", "Esse link não é de um vídeo suportado."),
    ("is not a valid URL", "Esse link não é válido."),
    ("HTTP Error 404", "Link não encontrado (erro 404)."),
    ("HTTP Error 403", "Acesso negado pelo site (erro 403). Tente atualizar o motor."),
    ("No space left", "Disco cheio."),
    ("getaddrinfo failed", "Sem conexão com a internet."),
    ("Unable to download", "Não consegui acessar o link. Verifique a internet."),
]


def erro_amigavel(msg: str) -> str:
    """Traduz as mensagens mais comuns; a original fica no log."""
    for chave, texto in _ERROS_CONHECIDOS:
        if chave.lower() in msg.lower():
            return texto
    msg = msg.replace("ERROR: ", "")
    msg = re.sub(r"^\[[^\]]+\]\s*[^:\s]{1,40}:\s*", "", msg)   # tira "[youtube] abc123: "
    msg = re.sub(r"\s*\(caused by .*$", "", msg, flags=re.S)
    return msg.strip() or "Erro desconhecido."


def fmt_bytes(n) -> str:
    if not n:
        return "?"
    for un in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {un}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_tempo(seg) -> str:
    if seg is None:
        return "?"
    seg = int(seg)
    h, r = divmod(seg, 3600)
    return f"{h}:{r // 60:02d}:{r % 60:02d}" if h else f"{r // 60}:{r % 60:02d}"


# ----- execução ------------------------------------------------------------

@dataclass
class Resultado:
    codigo: int = 0
    cancelado: bool = False
    arquivos: list[str] = field(default_factory=list)
    erros: list[str] = field(default_factory=list)


class Execucao:
    """Roda um download do yt-dlp e repassa os eventos para `ao_evento(tipo, dados)`."""

    def __init__(self, url: str, op: Opcoes, m: motor.Motor, ao_evento=None, ao_log=None):
        self.args = montar_argumentos(url, op, m)
        self.pasta = op.pasta_final
        self.ao_evento = ao_evento or (lambda tipo, dados: None)
        self.ao_log = ao_log or (lambda texto: None)
        self.proc = None
        self._cancelado = False

    def rodar(self) -> Resultado:
        res = Resultado()
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.proc = motor.abrir_processo(self.args)
        for linha in self.proc.stdout:
            tipo, dados = interpretar_linha(linha)
            if tipo == "arquivo":
                res.arquivos.append(dados)
            elif tipo == "erro":
                res.erros.append(dados)
                self.ao_log("ERRO " + dados)
            elif tipo == "aviso":
                self.ao_log("AVISO " + dados)
            if tipo not in ("texto", "aviso"):
                self.ao_evento(tipo, dados)
        res.codigo = self.proc.wait()
        res.cancelado = self._cancelado
        return res

    def cancelar(self):
        self._cancelado = True
        if self.proc is not None:
            motor.encerrar(self.proc)


# ----- linha de comando ------------------------------------------------------

def cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="nucleo.py", description="Baixa vídeos/áudios do YouTube.")
    p.add_argument("urls", nargs="+")
    p.add_argument("--audio", action="store_true", help="só o áudio, em MP3")
    p.add_argument("--qualidade", default="Melhor", choices=QUALIDADES)
    p.add_argument("--kbps", default="192", choices=KBPS, help="qualidade do MP3")
    p.add_argument("--pasta", default=str(PASTA_PADRAO))
    p.add_argument("--playlist", action="store_true", help="baixar a playlist inteira")
    p.add_argument("--legendas", action="store_true", help="embutir legendas pt/en")
    p.add_argument("--compativel", action="store_true", help="preferir H.264")
    a = p.parse_args(argv)

    m = motor.localizar()
    if m is None:
        print("Motor não encontrado. Rode: pip install -r requirements-motor.txt")
        return 2
    op = Opcoes(Path(a.pasta), a.audio, a.qualidade, a.playlist, a.legendas, a.compativel, a.kbps)

    def evento(tipo, d):
        if tipo == "info":
            print(f"\n{d.get('title')}")
        elif tipo == "progresso" and d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate")
            pct = 100 * (d.get("downloaded_bytes") or 0) / tot if tot else 0
            print(f"\r  {pct:5.1f}% de {fmt_bytes(tot)}   ", end="", flush=True)
        elif tipo == "arquivo":
            print(f"\n  → {d}")
        elif tipo == "erro":
            print(f"\n  ✕ {erro_amigavel(d)}")

    falhas = 0
    for url in a.urls:
        r = Execucao(url, op, m, evento).rodar()
        falhas += bool(r.codigo or not r.arquivos)
    print("\nConcluído." if not falhas else f"\n{falhas} link(s) com erro.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
