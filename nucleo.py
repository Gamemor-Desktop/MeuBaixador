"""
Lógica do MeuBaixador sem interface: monta a linha de comando do yt-dlp, roda o
download e interpreta o progresso. Também funciona sozinho pela linha de comando:

    python nucleo.py URL [URL ...] [--audio] [--qualidade 1080] [--pasta D:\\Videos]
                     [--playlist] [--legendas] [--compativel] [--kbps 192]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from dataclasses import dataclass, field, replace
from pathlib import Path

import motor

VERSAO = "1.0.0"
REPOSITORIO = "Gamemor-Desktop/MeuBaixador"

PASTA_PADRAO = Path.home() / "Videos" / "MeuBaixador"
QUALIDADES = ["Melhor", "2160", "1440", "1080", "720", "480", "360"]
KBPS = ["128", "192", "256", "320"]

# Marcadores que o yt-dlp imprime e que lemos de volta
_P, _Q, _I, _F = "@@P ", "@@Q ", "@@I ", "@@F "


# ----- links ---------------------------------------------------------------

# Domínios aceitos mesmo colados sem "https://"
_SEM_HTTPS = ("www.", "youtu.be/", "youtube.com/", "m.youtube.com/", "music.youtube.com/",
              "instagram.com/", "tiktok.com/", "vm.tiktok.com/", "vt.tiktok.com/", "x.com/",
              "twitter.com/", "facebook.com/", "m.facebook.com/", "fb.watch/", "threads.net/",
              "threads.com/", "vimeo.com/", "reddit.com/", "twitch.tv/", "soundcloud.com/")

# Domínio -> nome do site mostrado na fila
SITES = {
    "youtube.com": "YouTube", "youtu.be": "YouTube", "instagram.com": "Instagram",
    "tiktok.com": "TikTok", "x.com": "X", "twitter.com": "X", "facebook.com": "Facebook",
    "fb.watch": "Facebook", "threads.net": "Threads", "threads.com": "Threads",
    "vimeo.com": "Vimeo", "reddit.com": "Reddit", "redd.it": "Reddit", "twitch.tv": "Twitch",
    "soundcloud.com": "SoundCloud", "kwai.com": "Kwai", "pinterest.com": "Pinterest",
}
# Sites que exigem login para a maioria dos vídeos. Só neles o app manda os cookies:
# no YouTube, cookies costumam causar mais problemas do que resolvem.
SITES_COM_LOGIN = {"Instagram", "Facebook", "Threads", "X"}
LOGINS = ("nenhum", "firefox", "arquivo")


# Sites "espelho" que o Discord/Telegram mostram no lugar do original. O yt-dlp não os
# reconhece, então o link é trocado pelo original antes de ir para a fila.
ESPELHOS = {
    "fxtwitter.com": "x.com", "vxtwitter.com": "x.com", "fixupx.com": "x.com",
    "fixvx.com": "x.com", "twittpr.com": "x.com", "nitter.net": "x.com",
    "xcancel.com": "x.com", "ddinstagram.com": "www.instagram.com",
    "kkinstagram.com": "www.instagram.com", "instagramez.com": "www.instagram.com",
    "vxtiktok.com": "www.tiktok.com", "tnktok.com": "www.tiktok.com",
    "tfxktok.com": "www.tiktok.com", "rxddit.com": "www.reddit.com",
    "vxreddit.com": "www.reddit.com",
}


def normalizar_link(url: str) -> str:
    """Troca links de espelho (fxtwitter, ddinstagram…) pelo endereço original."""
    partes = urllib.parse.urlsplit(url)
    host = (partes.hostname or "").lower()
    for espelho, original in ESPELHOS.items():
        if host == espelho or host.endswith("." + espelho):
            return urllib.parse.urlunsplit(("https", original) + tuple(partes[2:]))
    return url


def parecer_link(texto: str) -> bool:
    t = texto.strip().lower()
    return t.startswith(("http://", "https://") + _SEM_HTTPS)


def _dominio(url: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def detectar_site(url: str) -> str:
    """Nome do site do link ("YouTube", "Instagram"…); para os outros, o domínio."""
    host = _dominio(url)
    for dominio, nome in SITES.items():
        if host == dominio or host.endswith("." + dominio):
            return nome
    return host or "?"


def separar_links(texto: str) -> list[str]:
    """Extrai os links de um texto colado (vários por linha, com lixo em volta)."""
    links = []
    for parte in (texto or "").split():
        parte = parte.strip("<>\"'{}()[],;")
        if parecer_link(parte):
            link = normalizar_link(parte if "://" in parte else "https://" + parte)
            if link not in links:
                links.append(link)
    return links


def eh_playlist_pura(url: str) -> bool:
    """Link de playlist sem vídeo escolhido (ex.: youtube.com/playlist?list=...)."""
    partes = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qs(partes.query)
    if "list" not in q:
        return False
    if partes.netloc.lower().endswith("youtu.be"):
        return False                     # youtu.be/<vídeo>?list=...
    return "v" not in q and not partes.path.startswith(("/shorts/", "/live/", "/embed/"))


_INSTAGRAM_NAO_PERFIL = {"p", "reel", "reels", "tv", "stories", "explore", "accounts",
                         "share", "direct", "s"}


def tipo_de_link(url: str) -> str:
    """"video", "playlist" ou "perfil" (canal/perfil inteiro: pode ter milhares de vídeos)."""
    site = detectar_site(url)
    partes = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
    if eh_playlist_pura(url):
        return "playlist"
    if site == "YouTube" and partes and (partes[0].startswith("@")
                                        or partes[0] in ("channel", "c", "user")):
        return "perfil"
    if site == "TikTok" and len(partes) == 1 and partes[0].startswith("@"):
        return "perfil"
    if site == "Instagram" and partes and partes[0] not in _INSTAGRAM_NAO_PERFIL and (
            len(partes) == 1 or partes[1] in ("reels", "tagged", "guides", "channel")):
        return "perfil"
    return "video"


def validar_cookies(caminho) -> str | None:
    """Erro do arquivo cookies.txt, ou None se ele parecer válido (formato Netscape)."""
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            linhas = [ln for ln in (f.readline() for _ in range(50)) if ln.strip()]
    except OSError:
        return "Não consegui abrir o arquivo."
    if not linhas:
        return "O arquivo está vazio."
    if linhas[0].startswith(("# Netscape HTTP Cookie File", "# HTTP Cookie File")):
        return None
    if any(ln.count("\t") >= 6 for ln in linhas if not ln.startswith("#")):
        return None
    return ("Esse arquivo não está no formato cookies.txt (Netscape). Exporte de novo com "
            "uma extensão como “Get cookies.txt LOCALLY”.")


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
    login: str = "nenhum"            # "nenhum", "firefox" ou "arquivo"
    cookies: Path | None = None      # cookies.txt quando login == "arquivo"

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


def ajustar_opcoes(url: str, op: "Opcoes") -> tuple["Opcoes", str | None]:
    """Corrige as opções para um link específico. Devolve (opções, aviso ou None).

    O --no-playlist do yt-dlp só vale para links com vídeo E lista; num link de playlist
    pura ele baixaria tudo solto na pasta. Então, nesse caso, liga o modo playlist.
    """
    tipo = tipo_de_link(url)
    if not op.playlist and tipo == "playlist":
        return replace(op, playlist=True), "Link de playlist: vou baixar a playlist inteira."
    if not op.playlist and tipo == "perfil":
        return (replace(op, playlist=True),
                "Link de perfil/canal: vou baixar todos os vídeos, numa subpasta.")
    return op, None


def pasta_valida(texto) -> Path:
    """Pasta de destino escolhida pelo usuário; vazia ou relativa vira a pasta padrão."""
    texto = (texto or "").strip() if isinstance(texto, str) else ""
    p = Path(texto) if texto else None
    if p is None or not p.is_absolute():
        return PASTA_PADRAO
    return p


BYTES_ID = 24        # cabe o id do YouTube (11), TikTok/X (19), Instagram, Facebook…
FOLGA_NOME = 30      # " [", "]", ".f251.webm.part", "/001 - " da playlist
LIMITE_CAMINHO = 255  # o Windows não abre caminhos com mais de 260 caracteres


def cortar_bytes(texto: str, n: int) -> str:
    """Corta em n bytes de UTF-8 sem partir um caractere (igual ao ".nB" do yt-dlp)."""
    return texto.encode("utf-8")[:n].decode("utf-8", "ignore")


def _limites(pasta: Path, playlist: bool) -> tuple[int, int]:
    """(bytes do título, bytes do nome da playlist) para o caminho caber no Windows."""
    resto = LIMITE_CAMINHO - (len(str(pasta)) + 1) - FOLGA_NOME - BYTES_ID
    if not playlist:
        return max(20, min(100, resto)), 0
    nome_playlist = max(20, min(60, resto * 2 // 5))
    return max(20, min(100, resto - nome_playlist)), nome_playlist


def montar_argumentos(url: str, op: Opcoes, m: motor.Motor) -> list[str]:
    # Título e id cortados em bytes: no TikTok/Instagram o "título" é a legenda inteira do
    # post, e em links diretos o id é o próprio nome do arquivo. Os limites encolhem com
    # pastas fundas, para o caminho inteiro caber no limite do Windows.
    t, pl = _limites(op.pasta_final, op.playlist)
    nome = f"%(title).{t}B [%(id).{BYTES_ID}B].%(ext)s"
    if op.playlist:
        modelo = f"%(playlist_title|Playlist).{pl}B/%(playlist_index|0)03d - {nome}"
    else:
        modelo = nome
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
    if op.playlist or op.legendas:
        # Playlist: um vídeo indisponível não derruba o resto.
        # Legendas: sem isso, uma falha só na legenda (ex.: erro 429) cancelava o vídeo.
        a.append("--ignore-errors")
    if detectar_site(url) in SITES_COM_LOGIN:
        if op.login == "firefox":
            a += ["--cookies-from-browser", "firefox"]
        elif op.login == "arquivo" and op.cookies and Path(op.cookies).is_file():
            a += ["--cookies", str(op.cookies)]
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
    # Do mais específico para o mais genérico: a primeira chave encontrada vence.
    ("video subtitles", "Não consegui baixar a legenda."),
    ("login required", "Este conteúdo exige login. Em Configurações, ative “Usar meu login” "
                       "(Firefox ou arquivo cookies.txt)."),
    ("cookies are no longer valid", "Seu login expirou. Entre de novo no site pelo Firefox "
                                    "(ou exporte um cookies.txt novo)."),
    ("firefox cookies database", "Não achei o login do Firefox neste PC. Entre no site pelo "
                                 "Firefox ou use um arquivo cookies.txt."),
    ("impersonat", "Falta um componente do motor para este site. Atualize o motor em "
                   "Configurações."),
    ("There is no video in this post", "Esse post não tem vídeo (só fotos)."),
    ("IP address is blocked", "O site bloqueou seu IP temporariamente. Tente mais tarde."),
    ("does not look like a Netscape", "O arquivo cookies.txt salvo não é válido. Exporte e "
                                      "importe de novo em Configurações."),
    ("File name too long", "O caminho do arquivo ficou longo demais. Escolha uma pasta mais "
                           "curta em “Salvar em”."),
    ("Errno 36", "O caminho do arquivo ficou longo demais. Escolha uma pasta mais curta em "
                 "“Salvar em”."),
    ("WinError 206", "O caminho do arquivo ficou longo demais. Escolha uma pasta mais curta "
                     "em “Salvar em”."),
    ("Private video", "Vídeo privado."),
    ("Sign in to confirm your age", "Vídeo com restrição de idade (o YouTube exige login)."),
    ("Sign in to confirm you", "O YouTube pediu verificação anti-robô. Espere um pouco e "
                               "tente de novo, ou atualize o motor."),
    ("members-only", "Vídeo exclusivo para membros do canal."),
    ("This live event will begin", "A live ainda não começou."),
    ("Video unavailable", "Vídeo indisponível (removido ou bloqueado na sua região)."),
    ("Requested format is not available", "Formato indisponível para esse vídeo. "
                                          "Tente outra qualidade."),
    ("Unsupported URL", "Esse link não é de um vídeo suportado."),
    ("is not a valid URL", "Esse link não é válido."),
    ("HTTP Error 429", "Muitos pedidos seguidos ao site (erro 429). Espere alguns minutos."),
    ("HTTP Error 404", "Link não encontrado (erro 404)."),
    ("HTTP Error 403", "Acesso negado pelo site (erro 403). Tente atualizar o motor."),
    ("No space left", "Disco cheio."),
    ("Errno 28", "Disco cheio."),
    ("Permission denied", "Sem permissão para gravar na pasta escolhida."),
    ("Errno 13", "Sem permissão para gravar na pasta escolhida."),
    ("getaddrinfo failed", "Sem conexão com a internet."),
    ("Name or service not known", "Sem conexão com a internet."),
    ("timed out", "A conexão demorou demais. Verifique a internet."),
    ("Unable to download webpage", "Não consegui acessar o link. Verifique a internet."),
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


# ----- configuração ----------------------------------------------------------

def _valor_ok(chave, valor, padrao) -> bool:
    if isinstance(padrao, bool):
        return isinstance(valor, bool)
    if isinstance(padrao, (int, float)):
        return isinstance(valor, (int, float)) and not isinstance(valor, bool)
    if not isinstance(valor, type(padrao)):
        return False
    permitidos = {"modo": ("Vídeo", "Áudio"), "qualidade": QUALIDADES, "kbps": KBPS,
                  "login": LOGINS}
    return valor in permitidos.get(chave, (valor,))


def carregar_config(caminho: Path, padrao: dict) -> dict:
    """Lê o config.json; qualquer valor ausente, do tipo errado ou fora da lista volta
    para o padrão. Chaves desconhecidas são descartadas."""
    cfg = dict(padrao)
    try:
        lido = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    if isinstance(lido, dict):
        for chave, p in padrao.items():
            if chave in lido and _valor_ok(chave, lido[chave], p):
                cfg[chave] = lido[chave]
        for chave in ("versao_nova",):            # opcionais, sem padrão
            if isinstance(lido.get(chave), str):
                cfg[chave] = lido[chave]
    return cfg


class TravaInstancia:
    """Garante uma janela do app por vez (duas gravariam o mesmo config e o mesmo motor)."""

    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)
        self._arq = None

    def adquirir(self) -> bool:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        arq = open(self.caminho, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                arq.seek(0)
                msvcrt.locking(arq.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(arq.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            arq.close()
            return False
        self._arq = arq
        return True

    def liberar(self) -> None:
        if self._arq is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self._arq.seek(0)
                msvcrt.locking(self._arq.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._arq.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._arq.close()
        self._arq = None


_PARCIAL = re.compile(r"(\.part|\.ytdl|\.f[\w-]+\.\w+|\.f[\w-]+\.\w+\.part)$", re.I)


def limpar_parciais(pasta: Path, ids) -> list[Path]:
    """Apaga sobras de downloads interrompidos (.part, .ytdl, partes .f137.mp4) dos vídeos
    `ids`, na pasta e nas subpastas de playlist. Nunca toca em arquivos completos."""
    ids = {i for i in ids if i}
    pasta = Path(pasta)
    if not ids or not pasta.is_dir():
        return []
    apagados = []
    candidatos = [p for p in pasta.iterdir() if p.is_file()]
    for sub in (p for p in pasta.iterdir() if p.is_dir()):
        candidatos += [p for p in sub.iterdir() if p.is_file()]
    for arq in candidatos:
        if (any(f"[{cortar_bytes(i, BYTES_ID)}]" in arq.name for i in ids)
                and _PARCIAL.search(arq.name)):
            try:
                arq.unlink()
                apagados.append(arq)
            except OSError:
                pass
    return apagados


# ----- execução ------------------------------------------------------------

@dataclass
class Resultado:
    codigo: int = 0
    cancelado: bool = False
    arquivos: list[str] = field(default_factory=list)
    erros: list[str] = field(default_factory=list)
    ids: set[str] = field(default_factory=set)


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
        if not self._esperar_motor():
            res.cancelado = True
            return res
        try:
            if self._cancelado:
                res.cancelado = True
                return res
            self.pasta.mkdir(parents=True, exist_ok=True)
            self.proc = motor.abrir_processo(self.args)
            if self._cancelado:                 # cancelou enquanto o processo abria
                motor.encerrar(self.proc)
            for linha in self.proc.stdout:
                tipo, dados = interpretar_linha(linha)
                if tipo == "info" and isinstance(dados, dict) and dados.get("id"):
                    res.ids.add(dados["id"])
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
        finally:
            motor.TRAVA.release()

    def _esperar_motor(self) -> bool:
        """Espera uma atualização do motor terminar. False = cancelado enquanto esperava."""
        if motor.TRAVA.acquire(blocking=False):
            return True
        self.ao_evento("aguardando", {})
        while not motor.TRAVA.acquire(timeout=0.25):
            if self._cancelado:
                return False
        return True

    def cancelar(self):
        self._cancelado = True
        if self.proc is not None:
            motor.encerrar(self.proc)


# ----- linha de comando ------------------------------------------------------

def cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="nucleo.py", description="Baixa vídeos/áudios do YouTube, Instagram, TikTok e outros.")
    p.add_argument("urls", nargs="+")
    p.add_argument("--audio", action="store_true", help="só o áudio, em MP3")
    p.add_argument("--qualidade", default="Melhor", choices=QUALIDADES)
    p.add_argument("--kbps", default="192", choices=KBPS, help="qualidade do MP3")
    p.add_argument("--pasta", default=str(PASTA_PADRAO))
    p.add_argument("--playlist", action="store_true", help="baixar a playlist inteira")
    p.add_argument("--legendas", action="store_true", help="embutir legendas pt/en")
    p.add_argument("--compativel", action="store_true", help="preferir H.264")
    p.add_argument("--firefox", action="store_true",
                   help="usar o login do Firefox (Instagram, X, Facebook, Threads)")
    p.add_argument("--cookies", help="arquivo cookies.txt com o login dos sites")
    a = p.parse_args(argv)

    m = motor.localizar()
    if m is None:
        print("Motor não encontrado. Rode: pip install -r requirements-motor.txt")
        return 2
    login = "arquivo" if a.cookies else ("firefox" if a.firefox else "nenhum")
    op = Opcoes(Path(a.pasta), a.audio, a.qualidade, a.playlist, a.legendas, a.compativel,
                a.kbps, login, Path(a.cookies) if a.cookies else None)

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
