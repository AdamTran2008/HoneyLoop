"""Bugs, bosses and places, drawn for HoneyLoop on a 64 x 64 sheet."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from .theme import INK


def _eyes(x1, x2, y, r=2.6, color=INK):
    return f'<g fill="{color}"><circle cx="{x1}" cy="{y}" r="{r}"/><circle cx="{x2}" cy="{y}" r="{r}"/></g>'


def _legs(path, color=INK, width=3):
    return (f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def _chick(body, wing, extra=""):
    return (_legs("M26 54v6M38 54v6", "#e8913a") + f'<ellipse cx="32" cy="36" rx="21" ry="20" fill="{body}"/>'
            f'<path d="M12 34c-6 4-5 12 1 13 4-3 5-9 3-13zM52 34c6 4 5 12-1 13-4-3-5-9-3-13z" fill="{wing}"/>'
            + _eyes(24, 40, 31, 3) + '<path d="M27 37h10l-5 7z" fill="#f08a2c"/>' + extra)


def _bear(fur, muzzle, extra=""):
    return (f'<g fill="{fur}"><circle cx="15" cy="17" r="8"/><circle cx="49" cy="17" r="8"/>'
            f'<ellipse cx="32" cy="35" rx="24" ry="23"/></g><ellipse cx="32" cy="43" rx="11" ry="8" fill="{muzzle}"/>'
            f'<ellipse cx="32" cy="39" rx="4" ry="3" fill="{INK}"/>' + _eyes(22, 42, 30, 3) + extra)


def _machine(color, sign):
    """A dispenser: a glass jar on a stand."""
    return (f'<path d="M16 40h32l4 20H12z" fill="{color}"/><rect x="25" y="47" width="14" height="8" rx="2" fill="{INK}"/>'
            f'<circle cx="32" cy="24" r="19" fill="#dbeaf4" opacity=".9"/>{sign}'
            f'<rect x="22" y="2" width="20" height="6" rx="3" fill="{color}"/>'
            '<path d="M20 17c2-4 5-6 8-7" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/>')


def _ticket(color, sign):
    return (f'<g transform="rotate(-12 32 32)"><path d="M5 17h54v9a6 6 0 0 0 0 12v9H5v-9a6 6 0 0 0 0-12z" fill="{color}"/>'
            f'<path d="M45 20v24" stroke="{INK}" stroke-opacity=".4" stroke-width="2.500" stroke-dasharray="3 4"/>{sign}</g>')


def _booster(color, light):
    petals = "".join(f'<ellipse cx="32" cy="15" rx="7" ry="10" fill="{light}" transform="rotate({a} 32 25)"/>'
                     for a in range(0, 360, 60))
    return (f'<path d="M14 46h36l5 14H9z" fill="{color}"/><rect x="28" y="28" width="8" height="20" fill="#6fae4c"/>'
            f'{petals}<circle cx="32" cy="25" r="7" fill="#ffc629"/>')


def _cards(back, sign, extra=""):
    return (f'<g transform="rotate(-12 24 34)"><rect x="8" y="12" width="29" height="40" rx="5" fill="{back}"/>'
            f'<rect x="12" y="16" width="21" height="32" rx="3" fill="none" stroke="{INK}" stroke-opacity=".35" stroke-width="2"/></g>'
            f'<g transform="rotate(9 42 34)"><rect x="28" y="13" width="29" height="40" rx="5" fill="#f7f2e4"/>'
            f'<g transform="translate(42.500 33)">{sign}</g></g>{extra}')


_CELL = '<path d="M-10 0-5-8.700H5L10 0 5 8.700H-5z" fill="#ffc629"/>'
_STAR = '<path d="M0-10 3-3.500 10-3 4.500 1.500 6.500 9 0 5-6.500 9-4.500 1.500-10-3-3-3.500z" fill="{}"/>'
_FLAKE = _legs("M0-10V10M-8.700-5 8.700 5M-8.700 5 8.700-5", "#4fa8f6", 3)

DRAWINGS = {
    "ladybug": _legs("M13 30 5 25M11 40H3M14 50 6 55M51 30l8-5M53 40h8M50 50l8 5M25 14 20 6M39 14l5-8", "#6b7a89")
    + f'<circle cx="32" cy="20" r="12" fill="{INK}"/><ellipse cx="32" cy="39" rx="22" ry="20" fill="#f0625a"/>'
      f'<path d="M32 20v39" stroke="{INK}" stroke-width="3"/><g fill="{INK}"><circle cx="21" cy="33" r="4.500"/>'
      '<circle cx="43" cy="33" r="4.500"/><circle cx="23" cy="47" r="4"/><circle cx="41" cy="47" r="4"/></g>'
    + _eyes(27, 37, 15, 2.8, "#fff"),
    "rhino": _legs("M13 32 4 27M11 42H3M15 52l-8 5M51 32l9-5M53 42h8M49 52l8 5", "#6e4a2c")
    + '<ellipse cx="32" cy="41" rx="21" ry="19" fill="#8a5a36"/><path d="M32 26v34" stroke="#5c3a20" stroke-width="3"/>'
      '<ellipse cx="32" cy="24" rx="15" ry="10" fill="#a8714a"/>'
      '<path d="M25 21C26 12 29 6 37 1c-2 7-1 13 2 20z" fill="#e5cda5"/>' + _eyes(24, 40, 24),
    "spider": _legs("M20 30 9 20 4 27M18 37 6 34 2 42M19 44 8 47l-2 9M44 30l11-10 5 7M46 37l12-3 4 8M45 44l11 3 2 9", "#8d97a3", 3.5)
    + '<ellipse cx="32" cy="42" rx="17" ry="16" fill="#c9cfd6"/><circle cx="32" cy="24" r="12" fill="#e4e8ec"/>'
      '<path d="M26 40l6 6 6-6M26 48l6 6 6-6" fill="none" stroke="#8d97a3" stroke-width="3" stroke-linecap="round"/>'
    + _eyes(27, 37, 23, 3) + _eyes(23, 41, 18, 1.6),
    "mantis": _legs("M27 46 16 52l-3 9M37 46l11 6 3 9M25 9 19 2M39 9l6-7", "#5fa544")
    + '<ellipse cx="32" cy="46" rx="8" ry="15" fill="#6fbf4f"/>'
    + _legs("M27 34 12 38 9 20l9 7M37 34l15 4 3-18-9 7", "#8fd36c", 5)
    + '<path d="M13 9h38c0 9-9 19-19 21C22 28 13 18 13 9z" fill="#8fd36c"/>' + _eyes(20, 44, 14, 4.2),
    "scorpion": _legs("M20 42 10 46M20 49 11 55M44 42l10 4M44 49l9 6", "#a94f2c", 3.5)
    + _legs("M32 34c0-8 14-8 14-17S34 6 30 12", "#e8825a", 6) + '<path d="M33 6c-7 0-10 5-9 12 3-1 8-4 9-12z" fill="#a94f2c"/>'
      '<ellipse cx="32" cy="45" rx="14" ry="15" fill="#e8825a"/><path d="M20 41h24M20 48h24" stroke="#a94f2c" stroke-width="2.500"/>'
      '<path d="M18 38C6 40 2 32 5 25l6 5 4-6c5 4 6 9 3 14zM46 38c12 2 16-6 13-13l-6 5-4-6c-5 4-6 9-3 14z" fill="#f29a74"/>'
    + _eyes(27, 37, 54),
    "werewolf": '<path d="M9 5l15 10h16L55 5l2 27-9 18-16 11-16-11L7 32z" fill="#8493a3"/>'
                '<path d="M14 13l7 6-6 7zM50 13l-7 6 6 7z" fill="#5f6d7c"/>'
                '<path d="M32 28l12 14-12 15-12-15z" fill="#cfd8e0"/><path d="M27 41h10l-5 6z" fill="#1b1a14"/>'
                '<path d="M26 50l2 5 2-4M38 50l-2 5-2-4" fill="#fff"/>'
                '<path d="M16 27l10 4-8 3zM48 27l-10 4 8 3z" fill="#ffc629"/>',
    "vicious": '<path d="M32 63 26 48h12z" fill="#dff1ff"/><ellipse cx="13" cy="22" rx="12" ry="9" fill="#fff" opacity=".7"/>'
               '<ellipse cx="51" cy="22" rx="12" ry="9" fill="#fff" opacity=".7"/>'
               '<rect x="12" y="15" width="40" height="36" rx="8" fill="#4fa8f6"/>'
               f'<path d="M12 37h40v6H12z" fill="{INK}"/><path d="M17 17 19 5l7 11zM47 17 45 5l-7 11z" fill="#dff1ff"/>'
               f'<path d="M18 22l10 5M46 22l-10 5" stroke="{INK}" stroke-width="3" stroke-linecap="round"/>' + _eyes(24, 40, 30, 3),
    "mondo": _chick("#ffd84d", "#f0b62a", '<path d="M27 17c-2-7 1-11 5-13-1 5 3 4 5 1 1 5 0 9-2 12z" fill="#f0b62a"/>'),
    "commando": _chick("#ffe27a", "#8fb573", '<path d="M10 28C10 12 20 7 32 7s22 5 22 21c-14-5-30-5-44 0z" fill="#5f7f49"/>'
                       '<path d="M18 17l6-4 5 4-5 4zM36 13l7 1 1 6-7-1z" fill="#8fb573"/>'),
    "tunnelbear": _bear("#8a5a36", "#d8ab7c", '<path d="M11 20C12 8 20 2 32 2s20 6 21 18z" fill="#ffc629"/>'
                        '<rect x="7" y="18" width="50" height="5" rx="2.500" fill="#d99a1c"/>'
                        '<circle cx="32" cy="11" r="5.500" fill="#fff"/>'),
    "ants": _legs("M20 30L8 22M18 36H6M20 42L8 52M44 30l12-8M46 36h12M44 42l12 10M27 12l-7-8M37 12l7-8", INK, 3.5)
            + f'<g fill="{INK}"><ellipse cx="32" cy="47" rx="13" ry="14"/><circle cx="32" cy="31" r="9"/>'
            '<circle cx="32" cy="18" r="11"/></g>' + _eyes(27, 37, 17, 3, "#fff"),
    "clock": '<path d="M14 58l5-9M50 58l-5-9" stroke="#d99a1c" stroke-width="5" stroke-linecap="round"/>'
             '<circle cx="32" cy="31" r="27" fill="#d99a1c"/><circle cx="32" cy="31" r="21" fill="#f7f2e4"/>'
             + _legs("M32 31V17M32 31l10 6", INK, 4) + '<circle cx="32" cy="31" r="3.500" fill="#d99a1c"/>',
    "treat": _machine("#b98a5c", '<g fill="#c98f4e"><circle cx="24" cy="27" r="6"/><circle cx="38" cy="29" r="6"/><circle cx="32" cy="18" r="6"/></g>'),
    "blueberry": _machine("#4fa8f6", '<g fill="#3f6fd8"><circle cx="24" cy="28" r="7"/><circle cx="39" cy="28" r="7"/><circle cx="32" cy="17" r="7"/></g>'),
    "strawberry": _machine("#f0625a", '<path d="M20 18h24c1 9-6 18-12 20-6-2-13-11-12-20z" fill="#e2443f"/>'
                           '<path d="M20 18l6-6 6 4 6-4 6 6-12 4z" fill="#6fae4c"/><g fill="#ffe27a"><circle cx="27" cy="25" r="1.500"/>'
                           '<circle cx="37" cy="25" r="1.500"/><circle cx="32" cy="31" r="1.500"/></g>'),
    "antpass": _ticket("#e8825a", _legs("M17 26l-3-4M24 26v-5M31 26l3-4M17 38l-3 4M24 38v5M31 38l3 4", INK, 2.5)
                       + f'<g fill="{INK}"><circle cx="15" cy="32" r="5"/><circle cx="24" cy="32" r="4.500"/><ellipse cx="34" cy="32" rx="7" ry="5.500"/></g>'),
    "robopass": _ticket("#a3b4c4", f'<path d="M25 24v-4" stroke="{INK}" stroke-width="3"/><rect x="14" y="24" width="22" height="17" rx="4" fill="{INK}"/>'
                        + _eyes(20, 30, 31, 3, "#8fe3f5") + '<path d="M20 37h10" stroke="#8fe3f5" stroke-width="2"/>'),
    "blueboost": _booster("#3f7fc4", "#4fa8f6"), "redboost": _booster("#b8413b", "#f0625a"),
    "mm_normal": _cards("#6fae4c", _CELL), "mm_mega": _cards("#ffc629", _STAR.format("#f0625a")),
    "mm_extreme": _cards("#bda4ff", _STAR.format("#8d5cf0")), "mm_winter": _cards("#a9d8f5", _FLAKE),
    "stockings": '<path d="M20 8h24v28l10 10c4 5 1 13-7 13H34c-9 0-14-5-14-14z" fill="#e2443f"/><rect x="16" y="4" width="32" height="13" rx="6" fill="#f7f2e4"/>'
                 '<path d="M20 47c0 8 5 12 12 12-1-8-5-12-12-12zM47 59c8 0 11-8 7-13-6 2-8 7-7 13z" fill="#f7f2e4"/>',
    "feast": '<ellipse cx="32" cy="50" rx="28" ry="8" fill="#f7f2e4"/><path d="M12 46c0-16 8-27 21-27s20 11 20 27c-10 6-31 6-41 0z" fill="#c9773a"/>'
             '<path d="M18 41c1-9 6-15 13-16" stroke="#f0b27a" stroke-width="4" fill="none" stroke-linecap="round"/>'
             '<path d="M48 29l7-10" stroke="#f7f2e4" stroke-width="6" stroke-linecap="round"/><circle cx="53" cy="16" r="4" fill="#f7f2e4"/><circle cx="58" cy="20" r="4" fill="#f7f2e4"/>',
    "gingerbread": '<path d="M14 30h36v28H14z" fill="#b87333"/><path d="M6 32 32 8l26 24z" fill="#8a5a36"/><path d="M6 32 32 8l26 24q-6 6-9 0-4 6-9 0-4 6-8 0-4 6-8 0-5 6-9 0-3 6-9 0z" fill="#f7f2e4"/>'
                   '<path d="M27 58V44a5 5 0 0 1 10 0v14z" fill="#f0625a"/><circle cx="20" cy="44" r="3" fill="#6fcf5a"/><circle cx="44" cy="44" r="3" fill="#ffc629"/>',
    "snowmachine": _machine("#4fa8f6", '<g transform="translate(32 24) scale(1.2)">' + _FLAKE.replace("#4fa8f6", "#fff") + "</g>"),
    "candles": '<path d="M8 50h48l-6 9H14z" fill="#d99a1c"/><path d="M12 28h10v22H12zM42 28h10v22H42z" fill="#f0625a"/><path d="M27 20h10v30H27z" fill="#f7f2e4"/>'
               '<path d="M17 12c5 6 5 13 0 13s-5-7 0-13zM47 12c5 6 5 13 0 13s-5-7 0-13zM32 4c5 6 5 13 0 13s-5-7 0-13z" fill="#ffc629"/>',
    "samovar": '<path d="M20 54h24l4 6H16z" fill="#a8650c"/><path d="M16 20h32c4 16-2 30-9 34H25c-7-4-13-18-9-34z" fill="#ffc629"/><path d="M22 20c0-7 4-11 10-11s10 4 10 11z" fill="#d99a1c"/>'
               '<circle cx="32" cy="6" r="4" fill="#f0625a"/><path d="M16 26c-10-2-12 12-2 12M48 26c10-2 12 12 2 12" stroke="#d99a1c" stroke-width="4" fill="none"/><path d="M29 38h6v9h-6z" fill="#a8650c"/>',
    "lidart": '<path d="M32 58V34" stroke="#8a5a36" stroke-width="6"/><circle cx="32" cy="26" r="21" fill="#a3b4c4"/><circle cx="32" cy="26" r="15" fill="#4fa8f6"/><g transform="translate(32 26)">'
              + _STAR.format("#ffc629") + "</g>",
}


@lru_cache(maxsize=80)
def picture(key, size, on=True):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setOpacity(1 if on else .5)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{DRAWINGS[key]}</svg>'
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(pix.rect()))
    p.end()
    pix.setDevicePixelRatio(2)
    return pix


class Creature(QWidget):
    """What a job is about. Faded while the job is off."""

    def __init__(self, key, on=True, size=58):
        super().__init__()
        self.setFixedSize(size, size)
        self.key, self.on = key, on

    def light(self, on):
        self.on = on
        self.update()

    def paintEvent(self, _):
        QPainter(self).drawPixmap(0, 0, picture(self.key, self.width(), self.on))
