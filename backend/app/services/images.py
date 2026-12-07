"""Traitement des images : composition, amélioration, détection des lignes du tableau, découpage, masquage."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

# ---------------------------------------------------------------- chargement / composition


def ouvrir(chemin_ou_octets: str | Path | bytes) -> Image.Image:
    if isinstance(chemin_ou_octets, bytes):
        img = Image.open(io.BytesIO(chemin_ou_octets))
    else:
        img = Image.open(chemin_ou_octets)
    img = ImageOps.exif_transpose(img)  # respecte l'orientation du téléphone
    return img.convert("RGB")


def composer(images: list[Image.Image]) -> Image.Image:
    """Une page = 1 image, ou 2 images (gauche + droite) collées côte à côte."""
    if len(images) == 1:
        return images[0]
    hauteur = min(im.height for im in images)
    redim = [im.resize((max(1, round(im.width * hauteur / im.height)), hauteur)) for im in images]
    total = sum(im.width for im in redim)
    sortie = Image.new("RGB", (total, hauteur), "white")
    x = 0
    for im in redim:
        sortie.paste(im, (x, 0))
        x += im.width
    return sortie


def limiter_taille(img: Image.Image, max_cote: int) -> Image.Image:
    if max(img.size) <= max_cote:
        return img
    ratio = max_cote / max(img.size)
    return img.resize((round(img.width * ratio), round(img.height * ratio)), Image.LANCZOS)


def _vers_cv(img: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def _vers_pil(arr: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))


def ameliorer(img: Image.Image) -> Image.Image:
    """Contraste local (CLAHE) + redressement léger de l'inclinaison."""
    bgr = _vers_cv(img)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
    bgr = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    angle = estimer_inclinaison(bgr)
    if angle is not None and 0.3 <= abs(angle) <= 8:
        h, w = bgr.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        bgr = cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    return _vers_pil(bgr)


def _binaire(bgr: np.ndarray) -> np.ndarray:
    gris = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return cv2.adaptiveThreshold(gris, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15)


def _masque_horizontal(bin_: np.ndarray) -> np.ndarray:
    w = bin_.shape[1]
    noyau = cv2.getStructuringElement(cv2.MORPH_RECT, (max(10, w // 25), 1))
    return cv2.morphologyEx(bin_, cv2.MORPH_OPEN, noyau)


def _masque_vertical(bin_: np.ndarray) -> np.ndarray:
    h = bin_.shape[0]
    noyau = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(10, h // 25)))
    return cv2.morphologyEx(bin_, cv2.MORPH_OPEN, noyau)


def estimer_inclinaison(bgr: np.ndarray) -> float | None:
    masque = _masque_horizontal(_binaire(bgr))
    lignes = cv2.HoughLinesP(masque, 1, np.pi / 720, threshold=100, minLineLength=bgr.shape[1] // 6, maxLineGap=20)
    if lignes is None:
        return None
    angles = []
    for x1, y1, x2, y2 in np.asarray(lignes).reshape(-1, 4):  # format différent selon la version d OpenCV
        if x2 != x1:
            a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            if abs(a) < 10:
                angles.append(a)
    if len(angles) < 3:
        return None
    return float(np.median(angles))


def _regrouper(positions: np.ndarray, ecart: int) -> list[int]:
    if len(positions) == 0:
        return []
    groupes: list[list[int]] = [[int(positions[0])]]
    for p in positions[1:]:
        if p - groupes[-1][-1] <= ecart:
            groupes[-1].append(int(p))
        else:
            groupes.append([int(p)])
    return [int(round(sum(g) / len(g))) for g in groupes]


def lignes_horizontales(img: Image.Image) -> list[int]:
    bgr = _vers_cv(img)
    masque = _masque_horizontal(_binaire(bgr))
    masque = cv2.dilate(masque, np.ones((3, 15), np.uint8))
    profil = (masque > 0).sum(axis=1)
    candidats = np.where(profil > 0.25 * masque.shape[1])[0]
    return _regrouper(candidats, ecart=max(4, img.height // 300))


def lignes_verticales(img: Image.Image, y0: int = 0, y1: int | None = None) -> list[int]:
    bgr = _vers_cv(img)
    zone = bgr[y0 : (y1 or bgr.shape[0])]
    masque = _masque_vertical(_binaire(zone))
    masque = cv2.dilate(masque, np.ones((15, 3), np.uint8))
    profil = (masque > 0).sum(axis=0)
    candidats = np.where(profil > 0.3 * masque.shape[0])[0]
    return _regrouper(candidats, ecart=max(4, img.width // 400))


# ---------------------------------------------------------------- structure du tableau


@dataclass
class Structure:
    entete: tuple[int, int] | None  # (y0, y1) de l'en-tête
    rangees: list[tuple[int, int]]  # lignes de données (y0, y1)


def analyser_structure(img: Image.Image) -> Structure:
    ys = lignes_horizontales(img)
    if len(ys) < 4:
        return Structure(None, [])
    ecarts = np.diff(ys)
    mediane = float(np.median(ecarts))
    normal = [(0.6 * mediane <= e <= 1.5 * mediane) for e in ecarts]
    debut = None
    for i in range(len(normal) - 2):
        if normal[i] and normal[i + 1] and normal[i + 2]:
            debut = i
            break
    if debut is None:
        return Structure(None, [])
    rangees = []
    i = debut
    while i < len(ecarts) and normal[i]:
        rangees.append((ys[i], ys[i + 1]))
        i += 1
    haut_entete = ys[debut - 1] if debut >= 1 else max(0, ys[debut] - int(3 * mediane))
    # L'en-tête doit être nettement plus haut qu'une ligne, sinon la détection n'est pas fiable
    entete = (max(0, haut_entete - 2), ys[debut]) if ys[debut] - haut_entete >= 1.5 * mediane else None
    return Structure(entete, rangees)


@dataclass
class Bande:
    image: Image.Image
    y0: int
    y1: int
    hauteur_entete: int


def decouper(img: Image.Image, lignes_par_bande: int) -> list[Bande]:
    """Découpe la page en bandes de N lignes, chacune précédée de l'en-tête.

    Si le tableau n'est pas détecté correctement, renvoie la page entière.
    """
    entiere = [Bande(img, 0, img.height, 0)]
    if lignes_par_bande <= 0:
        return entiere
    s = analyser_structure(img)
    if s.entete is None or len(s.rangees) < 3:
        return entiere
    e0, e1 = s.entete
    entete = img.crop((0, e0, img.width, e1))
    bandes = []
    for k in range(0, len(s.rangees), lignes_par_bande):
        groupe = s.rangees[k : k + lignes_par_bande]
        y0, y1 = groupe[0][0], groupe[-1][1]
        corps = img.crop((0, max(0, y0 - 2), img.width, min(img.height, y1 + 2)))
        sortie = Image.new("RGB", (img.width, entete.height + corps.height), "white")
        sortie.paste(entete, (0, 0))
        sortie.paste(corps, (0, entete.height))
        bandes.append(Bande(sortie, y0, y1, entete.height))
    return bandes


def bornes_colonnes(img: Image.Image) -> list[float]:
    """Positions (fractions de la largeur) des traits verticaux du tableau."""
    s = analyser_structure(img)
    y0 = s.entete[0] if s.entete else 0
    y1 = s.rangees[-1][1] if s.rangees else None
    xs = lignes_verticales(img, y0, y1)
    return [round(x / img.width, 4) for x in xs]


def zones_depuis_bornes(bornes: list[float], nb_colonnes: int, indices: list[int]) -> list[dict] | None:
    """Si le nombre de colonnes détectées correspond, renvoie les zones à masquer."""
    if len(bornes) < 2:
        return None
    intervalles = list(zip(bornes[:-1], bornes[1:]))
    intervalles = [iv for iv in intervalles if iv[1] - iv[0] > 0.004]
    if len(intervalles) != nb_colonnes:
        return None
    return [{"x0": intervalles[i][0], "x1": intervalles[i][1], "colonne": i} for i in indices if i < len(intervalles)]


def masquer(img: Image.Image, zones: list[dict]) -> Image.Image:
    sortie = img.copy()
    arr = np.asarray(sortie).copy()
    for z in zones:
        x0 = max(0, int(z["x0"] * img.width) - 2)
        x1 = min(img.width, int(z["x1"] * img.width) + 2)
        arr[:, x0:x1] = 255
    return Image.fromarray(arr)


# ---------------------------------------------------------------- encodage


def en_jpeg(img: Image.Image, qualite: int = 90) -> bytes:
    tampon = io.BytesIO()
    img.save(tampon, format="JPEG", quality=qualite)
    return tampon.getvalue()


def en_base64(img: Image.Image, max_cote: int) -> str:
    return base64.b64encode(en_jpeg(limiter_taille(img, max_cote), 88)).decode()
