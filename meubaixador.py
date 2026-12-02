"""
MeuBaixador — interface (CustomTkinter, mesmo visual do Meu Soundpad).

Cole links no topo; eles entram na fila e são baixados um de cada vez, cada um com as
opções que estavam marcadas no painel da direita quando foi adicionado.
"""
from __future__ import annotations

import itertools
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

import motor
import nucleo
from boas_vindas import BoasVindas
from tema import (ACENTO, ACENTO_ESCURO, ANDAMENTO, APAGADO, BORDA, BORDA_CLARA, ERRO,
                  FAMILIA, FUNDO, PAINEL, PERIGO, PERIGO_ESCURO, SUCESSO, TEXTO, TEXTO_SUAVE,
                  aplicar_icone, fonte)

try:
    from tkinterdnd2 import DND_TEXT, TkinterDnD
except Exception:  # arrastar e soltar é opcional
    DND_TEXT = TkinterDnD = None

ARQ_CONFIG = motor.PASTA_DADOS / "config.json"
ARQ_LOG = motor.PASTA_DADOS / "meubaixador.log"
ARQ_TRAVA = motor.PASTA_DADOS / "instancia.lock"
ARQ_COOKIES = motor.PASTA_DADOS / "cookies.txt"     # login importado; nunca vai para o log
URL_REPO = f"https://github.com/{nucleo.REPOSITORIO}"
log = logging.getLogger("meubaixador")

# Estados de um item da fila
NA_FILA, BAIXANDO, CONCLUIDO, FALHOU, CANCELADO = "fila", "baixando", "ok", "erro", "cancelado"
TEXTO_ESTADO = {NA_FILA: "Na fila", BAIXANDO: "Baixando…", CONCLUIDO: "✓ Concluído",
                FALHOU: "✕ Erro", CANCELADO: "Cancelado"}

PADRAO = {"pasta": str(nucleo.PASTA_PADRAO), "modo": "Vídeo", "qualidade": "1080",
          "playlist": False, "legendas": False, "compativel": True, "kbps": "192",
          "auto": True, "abrir_ao_terminar": False, "atualizar_auto": True,
          "ultima_verificacao": 0, "boas_vindas_vista": False, "login": "nenhum"}
NOMES_LOGIN = {"nenhum": "Não usar", "firefox": "Login do Firefox",
               "arquivo": "Arquivo cookies.txt"}
UM_DIA = 20 * 3600


def configurar_log():
    try:
        h = RotatingFileHandler(ARQ_LOG, maxBytes=500_000, backupCount=1, encoding="utf-8")
    except OSError:
        return
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)


def versao_maior(a: str, b: str) -> bool:
    """True se a versão a ("v1.2.0") for mais nova que b."""
    def partes(v):
        return tuple(int(x) for x in v.lstrip("vV").split(".") if x.isdigit())
    try:
        return partes(a) > partes(b)
    except ValueError:
        return False


@dataclass
class Item:
    id: str
    url: str
    op: nucleo.Opcoes
    titulo: str = ""
    estado: str = NA_FILA
    detalhe: str = ""
    arquivos: list = field(default_factory=list)
    ids: set = field(default_factory=set)        # ids dos vídeos (para limpar .part)


class App:
    def __init__(self, root):
        self.root = root
        self.fila = queue.Queue()          # tarefas vindas de outras threads
        self.itens: dict[str, Item] = {}
        self._ids = itertools.count(1)
        self._trabalhando = False
        self._cancelar = threading.Event()
        self._atual: Item | None = None
        self._execucao: nucleo.Execucao | None = None
        self._salvar_agendado = None
        self._janela_config = None
        self._boas_vindas = None
        self.config = self._ler_config()
        self.motor = motor.localizar()

        root.title("MeuBaixador")
        root.geometry("980x680")
        root.minsize(840, 620)

        self._montar_interface()
        root.protocol("WM_DELETE_WINDOW", self.sair)
        self._processar_fila()

        if self.motor is None or not self.config["boas_vindas_vista"]:
            root.after(400, self.mostrar_boas_vindas)
        else:
            root.after(1500, self._verificar_atualizacoes)

    # ----- configuração ---------------------------------------------------

    def _ler_config(self):
        cfg = nucleo.carregar_config(ARQ_CONFIG, PADRAO)
        if not versao_maior(cfg.get("versao_nova") or "0", nucleo.VERSAO):
            cfg.pop("versao_nova", None)   # já atualizou
        return cfg

    def _agendar_salvar(self):
        if self._salvar_agendado:
            self.root.after_cancel(self._salvar_agendado)
        self._salvar_agendado = self.root.after(600, self._salvar_config)

    def _salvar_config(self):
        self._salvar_agendado = None
        self.config.update({
            "pasta": self.var_pasta.get(), "modo": self.var_modo.get(),
            "qualidade": self.var_qualidade.get(), "playlist": self.var_playlist.get(),
            "legendas": self.var_legendas.get(), "compativel": self.var_compat.get(),
            "kbps": self.var_kbps.get(), "auto": self.var_auto.get(),
            "abrir_ao_terminar": self.var_abrir.get(),
            "atualizar_auto": self.var_atualizar_auto.get(), "login": self.var_login.get(),
        })
        try:
            ARQ_CONFIG.write_text(json.dumps(self.config, indent=2, ensure_ascii=False),
                                  encoding="utf-8")
        except OSError:
            log.exception("Falha ao salvar a configuração")

    # ----- interface ------------------------------------------------------

    def _criar_variaveis(self):
        c = self.config
        self.var_pasta = tk.StringVar(value=c["pasta"])
        self.var_modo = tk.StringVar(value=c["modo"])
        self.var_qualidade = tk.StringVar(value=c["qualidade"])
        self.var_playlist = tk.BooleanVar(value=c["playlist"])
        self.var_legendas = tk.BooleanVar(value=c["legendas"])
        self.var_compat = tk.BooleanVar(value=c["compativel"])
        self.var_kbps = tk.StringVar(value=c["kbps"])
        self.var_auto = tk.BooleanVar(value=c["auto"])
        self.var_abrir = tk.BooleanVar(value=c["abrir_ao_terminar"])
        self.var_atualizar_auto = tk.BooleanVar(value=c["atualizar_auto"])
        self.var_login = tk.StringVar(value=c["login"])
        for var in (self.var_pasta, self.var_modo, self.var_qualidade, self.var_playlist,
                    self.var_legendas, self.var_compat, self.var_kbps, self.var_auto,
                    self.var_abrir, self.var_atualizar_auto, self.var_login):
            var.trace_add("write", lambda *a: self._agendar_salvar())
        self.var_modo.trace_add("write", lambda *a: self._ajustar_modo())
        self.var_pasta.trace_add("write", lambda *a: self._mostrar_pasta())

    def _montar_interface(self):
        self._criar_variaveis()
        self.root.configure(fg_color=FUNDO)

        # Barra de baixo (criada primeiro para nunca ser empurrada para fora)
        rodape = ctk.CTkFrame(self.root, fg_color=PAINEL, corner_radius=0, height=48)
        rodape.pack(fill="x", side="bottom")
        self.btn_cancelar = ctk.CTkButton(
            rodape, text="■  Cancelar", width=120, fg_color=BORDA, hover_color=PERIGO_ESCURO,
            font=fonte(13, "bold"), command=self.cancelar, state="disabled")
        self.btn_cancelar.pack(side="right", padx=(8, 16), pady=8)
        ctk.CTkButton(rodape, text="Limpar concluídos", width=130, fg_color=BORDA,
                      hover_color=BORDA_CLARA, font=fonte(12),
                      command=self.limpar_concluidos).pack(side="right", pady=8)
        self.barra = ctk.CTkProgressBar(rodape, width=180, height=8, progress_color=ACENTO,
                                        fg_color=BORDA)
        self.barra.set(0)
        self.barra.pack(side="right", padx=16)
        self.lbl_status = ctk.CTkLabel(rodape, text="Cole um link de vídeo para começar.",
                                       anchor="w", text_color=TEXTO_SUAVE, font=fonte(12))
        self.lbl_status.pack(side="left", fill="x", expand=True, padx=16, pady=10)

        # Topo: campo do link e ações
        topo = ctk.CTkFrame(self.root, fg_color="transparent")
        topo.pack(fill="x", padx=16, pady=(16, 8))
        self.entrada = ctk.CTkEntry(
            topo, height=38, font=fonte(13), fg_color=PAINEL, border_color=BORDA,
            placeholder_text="Cole o link do vídeo: YouTube, Instagram, TikTok, X…  "
                             "(Ctrl+V e Enter)")
        self.entrada.pack(side="left", fill="x", expand=True)
        self.entrada.bind("<Return>", lambda e: self.adicionar_da_entrada())
        botao_topo = dict(height=38, font=fonte(13), fg_color=PAINEL, hover_color=BORDA,
                          border_width=1, border_color=BORDA)
        ctk.CTkButton(topo, text="?", width=38, command=self.mostrar_boas_vindas,
                      **botao_topo).pack(side="right", padx=(8, 0))
        ctk.CTkButton(topo, text="⚙  Configurações", width=140,
                      command=self.abrir_configuracoes, **botao_topo).pack(side="right", padx=(8, 0))
        ctk.CTkButton(topo, text="Colar", width=80, command=self.colar,
                      **botao_topo).pack(side="right", padx=(8, 0))
        ctk.CTkButton(topo, text="+  Adicionar", width=130, height=38, font=fonte(13, "bold"),
                      fg_color=ACENTO, hover_color=ACENTO_ESCURO,
                      command=self.adicionar_da_entrada).pack(side="right", padx=(8, 0))

        corpo = ctk.CTkFrame(self.root, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(0, weight=1)

        # Fila de downloads
        quadro_lista = ctk.CTkFrame(corpo, fg_color=PAINEL, corner_radius=10)
        quadro_lista.grid(row=0, column=0, sticky="nsew")
        estilo = ttk.Style()
        estilo.theme_use("clam")
        estilo.configure("Fila.Treeview", background=PAINEL, fieldbackground=PAINEL,
                         foreground=TEXTO, rowheight=self._px(36), borderwidth=0,
                         relief="flat",
                         bordercolor=PAINEL, lightcolor=PAINEL, darkcolor=PAINEL,
                         font=(FAMILIA, 11))
        estilo.configure("Fila.Treeview.Heading", background=PAINEL, foreground=TEXTO_SUAVE,
                         relief="flat", borderwidth=0, font=(FAMILIA, 10, "bold"),
                         padding=(8, 8))
        estilo.map("Fila.Treeview", background=[("selected", ACENTO_ESCURO)],
                   foreground=[("selected", "white")])
        estilo.map("Fila.Treeview.Heading", background=[("active", PAINEL)])
        self.lista = ttk.Treeview(quadro_lista, columns=("titulo", "site", "formato", "estado"),
                                  show="headings", selectmode="extended", style="Fila.Treeview")
        self.lista.heading("titulo", text="VÍDEO", anchor="w")
        self.lista.heading("site", text="SITE", anchor="center")
        self.lista.heading("formato", text="FORMATO", anchor="center")
        self.lista.heading("estado", text="STATUS", anchor="center")
        self.lista.column("titulo", width=320, anchor="w")
        self.lista.column("site", width=self._px(95), anchor="center", stretch=False)
        self.lista.column("formato", width=self._px(140), anchor="center", stretch=False)
        self.lista.column("estado", width=self._px(175), anchor="center", stretch=False)
        self.lista.tag_configure(BAIXANDO, foreground=ANDAMENTO)
        self.lista.tag_configure(CONCLUIDO, foreground=SUCESSO)
        self.lista.tag_configure(FALHOU, foreground=ERRO)
        self.lista.tag_configure(CANCELADO, foreground=APAGADO)
        barra = ctk.CTkScrollbar(quadro_lista, command=self.lista.yview)
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        barra.pack(side="right", fill="y", padx=4, pady=8)
        self.lista.bind("<<TreeviewSelect>>", lambda e: self._ao_selecionar())
        self.lista.bind("<Double-1>", lambda e: self.abrir_local())
        self.lista.bind("<Delete>", lambda e: self.remover_selecionados())
        self.lista.bind("<Button-3>", self._menu_contexto)

        # Aviso de lista vazia, por cima da Treeview
        self.lbl_vazio = ctk.CTkLabel(
            quadro_lista, text="A fila está vazia\n\nCole um link no campo acima"
            + (" ou arraste-o para cá" if TkinterDnD else ""),
            text_color=APAGADO, font=fonte(13), fg_color=PAINEL)
        self.lbl_vazio.place(relx=0.5, rely=0.5, anchor="center")

        if TkinterDnD is not None:
            for alvo in (self.lista, self.lbl_vazio):
                alvo.drop_target_register(DND_TEXT)
                alvo.dnd_bind("<<Drop>>", self._ao_soltar)

        # Painel de opções (valem para os próximos links adicionados)
        painel = ctk.CTkFrame(corpo, fg_color=PAINEL, corner_radius=10, width=280)
        painel.grid(row=0, column=1, sticky="ns", padx=(12, 0))
        painel.pack_propagate(False)
        self.btn_baixar = ctk.CTkButton(
            painel, text="↓  Baixar fila", height=40, font=fonte(14, "bold"),
            fg_color=ACENTO, hover_color=ACENTO_ESCURO, command=self.iniciar)
        self.btn_baixar.pack(side="bottom", fill="x", padx=16, pady=16)
        ctk.CTkLabel(painel, text="Opções do download", font=fonte(15, "bold"),
                     anchor="w").pack(fill="x", padx=16, pady=(16, 0))
        ctk.CTkLabel(painel, text="Valem para os próximos links", text_color=TEXTO_SUAVE,
                     font=fonte(12), anchor="w").pack(fill="x", padx=16)

        def rotulo(texto, topo=12):
            ctk.CTkLabel(painel, text=texto, text_color=TEXTO_SUAVE, font=fonte(10, "bold"),
                         anchor="w").pack(fill="x", padx=16, pady=(topo, 4))

        rotulo("FORMATO")
        ctk.CTkSegmentedButton(
            painel, values=["Vídeo", "Áudio"], variable=self.var_modo, height=34,
            font=fonte(13), fg_color=BORDA, unselected_color=BORDA,
            unselected_hover_color=BORDA_CLARA, selected_color=ACENTO,
            selected_hover_color=ACENTO_ESCURO).pack(fill="x", padx=16)

        self.lbl_qualidade = ctk.CTkLabel(painel, text="QUALIDADE MÁXIMA", text_color=TEXTO_SUAVE,
                                          font=fonte(10, "bold"), anchor="w")
        self.lbl_qualidade.pack(fill="x", padx=16, pady=(12, 4))
        self.menu_qualidade = ctk.CTkOptionMenu(
            painel, values=nucleo.QUALIDADES, variable=self.var_qualidade, height=32,
            dynamic_resizing=False, fg_color=BORDA, button_color=BORDA,
            button_hover_color=BORDA_CLARA, font=fonte(13))
        self.menu_qualidade.pack(fill="x", padx=16)

        rotulo("EXTRAS")
        ctk.CTkSwitch(painel, text="Baixar a playlist inteira", variable=self.var_playlist,
                      font=fonte(13)).pack(anchor="w", padx=16)
        self.sw_legendas = ctk.CTkSwitch(painel, text="Embutir legendas (pt/en)",
                                         variable=self.var_legendas, font=fonte(13))
        self.sw_legendas.pack(anchor="w", padx=16, pady=(8, 0))
        self.sw_compat = ctk.CTkSwitch(painel, text="Máx. compatibilidade (H.264)",
                                       variable=self.var_compat, font=fonte(13))
        self.sw_compat.pack(anchor="w", padx=16, pady=(8, 0))

        rotulo("SALVAR EM", topo=14)
        self.lbl_pasta = ctk.CTkLabel(painel, text="", font=fonte(12), anchor="w",
                                      wraplength=245, justify="left")
        self.lbl_pasta.pack(fill="x", padx=16)
        linha = ctk.CTkFrame(painel, fg_color="transparent")
        linha.pack(fill="x", padx=16, pady=(6, 0))
        linha.columnconfigure((0, 1), weight=1)
        ctk.CTkButton(linha, text="Escolher…", height=32, font=fonte(12), fg_color=BORDA,
                      hover_color=BORDA_CLARA, command=self.escolher_pasta
                      ).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(linha, text="Abrir pasta", height=32, font=fonte(12), fg_color=BORDA,
                      hover_color=BORDA_CLARA, command=self.abrir_pasta
                      ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.root.bind("<Control-v>", self._ctrl_v)
        self.root.bind("<Control-V>", self._ctrl_v)
        self._ajustar_modo()
        self._mostrar_pasta()

    def _px(self, n: int) -> int:
        """Converte pixels para a escala do Windows (125%, 150%…). O ttk não escala sozinho."""
        try:
            return round(n * ctk.ScalingTracker.get_window_scaling(self.root))
        except Exception:
            return n

    def _ajustar_modo(self):
        audio = self.var_modo.get() == "Áudio"
        estado = "disabled" if audio else "normal"
        self.sw_legendas.configure(state=estado)
        self.sw_compat.configure(state=estado)
        if audio:
            self.lbl_qualidade.configure(text="QUALIDADE DO MP3 (kbps)")
            self.menu_qualidade.configure(values=nucleo.KBPS, variable=self.var_kbps)
        else:
            self.lbl_qualidade.configure(text="QUALIDADE MÁXIMA")
            self.menu_qualidade.configure(values=nucleo.QUALIDADES, variable=self.var_qualidade)

    def _mostrar_pasta(self):
        p = str(nucleo.pasta_valida(self.var_pasta.get()))
        self.lbl_pasta.configure(text=p if len(p) <= 60 else "…" + p[-58:])

    def status(self, texto):
        texto = " ".join(str(texto).split())
        self.lbl_status.configure(text=texto if len(texto) <= 110 else texto[:108] + "…")

    # ----- boas-vindas e motor ----------------------------------------------

    def mostrar_boas_vindas(self):
        if self._boas_vindas is not None and self._boas_vindas.janela.winfo_exists():
            self._boas_vindas.janela.lift()
            return
        preparar = self.motor is None and motor.pode_preparar()
        if self.motor is None and not preparar:
            messagebox.showerror(
                "MeuBaixador", "Motor de download não encontrado.\n\n"
                "Rode o abrir.bat (ele instala tudo) ou:\n"
                "pip install -r requirements-motor.txt")
        self._boas_vindas = BoasVindas(self.root, preparar, self._boas_vindas_fechou)

    def _boas_vindas_fechou(self, pronto):
        self._boas_vindas = None
        self.config["boas_vindas_vista"] = True
        self._agendar_salvar()
        if self.motor is None:
            self.motor = motor.localizar()
        if self.motor is None:
            self.status("O motor ainda não foi preparado. Clique em ? para tentar de novo.")
        else:
            self.status("Pronto! Cole um link de vídeo para começar.")
            self.root.after(1500, self._verificar_atualizacoes)
        self.entrada.focus_set()

    def _verificar_atualizacoes(self):
        """Uma vez por dia: atualiza o yt-dlp (no .exe) e vê se há versão nova do app."""
        agora = time.time()
        if agora - self.config.get("ultima_verificacao", 0) < UM_DIA:
            return
        m = self.motor

        def marcar_dia():
            self.config["ultima_verificacao"] = agora
            self._agendar_salvar()

        def trabalho():
            if m is not None and m.modo == "binario" and self.var_atualizar_auto.get():
                # esperar=False: se um download já começou, não troca o yt-dlp agora
                ok, msg = motor.atualizar(m, esperar=False)
                log.info("Atualização automática do motor: %s %s", ok, msg)
                if not ok and "em uso" in msg:
                    return self.fila.put(lambda: self.root.after(10 * 60_000,
                                                                 self._verificar_atualizacoes))
            self.fila.put(marcar_dia)
            try:
                req = urllib.request.Request(
                    f"https://api.github.com/repos/{nucleo.REPOSITORIO}/releases/latest",
                    headers={"User-Agent": "MeuBaixador"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    tag = json.load(r).get("tag_name", "")
            except Exception:
                return
            if versao_maior(tag, nucleo.VERSAO):
                self.fila.put(lambda: self.status(
                    f"Versão nova disponível: {tag}. Veja em Configurações → Sobre."))
                self.config["versao_nova"] = tag

        threading.Thread(target=trabalho, daemon=True).start()

    # ----- adicionar links ------------------------------------------------

    def _ctrl_v(self, evento):
        # Dentro do campo, deixa o Ctrl+V normal; fora dele, adiciona direto à fila
        if evento.widget is self.entrada._entry or not isinstance(evento.widget, tk.Misc):
            return None
        if str(evento.widget.winfo_toplevel()) != str(self.root):
            return None
        self.colar()
        return "break"

    def colar(self):
        try:
            texto = self.root.clipboard_get()
        except tk.TclError:
            texto = ""
        if not self.adicionar(nucleo.separar_links(texto)):
            self.status("A área de transferência não tem nenhum link.")

    def adicionar_da_entrada(self):
        texto = self.entrada.get()
        if not texto.strip():
            return self.colar()
        if self.adicionar(nucleo.separar_links(texto)):
            self.entrada.delete(0, "end")
        else:
            self.status("Isso não parece um link. Copie o endereço do vídeo no navegador.")

    def _ao_soltar(self, evento):
        if not self.adicionar(nucleo.separar_links(evento.data)):
            self.status("Nenhum link encontrado no que foi solto.")
        return evento.action

    def opcoes_atuais(self) -> nucleo.Opcoes:
        return nucleo.Opcoes(
            pasta=nucleo.pasta_valida(self.var_pasta.get()), audio=self.var_modo.get() == "Áudio",
            qualidade=self.var_qualidade.get(), playlist=self.var_playlist.get(),
            legendas=self.var_legendas.get(), compativel=self.var_compat.get(),
            kbps=self.var_kbps.get(), login=self.var_login.get(), cookies=ARQ_COOKIES)

    def adicionar(self, links: list[str]) -> int:
        if not links:
            return 0
        avisos, adicionados = [], 0
        for url in map(nucleo.normalizar_link, links):
            if nucleo.tipo_de_link(url) == "perfil" and not self.var_playlist.get() and not \
                    messagebox.askyesno(
                        "MeuBaixador", f"Este link é de um perfil ou canal inteiro:\n\n{url}\n\n"
                        "Baixar TODOS os vídeos dele? Pode ser muita coisa.", parent=self.root):
                continue
            op, aviso = nucleo.ajustar_opcoes(url, self.opcoes_atuais())
            adicionados += 1
            if aviso:
                avisos.append(aviso)
            item = Item(id=str(next(self._ids)), url=url, op=op)
            self.itens[item.id] = item
            self.lista.insert("", "end", iid=item.id, values=self._valores(item))
        if not adicionados:
            self.status("Nada adicionado.")
            return len(links)          # os links eram válidos; o usuário só desistiu
        self.lbl_vazio.place_forget()
        self.status(avisos[0] if avisos else f"{adicionados} link(s) adicionado(s) à fila.")
        if self.var_auto.get():
            self.iniciar()
        return len(links)

    def _valores(self, item: Item):
        estado = (item.detalhe if item.estado == BAIXANDO and item.detalhe
                  else TEXTO_ESTADO[item.estado])
        return (item.titulo or item.url, nucleo.detectar_site(item.url), item.op.descricao, estado)

    def _atualizar_linha(self, item: Item):
        if self.lista.exists(item.id):
            self.lista.item(item.id, values=self._valores(item), tags=(item.estado,))

    # ----- fila de downloads ----------------------------------------------

    def iniciar(self):
        if self._trabalhando:
            return
        if self.motor is None:
            self.status("O motor de download não está pronto.")
            self.mostrar_boas_vindas()
            return
        if not any(i.estado == NA_FILA for i in self.itens.values()):
            pend = [i for i in self.itens.values() if i.estado in (FALHOU, CANCELADO)]
            if not pend:
                self.status("Nada na fila. Cole um link primeiro.")
                return
            for i in pend:            # "Baixar fila" de novo = tentar os que falharam
                self._resetar(i)
        self._trabalhando = True
        self._cancelar.clear()
        self.btn_cancelar.configure(state="normal", fg_color=PERIGO)
        self.btn_baixar.configure(state="disabled", text="Baixando…")
        threading.Thread(target=self._trabalhador, daemon=True).start()

    def _proximo(self):
        for iid in self.lista.get_children():
            item = self.itens.get(iid)
            if item and item.estado == NA_FILA:
                return item
        return None

    def _na_interface(self, funcao):
        """Executa `funcao` na thread da interface e devolve o resultado."""
        pronto, caixa = threading.Event(), []
        self.fila.put(lambda: (caixa.append(funcao()), pronto.set()))
        pronto.wait()
        return caixa[0]

    def _trabalhador(self):
        teve_erro = False
        while not self._cancelar.is_set():
            item = self._na_interface(self._proximo)
            if item is None:
                break
            self._atual = item
            item.estado, item.detalhe = BAIXANDO, "Preparando…"
            self.fila.put(lambda i=item: (self._atualizar_linha(i), self.barra.set(0),
                                          self.status(f"Baixando: {i.titulo or i.url}")))
            teve_erro |= not self._baixar_item(item)
        self._atual = self._execucao = None
        self.fila.put(lambda: self._terminou(teve_erro))

    def _baixar_item(self, item: Item) -> bool:
        info = {}

        def evento(tipo, d):
            if tipo == "aguardando":
                item.detalhe = "Aguardando…"
                return self.fila.put(lambda: (
                    self._atualizar_linha(item),
                    self.status("Esperando a atualização do motor terminar…")))
            if tipo == "info":
                info.clear()
                info.update(d)
                if d.get("id"):
                    item.ids.add(d["id"])
                titulo = d.get("playlist_title") if item.op.playlist else d.get("title")
                item.titulo = titulo or d.get("title") or item.titulo
                return self.fila.put(lambda: self._atualizar_linha(item))
            prefixo = ""
            if item.op.playlist and info.get("playlist_index"):
                prefixo = f"{info['playlist_index']}/{info.get('n_entries') or '?'} · "
            nome = info.get("title") or item.titulo or item.url
            if tipo == "progresso" and d.get("status") == "downloading":
                tot = d.get("total_bytes") or d.get("total_bytes_estimate")
                frac = min((d.get("downloaded_bytes") or 0) / tot, 1) if tot else 0
                partes = [f"{frac * 100:.1f}% de {nucleo.fmt_bytes(tot)}"]
                if d.get("speed"):
                    partes.append(f"{nucleo.fmt_bytes(d['speed'])}/s")
                if d.get("eta") is not None:
                    partes.append(f"faltam {nucleo.fmt_tempo(d['eta'])}")
                item.detalhe = f"{prefixo}{frac * 100:.0f}%"
                texto = f"{nome} — " + "  •  ".join(partes)
            elif tipo == "etapa" and d.get("status") == "started":
                frac, item.detalhe = 1.0, f"{prefixo}Processando…"
                texto = f"{nome} — finalizando ({d.get('postprocessor', '')})…"
            else:
                return
            self.fila.put(lambda: (self._atualizar_linha(item), self.barra.set(frac),
                                   self.status(texto)))

        def registrar(texto):
            log.info("%s | %s", item.url, texto)

        try:
            exe = nucleo.Execucao(item.url, item.op, self.motor, evento, registrar)
            self._execucao = exe
            if self._cancelar.is_set():
                raise InterruptedError
            r = exe.rodar()
            item.arquivos = r.arquivos
            if r.cancelado:
                item.estado, item.detalhe = CANCELADO, "Cancelado"
            elif r.arquivos:
                item.estado = CONCLUIDO
                item.detalhe = (f"{len(r.erros)} vídeo(s) da playlist indisponível(is)"
                                if r.erros else "")
            else:
                item.estado = FALHOU
                item.detalhe = (nucleo.erro_amigavel(r.erros[-1]) if r.erros
                                else "O download não gerou nenhum arquivo.")
        except InterruptedError:
            item.estado, item.detalhe = CANCELADO, "Cancelado"
        except Exception as e:  # noqa: BLE001
            log.exception("Falha em %s", item.url)
            item.estado, item.detalhe = FALHOU, nucleo.erro_amigavel(str(e))
        self.fila.put(lambda: self._atualizar_linha(item))
        return item.estado != FALHOU

    def _terminou(self, teve_erro):
        self._trabalhando = False
        self.btn_cancelar.configure(state="disabled", fg_color=BORDA)
        self.btn_baixar.configure(state="normal", text="↓  Baixar fila")
        if self._cancelar.is_set():
            self.status("Cancelado. Clique em “Baixar fila” para continuar de onde parou.")
            return
        self.barra.set(1)
        if teve_erro:
            self.status("Terminou, mas algum link falhou. Clique nele para ver o motivo.")
        else:
            self.status("Tudo baixado! Dê dois cliques num item para abrir a pasta.")
            if self.var_abrir.get():
                self.abrir_pasta()
        self.root.bell()

    def cancelar(self):
        if self._trabalhando:
            self._cancelar.set()
            if self._execucao is not None:
                self._execucao.cancelar()
            self.status("Cancelando…")

    def _resetar(self, item: Item):
        item.estado, item.detalhe, item.arquivos = NA_FILA, "", []
        self._atualizar_linha(item)

    # ----- ações sobre itens ----------------------------------------------

    def _selecionados(self):
        return [self.itens[i] for i in self.lista.selection() if i in self.itens]

    def _ao_selecionar(self):
        sel = self._selecionados()
        if len(sel) != 1:
            return
        item = sel[0]
        if item.estado == FALHOU:
            self.status(f"Erro: {item.detalhe}")
        elif item.estado == CONCLUIDO and item.arquivos:
            extra = f"  ({item.detalhe})" if item.detalhe else ""
            self.status(f"Salvo em: {item.arquivos[-1]}{extra}")
        else:
            self.status(item.url)

    def _menu_contexto(self, evento):
        iid = self.lista.identify_row(evento.y)
        if not iid:
            return
        if iid not in self.lista.selection():
            self.lista.selection_set(iid)
        menu = tk.Menu(self.root, tearoff=0, bg=PAINEL, fg=TEXTO, activebackground=ACENTO,
                       activeforeground="white", bd=0, font=(FAMILIA, 10))
        menu.add_command(label="Abrir local do arquivo", command=self.abrir_local)
        menu.add_command(label="Copiar link", command=self.copiar_link)
        menu.add_command(label="Tentar de novo", command=self.tentar_de_novo)
        menu.add_separator()
        menu.add_command(label="Remover da fila", command=self.remover_selecionados)
        try:
            menu.tk_popup(evento.x_root, evento.y_root)
        finally:
            menu.grab_release()

    def abrir_local(self):
        sel = self._selecionados()
        if not sel:
            return
        item = sel[0]
        arquivo = next((Path(a) for a in reversed(item.arquivos) if Path(a).exists()), None)
        if arquivo and sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(arquivo)])
        else:
            self._abrir(item.op.pasta_final)

    def copiar_link(self):
        links = [i.url for i in self._selecionados()]
        if links:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(links))
            self.status("Link copiado.")

    def tentar_de_novo(self):
        for item in self._selecionados():
            if item.estado != BAIXANDO:
                self._resetar(item)
        self.iniciar()

    def remover_selecionados(self):
        apagados = 0
        for item in self._selecionados():
            if item is self._atual:
                continue  # o que está baixando só sai depois de cancelar
            if item.estado != CONCLUIDO:
                apagados += len(nucleo.limpar_parciais(item.op.pasta_final, item.ids))
            self.lista.delete(item.id)
            del self.itens[item.id]
        if apagados:
            self.status(f"Removido. {apagados} arquivo(s) incompleto(s) apagado(s).")
        self._checar_vazio()

    def limpar_concluidos(self):
        for item in list(self.itens.values()):
            if item.estado == CONCLUIDO:
                self.lista.delete(item.id)
                del self.itens[item.id]
        self._checar_vazio()

    def _checar_vazio(self):
        if not self.itens:
            self.lbl_vazio.place(relx=0.5, rely=0.5, anchor="center")
            self.barra.set(0)

    # ----- pastas ---------------------------------------------------------

    def escolher_pasta(self):
        d = filedialog.askdirectory(initialdir=self.var_pasta.get(), parent=self.root)
        if d:
            self.var_pasta.set(str(Path(d)))

    def abrir_pasta(self):
        self._abrir(nucleo.pasta_valida(self.var_pasta.get()))

    def _abrir(self, caminho: Path, criar=True):
        try:
            if criar:
                caminho.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(caminho)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(caminho)])
        except OSError as e:
            messagebox.showwarning("MeuBaixador", f"Não consegui abrir:\n{e}")

    # ----- configurações --------------------------------------------------

    def abrir_configuracoes(self):
        if self._janela_config is not None and self._janela_config.winfo_exists():
            self._janela_config.lift()
            self._janela_config.focus()
            return
        janela = ctk.CTkToplevel(self.root, fg_color=FUNDO)
        self._janela_config = janela
        janela.title("Configurações")
        aplicar_icone(janela)
        janela.geometry("540x620")
        janela.minsize(500, 480)
        janela.transient(self.root)
        janela.after(200, janela.focus)

        corpo = ctk.CTkScrollableFrame(janela, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=8, pady=8)

        def secao(titulo):
            quadro = ctk.CTkFrame(corpo, fg_color=PAINEL, corner_radius=10)
            quadro.pack(fill="x", padx=8, pady=6)
            ctk.CTkLabel(quadro, text=titulo, font=fonte(13, "bold"),
                         anchor="w").pack(fill="x", padx=16, pady=(12, 4))
            return quadro

        def texto(quadro, t, topo=0):
            ctk.CTkLabel(quadro, text=t, text_color=TEXTO_SUAVE, font=fonte(12), anchor="w",
                         justify="left", wraplength=440).pack(fill="x", padx=16, pady=(topo, 0))

        quadro = secao("Fila")
        ctk.CTkSwitch(quadro, text="Começar a baixar assim que adicionar um link",
                      variable=self.var_auto, font=fonte(13)).pack(anchor="w", padx=16, pady=(4, 0))
        ctk.CTkSwitch(quadro, text="Abrir a pasta quando a fila terminar",
                      variable=self.var_abrir, font=fonte(13)).pack(anchor="w", padx=16, pady=(10, 14))

        quadro = secao("Áudio")
        texto(quadro, "Qualidade do MP3 (kbps)")
        ctk.CTkOptionMenu(quadro, values=nucleo.KBPS, variable=self.var_kbps,
                          dynamic_resizing=False, fg_color=BORDA, button_color=BORDA,
                          button_hover_color=BORDA_CLARA, height=32
                          ).pack(fill="x", padx=16, pady=(2, 14))

        quadro = secao("Login nos sites")
        texto(quadro, "Instagram, X, Facebook e Threads exigem login para a maioria dos vídeos. "
              "O app usa o seu login só nesses sites, e ele nunca sai deste computador.")
        # O botão mostra o nome amigável; var_login guarda a chave. Os dois andam juntos
        # também quando Importar/Apagar muda o login (antes o botão ficava desatualizado).
        var_nome_login = tk.StringVar(value=NOMES_LOGIN[self.var_login.get()])
        ctk.CTkSegmentedButton(
            quadro, values=list(NOMES_LOGIN.values()), height=32, font=fonte(12),
            fg_color=BORDA, unselected_color=BORDA, unselected_hover_color=BORDA_CLARA,
            selected_color=ACENTO, selected_hover_color=ACENTO_ESCURO,
            variable=var_nome_login,
            command=lambda nome: self._escolher_login(nome, lbl_login)
        ).pack(fill="x", padx=16, pady=(10, 0))
        rastro = self.var_login.trace_add(
            "write", lambda *a: var_nome_login.set(NOMES_LOGIN[self.var_login.get()]))
        janela.bind("<Destroy>", lambda e: e.widget is janela
                    and self.var_login.trace_remove("write", rastro), add="+")
        lbl_login = ctk.CTkLabel(quadro, text="", font=fonte(12), anchor="w", justify="left",
                                 wraplength=440)
        lbl_login.pack(fill="x", padx=16, pady=(8, 0))
        linha_login = ctk.CTkFrame(quadro, fg_color="transparent")
        linha_login.pack(fill="x", padx=16, pady=(8, 14))
        linha_login.columnconfigure((0, 1), weight=1)
        ctk.CTkButton(linha_login, text="Importar cookies.txt…", fg_color=BORDA,
                      hover_color=BORDA_CLARA, height=32, font=fonte(12),
                      command=lambda: self._importar_cookies(lbl_login)
                      ).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(linha_login, text="Apagar login salvo", fg_color=BORDA,
                      hover_color=BORDA_CLARA, height=32, font=fonte(12),
                      command=lambda: self._apagar_cookies(lbl_login)
                      ).grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self._mostrar_login(lbl_login)

        quadro = secao("Motor de download")
        modo = {"binario": "yt-dlp.exe oficial (pasta motor)",
                "python": "pacote Python (requirements-motor.txt)"}
        lbl_versao = ctk.CTkLabel(
            quadro, anchor="w", font=fonte(12),
            text=f"{modo.get(self.motor.modo, '?')} · versão …" if self.motor
            else "Não preparado")
        lbl_versao.pack(fill="x", padx=16)
        texto(quadro, "Os sites mudam com frequência. Se os downloads começarem a falhar, "
              "atualize o motor.", topo=2)
        sw = ctk.CTkSwitch(quadro, text="Atualizar automaticamente (1 vez por dia)",
                           variable=self.var_atualizar_auto, font=fonte(13))
        sw.pack(anchor="w", padx=16, pady=(10, 0))
        if not self.motor or self.motor.modo != "binario":
            sw.configure(state="disabled")
        btn = ctk.CTkButton(quadro, text="⟳  Atualizar agora", fg_color=BORDA,
                            hover_color=BORDA_CLARA, height=32)
        btn.configure(command=lambda: self.atualizar_motor(btn, lbl_versao))
        btn.pack(fill="x", padx=16, pady=(10, 14))
        if self.motor is None:
            btn.configure(text="Preparar motor", command=self.mostrar_boas_vindas)
        else:
            self._mostrar_versao_motor(lbl_versao)

        quadro = secao("Sobre")
        texto(quadro, f"MeuBaixador {nucleo.VERSAO} · licença MIT · código aberto")
        if self.config.get("versao_nova"):
            ctk.CTkLabel(quadro, text=f"Versão nova disponível: {self.config['versao_nova']}",
                         text_color=SUCESSO, font=fonte(12, "bold"), anchor="w"
                         ).pack(fill="x", padx=16, pady=(4, 0))
        texto(quadro, "Use com responsabilidade: baixe conteúdo seu, com licença livre ou para "
              "uso pessoal onde a lei permitir.", topo=4)
        linha = ctk.CTkFrame(quadro, fg_color="transparent")
        linha.pack(fill="x", padx=16, pady=(10, 14))
        linha.columnconfigure((0, 1, 2), weight=1)
        for col, (rot, cmd) in enumerate((
                ("Página do projeto", lambda: webbrowser.open(URL_REPO)),
                ("Reportar problema", lambda: webbrowser.open(URL_REPO + "/issues")),
                ("Ver registro", lambda: self._abrir_log()))):
            ctk.CTkButton(linha, text=rot, fg_color=BORDA, hover_color=BORDA_CLARA, height=32,
                          font=fonte(12), command=cmd
                          ).grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 4, 0))

    # ----- login nos sites (cookies) -------------------------------------------

    def _mostrar_login(self, rotulo):
        modo = self.var_login.get()
        if modo == "firefox":
            txt, cor = ("Entre no Instagram (e nos outros sites) pelo Firefox, uma vez. "
                        "Chrome e Edge não servem: eles protegem o login contra outros "
                        "programas."), TEXTO
        elif modo == "arquivo":
            if ARQ_COOKIES.exists():
                txt, cor = "✓ Arquivo cookies.txt importado.", SUCESSO
            else:
                txt, cor = ("Nenhum arquivo importado. Exporte um cookies.txt com uma extensão "
                            "como “Get cookies.txt LOCALLY” e clique em Importar."), ERRO
        else:
            txt, cor = "Sem login: posts que exigem conta vão dar erro.", TEXTO_SUAVE
        if rotulo.winfo_exists():
            rotulo.configure(text=txt, text_color=cor)

    def _escolher_login(self, nome, rotulo):
        self.var_login.set(next(k for k, v in NOMES_LOGIN.items() if v == nome))
        self._mostrar_login(rotulo)

    def _importar_cookies(self, rotulo):
        caminho = filedialog.askopenfilename(
            parent=self._janela_config or self.root, title="Escolha o arquivo cookies.txt",
            filetypes=[("cookies.txt", "*.txt"), ("Todos os arquivos", "*.*")])
        if not caminho:
            return
        erro = nucleo.validar_cookies(caminho)
        if erro:
            messagebox.showwarning("MeuBaixador", erro, parent=self._janela_config)
            return
        try:
            shutil.copyfile(caminho, ARQ_COOKIES)
        except OSError as e:
            messagebox.showwarning("MeuBaixador", f"Não consegui copiar o arquivo:\n{e}",
                                   parent=self._janela_config)
            return
        self.var_login.set("arquivo")
        self._mostrar_login(rotulo)
        self.status("Login importado. Você pode apagar o cookies.txt original.")

    def _apagar_cookies(self, rotulo):
        try:
            ARQ_COOKIES.unlink()
        except FileNotFoundError:
            pass
        except OSError as e:
            messagebox.showwarning("MeuBaixador", f"Não consegui apagar:\n{e}",
                                   parent=self._janela_config)
            return
        if self.var_login.get() == "arquivo":
            self.var_login.set("nenhum")
        self._mostrar_login(rotulo)
        self.status("Login salvo apagado.")

    def _mostrar_versao_motor(self, rotulo):
        m = self.motor

        def trabalho():
            v = motor.versao(m)
            modo = "yt-dlp.exe oficial" if m.modo == "binario" else "pacote Python"
            self.fila.put(lambda: rotulo.winfo_exists() and rotulo.configure(
                text=f"yt-dlp {v} · {modo}"))
        threading.Thread(target=trabalho, daemon=True).start()

    def _abrir_log(self):
        if ARQ_LOG.exists():
            self._abrir(ARQ_LOG, criar=False)
        else:
            self.status("Nenhum registro ainda.")

    def atualizar_motor(self, botao, rotulo):
        if self._trabalhando:
            self.status("Espere a fila terminar para atualizar.")
            return
        botao.configure(state="disabled", text="Atualizando…")
        self.status("Atualizando o motor…")
        m = self.motor

        def trabalho():
            ok, msg = motor.atualizar(m)
            log.info("Atualização manual do motor: %s %s", ok, msg)

            def fim():
                if botao.winfo_exists():
                    botao.configure(state="normal", text="⟳  Atualizar agora")
                    self._mostrar_versao_motor(rotulo)
                self.status("Motor atualizado." if ok else
                            "Não consegui atualizar. Veja o registro em Configurações → Sobre.")
            self.fila.put(fim)

        threading.Thread(target=trabalho, daemon=True).start()

    # ----- laço de eventos ------------------------------------------------

    def _processar_fila(self):
        try:
            while True:
                self.fila.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(80, self._processar_fila)

    def sair(self):
        if self._trabalhando and not messagebox.askyesno(
                "MeuBaixador", "Ainda há um download em andamento. Sair mesmo assim?"):
            return
        self.cancelar()
        self._salvar_config()
        self.root.destroy()


if TkinterDnD is not None:
    class Janela(ctk.CTk, TkinterDnD.DnDWrapper):
        """Janela do CustomTkinter com suporte a arrastar e soltar."""

        def __init__(self):
            super().__init__()
            self.TkdndVersion = TkinterDnD._require(self)
else:
    Janela = ctk.CTk


def aplicar_tema():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    tema = ctk.ThemeManager.theme
    for widget, chaves in (("CTkSlider", ("button_color",)), ("CTkSwitch", ("progress_color",))):
        for chave in chaves:
            tema[widget][chave] = [ACENTO, ACENTO]
    for widget in ("CTkSlider", "CTkSwitch"):
        tema[widget]["button_hover_color"] = [ACENTO_ESCURO, ACENTO_ESCURO]


def criar_janela():
    try:
        root = Janela()
    except Exception:  # tkdnd indisponível nesta máquina: segue sem arrastar e soltar
        log.exception("Arrastar e soltar indisponível")
        globals()["TkinterDnD"] = None
        root = ctk.CTk()
    root.report_callback_exception = (
        lambda tipo, valor, tb: log.error("Erro na interface", exc_info=(tipo, valor, tb)))
    aplicar_icone(root, principal=True)
    return root


def main():
    configurar_log()
    trava = nucleo.TravaInstancia(ARQ_TRAVA)
    if not trava.adquirir():
        aviso = tk.Tk()
        aviso.withdraw()
        messagebox.showinfo("MeuBaixador", "O MeuBaixador já está aberto.\n\n"
                            "Procure a janela na barra de tarefas.", parent=aviso)
        aviso.destroy()
        return
    aplicar_tema()
    root = criar_janela()
    App(root)
    try:
        root.mainloop()
    finally:
        trava.liberar()


if __name__ == "__main__":
    main()
