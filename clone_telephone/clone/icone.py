"""Icône du logiciel, dessinée par le programme (deux téléphones qui se superposent)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap


def dessiner(taille: int = 256) -> QImage:
    image = QImage(taille, taille, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    u = taille / 256

    def telephone(x: float, y: float, coque: str, ecran: str) -> None:
        p.setPen(QPen(QColor("#ffffff"), 8 * u))
        p.setBrush(QColor(coque))
        p.drawRoundedRect(QRectF(x * u, y * u, 120 * u, 200 * u), 22 * u, 22 * u)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ecran))
        p.drawRoundedRect(QRectF((x + 12) * u, (y + 22) * u, 96 * u, 150 * u), 8 * u, 8 * u)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF((x + 52) * u, (y + 179) * u, 16 * u, 16 * u))

    telephone(28, 20, "#1f4e8c", "#8fb8ef")
    telephone(108, 36, "#0f7b6c", "#9be3d6")
    p.end()
    return image


def icone() -> QIcon:
    ic = QIcon()
    for t in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(QPixmap.fromImage(dessiner(t)))
    return ic


if __name__ == "__main__":
    # Utilisé à la fabrication du .exe : python -m clone.icone icone.ico
    import sys

    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication(sys.argv)
    destination = sys.argv[1] if len(sys.argv) > 1 else "icone.ico"
    if not dessiner(256).save(destination):
        dessiner(256).save(destination.rsplit(".", 1)[0] + ".png")
        raise SystemExit(f"Impossible d'écrire {destination}")
    print(f"Icône enregistrée : {destination}")
