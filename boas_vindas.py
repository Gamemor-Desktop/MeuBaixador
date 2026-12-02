"""Janela de boas-vindas: explica o uso em 3 passos e, no .exe, prepara o motor."""
from __future__ import annotations

import threading

import customtkinter as ctk

import motor
from tema import (ACENTO, ACENTO_ESCURO, BORDA, ERRO, aplicar_icone, FUNDO, PAINEL, SUCESSO,
                  TEXTO_SUAVE, fonte)

PASSOS = [
    ("Copie o link", "Do YouTube, Instagram, TikTok, X e outros: no navegador ou no app, "
                    "use Copiar link."),
    ("Escolha o formato", "No painel da direita: vídeo em MP4 ou só o áudio em MP3."),
    ("Cole e pronto", "Ctrl+V no campo do topo e Enter. O download começa sozinho."),
]


class BoasVindas:
    """preparar=True: baixa o motor antes de liberar o botão Começar."""

    def __init__(self, raiz, preparar: bool, ao_fechar):
        self.ao_fechar = ao_fechar
        self.pronto = not preparar
        self._cancelar = threading.Event()
        self._fila = []
        self._trava = threading.Lock()

        j = self.janela = ctk.CTkToplevel(raiz, fg_color=FUNDO)
        j.title("Bem-vindo ao MeuBaixador")
        aplicar_icone(j)
        j.geometry("520x600" if preparar else "520x500")
        j.resizable(False, False)
        j.transient(raiz)
        j.protocol("WM_DELETE_WINDOW", self.fechar)
        j.after(200, lambda: (j.lift(), j.focus(), j.grab_set()))

        cartao = ctk.CTkFrame(j, fg_color=PAINEL, corner_radius=12)
        cartao.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(cartao, text="Bem-vindo ao MeuBaixador", font=fonte(20, "bold"),
                     anchor="w").pack(fill="x", padx=24, pady=(24, 2))
        ctk.CTkLabel(cartao, text="Baixe vídeos e músicas de vários sites para ver sem internet.",
                     text_color=TEXTO_SUAVE, font=fonte(13), anchor="w"
                     ).pack(fill="x", padx=24, pady=(0, 16))

        for n, (titulo, texto) in enumerate(PASSOS, 1):
            linha = ctk.CTkFrame(cartao, fg_color="transparent")
            linha.pack(fill="x", padx=24, pady=6)
            ctk.CTkLabel(linha, text=str(n), width=32, height=32, corner_radius=16,
                         fg_color=ACENTO, text_color="white", font=fonte(14, "bold")
                         ).pack(side="left", anchor="n")
            txt = ctk.CTkFrame(linha, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, padx=(12, 0))
            ctk.CTkLabel(txt, text=titulo, font=fonte(14, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(txt, text=texto, text_color=TEXTO_SUAVE, font=fonte(12), anchor="w",
                         justify="left", wraplength=380).pack(fill="x")

        aviso = ctk.CTkFrame(cartao, fg_color=BORDA, corner_radius=8)
        aviso.pack(fill="x", padx=24, pady=(16, 0))
        ctk.CTkLabel(aviso, text="Use com responsabilidade: baixe conteúdo seu, com licença "
                     "livre ou para uso pessoal onde a lei permitir. Não redistribua conteúdo "
                     "de terceiros sem autorização.", font=fonte(12), justify="left",
                     anchor="w", wraplength=420).pack(fill="x", padx=14, pady=10)

        if preparar:
            ctk.CTkLabel(cartao, text="PREPARANDO O MOTOR (SÓ NA PRIMEIRA VEZ)",
                         text_color=TEXTO_SUAVE, font=fonte(10, "bold"), anchor="w"
                         ).pack(fill="x", padx=24, pady=(18, 4))
            self.lbl_preparo = ctk.CTkLabel(cartao, text="Conectando ao GitHub…",
                                            font=fonte(12), anchor="w")
            self.lbl_preparo.pack(fill="x", padx=24)
            self.barra = ctk.CTkProgressBar(cartao, height=8, progress_color=ACENTO,
                                            fg_color=BORDA)
            self.barra.set(0)
            self.barra.pack(fill="x", padx=24, pady=(6, 0))

        self.btn = ctk.CTkButton(cartao, text="Começar", height=40, font=fonte(14, "bold"),
                                 fg_color=ACENTO, hover_color=ACENTO_ESCURO, command=self.fechar)
        self.btn.pack(side="bottom", fill="x", padx=24, pady=24)

        if preparar:
            self.btn.configure(state="disabled", text="Aguarde…", fg_color=BORDA)
            self._iniciar_preparo()
            self._bombear()

    # ----- preparo do motor ------------------------------------------------

    def _iniciar_preparo(self):
        self._cancelar.clear()
        threading.Thread(target=self._preparar, daemon=True).start()

    def _avisar(self, funcao):
        with self._trava:
            self._fila.append(funcao)

    def _bombear(self):
        with self._trava:
            tarefas, self._fila = self._fila, []
        for t in tarefas:
            t()
        if self.janela.winfo_exists():
            self.janela.after(100, self._bombear)

    def _preparar(self):
        faltam = motor.faltando()
        total = len(faltam)

        def progresso(nome, feito, tam):
            n = faltam.index(nome) + 1 if nome in faltam else total
            texto = (f"{n}/{total} · {motor.NOMES_DOWNLOAD[nome]} — "
                     f"{feito / 1e6:.0f} de {tam / 1e6:.0f} MB")
            self._avisar(lambda: (self.lbl_preparo.configure(text=texto, text_color="white"),
                                  self.barra.set(feito / tam if tam else 0)))

        try:
            motor.preparar(progresso, self._cancelar)
        except motor.Cancelado:
            return
        except Exception as e:  # noqa: BLE001
            msg = f"Não consegui baixar o motor: {e}"
            self._avisar(lambda: self._falhou(msg))
            return
        self._avisar(self._concluiu)

    def _falhou(self, msg):
        self.lbl_preparo.configure(text=msg + "\nVerifique a internet.", text_color=ERRO,
                                   justify="left", wraplength=440)
        self.btn.configure(state="normal", text="Tentar de novo", fg_color=ACENTO,
                           command=self._tentar_de_novo)

    def _tentar_de_novo(self):
        self.btn.configure(state="disabled", text="Aguarde…", fg_color=BORDA,
                           command=self.fechar)
        self.lbl_preparo.configure(text="Conectando ao GitHub…", text_color="white")
        self._iniciar_preparo()

    def _concluiu(self):
        self.pronto = True
        self.barra.set(1)
        self.lbl_preparo.configure(text="✓ Tudo pronto!", text_color=SUCESSO)
        self.btn.configure(state="normal", text="Começar", fg_color=ACENTO)

    def fechar(self):
        self._cancelar.set()
        try:
            self.janela.grab_release()
        except Exception:
            pass
        self.janela.destroy()
        self.ao_fechar(self.pronto)

