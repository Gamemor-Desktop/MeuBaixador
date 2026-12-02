"""Cores, fontes e ícone do MeuBaixadorYT (mesmo tema do Meu Soundpad)."""

import sys
from pathlib import Path

import customtkinter as ctk

# Onde ficam os arquivos que vão dentro do .exe (assets/)
RECURSOS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))

# Tema escuro
FUNDO = "#16171a"
PAINEL = "#202226"
BORDA = "#2f3238"
BORDA_CLARA = "#3d4148"
TEXTO_SUAVE = "#9aa0a6"
TEXTO = "#e8eaed"
ACENTO = "#3b82f6"
ACENTO_ESCURO = "#2456a8"
PERIGO = "#dc2626"
PERIGO_ESCURO = "#b91c1c"
SUCESSO = "#4ade80"
ERRO = "#f87171"
ANDAMENTO = "#7cc4ff"
APAGADO = "#6b7280"
FAMILIA = "Segoe UI"


def fonte(tamanho, peso="normal"):
    return ctk.CTkFont(family=FAMILIA, size=tamanho, weight=peso)


def desenhar_icone(tamanho=256):
    """Quadrado azul arredondado com uma seta de download (mesmo estilo do Soundpad)."""
    from PIL import Image, ImageDraw

    s = tamanho / 64
    img = Image.new("RGBA", (tamanho, tamanho), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4 * s, 4 * s, 60 * s, 60 * s), radius=12 * s, fill=(37, 99, 235, 255))
    d.rectangle((28 * s, 13 * s, 36 * s, 33 * s), fill="white")
    d.polygon([(17 * s, 31 * s), (47 * s, 31 * s), (32 * s, 46 * s)], fill="white")
    d.rounded_rectangle((16 * s, 49 * s, 48 * s, 53 * s), radius=2 * s, fill="white")
    return img


def aplicar_icone(janela, principal=False):
    """Ícone do app; o CustomTkinter põe o dele ~200 ms depois de criar a janela."""
    ico = RECURSOS / "assets" / "icone.ico"
    if sys.platform == "win32" and ico.exists():
        janela.after(250, lambda: janela.winfo_exists() and janela.iconbitmap(str(ico)))
        return
    try:
        from PIL import ImageTk
        img = ImageTk.PhotoImage(desenhar_icone(64), master=janela)
        janela.after(250, lambda: janela.winfo_exists() and janela.iconphoto(principal, img))
        janela._icone_ref = img
    except Exception:
        pass
