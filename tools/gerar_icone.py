"""Gera assets/icone.ico e assets/icone.png a partir de tema.desenhar_icone()."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tema import desenhar_icone  # noqa: E402

pasta = RAIZ / "assets"
pasta.mkdir(exist_ok=True)
img = desenhar_icone(256)
img.save(pasta / "icone.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                     (128, 128), (256, 256)])
img.save(pasta / "icone.png")
print("Gerado:", pasta / "icone.ico")
