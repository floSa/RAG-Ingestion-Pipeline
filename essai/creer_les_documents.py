"""Cree les documents de l'essai isole : un PDF, une page HTML et deux notes.

Tout est invente ici, donc libre de droits. Le module n'emploie que la
bibliotheque standard, et rend toujours les memes octets : les identifiants
d'elements derivent du texte, donc deux essais se comparent.

    uv run python essai/creer_les_documents.py [dossier]
"""

from __future__ import annotations

import base64
import struct
import sys
import textwrap
import zlib
from pathlib import Path

LEGUMES = [
    ("La carotte", "mars", 12, "un sol sableux, sans caillou ni fumier frais"),
    ("Le poireau", "avril", 24, "une terre profonde, buttee deux fois en ete"),
    ("La tomate", "fevrier", 9, "un mur au sud et un arrosage au pied, jamais sur les feuilles"),
    ("La courge", "mai", 17, "un trou rempli de compost et deux metres de libre autour"),
    ("Le haricot", "mai", 8, "une terre deja chaude et des rames de deux metres"),
    ("L'epinard", "aout", 6, "une ombre legere et un sol toujours frais"),
    ("La betterave", "avril", 13, "un eclaircissage a dix centimetres"),
    ("Le radis", "mars", 4, "un arrosage regulier, sans quoi il devient piquant"),
    ("L'oignon", "fevrier", 21, "une terre qui n'a pas recu de fumier depuis deux ans"),
    ("Le chou", "juin", 18, "un filet pose des la plantation contre la pieride"),
    ("La laitue", "mars", 7, "un semis tous les quinze jours en petite quantite"),
    ("Le navet", "juillet", 9, "un voile contre l'altise pendant le premier mois"),
    ("L'ail", "octobre", 34, "une butte bien drainee, car il craint l'eau stagnante"),
    ("La feve", "novembre", 23, "un pincement des tetes a la floraison"),
    ("Le panais", "avril", 28, "une graine de l'annee, car elle perd vite sa force"),
]


def _paragraphes(rang: int) -> list[tuple[str, str]]:
    nom, mois, semaines, besoin = LEGUMES[rang]
    parcelle = 100 + 7 * rang
    return [
        (
            "Semis",
            f"Au jardin de Valombre, {nom.lower()} se seme en {mois}, sur la parcelle {parcelle}. "
            f"La recolte vient {semaines} semaines plus tard. Le carnet du jardin note chaque "
            "date de semis, la meteo du jour et le nombre de rangs, pour comparer les annees.",
        ),
        (
            "Entretien",
            f"Cette culture demande {besoin}. Le jardinier passe deux fois par semaine, le matin, "
            "et retire les herbes a la main tant que les plants sont jeunes. Un paillage de "
            "cinq centimetres garde ensuite la fraicheur.",
        ),
        (
            "Recolte",
            f"En moyenne, la parcelle {parcelle} donne {30 + 3 * rang} kilos par an. La moitie est "
            "mangee fraiche, un quart part en conserve et le reste est donne aux voisins. "
            "Les plus belles plantes sont gardees pour la graine.",
        ),
    ]


def _histogramme(largeur: int, hauteur: int, graine: int) -> bytes:
    """Pixels RVB d'un histogramme : une image que Docling reconnait comme une figure."""
    lignes = bytearray()
    barres = 6
    for y in range(hauteur):
        for x in range(largeur):
            barre = x * barres // largeur
            niveau = hauteur * (2 + (barre * 5 + graine * 3) % 7) // 10
            dans_la_barre = (x * barres % largeur) > largeur // 4 and hauteur - y < niveau
            bruit = (x * 31 + y * 17 + graine) % 23
            if dans_la_barre:
                lignes += bytes((40 + bruit, 90 + 20 * (graine % 5), 160 + bruit))
            else:
                lignes += bytes((245 - bruit % 4, 245, 240))
    return bytes(lignes)


def creer_un_png(graine: int, largeur: int = 240, hauteur: int = 140) -> bytes:
    """Un PNG dont le contenu depend de la graine : deux graines, deux images."""
    pixels = _histogramme(largeur, hauteur, graine)
    brut = b"".join(b"\0" + pixels[y * largeur * 3 : (y + 1) * largeur * 3] for y in range(hauteur))

    def bloc(nom: bytes, donnees: bytes) -> bytes:
        return (
            struct.pack(">I", len(donnees))
            + nom
            + donnees
            + struct.pack(">I", zlib.crc32(nom + donnees))
        )

    entete = struct.pack(">IIBBBBB", largeur, hauteur, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + bloc(b"IHDR", entete)
        + bloc(b"IDAT", zlib.compress(brut, 9))
        + bloc(b"IEND", b"")
    )


def _page(rang: int) -> bytes:
    """Contenu d'une page : un titre, trois sections, une figure legendee."""
    ordres: list[str] = []
    y = 780

    def ecrire(texte: str, police: str, taille: int, saut: int) -> None:
        nonlocal y
        propre = texte.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        ordres.append(f"BT /{police} {taille} Tf 60 {y} Td ({propre}) Tj ET")
        y -= saut

    ecrire(f"Chapitre {rang + 1}. {LEGUMES[rang][0]}", "F2", 22, 40)
    for titre, corps in _paragraphes(rang):
        ecrire(titre, "F2", 15, 24)
        for ligne in textwrap.wrap(corps, 88):
            ecrire(ligne, "F1", 11, 15)
        y -= 16
    ordres.append(f"q 300 0 0 175 145 {y - 175} cm /Im1 Do Q")
    y -= 195
    ecrire(f"Figure {rang + 1}. Recolte par mois sur la parcelle {100 + 7 * rang}.", "F1", 9, 12)
    return "\n".join(ordres).encode("cp1252")


def creer_un_pdf(pages: int = len(LEGUMES)) -> bytes:
    """Un PDF ecrit a la main : texte selectionnable, titres et une figure par page."""
    largeur, hauteur = 300, 175
    objets: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    numeros: list[int] = []
    for rang in range(pages):
        premier = len(objets) + 1
        contenu = _page(rang)
        image = zlib.compress(_histogramme(largeur, hauteur, rang), 9)
        numeros.append(premier)
        objets.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << "
                f"/Font << /F1 3 0 R /F2 4 0 R >> /XObject << /Im1 {premier + 2} 0 R >> >> "
                f"/Contents {premier + 1} 0 R >>"
            ).encode()
        )
        objets.append(f"<< /Length {len(contenu)} >>\nstream\n".encode() + contenu + b"\nendstream")
        objets.append(
            (
                f"<< /Type /XObject /Subtype /Image /Width {largeur} /Height {hauteur} "
                "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode "
                f"/Length {len(image)} >>\nstream\n"
            ).encode()
            + image
            + b"\nendstream"
        )
    enfants = " ".join(f"{numero} 0 R" for numero in numeros)
    objets[1] = f"<< /Type /Pages /Kids [{enfants}] /Count {pages} >>".encode()

    sortie = bytearray(b"%PDF-1.4\n")
    positions: list[int] = []
    for numero, objet in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    table = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    for position in positions:
        sortie += f"{position:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n"
    ).encode()
    return bytes(sortie)


HTML = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Le compost de Valombre</title></head>
<body><nav><a href="/">Accueil</a> <a href="/contact">Contact</a></nav>
<article>
<h1>Le compost de Valombre</h1>
<p>Le jardin de Valombre produit son compost dans trois bacs de chataignier. Le premier
recoit les dechets frais, le deuxieme chauffe, et le troisieme murit pendant neuf mois.</p>
<h2>La temperature</h2>
<p>Au coeur du deuxieme bac, le thermometre monte a 62 degres au bout de cinq jours. En
dessous de 45 degres, le jardinier retourne le tas et ajoute des tontes de gazon.</p>
<figure><img alt="Temperature du bac" src="data:image/png;base64,{image}">
<figcaption>Temperature du deuxieme bac, semaine par semaine.</figcaption></figure>
<h2>Les melanges a eviter</h2>
<p>Les agrumes en quantite, les plantes malades et le pain attirent des ennuis. Le carnet
conseille deux seaux de feuilles mortes pour un seau d'epluchures.</p>
</article></body></html>
"""

NOTES = {
    "A": (
        "La serre",
        "La serre de Valombre mesure huit metres sur trois. Elle abrite les semis de "
        "fevrier a mai, et les poivrons en ete.",
        "La porte reste ouverte des que l'air depasse 25 degres, sinon les plants filent.",
    ),
    "B": (
        "Le ruisseau",
        "Le ruisseau de Valombre alimente une cuve de 1 800 litres. Une vanne la remplit "
        "chaque nuit de juin a septembre.",
        "En cas de secheresse, seuls les semis et les tomates sont arroses.",
    ),
}


def ecrire_les_documents(racine: Path) -> list[Path]:
    """Ecrit les documents sous ``racine``, avec l'arborescence de ``Datas/``.

    Les deux notes s'appellent `Introduction.md` et leur image `image.png` :
    c'est le cas qui faisait s'ecraser les images de deux notes homonymes.
    """
    # Grande a dessein : le nettoyage n'exporte que les images au-dela de 4 096 octets.
    image = base64.b64encode(creer_un_png(50, 900, 500)).decode()
    contenus: dict[str, bytes] = {
        "pdfs/Le potager de Valombre.pdf": creer_un_pdf(),
        "htms/Carnet de Valombre/Le compost.html": HTML.replace("{image}", image).encode(),
    }
    for rang, (dossier, (titre, premier, second)) in enumerate(NOTES.items()):
        contenus[f"mds/{dossier}/Introduction.md"] = (
            f"# {titre}\n\n{premier}\n\n![{titre}](image.png)\n\n## Conseils\n\n{second}\n"
        ).encode()
        contenus[f"mds/{dossier}/image.png"] = creer_un_png(60 + rang)

    chemins: list[Path] = []
    for relatif, octets in contenus.items():
        chemin = racine / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(octets)
        chemins.append(chemin)
    return chemins


if __name__ == "__main__":
    cible = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "Datas"
    for ecrit in ecrire_les_documents(cible):
        print(ecrit)
