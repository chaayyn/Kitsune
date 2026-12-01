"""Calculs et conversions, hors ligne et sans exécuter de code."""

from __future__ import annotations

import ast
import math
import operator
import re

MAX_POWER = 1000
MAX_FACTORIAL = 170
CONSTANTS = {"pi": math.pi, "π": math.pi, "e": math.e, "tau": math.tau}
FUNCTIONS = {
    "sqrt": math.sqrt, "racine": math.sqrt, "abs": abs, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "ln": math.log, "log": math.log10, "log2": math.log2,
    "exp": math.exp, "arrondi": round, "round": round, "floor": math.floor, "ceil": math.ceil,
    "rad": math.radians, "deg": math.degrees, "min": min, "max": max,
}
BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}
#: Ce qui fait d'un texte un calcul, et non un nombre ou un nom d'appli.
LOOKS_LIKE = re.compile(r"[-+*/×÷^%()!]|" + "|".join(rf"\b{name}\b" for name in FUNCTIONS))


class NotACalculation(ValueError):
    pass


def evaluate(text: str) -> float | int | None:
    """Résultat, ou ``None`` si ce n'est pas un calcul."""
    source = text.strip().rstrip("=").strip()
    if not source or len(source) > 200 or not re.search(r"\d|\b(pi|tau|e)\b|π", source) or not LOOKS_LIKE.search(source):
        return None
    source = source.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**").replace(" ", "").replace("\xa0", "")
    source = re.sub(r"(?<=\d) (?=\d{3}\b)", "", source)  # 12 000
    source = re.sub(r"(?<=\d),(?=\d)(?![^()]*;)", ".", source) if "(" not in source else re.sub(r"(?<=\d),(?=\d)", ".", source)
    source = source.replace(";", ",")
    source = re.sub(r"([\d.]+)\s*%\s*(?:de|of)\s*", r"(\1/100)*", source)
    # « 150 + 20 % » : le pourcentage porte sur ce qui précède.
    plus = re.fullmatch(r"(.+?)\s*([-+])\s*([\d.]+)\s*%", source)
    if plus:
        source = f"({plus[1]})*(1{plus[2]}{plus[3]}/100)"
    source = re.sub(r"([\d.]+)\s*%(?!\s*[\d(])", r"(\1/100)", source)
    source = re.sub(r"(\d+)\s*!", r"__fact(\1)", source)
    try:
        tree = ast.parse(source, mode="eval")
        value = _node(tree.body)
    except (NotACalculation, SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError, RecursionError, MemoryError):
        return None
    if not isinstance(value, (int, float)) or abs(value) > 1e300 or value != value:
        return None
    return value


def _node(node: ast.AST) -> float | int:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id.lower() in CONSTANTS:
        return CONSTANTS[node.id.lower()]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _node(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _node(node.left), _node(node.right)
        if isinstance(node.op, ast.Pow):
            # Ni nombres à des millions de chiffres, ni résultats complexes.
            if abs(right) > MAX_POWER or abs(left) > 1e100 or (left < 0 and right != int(right)):
                raise NotACalculation
            return left ** right
        if type(node.op) in BINARY:
            return BINARY[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        name = node.func.id.lower()
        arguments = [_node(argument) for argument in node.args]
        if name == "__fact" and len(arguments) == 1 and isinstance(arguments[0], int) and 0 <= arguments[0] <= MAX_FACTORIAL:
            return math.factorial(arguments[0])
        if name in FUNCTIONS and arguments:
            return FUNCTIONS[name](*arguments)
    raise NotACalculation


def show(value: float | int) -> str:
    """Nombre à la française : espaces fines, virgule, sans décimales inutiles."""
    if isinstance(value, int) or (abs(value) < 1e15 and value == int(value)):
        text = f"{int(value):,}"
        return (text if len(text) < 30 else f"{value:.6e}").replace(",", " ").replace(".", ",")
    if abs(value) >= 1e15 or abs(value) < 1e-6:
        return f"{value:.6g}".replace(".", ",")
    whole, _, rest = f"{value:,.10g}".partition(".")
    if "e" in whole + rest:
        return f"{value:.10g}".replace(".", ",")
    return whole.replace(",", " ") + (f",{rest}" if rest else "")


def plain(value: float | int) -> str:
    """Le même nombre, à coller ailleurs."""
    if isinstance(value, int) or (abs(value) < 1e15 and value == int(value)):
        return str(int(value))
    return f"{value:.10g}".replace(".", ",")


# -- conversions ----------------------------------------------------------------------------

#: dimension → (facteur vers l'unité de base, noms). Le premier nom est celui affiché.
UNITS: dict[str, list[tuple[float, tuple[str, ...]]]] = {
    "longueur": [
        (1, ("m", "mètre", "metre", "meter")), (1000, ("km", "kilomètre", "kilometre", "kilometer")),
        (0.01, ("cm", "centimètre", "centimetre")), (0.001, ("mm", "millimètre", "millimetre")), (1e-6, ("µm", "um", "micron")),
        (1609.344, ("mi", "mile", "miles")), (0.3048, ("ft", "pied", "foot", "feet")), (0.0254, ("in", "pouce", "inch", "inches", '"')),
        (0.9144, ("yd", "yard")), (1852, ("nmi", "mille marin", "milles marins")),
    ],
    "masse": [
        (1, ("kg", "kilo", "kilogramme")), (0.001, ("g", "gramme")), (1e-6, ("mg", "milligramme")), (1000, ("t", "tonne")),
        (0.45359237, ("lb", "livre", "pound", "lbs")), (0.028349523125, ("oz", "once", "ounce")), (6.35029318, ("st", "stone")),
    ],
    "volume": [
        (1, ("l", "litre", "liter")), (0.01, ("cl", "centilitre")), (0.001, ("ml", "millilitre", "cm3", "cm³")), (0.1, ("dl", "décilitre", "decilitre")),
        (1000, ("m3", "m³")), (3.785411784, ("gal", "gallon")), (0.2365882365, ("tasse", "cup")), (0.0295735295625, ("fl oz", "floz")),
        (0.473176473, ("pt", "pinte", "pint")),
    ],
    "durée": [
        (1, ("s", "sec", "seconde")), (60, ("min", "minute")), (3600, ("h", "heure", "hour")), (86400, ("j", "jour", "day")),
        (604800, ("semaine", "sem", "week")), (2629800, ("mois", "month")), (31557600, ("an", "année", "annee", "year", "ans")), (0.001, ("ms", "milliseconde")),
    ],
    "vitesse": [(1, ("m/s",)), (1 / 3.6, ("km/h", "kmh", "kph")), (0.44704, ("mph", "mi/h")), (0.514444444, ("kn", "nœud", "noeud", "knot"))],
    "surface": [
        (1, ("m2", "m²")), (1e6, ("km2", "km²")), (1e-4, ("cm2", "cm²")), (10000, ("ha", "hectare")), (4046.8564224, ("acre",)),
        (0.09290304, ("ft2", "ft²", "pied carré")),
    ],
    "données": [
        (1, ("o", "octet", "b", "byte")), (1e3, ("ko", "kb")), (1e6, ("Mo", "mb")), (1e9, ("Go", "gb")), (1e12, ("To", "tb")), (1e15, ("Po", "pb")),
        (2**10, ("Kio", "kib")), (2**20, ("Mio", "mib")), (2**30, ("Gio", "gib")), (2**40, ("Tio", "tib")), (0.125, ("bit", "bits")),
        (125e3, ("Mbit", "mbits")), (125e6, ("Gbit", "gbits")),
    ],
    "pression": [(1, ("Pa", "pascal")), (100, ("hPa", "mbar")), (1000, ("kPa",)), (1e5, ("bar",)), (101325, ("atm",)), (6894.757293168, ("psi",)), (133.322387415, ("mmHg",))],
    "énergie": [(1, ("J", "joule")), (1000, ("kJ",)), (3600, ("Wh",)), (3.6e6, ("kWh",)), (4.184, ("cal", "calorie")), (4184, ("kcal",))],
    "angle": [(1, ("rad", "radian")), (math.pi / 180, ("°", "deg", "degré", "degre")), (math.pi / 200, ("gon", "grade"))],
}
TEMPERATURES = {"°c": "C", "c": "C", "celsius": "C", "°f": "F", "f": "F", "fahrenheit": "F", "k": "K", "kelvin": "K"}
BASES = {"hex": 16, "hexadécimal": 16, "hexa": 16, "bin": 2, "binaire": 2, "oct": 8, "octal": 8, "déc": 10, "décimal": 10, "decimal": 10, "dec": 10}
CONVERSION = re.compile(r"^(.+?)\s*(?:\ben\b|\bvers\b|\bto\b|\bin\b(?=\s)|->|→|=)\s*(.+)$", re.IGNORECASE)
QUANTITY = re.compile(r"^([-+]?[\d\s., ]*\d)\s*(.+)$")


def _lookup(name: str) -> tuple[str, float, str] | None:
    name = name.strip()
    fallback = None
    for dimension, units in UNITS.items():
        for factor, names in units:
            for known in names:
                if name == known:  # la casse compte d'abord : « Mo » et « mo »
                    return dimension, factor, names[0]
                low = name.lower()
                if fallback is None and low in {known.lower(), f"{known.lower()}s"} and len(low) > 1:
                    fallback = (dimension, factor, names[0])
                elif fallback is None and low == known.lower():
                    fallback = (dimension, factor, names[0])
    return fallback


def convert(text: str) -> tuple[float | int | str, str] | None:
    """(valeur, unité) pour « 10 km en miles », « 72 F en C », « 255 en hex »."""
    match = CONVERSION.match(text.strip())
    if not match:
        return None
    left, target = match[1].strip(), match[2].strip()
    base = BASES.get(target.lower())
    if base is not None:
        return _base(left, base)
    quantity = QUANTITY.match(left)
    if not quantity:
        return None
    try:
        value = float(re.sub(r"[\s ]", "", quantity[1]).replace(",", "."))
    except ValueError:
        return None
    source = quantity[2].strip()
    if source.lower() in TEMPERATURES and target.lower() in TEMPERATURES:
        kelvin = {"C": value + 273.15, "F": (value - 32) * 5 / 9 + 273.15, "K": value}[TEMPERATURES[source.lower()]]
        unit = TEMPERATURES[target.lower()]
        result = {"C": kelvin - 273.15, "F": (kelvin - 273.15) * 9 / 5 + 32, "K": kelvin}[unit]
        return round(result, 4), "K" if unit == "K" else f"°{unit}"
    first, second = _lookup(source), _lookup(target)
    if first is None or second is None or first[0] != second[0]:
        return None
    return float(f"{value * first[1] / second[1]:.8g}"), second[2]


def _base(text: str, base: int) -> tuple[str, str] | None:
    try:
        number = int(text.replace(" ", ""), 0)
    except ValueError:
        return None
    if abs(number) > 1 << 256:
        return None
    return {16: hex(number), 2: bin(number), 8: oct(number), 10: str(number)}[base], ""
