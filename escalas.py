# -*- coding: utf-8 -*-
"""
escalas.py (sin pandas)
Lee el maestro Excel con openpyxl y expone helpers para:
- /meta (ramas, meses, agrupamientos, categorias)
- /payload (básico / no_rem / suma_fija)
- reglas: conexiones Agua Potable, adicionales Fúnebres, título Turismo, cajero, KM
"""
from __future__ import annotations

import os
import re
import datetime as _dt
import unicodedata
from functools import lru_cache
from typing import Dict, Tuple, List, Any, Optional

from decimal import Decimal, ROUND_HALF_UP

import openpyxl


# ---------------------------
# Config
# ---------------------------

def _default_maestro_path() -> str:
    # Preferimos SIEMPRE data/maestro_actualizado.xlsx (evita conflicto con un maestro en raíz).
    # Resolvemos relativo a este archivo, no al CWD, para evitar errores 500 en deploy.
    here = os.path.dirname(__file__)

    p1 = os.path.join(here, "data", "maestro_actualizado.xlsx")
    if os.path.exists(p1):
        return p1

    p2 = os.path.join(here, "data", "maestro.xlsx")
    if os.path.exists(p2):
        return p2

    # último fallback (raíz del proyecto)
    p3 = os.path.join(here, "maestro.xlsx")
    if os.path.exists(p3):
        return p3

    return "maestro.xlsx"


MAESTRO_PATH = os.getenv("MAESTRO_PATH", _default_maestro_path())


def round2(x: float) -> float:
    """Redondeo a 2 decimales (half up) para importes."""
    try:
        return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


def _fmt_pct(x: float) -> str:
    """Formatea un porcentaje para etiqueta (1.0 -> '1', 1.5 -> '1.5')."""
    try:
        xf = float(x)
    except Exception:
        return str(x)
    if abs(xf - round(xf)) < 1e-9:
        return str(int(round(xf)))
    s = f"{xf:.2f}".rstrip('0').rstrip('.')
    return s


def _fmt_unidad_num(x: Any) -> str:
    """Formatea cantidades para la columna Unidad."""
    try:
        xf = float(x)
    except Exception:
        return ""
    if abs(xf - round(xf)) < 1e-9:
        return str(int(round(xf)))
    return f"{xf:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _fmt_unidad_pct(x: Any) -> str:
    n = _fmt_unidad_num(x)
    return f"{n}%" if n else ""


def _fmt_unidad_anios(x: Any) -> str:
    try:
        xf = float(x or 0)
    except Exception:
        return ""
    if xf <= 0:
        return ""
    n = _fmt_unidad_num(xf)
    return f"{n} año" if abs(xf - 1.0) < 1e-9 else f"{n} años"


def _unidad_pct_from_label(label: Any) -> str:
    s = str(label or "")
    m = re.search(r"\(([\d.,]+)\s*%\)", s)
    if not m:
        m = re.search(r"(?<![\d/])(\d+(?:[\.,]\d+)?)\s*%", s)
    return f"{m.group(1)}%" if m else ""


# ---------------------------
# Utils
# ---------------------------

def _mes_to_key(v: Any) -> str:
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.strftime("%Y-%m")
    if v is None:
        return ""
    s = str(v).strip()
    # admite "2026-04-01 00:00:00"
    if len(s) >= 7 and s[4] == "-" and s[6].isdigit():
        return s[:7]
    return s

def _to_float(v: Any) -> float:
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    # números argentinos: "1.176.516" o "1.176.516,50"
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except Exception:
        return 0.0

def _norm(s: Any) -> str:
    return str(s).strip() if s is not None else ""


def norm_rama(rama: Any) -> str:
    """Normaliza el nombre de rama para comparaciones."""
    return _norm(rama).upper().replace("  ", " ").strip()


def _norm_fold(s: Any) -> str:
    raw = unicodedata.normalize("NFKD", _norm(s))
    folded = raw.encode("ascii", "ignore").decode("ascii")
    return folded.upper().replace("  ", " ").strip()


def aplica_osecac_fijo(rama: Any, mes: Any) -> bool:
    """Define si corresponde el aporte fijo OSECAC $100."""
    mes_k = _mes_to_key(mes)
    if not mes_k or mes_k < "2026-04":
        return True
    return False



def _extract_hs_from_categoria(cat: Any) -> Optional[float]:
    """Extrae horas de una categoría tipo '... 20HS' / '... 36 hs'."""
    s = _norm(cat).upper()
    if not s:
        return None
    m = re.search(r"(\d+(?:[\.,]\d+)?)\s*H", s)
    if not m:
        return None
    raw = m.group(1).replace(",", ".")
    try:
        v = float(raw)
    except Exception:
        return None
    # límites razonables
    if v <= 0 or v > 48:
        return None
    return v

EXTRAORDINARIA_REVISION_2026 = "Asignación Extraordinaria por Única Vez - Revisión 2026"
SUMA_UNICA_OCTUBRE_2026 = "Suma No Remunerativa Única - Revisión octubre 2026"
SUMA_UNICA_TURISMO_NOVIEMBRE_2026 = "Suma No Remunerativa Única - Revisión noviembre 2026"
SUMA_UNICA_CEREALES_NOVIEMBRE_2026 = "Suma No Remunerativa Única - Revisión 2026"
MESES_CEREALES_ACUERDO_NOVIEMBRE_2026 = ("2026-11", "2026-12", "2027-01")

# Importes anuales de caja y valores por km, por tramo, publicados en las escalas.
CEREALES_ADICIONALES_NOVIEMBRE_2026 = {
    ("2026-11", "HASTA 25.000 TN."): {"caja": (176622.86, 697470.72), "ayudante": (118.23, 145.46), "chofer": (145.79, 170.58)},
    ("2026-11", "DESDE 25.001 A 75.000 TN."): {"caja": (183566.82, 724928.45), "ayudante": (122.88, 157.30), "chofer": (151.53, 184.52)},
    ("2026-11", "MAS DE 75.000 TN."): {"caja": (191378.52, 755813.77), "ayudante": (128.12, 163.87), "chofer": (158.01, 192.24)},
    ("2026-12", "HASTA 25.000 TN."): {"caja": (183319.15, 723898.00), "ayudante": (122.71, 150.97), "chofer": (151.31, 177.04)},
    ("2026-12", "DESDE 25.001 A 75.000 TN."): {"caja": (190506.15, 752317.03), "ayudante": (127.52, 163.22), "chofer": (157.25, 191.46)},
    ("2026-12", "MAS DE 75.000 TN."): {"caja": (198591.25, 784283.24), "ayudante": (132.95, 170.02), "chofer": (163.96, 199.45)},
    ("2027-01", "HASTA 25.000 TN."): {"caja": (190249.86, 751250.32), "ayudante": (127.35, 156.67), "chofer": (157.03, 183.72)},
    ("2027-01", "DESDE 25.001 A 75.000 TN."): {"caja": (197688.41, 780664.15), "ayudante": (132.33, 169.35), "chofer": (163.18, 198.64)},
    ("2027-01", "MAS DE 75.000 TN."): {"caja": (206056.50, 813748.95), "ayudante": (137.94, 176.39), "chofer": (170.12, 206.92)},
}


def _es_revision_octubre_2026(rama: Any, mes: Any) -> bool:
    return (
        _norm_fold(rama) in ("GENERAL", "FUNEBRES", "AGUA POTABLE", "AGUA", "AGUAPOTABLE", "CALL CENTER")
        and _mes_to_key(mes) in ("2026-10", "2026-11")
    )


def _es_suma_unica(concepto: Any) -> bool:
    return _norm_fold(concepto) in (
        _norm_fold(EXTRAORDINARIA_REVISION_2026),
        _norm_fold(SUMA_UNICA_OCTUBRE_2026),
        _norm_fold(SUMA_UNICA_TURISMO_NOVIEMBRE_2026),
        _norm_fold(SUMA_UNICA_CEREALES_NOVIEMBRE_2026),
    )


def _es_revision_turismo_noviembre_2026(rama: Any, mes: Any) -> bool:
    return norm_rama(rama) == "TURISMO" and _mes_to_key(mes) in ("2026-11", "2026-12")


def _base_incagro(rama: str, agrup: str, mes: str, basico: float) -> float:
    if _mes_to_key(mes) in MESES_CEREALES_ACUERDO_NOVIEMBRE_2026:
        referencia = get_payload(rama, mes, agrup, "MAESTRANZA A")
        basico += referencia.get("no_rem", 0.0) + referencia.get("suma_fija", 0.0)
    return basico


def _nr_labels(rama: str, mes: Any = "") -> dict:
    """Nombres oficiales de los NR según rama (criterio César)."""
    r = _norm(rama).upper()
    mes_k = _mes_to_key(mes)
    if "2026-04" <= mes_k <= "2026-06" and norm_rama(r) == "CALL CENTER":
        return {
            "no_rem": "Aum. NR Suma Fija Acu. Abr 26",
            "suma_fija": "Recomp. NR Acu. Abr 26",
        }
    if mes_k >= "2026-07" and r in (
        "CALL CENTER",
        "CALLCENTER",
        "CALL",
        "CENTRO DE LLAMADAS",
        "CENTRO DE LLAMADA",
    ):
        return {
            "no_rem": "Aum. NR Suma Fija Acu. Jul 26",
            "suma_fija": "Recomp. NR Acu. Jul 26",
        }
    if mes_k >= "2026-05" and r == "TURISMO":
        return {
            "no_rem": "Incr. NR. Acu. May 26",
            "suma_fija": "Recomp. Acu. May 26",
        }
    if mes_k >= "2026-04" and r in ("GENERAL", "FUNEBRES", "FÚNEBRES", "AGUA POTABLE", "CEREALES"):
        return {
            "no_rem": "Incr. NR. Acu. Abr 26",
            "suma_fija": "Recomp. Acu. Abr 26",
        }
    if r in ("TURISMO", "CEREALES"):
        # En el maestro de Turismo/Cereales, suele venir 60k en no_rem y 40k en suma_fija.
        return {
            "no_rem": "Recomp. NR. Acu. 26",
            "suma_fija": "Incr. NR. Acu. Ene 26",
        }
    return {
        "no_rem": "Incr. NR. Acu. Dic 25",
        "suma_fija": "Recomp. NR. Acu. 25",
    }

# ---------------------------
# Maestro loader / parser
# ---------------------------

@lru_cache(maxsize=1)
def _load_wb() -> openpyxl.Workbook:
    return openpyxl.load_workbook(MAESTRO_PATH, data_only=True)

@lru_cache(maxsize=1)
def _build_index() -> Dict[str, Any]:
    wb = _load_wb()

    # salida
    payload: Dict[Tuple[str, str, str, str], Dict[str, float]] = {}
    ramas_set = set()
    meses_set = set()
    agrup_by_rama: Dict[str, set] = {}
    cat_by_rama_agrup: Dict[Tuple[str, str], set] = {}
    meses_by_rama: Dict[str, set] = {}

    def add_row(
        rama: str,
        agrup: str,
        cat: str,
        mes: str,
        bas: float,
        nr: float,
        sf: float,
        extraordinaria: float = 0.0,
    ):
        rama_u = _norm(rama).upper()
        agrup_u = _norm(agrup).upper() if _norm(agrup) else "—"
        cat_u = _norm(cat).upper() if _norm(cat) else "—"

        # Fix maestro FUNEBRES: a veces las categorías quedaron en "Agrupamiento" y "Categoria" viene vacío.
        if rama_u in ("FUNEBRES", "FÚNEBRES") and (cat_u == "—" or cat_u == "") and agrup_u not in ("—", ""):
            cat_u = agrup_u
            agrup_u = "—"
        mes_k = _mes_to_key(mes)

        if not rama_u or not mes_k:
            return

        payload[(rama_u, agrup_u, cat_u, mes_k)] = {
            "basico": bas,
            "no_rem": nr,
            "suma_fija": sf,
            "extraordinaria": extraordinaria,
        }
        # Alias de categoría (Fúnebres): permitir lookup sin la letra final "(A/B/C/D)"
        if rama_u in ("FUNEBRES", "FÚNEBRES"):
            cat_base = re.sub(r"\s*\([A-D]\)\s*$", "", cat_u).strip()
            if cat_base and cat_base != cat_u:
                payload[(rama_u, agrup_u, cat_base, mes_k)] = {
                    "basico": bas,
                    "no_rem": nr,
                    "suma_fija": sf,
                    "extraordinaria": extraordinaria,
                }
        ramas_set.add(rama_u)
        meses_set.add(mes_k)
        agrup_by_rama.setdefault(rama_u, set()).add(agrup_u)
        cat_by_rama_agrup.setdefault((rama_u, agrup_u), set()).add(cat_u)
        meses_by_rama.setdefault(rama_u, set()).add(mes_k)

    # --- Tabulares (GENERAL, TURISMO, FUNEBRES, CEREALES, CALL CENTER)
    for sh_name in wb.sheetnames:
        if not sh_name.startswith("Categorias_"):
            continue
        if sh_name == "Categorias_Agua_Potable":
            continue  # parse especial abajo

        ws = wb[sh_name]
        # headers en fila 1
        headers = [_norm(ws.cell(1, c).value).lower() for c in range(1, 10)]
        # buscamos indices
        def idx(name: str) -> Optional[int]:
            for i,h in enumerate(headers, start=1):
                if h == name:
                    return i
            return None

        i_rama = idx("rama") or 1
        i_agr = idx("agrupamiento") or 2
        i_cat = idx("categoria") or 3
        i_mes = idx("mes") or 4
        i_bas = idx("basico") or 5
        i_nr  = idx("no_rem") or 6
        i_sf  = idx("suma_fija") or 7
        i_extra = idx("asignacion_extraordinaria")

        for r in range(2, ws.max_row + 1):
            rama = ws.cell(r, i_rama).value
            if rama is None:
                continue
            mes = ws.cell(r, i_mes).value
            rama_u = _norm(rama).upper()
            agrup = ws.cell(r, i_agr).value
            cat = ws.cell(r, i_cat).value
            bas = _to_float(ws.cell(r, i_bas).value)
            nr  = _to_float(ws.cell(r, i_nr).value)
            sf  = _to_float(ws.cell(r, i_sf).value)
            extraordinaria = _to_float(ws.cell(r, i_extra).value) if i_extra else 0.0
            add_row(rama_u, agrup, cat, mes, bas, nr, sf, extraordinaria)

    # --- AGUA POTABLE (sheet no tabular, por bloques)
    if "Categorias_Agua_Potable" in wb.sheetnames:
        ws = wb["Categorias_Agua_Potable"]
        rama_u = "AGUA POTABLE"
        current_agr = "—"
        current_cat = ""
        in_table = False

        for r in range(1, ws.max_row + 1):
            a = ws.cell(r, 1).value
            b = ws.cell(r, 2).value
            c = ws.cell(r, 3).value
            d = ws.cell(r, 4).value

            a_s = _norm(a)

            # AGRUPAMIENTO:
            if isinstance(a, str) and a_s.upper().startswith("AGRUPAMIENTO"):
                # el valor puede venir en col 2
                current_agr = _norm(b) if _norm(b) else "—"
                in_table = False
                continue

            # Categoría:
            if isinstance(a, str) and a_s.upper().startswith("CATEGOR"):
                current_cat = _norm(b)
                in_table = False
                continue

            # header MES - AÑO
            if isinstance(a, str) and a_s.upper().startswith("MES"):
                in_table = True
                continue

            if not in_table:
                continue

            # filas de mes
            mes_k = _mes_to_key(a)
            if not mes_k or mes_k.lower().startswith("mes"):
                continue

            bas = _to_float(b)
            # En Agua Potable, los NR vienen como 2 columnas (incrementos NR) => los consolidamos en "suma_fija"
            sf = _to_float(c) + _to_float(d)
            nr = 0.0

            add_row(rama_u, current_agr or "—", current_cat or "—", mes_k, bas, nr, sf)

    # ---------------------------
    # Adicionales Fúnebres
    # ---------------------------
    # La hoja "Adicionales" del maestro puede venir en distintos formatos según versión.
    # Formato usual actual (enero 2026): Rama | Concepto | Mes | Valor | Detalle
    # Otros formatos posibles: Rama | Concepto | Mes | Tipo | Monto | % | Observación
    funebres_adic: Dict[str, List[Dict[str, Any]]] = {}  # mes -> list
    if "Adicionales" in wb.sheetnames:
        ws = wb["Adicionales"]

        # Mapear columnas por encabezados (fila 1)
        header = {}
        for c in range(1, ws.max_column + 1):
            h = _norm(ws.cell(1, c).value)
            if h:
                header[h.lower()] = c

        col_rama = header.get("rama", 1)
        col_concepto = header.get("concepto", 2)
        col_mes = header.get("mes", 3)
        col_tipo = header.get("tipo")  # opcional
        col_monto = header.get("monto") or header.get("valor") or header.get("importe")
        col_pct = header.get("%") or header.get("porcentaje") or header.get("pct")
        col_obs = header.get("observación") or header.get("observacion") or header.get("detalle") or header.get("obs")

        for r in range(2, ws.max_row + 1):
            rama = _norm(ws.cell(r, col_rama).value)
            if rama.lower() not in ["funebres", "fúnebres"]:
                continue

            concepto_raw = _norm(ws.cell(r, col_concepto).value)
            mes_k = _mes_to_key(ws.cell(r, col_mes).value)
            if not mes_k or not concepto_raw:
                continue

            tipo_raw = _norm(ws.cell(r, col_tipo).value).lower() if col_tipo else ""
            monto_val = _to_float(ws.cell(r, col_monto).value) if col_monto else 0.0
            pct_val = _to_float(ws.cell(r, col_pct).value) if col_pct else 0.0
            obs_raw = _norm(ws.cell(r, col_obs).value) if col_obs else ""

            # Determinar tipo
            tipo = "pct" if ("por" in tipo_raw or "%" in tipo_raw) else "monto"

            # Etiquetas amigables (como en el HTML offline)
            # IMPORTANTÍSIMO (Fúnebres):
            # - "Adicional General (todo el personal, incluidos choferes)" corresponde a
            #   **Manipulación de cadáveres** (Inciso 1).
            # - "Personal no incluido en inciso 1" corresponde a **Resto del personal** (Inciso 2).
            # El texto del inciso 2 menciona "inciso 1", por eso se evalúa primero "no incluido".
            cl = concepto_raw.lower()
            label = concepto_raw
            if "indument" in cl:
                label = "Indumentaria"
            elif "no incluido" in cl:
                label = "Resto del personal"
            elif ("general" in cl) or ("todo el personal" in cl) or ("cadaver" in cl) or ("cadáver" in cl) or re.search(r"\binciso\s*1\b", cl):
                # Ojo: este concepto suele venir como "... incluidos choferes", por eso
                # se evalúa ANTES que el de chofer/furgonero.
                label = "Manipulación de cadáveres"
            elif "furgon" in cl or "chofer/furgon" in cl:
                label = "Chofer/Furgonero"

            funebres_adic.setdefault(mes_k, []).append({
                "id": concepto_raw,   # id estable (se usa en fun_adic[] del /calcular)
                "label": label,
                "tipo": tipo,
                "monto": monto_val if tipo == "monto" else 0.0,
                "pct": pct_val if tipo == "pct" else 0.0,
                "obs": obs_raw,
            })


    # ---------------------------
    # Build meta
    # ---------------------------
    ramas = sorted(ramas_set)
    meses = sorted(meses_set)

    agrupamientos: Dict[str, List[str]] = {}
    categorias: Dict[str, Dict[str, List[str]]] = {}

    for rama in ramas:
        agrupamientos[rama] = sorted(list(agrup_by_rama.get(rama, set())))
        categorias[rama] = {}
        for agr in agrupamientos[rama]:
            categorias[rama][agr] = sorted(list(cat_by_rama_agrup.get((rama, agr), set())))

    return {
        "payload": payload,
        "meta": {
            "ramas": ramas,
            "meses": meses,
            "agrupamientos": agrupamientos,
            "categorias": categorias,
        },
        "meses_by_rama": {k: sorted(list(v)) for k, v in meses_by_rama.items()},
        "funebres_adic": funebres_adic,
    }


# ---------------------------
# Public API (used by main.py)
# ---------------------------

def get_meta() -> Dict[str, Any]:
    return _build_index()["meta"]

def get_payload(
    rama: str,
    mes: str,
    agrup: str = "—",
    categoria: str = "—",
    conex_cat: str = "",
    conexiones: int = 0,
    fun_adic: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Devuelve los valores base del maestro para la combinación dada.

    Se usa en:
      - /payload (solo rama + mes)
      - /calcular (rama + mes + agrup + categoria) como base.
    """
    idx = _build_index()
    key = (_norm(rama).upper(), (_norm(agrup).upper() if _norm(agrup) else "—"), (_norm(categoria).upper() if _norm(categoria) else "—"), _mes_to_key(mes))
    rec = idx["payload"].get(key)

    if not rec:
        # fallback: algunos front mandan "—" en agrup/cat o vienen vacíos
        key2 = (_norm(rama).upper(), "—", "—", _mes_to_key(mes))
        rec = idx["payload"].get(key2)

    if not rec:
        return {
            "ok": False,
            "error": "No se encontró esa combinación en el maestro",
            "rama": _norm(rama).upper(),
            "agrup": (_norm(agrup).upper() if _norm(agrup) else "—"),
            "categoria": (_norm(categoria).upper() if _norm(categoria) else "—"),
            "mes": _mes_to_key(mes),
        }

    labels = _nr_labels(key[0], key[3])

    out = {"ok": True, "rama": key[0], "agrup": key[1], "categoria": key[2], "mes": key[3], **rec, "labels": labels}

    # Agua Potable: ajustar valores base según selector de conexiones (A/B/C/D)
    if norm_rama(key[0]) in ("AGUA POTABLE", "AGUA", "AGUAPOTABLE") and (conex_cat or conexiones):
        regla = match_regla_conexiones(conex_cat or conexiones)
        try:
            f = float(regla.get("factor", 1.0))
        except Exception:
            f = 1.0
        if f and f != 1.0:
            out["basico"] = round2(out.get("basico", 0.0) * f)
            out["no_rem"] = round2(out.get("no_rem", 0.0) * f)
            out["suma_fija"] = round2(out.get("suma_fija", 0.0) * f)
            if not _es_revision_octubre_2026(rama, mes):
                out["extraordinaria"] = round2(out.get("extraordinaria", 0.0) * f)
            out["conex_cat"] = _norm(conex_cat).upper() if conex_cat else ""
            out["conexiones"] = int(conexiones or 0)

    return out


# Compat: algunos módulos históricos importan find_row().
# Devuelve el registro del maestro para (rama, agrup, categoria, mes) o None si no existe.
def find_row(rama: str, agrup: str, categoria: str, mes: str) -> Optional[Dict[str, Any]]:
    res = get_payload(rama=rama, mes=mes, agrup=agrup, categoria=categoria)
    if not isinstance(res, dict) or not res.get("ok"):
        return None
    return res


def _positive_float(value: Any) -> float:
    try:
        return max(0.0, float(value or 0.0))
    except Exception:
        return 0.0


def _canon_ref(s: Any) -> str:
    s = _norm(s).upper()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _basico_ref_empleador(_rama: str, _mes: str, candidates: List[str], agrup_hint: Optional[str] = None) -> float:
    idx = _build_index()
    mes_k = _mes_to_key(_mes)
    cand_can = [_canon_ref(c) for c in candidates]
    agr_can = _canon_ref(agrup_hint) if agrup_hint else None

    def _search(rama_k: str, agr_k: Optional[str]) -> float:
        for contains in (False, True):
            for (r, _agr, cat, m), rec in idx.get("payload", {}).items():
                if r != rama_k or m != mes_k:
                    continue
                if agr_k and _canon_ref(_agr) != agr_k:
                    continue
                cat_c = _canon_ref(cat)
                if "MENORES" in cat_c:
                    continue
                ok = any((cc in cat_c) for cc in cand_can) if contains else (cat_c in cand_can)
                if ok:
                    try:
                        return float(rec.get("basico") or 0.0)
                    except Exception:
                        return 0.0
        return 0.0

    r0 = _canon_ref(_rama)
    v = _search(r0, agr_can) if agr_can else 0.0
    if not v:
        v = _search(r0, None)
    if (not v) and r0 != "GENERAL":
        v = _search("GENERAL", agr_can) if agr_can else 0.0
    if (not v) and r0 != "GENERAL":
        v = _search("GENERAL", None)
    return float(v or 0.0)


def _calcular_contribuciones_empleador(
    *,
    rama: str,
    agrup: str,
    mes: str,
    regimen_contribuciones: str = "inciso_b",
    art_pct: float = 3,
    art_fijo: float = 1765,
    seguro_vida_cct_prima: float = 0,
    osecac: bool = True,
    jubilado: bool = False,
    rem_aportes: float = 0,
    os_base: float = 0,
    base_fs: float = 0,
    bruto_trabajador: float = 0,
    basico_ref_fallback: float = 0,
    fuera_convenio: bool = False,
    incatur_base_remuneraciones: Optional[float] = None,
) -> Dict[str, Any]:
    def contrib_item(concepto: str, importe: float, base_num: float = 0.0, unidad: Any = "") -> Dict[str, Any]:
        out = {
            "concepto": concepto,
            "importe": float(round2(importe)),
        }
        unidad_txt = str(unidad or "").strip() or _unidad_pct_from_label(concepto)
        if unidad_txt:
            out["unidad"] = unidad_txt
        if base_num:
            out["base"] = float(round2(base_num))
        return out

    regimen_raw = _norm_fold(regimen_contribuciones)
    if "RIFL" in regimen_raw:
        regimen_key = "rifl"
        regimen_label = "RIFL 5%"
        ss_rates = [
            ("SIPA empleador (1,31%)", 1.31),
            ("INSSJP / PAMI empleador (3%)", 3.0),
            ("Asignaciones Familiares (0,57%)", 0.57),
            ("Fondo Nacional de Empleo (0,12%)", 0.12),
        ]
    elif "20" in regimen_raw or regimen_raw.endswith("A"):
        regimen_key = "inciso_a"
        regimen_label = "Inciso A 20,40%"
        ss_rates = [
            ("SIPA empleador (12,35%)", 12.35),
            ("INSSJP / PAMI empleador (1,58%)", 1.58),
            ("Asignaciones Familiares (5,40%)", 5.40),
            ("Fondo Nacional de Empleo (1,07%)", 1.07),
        ]
    else:
        regimen_key = "inciso_b"
        regimen_label = "Inciso B 18%"
        ss_rates = [
            ("SIPA empleador (10,77%)", 10.77),
            ("INSSJP / PAMI empleador (1,58%)", 1.58),
            ("Asignaciones Familiares (4,70%)", 4.70),
            ("Fondo Nacional de Empleo (0,95%)", 0.95),
        ]

    aplica_costo_empleador = bool(_mes_to_key(mes) and _mes_to_key(mes) >= "2026-05")
    items: List[Dict[str, Any]] = []
    contrib_base_ss = round2(_positive_float(rem_aportes))
    os_base_f = round2(_positive_float(os_base))
    base_fs_f = round2(_positive_float(base_fs))

    if aplica_costo_empleador and contrib_base_ss:
        for label, pct in ss_rates:
            items.append(contrib_item(label, contrib_base_ss * (pct / 100.0), contrib_base_ss))

    # La contribución patronal de Obra Social corresponde aun cuando el trabajador
    # no elija OSECAC. El selector define la base (REM+NR o solo REM), no la existencia
    # de la contribución.
    if aplica_costo_empleador and not bool(jubilado) and os_base_f:
        items.append(contrib_item("Obra Social empleador (6%)", os_base_f * 0.06, os_base_f))

    art_pct_f = _positive_float(art_pct)
    if aplica_costo_empleador and art_pct_f and base_fs_f:
        items.append(contrib_item(f"ART variable ({_fmt_pct(art_pct_f)}%)", base_fs_f * (art_pct_f / 100.0), base_fs_f))

    art_fijo_monto = round2(_positive_float(art_fijo)) if aplica_costo_empleador else 0.0
    if art_fijo_monto:
        items.append(contrib_item("FFEP / ART fijo", art_fijo_monto))

    scvo_monto = 424.62 if aplica_costo_empleador else 0.0
    if scvo_monto:
        items.append(contrib_item("Seguro de vida obligatorio Dec. 1567/74", scvo_monto))

    seguro_prima = 0.0 if bool(fuera_convenio) else round2(_positive_float(seguro_vida_cct_prima))
    seguro_trabajador = round2(seguro_prima / 3.0) if seguro_prima else 0.0
    seguro_empleador = round2(seguro_prima * (2.0 / 3.0)) if seguro_prima else 0.0
    if aplica_costo_empleador and seguro_empleador:
        items.append(contrib_item("Seguro vida art. 97 CCT 130/75 empleador (2/3)", seguro_empleador, seguro_prima))

    rama_norm = _norm_fold(rama)
    if aplica_costo_empleador and not bool(fuera_convenio):
        if rama_norm in ("GENERAL", "FUNEBRES", "FUNEBRE", "AGUA POTABLE", "AGUA", "AGUAPOTABLE"):
            inacap_base = (
                _basico_ref_empleador("GENERAL", mes, ["MAESTRANZA A", "MAESTRANZA  A"], "GENERAL")
                or _basico_ref_empleador(rama, mes, ["MAESTRANZA A", "MAESTRANZA  A"], agrup)
                or _positive_float(basico_ref_fallback)
            )
            if inacap_base:
                items.append(contrib_item("INACAP (0,5%)", inacap_base * 0.005, inacap_base))
        elif rama_norm == "TURISMO":
            incatur_base = round2(_positive_float(bruto_trabajador if incatur_base_remuneraciones is None else incatur_base_remuneraciones))
            if incatur_base:
                items.append(contrib_item("INCATUR (1%)", incatur_base * 0.01, incatur_base))
        elif rama_norm == "CEREALES":
            incagro_base = (
                _basico_ref_empleador(rama, mes, ["MAESTRANZA A", "MAESTRANZA  A"], agrup)
                or _positive_float(basico_ref_fallback)
            )
            incagro_base = _base_incagro(rama, agrup, mes, incagro_base)
            if incagro_base:
                items.append(contrib_item("INCAGRO (1%)", incagro_base * 0.01, incagro_base))

        items.append(contrib_item("OSECAC contribucion patronal adicional", 28000.0))

    if aplica_costo_empleador and not bool(fuera_convenio) and rama_norm != "CEREALES" and contrib_base_ss:
        items.append(contrib_item("La Estrella (1,60%)", contrib_base_ss * 0.016, contrib_base_ss))

    total = round2(sum(float(x.get("importe") or 0.0) for x in items))
    costo_total = round2(_positive_float(bruto_trabajador) + total)
    return {
        "regimen": regimen_key,
        "regimen_label": regimen_label,
        "items": items,
        "total": float(total),
        "costo_laboral_total": float(costo_total),
        "seguro_vida_cct_prima": float(seguro_prima),
        "seguro_vida_cct_trabajador": float(seguro_trabajador),
        "seguro_vida_cct_empleador": float(seguro_empleador),
    }


def _tope_indemnizatorio_art245(rama: str, mes: str) -> Dict[str, Any]:
    idx = _build_index()
    rama_k = _canon_ref(rama)
    mes_k = _mes_to_key(mes)
    valores: List[float] = []
    vistos = set()
    for (r, agr, cat, m), rec in idx.get("payload", {}).items():
        if r != rama_k or m != mes_k:
            continue
        cat_c = _canon_ref(cat)
        if not cat_c or "MENORES" in cat_c:
            continue
        key = (r, agr, cat_c, m)
        if key in vistos:
            continue
        vistos.add(key)
        bas = _positive_float(rec.get("basico"))
        nr = round2(_positive_float(rec.get("no_rem")) + _positive_float(rec.get("suma_fija")))
        base_categoria = round2(bas + nr)
        if base_categoria <= 0:
            continue
        presentismo = round2(base_categoria / 12.0)
        valores.append(round2(base_categoria + presentismo))
    if not valores:
        return {
            "aplica": False,
            "rama": rama_k,
            "mes": mes_k,
            "cantidad": 0,
            "promedio_base": 0.0,
            "tope_mensual": 0.0,
        }
    promedio = round2(sum(valores) / len(valores))
    return {
        "aplica": True,
        "rama": rama_k,
        "mes": mes_k,
        "cantidad": len(valores),
        "promedio_base": float(promedio),
        "tope_mensual": float(round2(promedio * 3.0)),
        "origen": "estimacion_escalas",
        "homologado": False,
        "incluye_presentismo": True,
        "incluye_no_remunerativos": True,
    }

# ANSES: topes por periodo devengado, no por fecha de pago.
# Solo aportes personales; no contribuciones patronales. Guia 31 LSD.
_TOPES_ANSES = {
    "2026-01": 3823372.95,  # Resolución ANSES 381/2025
    "2026-02": 3932339.08,  # Resolución ANSES 21/2026
    "2026-03": 4045590.45,  # Resolución ANSES 38/2026
    "2026-04": 4162912.57,  # Resolución ANSES 74/2026
    "2026-05": 4303619.01,  # Resolución ANSES 110/2026
    "2026-06": 4414652.38,  # Resolución ANSES 139/2026
    "2026-07": 4509567.41,  # Resolución ANSES 186/2026
    "2026-08": 4594798.23,  # Resolución ANSES 232/2026
    "2026-09": 4691748.47,  # Resolución ANSES 257/2026
    "2026-10": 4769631.49,  # Resolución ANSES 284/2026
    "2026-11": 4861685.38,  # Resolución ANSES 304/2026
    "2026-12": 4967183.95,  # Resolución ANSES 327/2026
    "2027-01": 5042685.15,  # Resolución ANSES 347/2026
}

def _tope_legal(mes: str, dias: float = 30, divisor: float = 30) -> float:
    t = _TOPES_ANSES.get(_mes_to_key(mes), 0.0)
    return float((Decimal(str(t))*Decimal(str(max(0,dias)))/Decimal(str(divisor))).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))

def _base_topada(base: float, tope: float) -> float:
    return min(max(0.0, base), tope) if tope > 0 else max(0.0, base)

def _obra_social_base(result: Dict[str, Any]) -> float:
    if "base_os_patronal" in result:
        return float(result["base_os_patronal"])
    return next((float(x.get("base", 0.0)) for x in result.get("items", [])
                 if x.get("concepto") == "Obra Social 3%"), 0.0)


def calcular_payload(
    rama: str,
    agrup: str,
    categoria: str,
    mes: str,
    fecha_alta: str = "",
    jornada: float = 48,
    basico_manual: float = 0,
    basico_cct_superior: float = 0,
    fuera_convenio: bool = False,
    anios_antig: float = 0,
    osecac: bool = True,
    obra_social_sobre_no_rem: bool = True,
    afiliado: bool = False,
    sind_pct: float = 0,
    sind_fijo: float = 0,
    aporte_zonal_nombre: str = "",
    aporte_zonal_pct: float = 0,
    tope_aportes_mensual: float = 0,
    tope_aportes_sac: float = 0,
    titulo_pct: float = 0,
    zona_pct: float = 0,
    fer_no_trab: int = 0,
    fer_trab: int = 0,
    vac_goz: int = 0,
    aus_inj: int = 0,
    # Etapa 8: Jubilado / Suspensión-Licencia sin goce / Embargo
    jubilado: bool = False,
    susp_dias: int = 0,
    embargo: float = 0,
    # Horas (cantidades)
    hex50: float = 0,
    hex100: float = 0,
    hs_noct: float = 0,

    # Adicional por KM (Art. 36 Chofer/Ayudante)
    km_tipo: str = "",
    km_menos100: float = 0,
    km_mas100: float = 0,
    # Etapa 5/6: A cuenta (REM) / Viáticos (NR sin aportes)
    a_cuenta_rem: float = 0,
    adicional_empresa_rem: float = 0,
    comisiones_rem: float = 0,
    viaticos_nr: float = 0,
    custom_rem_pct: float = 0,
    custom_nr_pct: float = 0,

    # Etapa 7: Manejo de Caja / Vidriera / Adelanto
    manejo_caja: bool = False,
    cajero_tipo: str = "",
    faltante_caja: float = 0,
    armado_vidriera: bool = False,
    adelanto_sueldo: float = 0,
    adelanto_vacaciones: float = 0,
    # SAC (estimación proporcional en mensual)
    sac_prop_mes: bool = False,
    # Empresas: base real tomada de liquidaciones mensuales ya guardadas.
    # Los valores negativos conservan el cálculo público basado en escalas.
    sac_base_rem: float = -1,
    sac_base_nr: float = -1,
    sac_factor: float = 1,
    sac_base_period: str = "",
    # Agua potable: selector A/B/C/D (impacta en básicos y NR). Se mantiene conexiones por compatibilidad.
    conex_cat: str = "",
    conexiones: int = 0,
    # Fúnebres: ids de adicionales seleccionados (coma-separados)
    fun_adic: str = "",
    # Ley 27.802 / art. 140 LCT: conceptos a cargo del empleador
    regimen_contribuciones: str = "inciso_b",
    art_pct: float = 3,
    art_fijo: float = 1765,
    scvo_legal: bool = True,
    seguro_vida_cct_prima: float = 0,
    osecac_adicional_patronal: bool = True,
    la_estrella: bool = True,
    instituto_capacitacion: bool = True,
    dias_liquidar: int = 0,
    _os_48_simulation: bool = False,
) -> Dict[str, Any]:
    """Cálculo del endpoint /calcular (servidor).

    El front NO calcula: solo renderiza.
    Devuelve items + totales numéricos para que el HTML muestre cada fila.

    Versión núcleo (GENERAL): Básico, Antigüedad, Presentismo, NR base y descuentos principales.
    """
    os_original_params = locals().copy()
    base = get_payload(rama=rama, mes=mes, agrup=agrup, categoria=categoria)
    if not base.get("ok"):
        return base
    mes_key = _mes_to_key(base.get("mes") or mes)
    aplica_costo_empleador = bool(mes_key and mes_key >= "2026-05")

    # Ingreso durante el período: los conceptos salariales automáticos se liquidan
    # desde el día de alta con divisor mensual de 30. Ej.: día 15 => 16 días.
    dias_ingreso = 30
    fecha_alta_txt = str(fecha_alta or "").strip()
    if fecha_alta_txt and mes_key:
        try:
            alta_dt = _dt.datetime.strptime(fecha_alta_txt[:10], "%Y-%m-%d").date()
            mes_anio, mes_numero = (int(x) for x in mes_key.split("-", 1))
            alta_periodo = (alta_dt.year, alta_dt.month)
            periodo = (mes_anio, mes_numero)
            if alta_periodo > periodo:
                dias_ingreso = 0
            elif alta_periodo == periodo:
                dias_ingreso = max(1, 30 - min(alta_dt.day, 30) + 1)
        except Exception:
            dias_ingreso = 30
    # Cero mantiene el modo automático por fecha de alta; 1..30 son días
    # remunerados indicados por el usuario, sin volver a descontar el ingreso.
    try:
        dias_manual = int(dias_liquidar)
        if float(dias_liquidar) != dias_manual or not 0 <= dias_manual <= 30:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        return {"ok": False, "error": "Los días a liquidar deben ser enteros entre 1 y 30 (0 = mes automático)."}
    if dias_manual:
        if dias_manual > dias_ingreso:
            return {"ok": False, "error": "Los días a liquidar superan los disponibles desde la fecha de alta."}
        dias_ingreso = dias_manual
    for novedad in (fer_trab, fer_no_trab, vac_goz, aus_inj, susp_dias):
        if dias_manual and int(novedad or 0) > dias_ingreso:
            return {"ok": False, "error": "Una novedad supera los días a liquidar."}
    if dias_manual and int(fer_trab or 0) + int(fer_no_trab or 0) > dias_ingreso:
        return {"ok": False, "error": "Los feriados superan los días a liquidar."}
    factor_ingreso = float(dias_ingreso) / 30.0

    # -------- Bases prorrateadas (48hs) --------
    # CALL CENTER: la categoría ya trae su jornada (20/21/24/30/34/35/36/48hs).
    # No se prorratea por selector (evita que el básico se achique al poner 20hs).
    is_call = norm_rama(rama) in ("CALL CENTER", "CALLCENTER", "CALL", "CENTRO DE LLAMADAS", "CENTRO DE LLAMADA")
    is_cereales = norm_rama(rama) in ("CEREALES", "CEREAL")
    acuerdo_cereales = is_cereales and mes_key in MESES_CEREALES_ACUERDO_NOVIEMBRE_2026
    suma_unica_cereales = acuerdo_cereales and mes_key in ("2026-11", "2026-12")
    # Las escalas oficiales de menores de seis horas ya contemplan 36 horas.
    # No corresponde aplicarles nuevamente el factor 36/48.
    categoria_norm = _norm_fold(base.get("categoria", ""))
    escala_menor_6_horas = (
        (is_cereales and categoria_norm.startswith("6 HS - MENOR"))
        or (norm_rama(rama) == "GENERAL" and categoria_norm.startswith("MENORES") and "6 HS" in categoria_norm)
    ) and not bool(fuera_convenio)
    adicionales_cereales = CEREALES_ADICIONALES_NOVIEMBRE_2026.get((mes_key, base.get("agrup"))) if acuerdo_cereales else None
    hs_cat = _extract_hs_from_categoria(categoria) if is_call else None

    if is_call and hs_cat:
        j = float(hs_cat)
        factor = (48.0 / j) if _os_48_simulation else 1.0
        call_to_48 = (48.0 / j) if j else 1.0
        if _os_48_simulation:
            j = 48.0
    else:
        j = float(jornada or 48)
        if escala_menor_6_horas:
            j = min(j, 36.0)
            factor = j / 36.0
        else:
            factor = j / 48.0
        call_to_48 = 1.0
    if bool(fuera_convenio):
        factor = 1.0


    bas_base = float(base.get("basico", 0.0) or 0.0)
    nr_base = float(base.get("no_rem", 0.0) or 0.0)
    sf_base = float(base.get("suma_fija", 0.0) or 0.0)
    extraordinaria_base = float(base.get("extraordinaria", 0.0) or 0.0)
    if bool(fuera_convenio):
        nr_base = 0.0
        sf_base = 0.0
        extraordinaria_base = 0.0

    # Agua Potable: Conexiones (A/B/C/D) NO se muestra como adicional;
    # modifica directamente el valor del Básico y de los No Rem.
    is_agua = norm_rama(rama) in ("AGUA POTABLE", "AGUA", "AGUAPOTABLE")
    if is_agua:
        nivel = _norm(conex_cat).upper() if conex_cat else ""
        info = match_regla_conexiones(nivel if nivel else conexiones)
        fac = float(info.get("factor", 1.0) or 1.0)
        if fac and fac != 1.0:
            bas_base *= fac
            nr_base *= fac
            sf_base *= fac
            if not _es_revision_octubre_2026(rama, mes):
                extraordinaria_base *= fac

    basico_manual_val = _positive_float(basico_manual)
    if basico_manual_val > 0:
        bas_base = basico_manual_val
    if not bool(fuera_convenio):
        superior = _positive_float(basico_cct_superior)
        # El módulo profesional de las ramas no especiales expresa el básico
        # superior como equivalente de 48 horas. Conservar ese contrato para
        # las categorías recién corregidas; la escala mensual ya es de 36.
        if escala_menor_6_horas and not acuerdo_cereales:
            superior *= 36.0 / 48.0
        bas_base = max(bas_base, superior)

    bas_mes_completo = bas_base * factor
    nr_mes_completo = nr_base * factor
    sf_mes_completo = sf_base * factor
    bas = bas_mes_completo * factor_ingreso
    nr = nr_mes_completo * factor_ingreso
    sf = sf_mes_completo * factor_ingreso

    # Sumas por única vez de las revisiones salariales:
    # - proporcional a la jornada y a los días efectivamente cumplidos;
    # - no integra antigüedad, presentismo, SAC, aportes, contribuciones ni descuentos.
    aus_dias_extra = max(0, min(30, int(aus_inj or 0)))
    # La cuota cerealera se guarda como valor de 48 horas aun en menores.
    # En General, julio/agosto ya trae $18.750 para menores; octubre/noviembre
    # guarda $25.000 sin proporción. El básico/NR habitual usa siempre su escala.
    factor_extraordinaria = factor
    if escala_menor_6_horas and (is_cereales or _es_revision_octubre_2026(rama, mes)):
        factor_extraordinaria = j / 48.0
    # Descontar las ausencias de los días realmente comprendidos en el período.
    extraordinaria = round2(
        extraordinaria_base * factor_extraordinaria * max(0, dias_ingreso - aus_dias_extra) / 30.0
    )

    # NR base total (sin derivados). Se usa también para valor-hora NR.
    nr_base_total = round2(nr + sf)

    # -------- Horas extra / nocturnas --------
    # Reglas: divisor fijo 200. Nocturnas = recargo 13,33% (1h = 1h08m).
    def _fh(x: float) -> float:
        try:
            v = float(x or 0.0)
        except Exception:
            v = 0.0
        return max(0.0, v)

    hex50_h = _fh(hex50)
    hex100_h = _fh(hex100)
    hs_noct_h = _fh(hs_noct)

    # -------- Bases NR --------
    nr_base_total = round2(nr + sf)

    # -------- Horas (extras + nocturnas) --------
    # Divisor fijo: 200 hs.
    def _h(x) -> float:
        try:
            return max(0.0, float(x or 0.0))
        except Exception:
            return 0.0

    hex50_h = _h(hex50)
    hex100_h = _h(hex100)
    hs_noct_h = _h(hs_noct)

    # -------- Adicional por KM (Art. 36) --------
    # Regla histórica (Acuerdo 26/09/1983):
    #  - Ayudante: 0,0082% (primeros 100km) sobre básico inicial Auxiliar A
    #             0,01%   (>100km)         sobre básico inicial Auxiliar Especializado A
    #  - Chofer:   0,01%   (primeros 100km) sobre básico inicial Auxiliar B
    #             0,0115% (>100km)         sobre básico inicial Auxiliar Especializado B
    #
    # El front manda:
    #   km_tipo: "AY" (Ayudante) o "CH" (Chofer)
    #   km_menos100: km dentro de los primeros 100
    #   km_mas100: km por encima de 100
    #
    # Se prorratea por jornada (factor) igual que el básico (salvo Call Center, donde factor=1).
    def _canon(s: str) -> str:
        s = _norm(s).upper()
        s = re.sub(r"\s+", " ", s).strip()
        return s

    def _basico_ref(_rama: str, _mes: str, candidates: List[str], agrup_hint: Optional[str] = None) -> float:
        """Devuelve el básico de referencia para adicionales (KM/Caja/Vidriera).

        En CEREALES (y en cualquier rama con múltiples agrupamientos), debe respetarse el agrupamiento
        seleccionado; si no se encuentra, se hace fallback a cualquier agrupamiento de la rama y luego a GENERAL.
        """
        idx = _build_index()
        mes_k = _mes_to_key(_mes)
        cand_can = [_canon(c) for c in candidates]
        agr_can = _canon(agrup_hint) if agrup_hint else None

        def _search(rama_k: str, agr_k: Optional[str]) -> float:
            # 1) match exacto (prioriza mismo agrupamiento si agr_k está)
            for (r, _agr, cat, m), rec in idx.get("payload", {}).items():
                if r != rama_k or m != mes_k:
                    continue
                if agr_k and _canon(_agr) != agr_k:
                    continue
                cat_c = _canon(cat)
                if "MENORES" in cat_c:
                    continue
                if cat_c in cand_can:
                    try:
                        return float(rec.get("basico") or 0.0)
                    except Exception:
                        return 0.0
            # 2) contiene
            for (r, _agr, cat, m), rec in idx.get("payload", {}).items():
                if r != rama_k or m != mes_k:
                    continue
                if agr_k and _canon(_agr) != agr_k:
                    continue
                cat_c = _canon(cat)
                if "MENORES" in cat_c:
                    continue
                if any(cc in cat_c for cc in cand_can):
                    try:
                        return float(rec.get("basico") or 0.0)
                    except Exception:
                        return 0.0
            return 0.0

        r0 = _canon(_rama)

        # 1) Rama + mismo agrup
        v = _search(r0, agr_can) if agr_can else 0.0
        # 2) Rama (cualquier agrup)
        if not v:
            v = _search(r0, None)
        # 3) GENERAL + mismo agrup (por si el maestro replica agrupamientos)
        if (not v) and r0 != "GENERAL":
            v = _search("GENERAL", agr_can) if agr_can else 0.0
        # 4) GENERAL (cualquier agrup)
        if (not v) and r0 != "GENERAL":
            v = _search("GENERAL", None)

        return float(v or 0.0)

    km_tipo_n = _norm(km_tipo).upper()
    km_le100 = max(0.0, float(km_menos100 or 0.0))
    km_gt100 = max(0.0, float(km_mas100 or 0.0))

    # 2 renglones (<=100 y >100) para que el "Base" muestre el básico referencia correcto.
    km_rem_le = 0.0
    km_rem_gt = 0.0
    km_base_le = 0.0
    km_base_gt = 0.0

    # Turismo (CCT 547/08): adicionales por KM con valores fijos por categoría operativa (C4/C5)
    is_turismo = norm_rama(rama) == "TURISMO"
    tur_cat = None
    if is_turismo:
        if "C4" in km_tipo_n:
            tur_cat = "C4"
        elif "C5" in km_tipo_n:
            tur_cat = "C5"

    if is_turismo and tur_cat and (km_le100 or km_gt100):
        TUR_KM_RATES = {
            "C4": {
                "2026-01": {"le": 112.31, "gt": 129.16},
                "2026-02": {"le": 112.31, "gt": 129.16},
                "2026-03": {"le": 112.31, "gt": 129.16},
                "2026-04": {"le": 112.31, "gt": 129.16},
                "2026-05": {"le": 114.76, "gt": 131.97},
                "2026-06": {"le": 116.59, "gt": 134.08},
                "2026-07": {"le": 118.43, "gt": 136.19},
                "2026-08": {"le": 120.91, "gt": 139.04},
                "2026-09": {"le": 123.38, "gt": 141.89},
                "2026-10": {"le": 125.86, "gt": 144.74},
                "2026-11": {"le": 128.48, "gt": 147.75},
                "2026-12": {"le": 131.10, "gt": 150.77},
                "2027-01": {"le": 135.72, "gt": 156.08},
                "2027-02": {"le": 137.72, "gt": 158.38},
                "2027-03": {"le": 139.72, "gt": 160.68},
                "2027-04": {"le": 141.72, "gt": 162.98},
                "2027-05": {"le": 143.72, "gt": 165.28},
                "2027-06": {"le": 145.72, "gt": 167.58},
            },
            "C5": {
                "2026-01": {"le": 110.62, "gt": 127.21},
                "2026-02": {"le": 110.62, "gt": 127.21},
                "2026-03": {"le": 110.62, "gt": 127.21},
                "2026-04": {"le": 110.62, "gt": 127.21},
                "2026-05": {"le": 113.03, "gt": 129.99},
                "2026-06": {"le": 114.84, "gt": 132.07},
                "2026-07": {"le": 116.65, "gt": 134.15},
                "2026-08": {"le": 119.10, "gt": 136.96},
                "2026-09": {"le": 121.54, "gt": 139.77},
                "2026-10": {"le": 123.98, "gt": 142.58},
                "2026-11": {"le": 126.57, "gt": 145.55},
                "2026-12": {"le": 129.15, "gt": 148.52},
                "2027-01": {"le": 133.74, "gt": 153.80},
                "2027-02": {"le": 135.74, "gt": 156.10},
                "2027-03": {"le": 137.74, "gt": 158.40},
                "2027-04": {"le": 139.74, "gt": 160.70},
                "2027-05": {"le": 141.74, "gt": 163.00},
                "2027-06": {"le": 143.74, "gt": 165.30},
            },
        }

        def _pick_rate(rmap: Dict[str, Dict[str, float]], mes_k: str) -> Dict[str, float]:
            if not rmap:
                return {"le": 0.0, "gt": 0.0}
            keys = sorted(rmap.keys())
            chosen = keys[0]
            for k in keys:
                if k <= mes_k:
                    chosen = k
            return rmap.get(chosen) or {"le": 0.0, "gt": 0.0}

        mes_k = _mes_to_key(mes)
        rates = _pick_rate(TUR_KM_RATES.get(tur_cat, {}), mes_k)
        rate_le = float(rates.get("le") or 0.0)
        rate_gt = float(rates.get("gt") or 0.0)

        # En Turismo el "Base" lo mostramos como $/km (igual que en la escala).
        km_base_le = rate_le
        km_base_gt = rate_gt
        km_rem_le = round2(rate_le * km_le100) if (rate_le and km_le100) else 0.0
        km_rem_gt = round2(rate_gt * km_gt100) if (rate_gt and km_gt100) else 0.0

    elif adicionales_cereales and km_tipo_n in ("AY", "AYUDANTE", "CH", "CHOFER") and (km_le100 or km_gt100):
        tipo = "ayudante" if km_tipo_n in ("AY", "AYUDANTE") else "chofer"
        km_base_le, km_base_gt = adicionales_cereales[tipo]
        km_rem_le = round2(km_base_le * km_le100)
        km_rem_gt = round2(km_base_gt * km_gt100)
    elif km_tipo_n in ("AY", "AYUDANTE", "CH", "CHOFER") and (km_le100 or km_gt100):
        if km_tipo_n in ("AY", "AYUDANTE"):
            km_base_le = _basico_ref(rama, mes, ["AUXILIAR A", "AUXILIAR  A", "PERSONAL AUXILIAR A", "AUXILIAR LETRA A"], agrup)
            km_base_gt = _basico_ref(rama, mes, ["AUXILIAR ESPECIALIZADO A", "AUXILIAR  ESPECIALIZADO A"], agrup)
            # Art. 36: adicional por km recorrido (no se prorratea por jornada).
            km_rem_le = round2(km_base_le * 0.000082 * km_le100) if (km_base_le and km_le100) else 0.0
            km_rem_gt = round2(km_base_gt * 0.0001 * km_gt100) if (km_base_gt and km_gt100) else 0.0
        else:
            km_base_le = _basico_ref(rama, mes, ["AUXILIAR B", "AUXILIAR  B", "PERSONAL AUXILIAR B", "AUXILIAR LETRA B"], agrup)
            km_base_gt = _basico_ref(rama, mes, ["AUXILIAR ESPECIALIZADO B", "AUXILIAR  ESPECIALIZADO B"], agrup)
            # Art. 36: adicional por km recorrido (no se prorratea por jornada).
            km_rem_le = round2(km_base_le * 0.0001 * km_le100) if (km_base_le and km_le100) else 0.0
            km_rem_gt = round2(km_base_gt * 0.000115 * km_gt100) if (km_base_gt and km_gt100) else 0.0

    km_rem_total = round2(km_rem_le + km_rem_gt)

    DIV_HORA = 200.0
    # El valor hora se mantiene sobre la escala mensual completa; la fecha de alta
    # prorratea el haber mensual, no reduce el valor unitario de horas informadas.
    hora_rem = (float(bas_mes_completo) / DIV_HORA) if bas_mes_completo else 0.0
    nr_hora_mes_completo = round2(nr_mes_completo + sf_mes_completo)
    hora_nr = (float(nr_hora_mes_completo) / DIV_HORA) if nr_hora_mes_completo else 0.0

    hex50_rem = round2(hora_rem * 1.5 * hex50_h) if (hora_rem and hex50_h) else 0.0
    hex50_nr = round2(hora_nr * 1.5 * hex50_h) if (hora_nr and hex50_h) else 0.0
    hex100_rem = round2(hora_rem * 2.0 * hex100_h) if (hora_rem and hex100_h) else 0.0
    hex100_nr = round2(hora_nr * 2.0 * hex100_h) if (hora_nr and hex100_h) else 0.0

    # Hora nocturna: recargo 13,33% (1h nocturna = 1h 8m). Se liquida como adicional.
    NOCT_ADIC_PCT = 0.13333333333333333
    noct_rem = round2(hora_rem * NOCT_ADIC_PCT * hs_noct_h) if (hora_rem and hs_noct_h) else 0.0
    noct_nr = round2(hora_nr * NOCT_ADIC_PCT * hs_noct_h) if (hora_nr and hs_noct_h) else 0.0

    # -------- Cálculos núcleo --------
    # Remunerativos
    def _pct_antiguedad(_rama: str, _anios: float) -> float:
        anios = max(0, int(float(_anios or 0.0)))
        if norm_rama(_rama) in ("AGUA POTABLE", "AGUA", "AGUAPOTABLE"):
            return (pow(1.02, anios) - 1.0) if anios else 0.0
        return float(_anios or 0.0) * 0.01

    pct_ant = 0.0 if bool(fuera_convenio) else _pct_antiguedad(rama, anios_antig)

    # Etapa 5/6: A cuenta (REM) / Viáticos (NR sin aportes)
    def _fpos(x) -> float:
        try:
            return max(0.0, float(x or 0.0))
        except Exception:
            return 0.0

    custom_rem_pct_value = _fpos(custom_rem_pct)
    custom_nr_pct_value = _fpos(custom_nr_pct)
    a_cuenta = round2(_fpos(a_cuenta_rem) + (bas * custom_rem_pct_value / 100.0))
    adicional_empresa = round2(_fpos(adicional_empresa_rem))
    comisiones = round2(_fpos(comisiones_rem))
    extras_rem_sin_adicionales = round2(adicional_empresa + comisiones)
    viaticos = round2(_fpos(viaticos_nr) + (bas * custom_nr_pct_value / 100.0))

    # Etapa 7: Manejo de Caja / Vidriera / Adelanto / Faltante
    # - Manejo de Caja (Art. 30) (NR exento): A/C 12,25% sobre básico inicial Cajero A; B 48% sobre básico inicial Cajero B.
    #   Regla del sistema: el adicional se considera ANUAL, por lo que se liquida mensualmente como (importe anual / 12).
    # - Armado de vidriera (REM): 3,83% sobre básico inicial Vendedor B.
    # - Adelanto de sueldo y Faltante de caja: descuentos (no afectan bases de aportes).

    caj_tipo = str(cajero_tipo or "").strip().upper()
    manejo_caja_ok = bool(manejo_caja) and caj_tipo in ("A", "B", "C")

    caja_base = 0.0
    caja_pct = 0.0
    if manejo_caja_ok:
        if caj_tipo in ("A", "C"):
            caja_base = _basico_ref(rama, mes, ["CAJERO A", "CAJEROS A", "CAJERO  A", "CAJERO A "], agrup)
            caja_pct = 0.1225
        elif caj_tipo == "B":
            caja_base = _basico_ref(rama, mes, ["CAJERO B", "CAJEROS B", "CAJERO  B", "CAJERO B "], agrup)
            caja_pct = 0.48

    # ANUAL -> mensual (/12).
    # Art. 18 del Acuerdo 22/06/2011: para Cajero B se adiciona $ 1.635,183 mensuales
    # (excepto en CEREALES, según criterio del sistema).
    CAJERO_B_FIJO_MENSUAL = 1635.183

    caja_mensual = ((caja_base * caja_pct) / 12.0) if (caja_base and caja_pct) else 0.0
    if adicionales_cereales and manejo_caja_ok:
        caja_ac_anual, caja_b_anual = adicionales_cereales["caja"]
        caja_mensual = (caja_b_anual if caj_tipo == "B" else caja_ac_anual) / 12.0
    caja_fijo_b = 0.0
    if caja_mensual and caj_tipo == "B" and not is_cereales:
        caja_fijo_b = CAJERO_B_FIJO_MENSUAL
        caja_mensual += caja_fijo_b

    # Se prorratea por jornada usando factor (j/48). Manejo de Caja (Art. 30) se trata
    # como **No Remunerativo Exento**: se paga, pero NO integra bases de presentismo ni de aportes.
    caja_exento = round2(caja_mensual * factor * factor_ingreso) if caja_mensual else 0.0
    caja_rem = 0.0
    caja_rem_os = 0.0

    vid_base = _basico_ref(
        rama,
        mes,
        ["VENDEDOR B", "Vendedor B", "VENDEDOR  B", "VENDEDORES B", "VENDEDORES  B"],
        agrup,
    ) if bool(armado_vidriera) else 0.0
    vid_pct = 0.0383
    vid_rem = round2(vid_base * vid_pct * factor * factor_ingreso) if (vid_base and bool(armado_vidriera)) else 0.0
    vid_rem_os = round2(vid_base * vid_pct) if (vid_base and bool(armado_vidriera)) else 0.0

    faltante = _fpos(faltante_caja)
    adelanto = _fpos(adelanto_sueldo)
    adelanto_vacaciones_informado = round2(_fpos(adelanto_vacaciones))
    # El faltante se descuenta ÚNICAMENTE hasta el monto del adicional de Manejo de Caja.
    faltante_desc = round2(min(faltante, caja_exento)) if (faltante and caja_exento) else 0.0

    # Zona desfavorable (porcentaje sobre Básico prorrateado)
    try:
        zona_pct_f = float(zona_pct or 0.0)
    except Exception:
        zona_pct_f = 0.0
    zona_pct_f = max(0.0, zona_pct_f)
    zona = round2(bas * (zona_pct_f / 100.0)) if zona_pct_f else 0.0

    # Antigüedad: base incluye Zona (criterio del sistema para cálculos generales)
    base_ant = round2(bas + zona)
    antig = round2(base_ant * pct_ant)

    # Regla Presentismo: se pierde con 2 (dos) o más ausencias injustificadas.
    aus_dias = max(0, int(aus_inj or 0))
    presentismo_habil = (aus_dias < 2) and not bool(fuera_convenio)
    # Presentismo: doceava parte de (Básico + Zona + Antigüedad + Horas + Adicionales)
    # Incluye: horas extra/nocturnas, adicional por KM y A cuenta (REM).
    base_pres = round2(bas + zona + antig + hex50_rem + hex100_rem + noct_rem + km_rem_total + caja_rem + vid_rem + a_cuenta)
    presentismo = round2(base_pres / 12.0) if presentismo_habil else 0.0

    # Adicional empresa y Comisiones son remunerativos y aportables, pero no generan
    # antigüedad, presentismo, zona, horas extra ni otros adicionales.
    rem_total = round2(bas + zona + presentismo + antig + hex50_rem + hex100_rem + noct_rem + km_rem_total + caja_rem + vid_rem + a_cuenta + extras_rem_sin_adicionales)

    # No remunerativos (NR) + derivados (Antigüedad NR / Presentismo NR)
    antig_nr = round2(nr_base_total * pct_ant) if nr_base_total else 0.0
    # Presentismo Art. 40 sobre NR: una doceava parte de los importes NR,
    # incluida la antigüedad NR. La asignación extraordinaria queda excluida.
    # Se pierde si hay 2+ ausencias injustificadas.
    base_pres_nr = round2(nr_base_total + antig_nr + hex50_nr + hex100_nr + noct_nr)
    presentismo_nr = round2(base_pres_nr / 12.0) if (base_pres_nr and presentismo_habil) else 0.0

    nr_total = round2(nr_base_total + antig_nr + presentismo_nr + hex50_nr + hex100_nr + noct_nr)

    # Viáticos (NR sin aportes): se suman al NR a pagar, pero NO integran bases de aportes
    # ni el Presentismo sobre NR.
    if viaticos:
        nr_total = round2(nr_total + viaticos)
    if caja_exento:
        nr_total = round2(nr_total + caja_exento)

    # -------- FUNEBRES: Adicionales (según maestro) --------
    fun_rows: List[Dict[str, Any]] = []
    if norm_rama(base["rama"]) in ("FUNEBRES", "FÚNEBRES"):
        sel_raw = (fun_adic or "").strip()
        if sel_raw:
            # IMPORTANTE: NO cortar por coma, porque algunos IDs contienen comas
            # (p.ej. "incluidos choferes"). Usamos solo ";" como separador.
            sel_ids = [s.strip() for s in sel_raw.split(";") if s.strip()]
            if sel_ids:
                defs = get_adicionales_funebres(mes)
                by_id = {str(d.get("id")): d for d in defs}
                for sid in sel_ids:
                    d = by_id.get(str(sid))
                    if not d:
                        continue
                    label = str(d.get("label") or sid)
                    tipo = str(d.get("tipo") or "").strip().lower()
                    monto = float(d.get("monto") or 0.0)
                    pct = float(d.get("pct") or 0.0)

                    val = 0.0
                    base_num = 0.0
                    if tipo in ("monto", "importe", "fijo") and monto:
                        # prorrateo por jornada
                        val = round2(monto * factor * factor_ingreso)
                    elif pct:
                        base_num = float(bas)
                        val = round2(bas * (pct / 100.0))
                    elif monto:
                        val = round2(monto * factor * factor_ingreso)

                    if val:
                        fun_rows.append({"label": label, "val": float(val), "base": float(base_num)})
                        rem_total = round2(rem_total + val)

    # -------- TURISMO: Adicional por Título --------
    # Se aplica sobre el básico (REM) y sobre el total NR vigente (no_rem + suma_fija).
    try:
        titulo_pct_f = float(titulo_pct or 0.0)
    except Exception:
        titulo_pct_f = 0.0
    titulo_pct_f = max(0.0, titulo_pct_f)

    titulo_rem = 0.0
    titulo_nr = 0.0
    if base["rama"] == "TURISMO" and titulo_pct_f > 0:
        titulo_rem = round2(bas * (titulo_pct_f / 100.0)) if bas else 0.0
        titulo_nr = round2(nr_base_total * (titulo_pct_f / 100.0)) if nr_base_total else 0.0
        rem_total = round2(rem_total + titulo_rem)
        nr_total = round2(nr_total + titulo_nr)

    # -------- Feriados --------
    fer_no = max(0, int(fer_no_trab or 0))
    fer_si = max(0, int(fer_trab or 0))
    base_fer_rem = round2((bas + zona + antig) / factor_ingreso) if factor_ingreso else 0.0
    base_fer_nr = round2((nr_base_total + antig_nr) / factor_ingreso) if factor_ingreso else 0.0
    # Para mensualizados:
    # - Feriado NO trabajado: se suma la diferencia entre día feriado (1/25) y día normal incluido en el mensual (1/30).
    # - Feriado trabajado: se suma 1 día feriado (1/25).
    vdia25_rem = round2(base_fer_rem / 25.0) if base_fer_rem else 0.0
    vdia30_rem = round2(base_fer_rem / 30.0) if base_fer_rem else 0.0
    vdia25_nr = round2(base_fer_nr / 25.0) if base_fer_nr else 0.0
    vdia30_nr = round2(base_fer_nr / 30.0) if base_fer_nr else 0.0

    fer_no_rem = round2(fer_no * (vdia25_rem - vdia30_rem)) if fer_no else 0.0
    fer_si_rem = round2(fer_si * vdia25_rem) if fer_si else 0.0

    fer_no_nr = round2(fer_no * (vdia25_nr - vdia30_nr)) if fer_no else 0.0
    fer_si_nr = round2(fer_si * vdia25_nr) if fer_si else 0.0

    rem_total = round2(rem_total + fer_no_rem + fer_si_rem)
    nr_total = round2(nr_total + fer_no_nr + fer_si_nr)

    # -------- Vacaciones gozadas --------
    # Para mensualizados: plus por divisor 1/25 vs día normal (1/30).
    vac_goz_dias = max(0, int(vac_goz or 0))
    vac_goz_rem = 0.0
    vac_goz_nr = 0.0
    if vac_goz_dias:
        vac_goz_rem = round2(vac_goz_dias * (vdia25_rem - vdia30_rem))
        vac_goz_nr = round2(vac_goz_dias * (vdia25_nr - vdia30_nr))
        rem_total = round2(rem_total + vac_goz_rem)
        nr_total = round2(nr_total + vac_goz_nr)

    # -------- SAC (Jun/Dic) o SAC proporcional (mes) --------
    sac_concepto = ""
    sac_row_rem = 0.0
    sac_row_nr = 0.0
    sac_row_base = 0.0
    sac_row_rem_os = 0.0
    sac_row_nr_os = 0.0
    mes_num = 0
    try:
        mes_num = int(str(base.get("mes") or mes or "").split("-")[1])
    except Exception:
        mes_num = 0

    # En la calculadora pública la base continúa saliendo de la escala. En empresas
    # puede venir del mejor recibo mensual efectivamente guardado en el semestre.
    sac_historical_override = float(sac_base_rem or 0) >= 0 or float(sac_base_nr or 0) >= 0
    if sac_historical_override:
        base_sac_rem = round2(max(0.0, float(sac_base_rem or 0.0)))
        base_sac_nr = round2(max(0.0, float(sac_base_nr or 0.0)))
    else:
        base_sac_rem = round2((bas + zona + antig) + (presentismo if presentismo_habil else 0.0))
        base_sac_nr = round2((nr_base_total + antig_nr) + (presentismo_nr if presentismo_habil else 0.0))
    sac_row_base = round2(base_sac_rem + base_sac_nr)

    if mes_num in (6, 12):
        sac_concepto = "SAC (Junio)" if mes_num == 6 else "SAC (Diciembre)"
        sac_proration = max(0.0, min(1.0, float(sac_factor or 0.0)))
        sac_row_rem = round2(base_sac_rem * 0.5 * sac_proration)
        sac_row_nr = round2(base_sac_nr * 0.5 * sac_proration)
        rem_total = round2(rem_total + sac_row_rem)
        nr_total = round2(nr_total + sac_row_nr)
    elif bool(sac_prop_mes) and (1 <= mes_num <= 12):
        # Estimación: Base del mes * (meses del semestre / 12)
        meses_sem = mes_num if mes_num <= 6 else (mes_num - 6)
        factor_sac = float(meses_sem) / 12.0
        sac_concepto = "SAC proporcional (mes)"
        sac_row_rem = round2(base_sac_rem * factor_sac)
        sac_row_nr = round2(base_sac_nr * factor_sac)
        rem_total = round2(rem_total + sac_row_rem)
        nr_total = round2(nr_total + sac_row_nr)

    # -------- Ausencias injustificadas (descuento) --------
    base_mensual_aus = round2((bas + zona + antig) / factor_ingreso) if factor_ingreso else 0.0
    base_dia_aus = round2(base_mensual_aus / 30.0) if base_mensual_aus else 0.0
    aus_rem = round2(aus_dias * base_dia_aus) if aus_dias else 0.0

    # -------- Suspensión / Licencia sin goce (descuento) --------
    susp_d = max(0, int(susp_dias or 0))
    base_dia_susp = base_dia_aus  # mismo criterio que ausencias (Básico+Zona+Antig) / 30
    susp_rem = round2(susp_d * base_dia_susp) if susp_d else 0.0

    # Base imponible para aportes: REM - ausencias - suspensión/LSG
    rem_aportes = max(0.0, round2(rem_total - aus_rem - susp_rem))

    # Descuentos
    # Regla especial (definida por el admin): cuando el trabajador es JUBILADO,
    # los descuentos de ley quedan:
    #   - Jubilación 11%
    #   - FAECYS 0,5%
    #   - Sindicato 2%
    #   - Afiliación 2% (solo si está marcado Afiliado)
    # y NO se descuenta PAMI/OS/OSECAC.
    try:
        tope_mensual_f = max(0.0, float(tope_aportes_mensual or 0.0))
    except Exception:
        tope_mensual_f = 0.0
    try:
        tope_sac_f = max(0.0, float(tope_aportes_sac or 0.0))
    except Exception:
        tope_sac_f = 0.0
    if not tope_mensual_f:
        tope_mensual_f = _tope_legal(mes_key, dias_ingreso)
    if not tope_sac_f:
        if mes_num in (6, 12):
            tope_sac_f = _tope_legal(mes_key, 180 * max(0., min(1., float(sac_factor or 0))), 360)
        elif bool(sac_prop_mes) and 1 <= mes_num <= 12:
            tope_sac_f = _tope_legal(mes_key, 30 * (mes_num if mes_num <= 6 else mes_num - 6), 360)
    base_aportes_previsional = _base_topada(max(0.0, round2(rem_aportes - sac_row_rem)), tope_mensual_f) + _base_topada(sac_row_rem, tope_sac_f)
    jub = round2(base_aportes_previsional * 0.11)
    pami = 0.0 if bool(jubilado) else round2(base_aportes_previsional * 0.03)
    # Obra social: simular la jornada completa conservando días, novedades y
    # montos fijos. Multiplicar todos los totales inflaría comisiones y a cuenta.
    os_full = None
    if 0 < j < 48 and not _os_48_simulation:
        full_params = dict(os_original_params)
        full_params.update(jornada=48, _os_48_simulation=True)
        if is_call and hs_cat:
            full_category = re.sub(r"\b\d+\s*hs\b", "48hs", categoria, flags=re.I)
            if get_payload(rama=rama, mes=mes, agrup=agrup, categoria=full_category).get("ok"):
                full_params["categoria"] = full_category
        for historical in ("sac_base_rem", "sac_base_nr"):
            if float(full_params[historical]) >= 0:
                full_params[historical] = round2(float(full_params[historical]) * 48.0 / j)
        if bool(fuera_convenio) and float(basico_manual or 0) > 0:
            full_params["basico_manual"] = float(basico_manual) * 48.0 / j
        os_full = calcular_payload(**full_params)
        if not os_full.get("ok"):
            raise ValueError("No se pudo calcular la base de obra social de 48 horas")

    # Base para aportes porcentuales (Sindicato/FAECYS, etc.): excluye viáticos NR sin aportes.
    nr_aportable_real = max(0.0, round2(nr_total - (viaticos or 0.0) - (caja_exento or 0.0)))

    # Aportes sindicales/FAECYS: base = REM aportable + NR aportable (excluye viáticos).
    # Regla del sistema: Sindicato 2% y FAECYS 0,5% son obligatorios (no dependen de afiliación).
    # Base = REM aportable + NR aportable (sin viáticos NR sin aportes).
    base_fs = round2(rem_aportes + nr_aportable_real)

    # Aporte personal 3% y contribución patronal 6% comparten la base de 48hs.
    # OSECAC determina la inclusión de NR, nunca la proporcionalidad por jornada.
    os_base = (round2(_obra_social_base(os_full) + _obra_social_base(os_full.get("recibo_sac") or {}))
               if os_full else (base_fs if bool(osecac) else round2(rem_aportes)))
    # Separar aporte personal topado de contribucion patronal sin tope.
    os_sac_initial = (_obra_social_base(os_full.get("recibo_sac") or {}) if os_full else (round2(sac_row_rem + sac_row_nr) if bool(osecac) else sac_row_rem))
    os_personal_initial = _base_topada(max(0.0, round2(os_base - os_sac_initial)), tope_mensual_f) + _base_topada(os_sac_initial, tope_sac_f)
    os_aporte = 0.0 if bool(jubilado) else round2(os_personal_initial * 0.03)
    osecac_100 = 100.0 if (
        bool(osecac)
        and not bool(jubilado)
        and not bool(fuera_convenio)
        and aplica_osecac_fijo(base.get("rama"), base.get("mes") or mes)
    ) else 0.0
    # Base separada del solidario en las ramas de Comercio, desde 12/2026.
    # Mantener bases independientes para OSECAC, aporte zonal y afiliación.
    ramas_solidario = {"GENERAL", "AGUA POTABLE", "CALL CENTER", "CEREALES", "FUNEBRES", "TURISMO"}
    depurar_solidario = (_norm_fold(base.get("rama") or rama) in ramas_solidario
                         and re.fullmatch(r"\d{4}-\d{2}", mes_key or "") is not None
                         and mes_key >= "2026-12")
    if depurar_solidario:
        # Los básicos de Agua ya traen Conexiones. Los adicionales mensuales
        # de Fúnebres y el título de Turismo se agregan donde los liquida el motor.
        # Kilometraje/nocturnidad ingresados como novedad del mes no se presumen habituales.
        base_pres_conv_rem = round2(bas + zona + antig + caja_rem + vid_rem)
        base_pres_conv_nr = round2(nr_base_total + antig_nr)
        pres_conv_rem = round2(base_pres_conv_rem / 12.0) if presentismo_habil else 0.0
        pres_conv_nr = round2(base_pres_conv_nr / 12.0) if presentismo_habil else 0.0
        fun_conv_rem = round2(sum(fr["val"] for fr in fun_rows))
        solidario_base_mensual = round2(
            max(0.0, round2(base_pres_conv_rem + pres_conv_rem + fun_conv_rem + titulo_rem - aus_rem - susp_rem))
            + max(0.0, round2(base_pres_conv_nr + pres_conv_nr + titulo_nr))
        )
    else:
        solidario_base_mensual = None
    solidario_base_total = solidario_base_mensual if depurar_solidario else base_fs
    faecys = round2(solidario_base_total * 0.005) if (solidario_base_total and not bool(fuera_convenio)) else 0.0
    sind_solid = round2(solidario_base_total * 0.02) if (solidario_base_total and not bool(fuera_convenio)) else 0.0
    try:
        aporte_zonal_pct_f = max(0.0, float(aporte_zonal_pct or 0.0))
    except Exception:
        aporte_zonal_pct_f = 0.0
    aporte_zonal_nombre_txt = str(aporte_zonal_nombre or "").strip()
    aporte_zonal = round2(base_fs * (aporte_zonal_pct_f / 100.0)) if (base_fs and aporte_zonal_nombre_txt and aporte_zonal_pct_f > 0) else 0.0
    sind_af = 0.0

    sind = 0.0
    sind_fijo_monto = 0.0

    if bool(jubilado):
        # En JUBILADO, la afiliación respeta el selector (% 1–4) y/o monto fijo.
        sind_af = 0.0

    if bool(afiliado):
        try:
            sp = float(sind_pct or 0.0)
        except Exception:
            sp = 0.0
        if sp > 0:
            # Afiliación (%): adicional al solidario.
            sind = round2(base_fs * (sp / 100.0))

        # Monto fijo de sindicato (se aplica SOLO si está afiliado).
        try:
            sind_fijo_monto = round2(max(0.0, float(sind_fijo or 0.0)))
        except Exception:
            sind_fijo_monto = 0.0

    seguro_vida_cct_prima_monto = 0.0 if bool(fuera_convenio) else round2(_fpos(seguro_vida_cct_prima))
    seguro_vida_cct_trabajador = round2(seguro_vida_cct_prima_monto / 3.0) if seguro_vida_cct_prima_monto else 0.0
    seguro_vida_cct_empleador = round2(seguro_vida_cct_prima_monto * (2.0 / 3.0)) if seguro_vida_cct_prima_monto else 0.0

    ded_pre = round2(
        jub
        + pami
        + os_aporte
        + osecac_100
        + faecys
        + sind_solid
        + aporte_zonal
        + sind_af
        + sind
        + sind_fijo_monto
        + seguro_vida_cct_trabajador
        + aus_rem
        + susp_rem
        + faltante_desc
        + adelanto
        + adelanto_vacaciones_informado
    )
    neto_pre = round2((rem_total + nr_total + extraordinaria) - ded_pre)
    emb_in = 0.0
    try:
        emb_in = float(embargo or 0.0)
    except Exception:
        emb_in = 0.0
    emb_in = max(0.0, emb_in)
    embargo_monto = round2(min(emb_in, max(0.0, neto_pre))) if emb_in else 0.0
    ded_total = round2(ded_pre + embargo_monto)
    neto = round2(neto_pre - embargo_monto)

    sac_habil = bool(sac_concepto and (sac_row_rem or sac_row_nr))

    mensual_rem_total = round2(rem_total - sac_row_rem) if sac_habil else round2(rem_total)
    mensual_nr_total_aportable = round2(nr_total - sac_row_nr) if sac_habil else round2(nr_total)
    mensual_rem_aportes = max(0.0, round2(mensual_rem_total - aus_rem - susp_rem))
    mensual_nr_aportable = max(
        0.0,
        round2(
            mensual_nr_total_aportable
            - (viaticos or 0.0)
            - (caja_exento or 0.0)
        ),
    )
    mensual_nr_total = round2(mensual_nr_total_aportable + extraordinaria)
    mensual_base_fs = round2(mensual_rem_aportes + mensual_nr_aportable)

    sac_rem_total = round2(sac_row_rem if sac_habil else 0.0)
    sac_nr_total = round2(sac_row_nr if sac_habil else 0.0)
    sac_rem_aportes = sac_rem_total
    sac_nr_aportable = sac_nr_total
    sac_base_fs = round2(sac_rem_aportes + sac_nr_aportable)

    mensual_base_previsional = min(mensual_rem_aportes, tope_mensual_f) if tope_mensual_f > 0 else mensual_rem_aportes
    sac_base_previsional = min(sac_rem_aportes, tope_sac_f) if (sac_habil and tope_sac_f > 0) else sac_rem_aportes
    mensual_jub = round2(mensual_base_previsional * 0.11)
    sac_jub = round2(sac_base_previsional * 0.11) if sac_habil else 0.0

    if bool(jubilado):
        mensual_pami = 0.0
        sac_pami = 0.0
        mensual_os_base = _obra_social_base(os_full) if os_full else (mensual_base_fs if bool(osecac) else round2(mensual_rem_aportes))
        mensual_os_aporte = 0.0
        mensual_osecac_100 = 0.0
        sac_os_base = (_obra_social_base(os_full.get("recibo_sac") or {}) if os_full else (sac_base_fs if bool(osecac) else round2(sac_rem_aportes))) if sac_habil else 0.0
        sac_os_aporte = 0.0
    else:
        mensual_pami = round2(mensual_base_previsional * 0.03)
        sac_pami = round2(sac_base_previsional * 0.03) if sac_habil else 0.0
        mensual_os_base = _obra_social_base(os_full) if os_full else (mensual_base_fs if bool(osecac) else round2(mensual_rem_aportes))
        mensual_os_aporte = round2(_base_topada(mensual_os_base, tope_mensual_f) * 0.03)
        mensual_osecac_100 = 100.0 if (bool(osecac) and not bool(fuera_convenio) and aplica_osecac_fijo(base.get("rama"), base.get("mes") or mes)) else 0.0
        sac_os_base = (_obra_social_base(os_full.get("recibo_sac") or {}) if os_full else (sac_base_fs if bool(osecac) else round2(sac_rem_aportes))) if sac_habil else 0.0
        sac_os_aporte = round2(_base_topada(sac_os_base, tope_sac_f) * 0.03) if sac_habil else 0.0

    mensual_base_solidario = solidario_base_mensual if depurar_solidario else mensual_base_fs
    sac_base_solidario = 0.0 if depurar_solidario else sac_base_fs
    mensual_faecys = round2(mensual_base_solidario * 0.005) if not bool(fuera_convenio) else 0.0
    mensual_sind_solid = round2(mensual_base_solidario * 0.02) if not bool(fuera_convenio) else 0.0
    mensual_aporte_zonal = round2(mensual_base_fs * (aporte_zonal_pct_f / 100.0)) if (mensual_base_fs and aporte_zonal_nombre_txt and aporte_zonal_pct_f > 0) else 0.0
    sac_faecys = round2(sac_base_solidario * 0.005) if (sac_habil and not bool(fuera_convenio)) else 0.0
    sac_sind_solid = round2(sac_base_solidario * 0.02) if (sac_habil and not bool(fuera_convenio)) else 0.0
    sac_aporte_zonal = round2(sac_base_fs * (aporte_zonal_pct_f / 100.0)) if (sac_habil and sac_base_fs and aporte_zonal_nombre_txt and aporte_zonal_pct_f > 0) else 0.0

    mensual_sind = 0.0
    sac_sind = 0.0
    mensual_sind_fijo_monto = 0.0
    sac_sind_fijo_monto = 0.0
    if bool(afiliado):
        try:
            sp_sep = float(sind_pct or 0.0)
        except Exception:
            sp_sep = 0.0
        if sp_sep > 0:
            mensual_sind = round2(mensual_base_fs * (sp_sep / 100.0)) if mensual_base_fs else 0.0
            sac_sind = round2(sac_base_fs * (sp_sep / 100.0)) if (sac_habil and sac_base_fs) else 0.0
        try:
            mensual_sind_fijo_monto = round2(max(0.0, float(sind_fijo or 0.0)))
        except Exception:
            mensual_sind_fijo_monto = 0.0

    mensual_ded_sin_vacaciones = round2(
        mensual_jub
        + mensual_pami
        + mensual_os_aporte
        + mensual_osecac_100
        + mensual_faecys
        + mensual_sind_solid
        + mensual_aporte_zonal
        + mensual_sind
        + mensual_sind_fijo_monto
        + seguro_vida_cct_trabajador
        + aus_rem
        + susp_rem
        + faltante_desc
        + adelanto
    )
    disponible_para_adelanto_vacaciones = max(
        0.0,
        round2((mensual_rem_total + mensual_nr_total) - mensual_ded_sin_vacaciones),
    )
    adelanto_vacaciones_aplicado = round2(
        min(adelanto_vacaciones_informado, disponible_para_adelanto_vacaciones)
    )
    adelanto_vacaciones_pendiente = round2(
        max(0.0, adelanto_vacaciones_informado - adelanto_vacaciones_aplicado)
    )
    mensual_ded_pre = round2(
        mensual_ded_sin_vacaciones + adelanto_vacaciones_aplicado
    )
    mensual_neto_pre = round2((mensual_rem_total + mensual_nr_total) - mensual_ded_pre)
    mensual_embargo_monto = round2(min(emb_in, max(0.0, mensual_neto_pre))) if emb_in else 0.0

    sac_ded_pre = round2(
        sac_jub
        + sac_pami
        + sac_os_aporte
        + sac_faecys
        + sac_sind_solid
        + sac_aporte_zonal
        + sac_sind
        + sac_sind_fijo_monto
    )
    sac_neto_pre = round2((sac_rem_total + sac_nr_total) - sac_ded_pre)
    sac_embargo_monto = 0.0
    if emb_in and embargo_monto > mensual_embargo_monto:
        sac_embargo_monto = round2(min(round2(embargo_monto - mensual_embargo_monto), max(0.0, sac_neto_pre)))

    mensual_ded_total = round2(mensual_ded_pre + mensual_embargo_monto)
    mensual_neto = round2(mensual_neto_pre - mensual_embargo_monto)
    sac_ded_total = round2(sac_ded_pre + sac_embargo_monto)
    sac_neto = round2(sac_neto_pre - sac_embargo_monto)
    mensual_neto_entero = float(
        Decimal(str(mensual_neto)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    mensual_redondeo = round2(mensual_neto_entero - mensual_neto)
    if mensual_redondeo > 0:
        mensual_nr_total = round2(mensual_nr_total + mensual_redondeo)
        mensual_neto = round2(mensual_neto + mensual_redondeo)
    elif mensual_redondeo < 0:
        mensual_ded_total = round2(mensual_ded_total + abs(mensual_redondeo))
        mensual_neto = round2(mensual_neto + mensual_redondeo)

    def item(
        concepto: str,
        r: float = 0.0,
        n: float = 0.0,
        d: float = 0.0,
        base_num: float = 0.0,
        unidad: Any = "",
    ) -> Dict[str, Any]:
        out = {"concepto": concepto, "r": float(r), "n": float(n), "d": float(d)}
        unidad_txt = str(unidad or "").strip() or _unidad_pct_from_label(concepto)
        if unidad_txt:
            out["unidad"] = unidad_txt
        if base_num:
            out["base"] = float(base_num)
        return out

    dias_basico_unidad = max(0, dias_ingreso - int(aus_dias or 0) - int(susp_d or 0))
    unidad_dias_basico = _fmt_unidad_num(dias_basico_unidad)
    unidad_antig = _fmt_unidad_anios(anios_antig)
    unidad_presentismo = _fmt_unidad_pct(100.0 / 12.0)

    def append_aporte_items(
        target: List[Dict[str, Any]],
        *,
        rem_base: float,
        fs_base_val: float,
        solidario_base_val: float,
        os_base_val: float,
        jub_val: float,
        pami_val: float,
        os_val: float,
        osecac_fijo_val: float,
        faecys_val: float,
        sind_solid_val: float,
        aporte_zonal_val: float,
        sind_val: float,
        sind_fijo_val: float,
    ) -> None:
        if bool(jubilado):
            target.append(item("Jubilación 11% (Jubilado)", d=jub_val, base_num=rem_base, unidad=_fmt_unidad_pct(11)))
            if not bool(fuera_convenio):
                target.append(item("FAECYS 0,5%", d=faecys_val, base_num=solidario_base_val, unidad=_fmt_unidad_pct(0.5)))
                target.append(item("Sindicato 2% Art 100", d=sind_solid_val, base_num=solidario_base_val, unidad=_fmt_unidad_pct(2)))
            if aporte_zonal_val:
                target.append(item(aporte_zonal_nombre_txt, d=aporte_zonal_val, base_num=fs_base_val, unidad=_fmt_unidad_pct(aporte_zonal_pct_f)))
            if sind_val:
                target.append(item(f"Sindicato Afiliación {_fmt_pct(sind_pct)}%", d=sind_val, base_num=fs_base_val, unidad=_fmt_unidad_pct(sind_pct)))
            if sind_fijo_val:
                target.append(item("Sindicato Afiliación", d=sind_fijo_val))
            return

        target.append(item("Jubilación 11%", d=jub_val, base_num=rem_base, unidad=_fmt_unidad_pct(11)))
        target.append(item("Ley 19.032 (PAMI) 3%", d=pami_val, base_num=rem_base, unidad=_fmt_unidad_pct(3)))

        target.append(item("Obra Social 3%", d=os_val, base_num=os_base_val, unidad=_fmt_unidad_pct(3)))
        if osecac_fijo_val:
            target.append(item("OSECAC $100", d=osecac_fijo_val))

        if not bool(fuera_convenio):
            target.append(item("FAECYS 0,5%", d=faecys_val, base_num=solidario_base_val, unidad=_fmt_unidad_pct(0.5)))
            target.append(item("Sindicato 2% Art 100", d=sind_solid_val, base_num=solidario_base_val, unidad=_fmt_unidad_pct(2)))
        if aporte_zonal_val:
            target.append(item(aporte_zonal_nombre_txt, d=aporte_zonal_val, base_num=fs_base_val, unidad=_fmt_unidad_pct(aporte_zonal_pct_f)))

        if sind_val:
            target.append(item(f"Sindicato Afiliación {_fmt_pct(sind_pct)}%", d=sind_val, base_num=fs_base_val, unidad=_fmt_unidad_pct(sind_pct)))
        if sind_fijo_val:
            target.append(item("Sindicato Afiliación", d=sind_fijo_val))

    items: List[Dict[str, Any]] = [item("Básico", r=bas, base_num=bas, unidad=unidad_dias_basico)]

    if zona:
        items.append(item("Zona desfavorable", r=zona, base_num=bas, unidad=_fmt_unidad_pct(zona_pct_f)))

    if antig:
        items.append(item("Antigüedad", r=antig, base_num=base_ant, unidad=unidad_antig))

    # Horas extra / nocturnas (2 filas o 4 si hay NR)
    if hex50_rem:
        items.append(item("Horas extra 50% (Rem)", r=hex50_rem, base_num=hora_rem, unidad=_fmt_unidad_num(hex50_h)))
    if hex50_nr:
        items.append(item("Horas extra 50% (NR)", n=hex50_nr, base_num=hora_nr, unidad=_fmt_unidad_num(hex50_h)))
    if hex100_rem:
        items.append(item("Horas extra 100% (Rem)", r=hex100_rem, base_num=hora_rem, unidad=_fmt_unidad_num(hex100_h)))
    if hex100_nr:
        items.append(item("Horas extra 100% (NR)", n=hex100_nr, base_num=hora_nr, unidad=_fmt_unidad_num(hex100_h)))
    if noct_rem:
        items.append(item("Horas nocturnas (Rem)", r=noct_rem, base_num=hora_rem, unidad=_fmt_unidad_num(hs_noct_h)))
    if noct_nr:
        items.append(item("Horas nocturnas (NR)", n=noct_nr, base_num=hora_nr, unidad=_fmt_unidad_num(hs_noct_h)))

    # Adicional por KM — 2 filas (<=100 / >100)
    if km_rem_le:
        if is_turismo and tur_cat:
            items.append(item(f'Adicional por KM (Turismo - Operativo {tur_cat}) ≤100 km ({km_le100:g} km)', r=km_rem_le, base_num=km_base_le, unidad=_fmt_unidad_num(km_le100)))
        else:
            tipo_txt = 'Ayudante' if km_tipo_n in ('AY','AYUDANTE') else 'Chofer'
            items.append(item(f'Adicional por KM (Art. 36 - {tipo_txt}) ≤100 km ({km_le100:g} km)', r=km_rem_le, base_num=km_base_le, unidad=_fmt_unidad_num(km_le100)))
    if km_rem_gt:
        if is_turismo and tur_cat:
            items.append(item(f'Adicional por KM (Turismo - Operativo {tur_cat}) >100 km ({km_gt100:g} km)', r=km_rem_gt, base_num=km_base_gt, unidad=_fmt_unidad_num(km_gt100)))
        else:
            tipo_txt = 'Ayudante' if km_tipo_n in ('AY','AYUDANTE') else 'Chofer'
            items.append(item(f'Adicional por KM (Art. 36 - {tipo_txt}) >100 km ({km_gt100:g} km)', r=km_rem_gt, base_num=km_base_gt, unidad=_fmt_unidad_num(km_gt100)))

    # Manejo de Caja (Art. 30) — NR exento (se paga pero NO integra bases de aportes/presentismo)
    if caja_exento:
        lbl_tipo = "Cajero B" if caj_tipo == "B" else "Cajero A/C"
        if caj_tipo == "B" and caja_fijo_b:
            lbl_pct = "48% + $1.635,183"
        else:
            lbl_pct = "48%" if caj_tipo == "B" else "12,25%"
        items.append(item(
            f"Manejo de Caja ({lbl_tipo}) {lbl_pct} - NR exento",
            n=caja_exento,
            base_num=caja_base,
            unidad=_fmt_unidad_pct(caja_pct * 100.0) if caja_pct else "",
        ))

    # Armado de vidriera (REM)
    if vid_rem:
        items.append(item(
            "Armado de vidriera (Art. 23) 3,83%",
            r=vid_rem,
            base_num=vid_base,
            unidad=_fmt_unidad_pct(3.83),
        ))

    # A cuenta futuros aumentos (REM)
    if a_cuenta:
        items.append(item(
            "A cuenta futuros aumentos (REM)",
            r=a_cuenta,
            unidad=unidad_dias_basico,
        ))

    if adicional_empresa:
        items.append(item(
            "Adicional empresa (REM)",
            r=adicional_empresa,
            base_num=adicional_empresa,
        ))

    if comisiones:
        items.append(item(
            "Comisiones (REM)",
            r=comisiones,
            base_num=comisiones,
        ))

    # Presentismo: si se pierde por 2+ ausencias injustificadas, NO se muestra la fila (pedido César).
    if presentismo_habil and presentismo:
        items.append(item(
            "Presentismo",
            r=presentismo,
            base_num=base_pres,
            unidad=unidad_presentismo,
        ))

    # Fúnebres: adicionales seleccionados (según maestro)
    if fun_rows:
        for fr in fun_rows:
            items.append(item(
                str(fr.get("label") or "Adicional"),
                r=float(fr.get("val") or 0.0),
                base_num=float(fr.get("base") or 0.0),
            ))



    # -------- Etapa 12: Mostrar adicionales (Turismo Título / Agua Conexiones) --------
    if titulo_rem:
        items.append(item(
            'Adicional por Título',
            r=titulo_rem,
            base_num=bas,
            unidad=_fmt_unidad_pct(titulo_pct_f),
        ))
    if titulo_nr:
        items.append(item(
            'Adicional por Título (NR)',
            n=titulo_nr,
            base_num=nr_base_total,
            unidad=_fmt_unidad_pct(titulo_pct_f),
        ))

    # Conexiones (Agua Potable): no se agrega fila, porque el selector modifica el básico y los NR.
    # Feriados (REM)
    if fer_no_rem:
        items.append(item(
            f"Feriado no trabajado ({fer_no} día{'s' if fer_no != 1 else ''})",
            r=fer_no_rem,
            base_num=base_fer_rem,
            unidad=_fmt_unidad_num(fer_no),
        ))
    if fer_si_rem:
        items.append(item(
            f"Feriado trabajado ({fer_si} día{'s' if fer_si != 1 else ''})",
            r=fer_si_rem,
            base_num=base_fer_rem,
            unidad=_fmt_unidad_num(fer_si),
        ))

    # Vacaciones gozadas: plus por divisor 1/25 vs 1/30
    if vac_goz_dias and vac_goz_rem:
        items.append(item(
            f"Vacaciones gozadas (plus 1/25) ({vac_goz_dias} día{'s' if vac_goz_dias != 1 else ''})",
            r=vac_goz_rem,
            base_num=base_fer_rem,
            unidad=_fmt_unidad_num(vac_goz_dias),
        ))

    labels = _nr_labels(base["rama"], base.get("mes") or mes)

    if nr:
        items.append(item(labels.get("no_rem", "No Remunerativo"), n=nr, unidad=unidad_dias_basico))
    if sf:
        items.append(item(labels.get("suma_fija", "Suma Fija (NR)"), n=sf, unidad=unidad_dias_basico))
    if extraordinaria:
        concepto = EXTRAORDINARIA_REVISION_2026
        if _es_revision_octubre_2026(rama, mes):
            concepto = SUMA_UNICA_OCTUBRE_2026
        elif _es_revision_turismo_noviembre_2026(rama, mes):
            concepto = SUMA_UNICA_TURISMO_NOVIEMBRE_2026
        elif suma_unica_cereales:
            concepto = SUMA_UNICA_CEREALES_NOVIEMBRE_2026
        items.append(
            item(
                concepto,
                n=extraordinaria,
                unidad=unidad_dias_basico,
            )
        )

    # Viáticos (NR sin aportes)
    if viaticos:
        items.append(item(
            "Viáticos (NR sin aportes)",
            n=viaticos,
        ))

    # Derivados sobre NR (desglosado como filas NR)
    if antig_nr:
        items.append(item("Antigüedad (NR)", n=antig_nr, base_num=nr_base_total, unidad=unidad_antig))
    # Presentismo sobre NR: si se pierde por 2+ ausencias injustificadas, NO se muestra la fila.
    if presentismo_habil and presentismo_nr:
        items.append(item(
            "Presentismo (NR)",
            n=presentismo_nr,
            base_num=base_pres_nr,
            unidad=unidad_presentismo,
        ))

    # Feriados (NR)
    if fer_no_nr:
        items.append(item(
            f"Feriado no trabajado (NR) ({fer_no} día{'s' if fer_no != 1 else ''})",
            n=fer_no_nr,
            base_num=base_fer_nr,
            unidad=_fmt_unidad_num(fer_no),
        ))
    if fer_si_nr:
        items.append(item(
            f"Feriado trabajado (NR) ({fer_si} día{'s' if fer_si != 1 else ''})",
            n=fer_si_nr,
            base_num=base_fer_nr,
            unidad=_fmt_unidad_num(fer_si),
        ))

    if vac_goz_dias and vac_goz_nr:
        items.append(item(
            f"Vacaciones gozadas (NR) (plus 1/25) ({vac_goz_dias} día{'s' if vac_goz_dias != 1 else ''})",
            n=vac_goz_nr,
            base_num=base_fer_nr,
            unidad=_fmt_unidad_num(vac_goz_dias),
        ))

    # Ausencias injustificadas (descuento) – reduce bases de aportes vía rem_aportes
    if aus_rem:
        items.append(item(
            f"Ausencias injustificadas ({aus_dias} día{'s' if aus_dias != 1 else ''})",
            d=aus_rem,
            base_num=base_dia_aus,
            unidad=_fmt_unidad_num(aus_dias),
        ))

    # Suspensión / Licencia sin goce (descuento)
    if susp_rem:
        items.append(item(
            f"Licencia sin goce / suspensión ({susp_d} día{'s' if susp_d != 1 else ''})",
            d=susp_rem,
            base_num=base_dia_susp,
            unidad=_fmt_unidad_num(susp_d),
        ))

    if faltante_desc:
        items.append(item(
            "Faltante de caja (desc.)",
            d=faltante_desc,
            base_num=caja_exento,
        ))

    if adelanto:
        items.append(item(
            "Adelanto de sueldo",
            d=adelanto,
        ))

    if adelanto_vacaciones_aplicado:
        vacation_advance_item = item(
            "Adelanto de vacaciones abonado",
            d=adelanto_vacaciones_aplicado,
        )
        vacation_advance_item["metadata"] = {
            "tipo": "conciliacion_vacaciones",
            "informado": float(adelanto_vacaciones_informado),
            "aplicado": float(adelanto_vacaciones_aplicado),
            "saldo_pendiente": float(adelanto_vacaciones_pendiente),
        }
        items.append(vacation_advance_item)

    if seguro_vida_cct_trabajador:
        items.append(item(
            "Seguro vida art. 97 CCT 130/75 (1/3)",
            d=seguro_vida_cct_trabajador,
            base_num=seguro_vida_cct_prima_monto,
            unidad="1/3",
        ))

    if mensual_embargo_monto:
        items.append(item(
            "Embargo (desc.)",
            d=mensual_embargo_monto,
            base_num=mensual_neto_pre,
        ))

    append_aporte_items(
        items,
        rem_base=mensual_base_previsional,
        fs_base_val=mensual_base_fs,
        solidario_base_val=mensual_base_solidario,
        os_base_val=_base_topada(mensual_os_base, tope_mensual_f),
        jub_val=mensual_jub,
        pami_val=mensual_pami,
        os_val=mensual_os_aporte,
        osecac_fijo_val=mensual_osecac_100,
        faecys_val=mensual_faecys,
        sind_solid_val=mensual_sind_solid,
        aporte_zonal_val=mensual_aporte_zonal,
        sind_val=mensual_sind,
        sind_fijo_val=mensual_sind_fijo_monto,
    )
    if mensual_redondeo > 0:
        items.append(item("Redondeo", n=mensual_redondeo))
    elif mensual_redondeo < 0:
        items.append(item("Redondeo", d=abs(mensual_redondeo)))

    sac_items: List[Dict[str, Any]] = []
    if sac_habil:
        sac_items.append(item(
            sac_concepto,
            r=sac_rem_total,
            n=sac_nr_total,
            base_num=sac_row_base,
            unidad=_fmt_unidad_pct(50 if mes_num in (6, 12) else ((mes_num if mes_num <= 6 else mes_num - 6) * 100.0 / 12.0)),
        ))
        if sac_embargo_monto:
            sac_items.append(item(
                "Embargo (desc.)",
                d=sac_embargo_monto,
                base_num=sac_neto_pre,
            ))
        append_aporte_items(
            sac_items,
            rem_base=sac_base_previsional,
            fs_base_val=sac_base_fs,
            solidario_base_val=sac_base_solidario,
            os_base_val=_base_topada(sac_os_base, tope_sac_f),
            jub_val=sac_jub,
            pami_val=sac_pami,
            os_val=sac_os_aporte,
            osecac_fijo_val=0.0,
            faecys_val=sac_faecys,
            sind_solid_val=sac_sind_solid,
            aporte_zonal_val=sac_aporte_zonal,
            sind_val=sac_sind,
            sind_fijo_val=sac_sind_fijo_monto,
        )

    def contrib_item(concepto: str, importe: float, base_num: float = 0.0, unidad: Any = "") -> Dict[str, Any]:
        out = {
            "concepto": concepto,
            "importe": float(round2(importe)),
        }
        unidad_txt = str(unidad or "").strip() or _unidad_pct_from_label(concepto)
        if unidad_txt:
            out["unidad"] = unidad_txt
        if base_num:
            out["base"] = float(round2(base_num))
        return out

    regimen_raw = _norm_fold(regimen_contribuciones)
    if "RIFL" in regimen_raw:
        regimen_key = "rifl"
        regimen_label = "RIFL 5%"
        ss_rates = [
            ("SIPA empleador (1,31%)", 1.31),
            ("INSSJP / PAMI empleador (3%)", 3.0),
            ("Asignaciones Familiares (0,57%)", 0.57),
            ("Fondo Nacional de Empleo (0,12%)", 0.12),
        ]
    elif "20" in regimen_raw or regimen_raw.endswith("A"):
        regimen_key = "inciso_a"
        regimen_label = "Inciso A 20,40%"
        ss_rates = [
            ("SIPA empleador (12,35%)", 12.35),
            ("INSSJP / PAMI empleador (1,58%)", 1.58),
            ("Asignaciones Familiares (5,40%)", 5.40),
            ("Fondo Nacional de Empleo (1,07%)", 1.07),
        ]
    else:
        regimen_key = "inciso_b"
        regimen_label = "Inciso B 18%"
        ss_rates = [
            ("SIPA empleador (10,77%)", 10.77),
            ("INSSJP / PAMI empleador (1,58%)", 1.58),
            ("Asignaciones Familiares (4,70%)", 4.70),
            ("Fondo Nacional de Empleo (0,95%)", 0.95),
        ]

    contribuciones_empleador_items: List[Dict[str, Any]] = []
    contrib_base_ss = float(mensual_rem_aportes or 0.0)
    if aplica_costo_empleador and contrib_base_ss:
        for label, pct in ss_rates:
            contribuciones_empleador_items.append(contrib_item(label, contrib_base_ss * (pct / 100.0), contrib_base_ss))

    if aplica_costo_empleador and not bool(jubilado) and mensual_os_base:
        contribuciones_empleador_items.append(contrib_item("Obra Social empleador (6%)", mensual_os_base * 0.06, mensual_os_base))

    try:
        art_pct_f = max(0.0, float(art_pct or 0.0))
    except Exception:
        art_pct_f = 0.0
    if aplica_costo_empleador and art_pct_f and mensual_base_fs:
        contribuciones_empleador_items.append(contrib_item(f"ART variable ({_fmt_pct(art_pct_f)}%)", mensual_base_fs * (art_pct_f / 100.0), mensual_base_fs))

    art_fijo_monto = round2(_fpos(art_fijo)) if aplica_costo_empleador else 0.0
    if art_fijo_monto:
        contribuciones_empleador_items.append(contrib_item("FFEP / ART fijo", art_fijo_monto))

    scvo_monto = 424.62 if aplica_costo_empleador else 0.0
    if scvo_monto:
        contribuciones_empleador_items.append(contrib_item("Seguro de vida obligatorio Dec. 1567/74", scvo_monto))

    if aplica_costo_empleador and seguro_vida_cct_empleador:
        contribuciones_empleador_items.append(contrib_item("Seguro vida art. 97 CCT 130/75 empleador (2/3)", seguro_vida_cct_empleador, seguro_vida_cct_prima_monto, unidad="2/3"))

    rama_norm = _norm_fold(base.get("rama"))
    if aplica_costo_empleador and not bool(fuera_convenio):
        if rama_norm in ("GENERAL", "FUNEBRES", "FUNEBRE", "AGUA POTABLE", "AGUA", "AGUAPOTABLE"):
            inacap_base = (
                _basico_ref("GENERAL", mes, ["MAESTRANZA A", "MAESTRANZA  A"], "GENERAL")
                or _basico_ref(base.get("rama"), mes, ["MAESTRANZA A", "MAESTRANZA  A"], agrup)
                or bas_base
            )
            if inacap_base:
                contribuciones_empleador_items.append(contrib_item("INACAP (0,5%)", inacap_base * 0.005, inacap_base))
        elif rama_norm == "TURISMO":
            incatur_base = round2(mensual_rem_total + mensual_nr_total)
            if incatur_base:
                contribuciones_empleador_items.append(contrib_item("INCATUR (1%)", incatur_base * 0.01, incatur_base))
        elif rama_norm == "CEREALES":
            incagro_base = (
                _basico_ref(base.get("rama"), mes, ["MAESTRANZA A", "MAESTRANZA  A"], agrup)
                or bas_base
            )
            incagro_base = _base_incagro(rama, agrup, mes, incagro_base)
            if incagro_base:
                contribuciones_empleador_items.append(contrib_item("INCAGRO (1%)", incagro_base * 0.01, incagro_base))

    if aplica_costo_empleador and bool(osecac_adicional_patronal) and not bool(fuera_convenio):
        contribuciones_empleador_items.append(contrib_item("OSECAC contribucion patronal adicional", 28000.0))

    if aplica_costo_empleador and bool(la_estrella) and not bool(fuera_convenio) and rama_norm != "CEREALES" and mensual_rem_aportes:
        contribuciones_empleador_items.append(contrib_item("La Estrella (1,60%)", mensual_rem_aportes * 0.016, mensual_rem_aportes))

    total_contribuciones_empleador = round2(sum(float(x.get("importe") or 0.0) for x in contribuciones_empleador_items))
    costo_laboral_total = round2(mensual_rem_total + mensual_nr_total + total_contribuciones_empleador)

    # El recibo SAC empresarial lleva únicamente las contribuciones variables
    # propias del aguinaldo; no repite importes fijos mensuales.
    sac_contribuciones_empleador_items: List[Dict[str, Any]] = []
    if aplica_costo_empleador and sac_habil:
        if sac_rem_aportes:
            for label, pct in ss_rates:
                sac_contribuciones_empleador_items.append(
                    contrib_item(label, sac_rem_aportes * (pct / 100.0), sac_rem_aportes)
                )
        if not bool(jubilado) and sac_os_base:
            sac_contribuciones_empleador_items.append(
                contrib_item("Obra Social empleador (6%)", sac_os_base * 0.06, sac_os_base)
            )
        if art_pct_f and sac_base_fs:
            sac_contribuciones_empleador_items.append(
                contrib_item(f"ART variable ({_fmt_pct(art_pct_f)}%)", sac_base_fs * (art_pct_f / 100.0), sac_base_fs)
            )
        if rama_norm == "TURISMO" and (sac_rem_total + sac_nr_total):
            sac_contribuciones_empleador_items.append(
                contrib_item("INCATUR (1%)", (sac_rem_total + sac_nr_total) * 0.01, sac_rem_total + sac_nr_total)
            )
        if bool(la_estrella) and not bool(fuera_convenio) and rama_norm != "CEREALES" and sac_rem_aportes:
            sac_contribuciones_empleador_items.append(
                contrib_item("La Estrella (1,60%)", sac_rem_aportes * 0.016, sac_rem_aportes)
            )
    sac_total_contribuciones = round2(
        sum(float(x.get("importe") or 0.0) for x in sac_contribuciones_empleador_items)
    )
    sac_costo_laboral_total = round2(sac_rem_total + sac_nr_total + sac_total_contribuciones)

    return {
        "ok": True,
        "obra_social_jornada_base": max(48.0, j),
        "base_os_patronal": mensual_os_base,
        "rama": base["rama"],
        "agrup": base["agrup"],
        "categoria": base["categoria"],
        "mes": base["mes"],
        "fecha_alta": fecha_alta_txt,
        "dias_ingreso": int(dias_ingreso),
        "dias_liquidar": int(dias_ingreso),
        "modo_dias": bool(dias_manual),
        "factor_ingreso": float(factor_ingreso),
        "jornada": j,
        "anios_antig": float(anios_antig or 0),
        "osecac": bool(osecac),
            "obra_social_sobre_no_rem": bool(osecac),
        "afiliado": bool(afiliado),
        "sind_pct": float(sind_pct or 0),
        "sind_fijo": float(sind_fijo or 0),
        "titulo_pct": float(titulo_pct or 0),
        "zona_pct": float(zona_pct_f),

        "labels": labels,

        "basico_base": float(bas_base),
        "no_rem_base": float(nr_base),
        "suma_fija_base": float(sf_base),
        "extraordinaria_base": float(extraordinaria_base),
        "factor_extraordinaria": float(factor_extraordinaria),

        "basico": float(bas),
        "fuera_convenio": bool(fuera_convenio),
        "zona": float(zona),
        "no_rem": float(nr),
        "suma_fija": float(sf),
        "extraordinaria": float(extraordinaria),

        "conciliacion_vacaciones": {
            "adelanto_informado": float(adelanto_vacaciones_informado),
            "adelanto_aplicado": float(adelanto_vacaciones_aplicado),
            "saldo_pendiente": float(adelanto_vacaciones_pendiente),
            "afecta_aportes": False,
            "afecta_contribuciones": False,
        },
        "items": items,
        "totales": {
            "rem": float(mensual_rem_total),
            "nr": float(mensual_nr_total),
            "ded": float(mensual_ded_total),
            "neto": float(mensual_neto),
            "contribuciones_empleador": float(total_contribuciones_empleador),
            "costo_laboral_total": float(costo_laboral_total),
        },
        "contribuciones_empleador": {
            "regimen": regimen_key,
            "regimen_label": regimen_label,
            "items": contribuciones_empleador_items,
            "total": float(total_contribuciones_empleador),
            "costo_laboral_total": float(costo_laboral_total),
            "seguro_vida_cct_prima": float(seguro_vida_cct_prima_monto),
            "seguro_vida_cct_trabajador": float(seguro_vida_cct_trabajador),
            "seguro_vida_cct_empleador": float(seguro_vida_cct_empleador),
        },
        "recibo_sac": (
            {
                "concepto": sac_concepto,
                "obra_social_jornada_base": max(48.0, j),
                "base_os_patronal": sac_os_base,
                "items": sac_items,
                "totales": {
                    "rem": float(sac_rem_total),
                    "nr": float(sac_nr_total),
                    "ded": float(sac_ded_total),
                    "neto": float(sac_neto),
                    "contribuciones_empleador": float(sac_total_contribuciones),
                    "costo_laboral_total": float(sac_costo_laboral_total),
                },
                "contribuciones_empleador": {
                    "regimen": regimen_key,
                    "regimen_label": regimen_label,
                    "items": sac_contribuciones_empleador_items,
                    "total": float(sac_total_contribuciones),
                    "costo_laboral_total": float(sac_costo_laboral_total),
                },
                "base_sac": {
                    "origen": "liquidaciones_guardadas" if sac_historical_override else "escala",
                    "periodo": str(sac_base_period or ""),
                    "remunerativo": float(base_sac_rem),
                    "no_remunerativo": float(base_sac_nr),
                    "total": float(sac_row_base),
                    "factor": float(max(0.0, min(1.0, float(sac_factor or 0.0)))),
                },
            }
            if sac_habil
            else None
        ),
    }


def get_adicionales_funebres(mes: str) -> List[Dict[str, Any]]:
    """Adicionales de Fúnebres.

    - Si existe definición exacta para el mes, se usa esa.
    - Si no existe, se toma la última definición anterior (prórroga automática).
      Esto permite, por ejemplo, que si el maestro quedó hasta 2026-01, en
      2026-02/03/04 se sigan ofreciendo los mismos adicionales.
    """
    idx = _build_index()
    mes_k = _mes_to_key(mes)

    d = idx.get("funebres_adic", {})
    if mes_k in d:
        return list(d.get(mes_k, []))

    # fallback: última definición <= mes_k
    keys = [k for k in d.keys() if isinstance(k, str) and k <= mes_k]
    if not keys:
        return []
    best = max(keys)
    return list(d.get(best, []))

def match_regla_conexiones(conexiones_o_nivel) -> Dict[str, Any]:
    """
    Agua Potable: reglas por umbrales (según tu UI):
    A: hasta 500
    B: 501-1500
    C: 1501-3500
    D: desde 3501
    El % es 7% encadenado (A=0%, B=7%, C=14,49%, D=22,5043%).
    """
    # Soporta dos entradas:
    # 1) cantidad (int) -> determina A/B/C/D por umbral
    # 2) nivel directo ("A"/"B"/"C"/"D") -> usa ese nivel
    level = 0
    cat = None
    label = None
    if isinstance(conexiones_o_nivel, str) and conexiones_o_nivel.strip():
        c = _norm(conexiones_o_nivel).upper()
        if c in ["A", "B", "C", "D"]:
            cat = c
            level = {"A": 0, "B": 1, "C": 2, "D": 3}[c]
            label = {
                "A": "A (hasta 500)",
                "B": "B (+7% s/A)",
                "C": "C (+7% s/B)",
                "D": "D (+7% s/C)",
            }[c]
        else:
            # Si viene un texto no esperado, intentamos tratarlo como número
            try:
                conexiones_o_nivel = int(c)
            except Exception:
                conexiones_o_nivel = 0

    if cat is None:
        try:
            n = int(conexiones_o_nivel)
        except Exception:
            n = 0
        if n <= 0:
            return {"cat": None, "pct": 0.0, "factor": 1.0, "label": None}

        if n <= 500:
            level = 0
            cat = "A"
            label = "A (hasta 500)"
        elif n <= 1500:
            level = 1
            cat = "B"
            label = "B (501 a 1500)"
        elif n <= 3500:
            level = 2
            cat = "C"
            label = "C (1501 a 3500)"
        else:
            level = 3
            cat = "D"
            label = "D (desde 3501)"

    factor = 1.07 ** level
    pct = factor - 1.0  # level 0 => 0
    return {"cat": cat, "pct": pct, "factor": factor, "label": label}

def get_titulo_pct_por_nivel(nivel: str) -> float:
    n = _norm(nivel).lower()
    if n in ["terciario", "terciario_turismo", "terciario (2.5%)", "2.5", "2,5"]:
        return 2.5
    if n in ["universitario", "licenciatura", "universitario (5%)", "5"]:
        return 5.0
    return 0.0

def get_regla_cajero(tipo: str) -> Dict[str, Any]:
    """
    Regla (CCT 130/75 - Acuerdo 26/09/1983):
      - Cajeros A y C: 12,25% sobre básico inicial Cajeros A
      - Cajeros B: 48% sobre básico inicial Cajeros B
    """
    t = _norm(tipo).upper()
    if t in ["A", "CAJERO A", "CAJEROS A", "CAJERO C", "CAJEROS C", "C"]:
        return {"tipo": t, "pct": 12.25}
    if t in ["B", "CAJERO B", "CAJEROS B"]:
        return {"tipo": t, "pct": 48.0}
    return {"tipo": t, "pct": 0.0}

def get_regla_km(categoria: str, km: float) -> Dict[str, Any]:
    """Normaliza el input de KM para el endpoint /regla-km.

    El motor (y/o el front) puede decidir si aplica la regla <=100 o >100.
    Acá devolvemos ambos tramos ya separados.
    """
    try:
        k = float(km or 0)
    except Exception:
        k = 0.0

    km_le_100 = min(k, 100.0)
    km_gt_100 = max(k - 100.0, 0.0)

    return {
        "categoria": _norm(categoria),
        "km": k,
        "km_le_100": km_le_100,
        "km_gt_100": km_gt_100,
    }


# ---------------------------
# Liquidación Final (Etapa 9)
# ---------------------------

def _parse_date_yyyy_mm_dd(s: str) -> _dt.date:
    """Parsea 'YYYY-MM-DD'. Lanza ValueError si es inválido."""
    if not s:
        raise ValueError('Fecha requerida')
    parts = s.strip().split('-')
    if len(parts) != 3:
        raise ValueError('Formato de fecha inválido (YYYY-MM-DD)')
    y, m, d = (int(parts[0]), int(parts[1]), int(parts[2]))
    return _dt.date(y, m, d)


def _years_complete(fecha_ing: _dt.date, fecha_egr: _dt.date) -> int:
    """Años completos entre fechas (antigüedad)."""
    y = fecha_egr.year - fecha_ing.year
    if (fecha_egr.month, fecha_egr.day) < (fecha_ing.month, fecha_ing.day):
        y -= 1
    return max(0, y)


def _months_diff(fecha_ing: _dt.date, fecha_egr: _dt.date) -> int:
    """Diferencia aproximada en meses completos (para reglas de preaviso / 245)."""
    m = (fecha_egr.year - fecha_ing.year) * 12 + (fecha_egr.month - fecha_ing.month)
    if fecha_egr.day < fecha_ing.day:
        m -= 1
    return max(0, m)


def _years_art245(fecha_ing: _dt.date, fecha_egr: _dt.date) -> int:
    """Años computables art. 245: 1 por año o fracción mayor a 3 meses."""
    # Periodo de prueba general: 6 meses.
    total_months = _months_diff(fecha_ing, fecha_egr)
    if total_months < 6:
        return 0
    years = total_months // 12
    rem_months = total_months % 12
    if years == 0:
        return 1
    if rem_months > 3:
        years += 1
    return max(0, years)


def _vac_anuales_por_antig(anios: int) -> int:
    # LCT (estándar): <=5:14; >5<=10:21; >10<=20:28; >20:35
    if anios <= 5:
        return 14
    if anios <= 10:
        return 21
    if anios <= 20:
        return 28
    return 35


def calcular_vacaciones_payload(
    *,
    rama: str,
    agrup: str,
    categoria: str,
    mes: str,
    dias: float,
    jornada: float = 48.0,
    base_rem: float,
    base_nr: float = 0.0,
    osecac: bool = True,
    afiliado: bool = False,
    sind_pct: float = 0.0,
    jubilado: bool = False,
    regimen_contribuciones: str = "inciso_b",
    art_pct: float = 3.0,
    art_fijo: float = 1765.0,
    fuera_convenio: bool = False,
) -> Dict[str, Any]:
    """Adelanto de vacaciones para personal mensualizado (art. 155 LCT).

    La base proviene de una liquidación mensual guardada. El importe por día se
    calcula con divisor 25 y conserva la composición remunerativa/no remunerativa.
    """
    dias_f = round2(max(0.0, float(dias or 0.0)))
    rem_base = round2(max(0.0, float(base_rem or 0.0)))
    nr_base = round2(max(0.0, float(base_nr or 0.0)))
    if dias_f <= 0:
        raise ValueError("La cantidad de días de vacaciones debe ser mayor a 0")
    if rem_base + nr_base <= 0:
        raise ValueError("La base salarial de vacaciones debe ser mayor a 0")

    rem = round2((rem_base / 25.0) * dias_f)
    nr = round2((nr_base / 25.0) * dias_f)
    base_aportes = round2(rem + nr)
    os_hours = (_extract_hs_from_categoria(categoria) if norm_rama(rama) in ("CALL CENTER", "CALLCENTER", "CALL") else None) or float(jornada or 48)
    os_factor = max(1.0, 48.0 / os_hours) if os_hours > 0 else 1.0
    os_base = round2((base_aportes if bool(osecac) else rem) * os_factor)
    cap_vacaciones = _tope_legal(mes, dias_f)
    rem_personal = _base_topada(rem, cap_vacaciones)
    os_personal = _base_topada(os_base, cap_vacaciones)
    jub = round2(rem_personal * 0.11)
    pami = 0.0 if bool(jubilado) else round2(rem_personal * 0.03)
    obra_social = 0.0 if bool(jubilado) else round2(os_personal * 0.03)
    faecys = 0.0 if bool(fuera_convenio) else round2(base_aportes * 0.005)
    sindicato = 0.0 if bool(fuera_convenio) else round2(base_aportes * 0.02)
    afiliacion = round2(base_aportes * (max(0.0, float(sind_pct or 0.0)) / 100.0)) if (afiliado and not bool(fuera_convenio)) else 0.0
    ded = round2(jub + pami + obra_social + faecys + sindicato + afiliacion)
    neto = round2(rem + nr - ded)

    items = [
        {
            "concepto": "Vacaciones gozadas (adelanto art. 155 LCT)",
            "r": rem,
            "n": nr,
            "i": 0.0,
            "d": 0.0,
            "base": round2(rem_base + nr_base),
            "unidad": _fmt_unidad_num(dias_f),
        }
    ]
    for concepto, monto, base in [
        ("Jubilación 11%", jub, rem_personal),
        ("Ley 19.032 (PAMI) 3%", pami, rem_personal),
        ("Obra Social 3%", obra_social, os_personal),
        ("FAECYS 0,5%", faecys, base_aportes),
        ("Sindicato 2% Art 100", sindicato, base_aportes),
        (f"Sindicato Afiliación {_fmt_pct(sind_pct)}%", afiliacion, base_aportes),
    ]:
        if monto:
            items.append(
                {"concepto": concepto, "r": 0.0, "n": 0.0, "i": 0.0, "d": monto, "base": base}
            )

    contribuciones = _calcular_contribuciones_empleador(
        rama=rama,
        agrup=agrup,
        mes=mes,
        regimen_contribuciones=regimen_contribuciones,
        art_pct=art_pct,
        art_fijo=art_fijo,
        seguro_vida_cct_prima=0.0,
        osecac=osecac,
        jubilado=jubilado,
        rem_aportes=rem,
        os_base=os_base,
        base_fs=base_aportes,
        bruto_trabajador=round2(rem + nr),
        basico_ref_fallback=rem_base,
        fuera_convenio=fuera_convenio,
    )
    return {
        "ok": True,
        "obra_social_jornada_base": max(48.0, os_hours),
        "tipo": "VACACIONES",
        "rama": _norm(rama),
        "agrup": _norm(agrup),
        "categoria": _norm(categoria),
        "mes": mes,
        "dias_vacaciones": dias_f,
        "base_vacaciones": {
            "remunerativa": rem_base,
            "no_remunerativa": nr_base,
            "total": round2(rem_base + nr_base),
            "divisor": 25,
        },
        "items": items,
        "totales": {
            "rem": rem,
            "nr": nr,
            "ind": 0.0,
            "ded": ded,
            "neto": neto,
            "contribuciones_empleador": float(contribuciones.get("total") or 0.0),
            "costo_laboral_total": float(contribuciones.get("costo_laboral_total") or 0.0),
        },
        "contribuciones_empleador": contribuciones,
    }


def calcular_final_payload(
    *,
    rama: str,
    agrup: str,
    categoria: str,
    jornada: float = 48.0,
    fecha_ingreso: str,
    fecha_egreso: str,
    tipo: str,
    mejor_rem: float = 0.0,
    mejor_nr: float = 0.0,
    mejor_total: float = 0.0,
    dias_mes: int = 0,
    vac_anuales: int = 0,
    vac_dias_computables: float = 0.0,
    vac_no_gozadas_dias: float = 0.0,
    preaviso_dias: int = 0,
    integracion: bool = True,
    sac_sobre_preaviso: bool = False,
    sac_sobre_integracion: bool = True,
    sac_devengado_rem: float = -1.0,
    sac_devengado_nr: float = -1.0,
    osecac: bool = True,
    afiliado: bool = False,
    sind_pct: float = 0.0,
    sind_fijo: float = 0.0,
    # Extras del mes de baja (mismos parámetros que mensual)
    titulo_pct: float = 0.0,
    zona_pct: float = 0.0,
    fer_no_trab: int = 0,
    fer_trab: int = 0,
    vac_goz: int = 0,
    aus_inj: int = 0,
    susp_dias: int = 0,
    hex50: float = 0.0,
    hex100: float = 0.0,
    hs_noct: float = 0.0,
    km_tipo: str = "",
    km_menos100: int = 0,
    km_mas100: int = 0,
    a_cuenta_rem: float = 0.0,
    adicional_empresa_rem: float = 0.0,
    comisiones_rem: float = 0.0,
    viaticos_nr: float = 0.0,
    manejo_caja: bool = False,
    cajero_tipo: str = "",
    faltante_caja: float = 0.0,
    armado_vidriera: bool = False,
    adelanto_sueldo: float = 0.0,
    fun_adic: str = "",
    jubilado: bool = False,
    embargo: float = 0.0,
    regimen_contribuciones: str = "inciso_b",
    art_pct: float = 3,
    art_fijo: float = 1765,
    scvo_legal: bool = True,
    seguro_vida_cct_prima: float = 0,
    osecac_adicional_patronal: bool = True,
    la_estrella: bool = True,
    instituto_capacitacion: bool = True,
    basico_manual: float = 0.0,
    basico_cct_superior: float = 0.0,
    fuera_convenio: bool = False,
    _os_48_simulation: bool = False,
) -> Dict[str, Any]:
    """Liquidación final básica (MVP Etapa 9).

    - Usa MRMNH / Mejor salario como base (Rem + NR) y prorratea por día.
    - SAC proporcional por días de semestre (base * días / 360).
    - Vacaciones no gozadas (días) editable, pago 1/25, como indemnizatorio + SAC s/vac (sin descuentos).
    - Despido sin causa: incluye indemnización art. 245 + preaviso (opción) + integración (opción).

    Devuelve items con columnas: r (rem), n (no rem), i (indemnizatorio), d (descuentos).
    """
    os_original_params = locals().copy()
    import calendar as _cal

    fi = _parse_date_yyyy_mm_dd(fecha_ingreso)
    fe = _parse_date_yyyy_mm_dd(fecha_egreso)
    if fe < fi:
        raise ValueError('La fecha de egreso no puede ser anterior a la de ingreso')
    mes_baja = f"{fe.year:04d}-{fe.month:02d}"
    tipo_n = (tipo or '').strip().upper()
    despido_sin_causa = tipo_n in (
        'DESPIDO_SIN_CAUSA',
        'DESPIDO SIN CAUSA',
        'SIN_CAUSA',
    )

    # Base mejor salario
    mr = float(mejor_rem or 0.0)
    nn = float(mejor_nr or 0.0)
    mt = float(mejor_total or 0.0)

    if mt <= 0:
        mt = mr + nn
    if mr <= 0 and nn <= 0 and mt > 0:
        # si solo vino total, lo tratamos como Rem (compatibilidad)
        mr = mt
        nn = 0.0

    base_total = max(0.0, mr + nn)
    if base_total <= 0:
        raise ValueError('MRMNH / Mejor salario debe ser mayor a 0')

    share_rem = mr / base_total if base_total else 1.0
    share_nr = nn / base_total if base_total else 0.0

    # Días del mes de egreso
    dim = _cal.monthrange(fe.year, fe.month)[1]
    dia_baja = fe.day

    # Días trabajados del mes (criterio para evitar "inflar" o "achicar" meses de 28/29/31):
    # - Si el trabajador estuvo TODO el mes (desde el 1 hasta el último día del mes de baja),
    #   se liquida como mes completo (30/30), independientemente de que el mes tenga 28, 29, 30 o 31 días.
    # - Si NO es mes completo, se prorratea por días reales trabajados en ese mes, siempre sobre divisor 30.
    #   (Práctica estándar para mensualizados: divisor 30).
    mes_inicio = _dt.date(fe.year, fe.month, 1)
    mes_fin = _dt.date(fe.year, fe.month, dim)
    inicio_trab_mes = max(fi, mes_inicio)
    dm_real = (fe - inicio_trab_mes).days + 1 if fe >= inicio_trab_mes else 0
    dm_real = max(0, min(dim, int(dm_real)))
    mes_completo = (inicio_trab_mes == mes_inicio) and (fe == mes_fin)
    dm_prorr = 30 if mes_completo else dm_real

    # Antigüedad
    anios_antig = _years_complete(fi, fe)
    anios_245 = _years_art245(fi, fe)

    # Vacaciones
    vac_an = int(vac_anuales or 0)
    if vac_an <= 0:
        vac_an = _vac_anuales_por_antig(anios_antig)

    # Días trabajados del año (para sugerir vacaciones)
    start_year = max(fi, _dt.date(fe.year, 1, 1))
    dias_anio = (fe - start_year).days + 1
    dias_anio = max(0, dias_anio)
    dias_vac_computables = round2(_positive_float(vac_dias_computables))
    if dias_vac_computables <= 0:
        dias_vac_computables = float(dias_anio)

    # Sugerencia de vacaciones por proporción, pero el usuario define los días finales
    vac_sugeridas = round2(vac_an * (dias_vac_computables / 365.0)) if dias_vac_computables else 0.0
    vac_no_goz = float(vac_no_gozadas_dias or 0.0)
    if vac_no_goz <= 0:
        vac_no_goz = float(vac_sugeridas or 0.0)

    # Días trabajados del semestre (para SAC proporcional)
    sem_start = _dt.date(fe.year, 1, 1) if fe.month <= 6 else _dt.date(fe.year, 7, 1)
    start_sem = max(fi, sem_start)
    dias_sem = (fe - start_sem).days + 1
    dias_sem = max(0, dias_sem)

    # Helpers de prorrateo
    def split_amount(total: float) -> Tuple[float, float]:
        t = round2(total)
        r = round2(t * share_rem)
        n = round2(t - r)
        return r, n

    def _antig_pct_rama(_rama: str, _anios: int) -> float:
        """Porcentaje de antigüedad según rama.

        - Agua Potable: 2% anual acumulativo
        - Resto: 1% por año (no acumulativo)
        """
        try:
            r0 = norm_rama(_rama)
        except Exception:
            r0 = str(_rama or '').strip().upper()

        a = max(0, int(_anios or 0))
        if r0 in ("AGUA POTABLE", "AGUA", "AGUAPOTABLE"):
            # 2% anual acumulativo
            return (pow(1.02, a) - 1.0) if a else 0.0
        return 0.01 * float(a)

    def _desglosar_base(total: float, pct_ant: float) -> Tuple[float, float, float]:
        """Desglosa un total de (Básico + Antigüedad + Presentismo) en sus 3 componentes.

        Fórmula usada en mensual:
        - Antig = Básico * pct
        - Pres = (Básico + Antig) / 12
        - Total = Básico + Antig + Pres

        Ajusta el residuo por redondeo en Presentismo para que la suma coincida.
        """
        t = round2(float(total or 0.0))
        if t <= 0:
            return 0.0, 0.0, 0.0
        pct = max(0.0, float(pct_ant or 0.0))
        denom = (1.0 + pct) * (13.0 / 12.0)
        if denom <= 0:
            return t, 0.0, 0.0
        bas = round2(t / denom)
        ant = round2(bas * pct) if pct else 0.0
        pres = round2((bas + ant) / 12.0) if (bas or ant) else 0.0
        # Ajuste por redondeo: todo el residuo a Presentismo
        resid = round2(t - round2(bas + ant + pres))
        if resid:
            pres = round2(pres + resid)
        return bas, ant, pres

    # -------- Mes de baja (Liquidación del mes) --------
    # El MEJOR SALARIO (base indemnizatoria) no pierde presentismo.
    # En la liquidación del mes (y su integración), si hubo 2+ ausencias injustificadas,
    # se pierde el presentismo de ese mes.
    pct_ant_final = _antig_pct_rama(rama, anios_antig)
    bas_full_r, ant_full_r, pres_full_r = _desglosar_base(mr, pct_ant_final)
    bas_full_n, ant_full_n, pres_full_n = _desglosar_base(nn, pct_ant_final)

    aus_dias = max(0, int(aus_inj or 0))
    presentismo_habil_baja = aus_dias < 2

    base_mes_r = mr if presentismo_habil_baja else round2(mr - pres_full_r)
    base_mes_n = nn if presentismo_habil_baja else round2(nn - pres_full_n)
    base_mes_r = max(0.0, base_mes_r)
    base_mes_n = max(0.0, base_mes_n)

    frac_mes = (float(dm_prorr) / 30.0) if dm_prorr else 0.0
    hab_mes_r = round2(base_mes_r * frac_mes)
    hab_mes_n = round2(base_mes_n * frac_mes)
    hab_mes_total = round2(hab_mes_r + hab_mes_n)

    # Vacaciones no gozadas (indemnizatorio): pago 1/25 sobre base total (incluye NR)
    vac_pago_total = round2((base_total / 25.0) * vac_no_goz) if vac_no_goz else 0.0

    # SAC sobre vacaciones no gozadas (indemnizatorio)
    sac_vac_total = round2(vac_pago_total / 12.0) if vac_pago_total else 0.0
    # SAC proporcional: si empresas informa remuneraciones realmente devengadas
    # en el semestre, se aplica art. 123 LCT (doceava parte). Se conserva la
    # fórmula histórica solo como compatibilidad para la calculadora pública.
    sac_historico = float(sac_devengado_rem or 0) >= 0 or float(sac_devengado_nr or 0) >= 0
    if sac_historico:
        sac_prop_r = round2(max(0.0, float(sac_devengado_rem or 0.0)) / 12.0)
        sac_prop_n = round2(max(0.0, float(sac_devengado_nr or 0.0)) / 12.0)
        sac_prop_total = round2(sac_prop_r + sac_prop_n)
    else:
        sac_prop_total = round2(base_total * (dias_sem / 360.0)) if dias_sem else 0.0
        sac_prop_r, sac_prop_n = split_amount(sac_prop_total)

    # Integración mes despido (art. 233) – default ON
    dias_int = max(0, dim - dia_baja) if (integracion and despido_sin_causa) else 0
    # Integración del mes (mismo criterio de presentismo que el mes de baja)
    frac_int = (dias_int / 30.0) if dias_int else 0.0
    integ_r = round2(base_mes_r * frac_int) if dias_int else 0.0
    integ_n = round2(base_mes_n * frac_int) if dias_int else 0.0
    integ_total = round2(integ_r + integ_n)

    sac_integ_total = round2(integ_total / 12.0) if (sac_sobre_integracion and integ_total) else 0.0
    # Preaviso (art. 231/232) – indemnizatorio
    prev_dias = int(preaviso_dias or 0) if despido_sin_causa else 0
    prev_total = round2(base_total * (prev_dias / 30.0)) if prev_dias else 0.0
    sac_prev_total = round2(prev_total / 12.0) if (sac_sobre_preaviso and prev_total) else 0.0

    tope_indemnizatorio = _tope_indemnizatorio_art245(rama, mes_baja)
    tope_mensual_245 = round2(tope_indemnizatorio.get("tope_mensual") or 0.0)
    base_art245 = base_total
    tope_aplicado = False
    if tope_mensual_245 > 0 and base_total > tope_mensual_245:
        base_art245 = tope_mensual_245
        tope_aplicado = True

    # Indemnización antigüedad (art. 245)
    ind_antig = 0.0
    # Indemnización por fallecimiento (art. 248)
    ind_fall = 0.0
    if despido_sin_causa:
        ind_antig = round2(base_art245 * float(anios_245 or 0))

    if tipo_n == 'FALLECIMIENTO':
        # Art. 248: indemnización por fallecimiento = 50% de la indemnización art. 245
        ind_fall = round2(base_art245 * float(anios_245 or 0) * 0.5)

    # Armado de items
    def item(
        concepto: str,
        r: float = 0.0,
        n: float = 0.0,
        i: float = 0.0,
        d: float = 0.0,
        base_num: float = 0.0,
        unidad: Any = "",
    ) -> Dict[str, Any]:
        out = {"concepto": concepto, "r": float(r), "n": float(n), "i": float(i), "d": float(d)}
        unidad_txt = str(unidad or "").strip() or _unidad_pct_from_label(concepto)
        if unidad_txt:
            out["unidad"] = unidad_txt
        if base_num:
            out["base"] = float(base_num)
        return out

    items: List[Dict[str, Any]] = []
    unidad_antig_final = _fmt_unidad_anios(anios_antig)
    unidad_presentismo_final = _fmt_unidad_pct(100.0 / 12.0)

    # Desglose de DÍAS TRABAJADOS (Básico / Antigüedad / Presentismo), manteniendo totales.
    pct_ant_final = _antig_pct_rama(rama, anios_antig)
    bas_full_r, ant_full_r, pres_full_r = _desglosar_base(mr, pct_ant_final)
    bas_full_n, ant_full_n, pres_full_n = _desglosar_base(nn, pct_ant_final)

    def _prorratear_componentes(
        dias: int,
        total_r_obj: float,
        total_n_obj: float,
        label_base: str,
        ctx: str,
        base_num_first: float,
        incluir_presentismo: bool = True,
    ) -> None:
        """Agrega filas de desglose.

        - Si incluir_presentismo=True: 3 filas (Básico / Antigüedad / Presentismo).
        - Si incluir_presentismo=False: 2 filas (Básico / Antigüedad) y NO se muestra Presentismo.

        Se prorratea por días (sobre 30) y se ajusta el residuo por redondeo para que
        la suma coincida EXACTO con los totales objetivo (Rem/NR).
        """
        if dias <= 0:
            return
        frac = float(dias) / 30.0

        b_r = round2(bas_full_r * frac)
        a_r = round2(ant_full_r * frac)
        b_n = round2(bas_full_n * frac)
        a_n = round2(ant_full_n * frac)

        if incluir_presentismo:
            p_r = round2(pres_full_r * frac)
            p_n = round2(pres_full_n * frac)

            # Ajustes por redondeo (residuo va a Presentismo)
            dr = round2(round2(total_r_obj) - round2(b_r + a_r + p_r))
            if dr:
                p_r = round2(p_r + dr)
            dn = round2(round2(total_n_obj) - round2(b_n + a_n + p_n))
            if dn:
                p_n = round2(p_n + dn)

            # Evitar presentismo negativo por ajustes de redondeo
            if p_r < 0:
                b_r = round2(b_r + p_r)
                p_r = 0.0
            if p_n < 0:
                b_n = round2(b_n + p_n)
                p_n = 0.0

            items.append(item(label_base, r=b_r, n=b_n, base_num=base_num_first, unidad=_fmt_unidad_num(dias)))
            # Base para auditoría:
            # - Antigüedad: se calcula sobre Básico (prorrateado)
            # - Presentismo: se calcula sobre (Básico + Antigüedad) (prorrateados)
            base_ant = round2(b_r + b_n)
            base_pre = round2(b_r + b_n + a_r + a_n)
            items.append(item(f"Antigüedad ({ctx})", r=a_r, n=a_n, base_num=base_ant, unidad=unidad_antig_final))
            items.append(item(f"Presentismo ({ctx})", r=p_r, n=p_n, base_num=base_pre, unidad=unidad_presentismo_final))
            return

        # Sin presentismo: ajuste por redondeo contra (Básico + Antigüedad)
        dr2 = round2(round2(total_r_obj) - round2(b_r + a_r))
        if dr2:
            a_r = round2(a_r + dr2)
        dn2 = round2(round2(total_n_obj) - round2(b_n + a_n))
        if dn2:
            a_n = round2(a_n + dn2)

        # Evitar negativos por ajustes
        if a_r < 0:
            b_r = round2(max(0.0, b_r + a_r))
            a_r = 0.0
        if a_n < 0:
            b_n = round2(max(0.0, b_n + a_n))
            a_n = 0.0

        items.append(item(label_base, r=b_r, n=b_n, base_num=base_num_first, unidad=_fmt_unidad_num(dias)))
        # Sin presentismo, la antigüedad sigue basándose en el Básico prorrateado.
        items.append(item(f"Antigüedad ({ctx})", r=a_r, n=a_n, base_num=round2(b_r + b_n), unidad=unidad_antig_final))

    if mes_completo:
        suf_dm = f"mes completo ({dim} días)"
    else:
        suf_dm = f"{dm_real} día{'s' if dm_real != 1 else ''}"

    _prorratear_componentes(
        dm_prorr,
        hab_mes_r,
        hab_mes_n,
        f"Días trabajados del mes ({suf_dm}) — Básico",
        f"Días trabajados del mes ({suf_dm})",
        base_total,
        incluir_presentismo=presentismo_habil_baja,
    )

    if vac_pago_total:
        items.append(item(f"Vacaciones no gozadas (Indem.)", i=vac_pago_total, base_num=base_total, unidad=_fmt_unidad_num(vac_no_goz)))
        if sac_vac_total:
            items.append(item("SAC s/ Vacaciones no gozadas (Indem.)", i=sac_vac_total, base_num=vac_pago_total, unidad=_fmt_unidad_pct(100.0 / 12.0)))

    if sac_prop_total:
        items.append(item("SAC proporcional", r=sac_prop_r, n=sac_prop_n, base_num=base_total, unidad=_fmt_unidad_num(dias_sem)))

    if integ_total:
        suf_int = f"{dias_int} d\u00eda{'s' if dias_int != 1 else ''}"
        # LCT art. 233; Ley 24.241 art. 7. La integraci\u00f3n no es sueldo
        # efectivamente trabajado: se liquida como indemnizaci\u00f3n, sin
        # incorporarla a las bases de aportes ni contribuciones.
        items.append(item(f"Integraci\u00f3n mes despido ({suf_int}) (Indem.)", i=integ_total,
                          base_num=base_total, unidad=_fmt_unidad_num(dias_int)))
        if sac_integ_total:
            items.append(item("SAC s/ integraci\u00f3n (Indem.)", i=sac_integ_total,
                              base_num=integ_total, unidad=_fmt_unidad_pct(100.0 / 12.0)))


    if prev_total:
        items.append(item(f"Preaviso ({prev_dias} día{'s' if prev_dias != 1 else ''})", i=prev_total, base_num=base_total, unidad=_fmt_unidad_num(prev_dias)))
        if sac_prev_total:
            items.append(item("SAC s/ preaviso", i=sac_prev_total, base_num=prev_total, unidad=_fmt_unidad_pct(100.0 / 12.0)))

    if ind_fall:
        items.append(item("Indemnización por fallecimiento (Art. 248)", i=ind_fall, base_num=base_art245, unidad=_fmt_unidad_num(anios_245)))

    if ind_antig:
        items.append(item(f"Indemnización antigüedad (Art. 245) ({anios_245} año{'s' if anios_245 != 1 else ''})", i=ind_antig, base_num=base_art245, unidad=_fmt_unidad_num(anios_245)))

    # -----------------
    # Extras del mes de baja (mismos conceptos que en mensual, pero dentro de Liquidación Final)
    # Nota: se calculan reutilizando el motor mensual del mes de egreso, y se agregan SOLO los
    # conceptos distintos de Básico/Antigüedad/Presentismo y deducciones.
    # -----------------
    try:
        mes_baja = f"{fe.year:04d}-{fe.month:02d}"

        # Fúnebres: lista de adicionales seleccionados (separados por ';')
        fun_list: List[str] = []
        if fun_adic:
            fun_list = [x.strip() for x in str(fun_adic).replace(",", ";").split(";") if x.strip()]

        mensual = calcular_payload(
            rama=rama,
            agrup=agrup,
            categoria=categoria,
            mes=mes_baja,
            jornada=jornada,
            _os_48_simulation=_os_48_simulation,
            basico_manual=basico_manual,
            basico_cct_superior=basico_cct_superior,
            fuera_convenio=fuera_convenio,
            anios_antig=anios_antig,
            osecac=osecac,
            afiliado=afiliado,
            sind_pct=float(sind_pct or 0),
            titulo_pct=float(titulo_pct or 0),
            zona_pct=float(zona_pct or 0),
            fer_no_trab=int(fer_no_trab or 0),
            fer_trab=int(fer_trab or 0),
			vac_goz=int(vac_goz or 0),
            aus_inj=int(aus_inj or 0),
            susp_dias=int(susp_dias or 0),
            hex50=float(hex50 or 0),
            hex100=float(hex100 or 0),
            hs_noct=float(hs_noct or 0),
            km_tipo=str(km_tipo or ""),
            km_menos100=int(km_menos100 or 0),
            km_mas100=int(km_mas100 or 0),
            a_cuenta_rem=float(a_cuenta_rem or 0),
            adicional_empresa_rem=float(adicional_empresa_rem or 0),
            comisiones_rem=float(comisiones_rem or 0),
            viaticos_nr=float(viaticos_nr or 0),
            manejo_caja=bool(manejo_caja),
            cajero_tipo=str(cajero_tipo or ""),
            faltante_caja=float(faltante_caja or 0),
            armado_vidriera=bool(armado_vidriera),
            adelanto_sueldo=float(adelanto_sueldo or 0),
            jubilado=bool(jubilado),
            embargo=0.0,
            fun_adic=(";".join(fun_list) if fun_list else ""),
        )

        def _skip_concepto(con: str) -> bool:
            c = (con or "").strip().lower()
            if not c:
                return True
            # excluir bases y deducciones (ya se calculan en final)
            claves = [
                "básico", "basico", "antigüedad", "antiguedad", "presentismo",
                "incr.", "recomp.",
                "jubil", "pami", "obra social", "osecac", "faecys", "sindicato", "art 100",
                "embargo", "total", "neto",
            ]
            return any((c == k) or c.startswith(k) or (k in c and k not in ("incr.", "recomp.")) for k in claves)

        for it in (mensual or {}).get("items", []) or []:
            con = str(it.get("concepto", ""))
            if _skip_concepto(con):
                continue
            r = float(it.get("r", 0.0) or 0.0)
            n = float(it.get("n", 0.0) or 0.0)
            d = float(it.get("d", 0.0) or 0.0)
            if _es_suma_unica(con):
                dias_cumplidos = max(0, dm_prorr - max(0, int(aus_inj or 0)))
                n = round2(mensual["extraordinaria_base"] * mensual["factor_extraordinaria"] * dias_cumplidos / 30.0)
            if abs(r) + abs(n) + abs(d) <= 0:
                continue
            # Preservar base numérica (ej. valor hora en horas extra) si viene del mensual
            base_num = 0.0
            try:
                if it.get("base") not in (None, ""):
                    base_num = float(it.get("base"))
            except Exception:
                base_num = 0.0
            items.append(item(con, r=r, n=n, d=d, base_num=base_num, unidad=it.get("unidad", "")))
    except Exception:
        # Si algo falla, no frenamos la liquidación final.
        pass

    # Totales antes de descuentos
    rem_total = round2(sum(x.get('r', 0.0) for x in items))
    nr_total = round2(sum(x.get('n', 0.0) for x in items))
    ind_total = round2(sum(x.get('i', 0.0) for x in items))

    # -----------------
    # Deducciones (misma lógica que mensual)
    # -----------------
    rem_aportes = rem_total
    cap_mes_final = _tope_legal(mes_baja, min(30, dm_prorr))
    cap_sac_final = _tope_legal(mes_baja, min(180, dias_sem), 360)
    rem_personal_final = round2(_base_topada(round2(rem_aportes - sac_prop_r), cap_mes_final) + _base_topada(sac_prop_r, cap_sac_final))

    os_hours = (_extract_hs_from_categoria(categoria) if norm_rama(rama) in ("CALL CENTER", "CALLCENTER", "CALL") else None) or float(jornada or 48)
    os_base = rem_aportes  # base mostrada para Obra Social
    os_sac_final = 0.0
    os_personal_final = 0.0

    jub = 0.0
    pami = 0.0
    os_aporte = 0.0
    osecac_100 = 0.0
    sind = 0.0
    sind_fijo_monto = 0.0

    # Aportes obligatorios (no dependen de afiliación):
    # - FAECYS 0,5%
    # - Sindicato 2%
    # Base = REM aportable + NR aportable (excluye viáticos NR sin aportes).
    viaticos_nr = 0.0
    extraordinaria_exenta_nr = 0.0
    for x in items:
        con = str(x.get("concepto", "")).lower()
        if ("viat" in con) or ("viát" in con):
            try:
                viaticos_nr += float(x.get("n", 0.0) or 0.0)
            except Exception:
                pass
        if _es_suma_unica(con):
            try:
                extraordinaria_exenta_nr += float(x.get("n", 0.0) or 0.0)
            except Exception:
                pass
    viaticos_nr = round2(viaticos_nr)
    extraordinaria_exenta_nr = round2(extraordinaria_exenta_nr)
    nr_aportable = max(
        0.0,
        round2(nr_total - viaticos_nr - extraordinaria_exenta_nr),
    )
    base_fs = round2(rem_aportes + nr_aportable)
    faecys = round2(base_fs * 0.005) if (base_fs and not bool(fuera_convenio)) else 0.0
    sind_solid = round2(base_fs * 0.02) if (base_fs and not bool(fuera_convenio)) else 0.0
    seguro_vida_cct_prima_monto = 0.0 if bool(fuera_convenio) else round2(_positive_float(seguro_vida_cct_prima))
    seguro_vida_cct_trabajador = round2(seguro_vida_cct_prima_monto / 3.0) if seguro_vida_cct_prima_monto else 0.0

    if bool(jubilado):
        # Jubilado: según criterio del sistema vigente
        jub = round2(rem_personal_final * 0.11)
        if bool(afiliado):
            if float(sind_pct or 0) > 0:
                sind = round2(base_fs * (float(sind_pct) / 100.0))
            if float(sind_fijo or 0) > 0:
                sind_fijo_monto = round2(float(sind_fijo))
    else:
        jub = round2(rem_personal_final * 0.11)
        pami = round2(rem_personal_final * 0.03)

        os_base = base_fs if bool(osecac) else round2(rem_aportes)
        os_sac_final = round2(sac_prop_r + sac_prop_n) if bool(osecac) else sac_prop_r
        os_hours = (_extract_hs_from_categoria(categoria) if norm_rama(rama) in ("CALL CENTER", "CALLCENTER", "CALL") else None) or float(jornada or 48)
        if 0 < os_hours < 48 and not _os_48_simulation:
            full_params = dict(os_original_params)
            full_params.update(jornada=48, _os_48_simulation=True)
            if norm_rama(rama) in ("CALL CENTER", "CALLCENTER", "CALL"):
                full_category = re.sub(r"\b\d+\s*hs\b", "48hs", categoria, flags=re.I)
                if get_payload(rama=rama, mes=mes_baja, agrup=agrup, categoria=full_category).get("ok"):
                    full_params["categoria"] = full_category
            for historical in ("mejor_rem", "mejor_nr", "mejor_total", "sac_devengado_rem", "sac_devengado_nr"):
                if float(full_params[historical]) >= 0:
                    full_params[historical] = round2(float(full_params[historical]) * 48.0 / os_hours)
            if bool(fuera_convenio) and float(basico_manual or 0) > 0:
                full_params["basico_manual"] = float(basico_manual) * 48.0 / os_hours
            os_full_final = calcular_final_payload(**full_params)
            os_base = _obra_social_base(os_full_final)
            os_sac_final = float(os_full_final.get("base_os_sac_patronal", os_sac_final))
        os_personal_final = round2(_base_topada(round2(os_base - os_sac_final), cap_mes_final) + _base_topada(os_sac_final, cap_sac_final))
        os_aporte = round2(os_personal_final * 0.03)
        osecac_100 = 100.0 if (bool(osecac) and not bool(fuera_convenio) and aplica_osecac_fijo(rama, mes_baja)) else 0.0

        if bool(afiliado):
            if float(sind_pct or 0) > 0:
                sind = round2(base_fs * (float(sind_pct) / 100.0))
            if float(sind_fijo or 0) > 0:
                sind_fijo_monto = round2(float(sind_fijo))

    # Total de deducciones (para neto): debe contemplar todos los conceptos
    # que efectivamente se agregan a la columna de Deducciones.
    if bool(jubilado):
        ded_pre = round2(jub + faecys + sind_solid + sind + sind_fijo_monto + seguro_vida_cct_trabajador)
    else:
        ded_pre = round2(jub + pami + os_aporte + osecac_100 + faecys + sind_solid + sind + sind_fijo_monto + seguro_vida_cct_trabajador)

    neto_pre = round2((rem_total + nr_total + ind_total) - ded_pre)

    emb_in = 0.0
    try:
        emb_in = float(embargo or 0.0)
    except Exception:
        emb_in = 0.0
    emb_in = max(0.0, emb_in)
    embargo_monto = round2(min(emb_in, max(0.0, neto_pre))) if emb_in else 0.0

    ded_total = round2(ded_pre + embargo_monto)
    neto = round2(neto_pre - embargo_monto)

    # Agregar filas de descuentos al final
    if bool(jubilado):
        if jub:
            items.append(item("Jubilación 11% (Jubilado)", d=jub, base_num=rem_personal_final))
        if faecys:
            items.append(item("FAECYS 0,5%", d=faecys, base_num=base_fs))
        if sind_solid:
            items.append(item("Sindicato 2% Art 100", d=sind_solid, base_num=base_fs))
        if sind:
            items.append(item(f"Sindicato Afiliación {_fmt_pct(sind_pct)}%", d=sind, base_num=base_fs))
        if sind_fijo_monto:
            items.append(item("Sindicato Afiliación", d=sind_fijo_monto))
    else:
        if jub:
            items.append(item("Jubilación 11%", d=jub, base_num=rem_personal_final))
        if pami:
            items.append(item("Ley 19.032 (PAMI) 3%", d=pami, base_num=rem_personal_final))
        items.append(item("Obra Social 3%", d=os_aporte, base_num=os_personal_final))
        if osecac_100:
            items.append(item("OSECAC $100", d=osecac_100))

        # Obligatorios (no dependen de afiliación)
        if faecys:
            items.append(item("FAECYS 0,5%", d=faecys, base_num=base_fs))
        if sind_solid:
            items.append(item("Sindicato 2% Art 100", d=sind_solid, base_num=base_fs))

        if sind:
            items.append(item(f"Sindicato Afiliación {_fmt_pct(sind_pct)}%", d=sind, base_num=base_fs))
        if sind_fijo_monto:
            items.append(item("Sindicato Afiliación", d=sind_fijo_monto))

    if seguro_vida_cct_trabajador:
        items.append(item("Seguro vida art. 97 CCT 130/75 (1/3)", d=seguro_vida_cct_trabajador, base_num=seguro_vida_cct_prima_monto, unidad="1/3"))

    if embargo_monto:
        items.append(item("Embargo (desc.)", d=embargo_monto, base_num=neto_pre))

    # Recalcular totales para que incluyan filas de descuentos en el cuerpo
    rem_total = round2(sum(x.get('r', 0.0) for x in items))
    nr_total = round2(sum(x.get('n', 0.0) for x in items))
    ind_total = round2(sum(x.get('i', 0.0) for x in items))
    bruto_trabajador_total = round2(rem_total + nr_total + ind_total)
    contribuciones_empleador = _calcular_contribuciones_empleador(
        rama=rama,
        agrup=agrup,
        mes=mes_baja,
        regimen_contribuciones=regimen_contribuciones,
        art_pct=art_pct,
        art_fijo=art_fijo,
        seguro_vida_cct_prima=seguro_vida_cct_prima,
        osecac=osecac,
        jubilado=jubilado,
        rem_aportes=rem_aportes,
        os_base=os_base,
        base_fs=base_fs,
        bruto_trabajador=bruto_trabajador_total,
        incatur_base_remuneraciones=round2(rem_total + nr_total),
        basico_ref_fallback=bas_full_r,
        fuera_convenio=fuera_convenio,
    )

    return {
        "ok": True,
        "obra_social_jornada_base": max(48.0, os_hours),
        "base_os_patronal": os_base,
        "base_os_sac_patronal": os_sac_final,
        "rama": _norm(rama),
        "agrup": _norm(agrup),
        "categoria": _norm(categoria),
        "tipo": tipo,
        "fecha_ingreso": fecha_ingreso,
        "fecha_egreso": fecha_egreso,
        "anios_antig": anios_antig,
        "anios_245": anios_245,
        # Días calendario trabajados dentro del mes de egreso
        "dias_mes": dm_real,
        # Días usados para prorrateo (sobre divisor 30). Si es mes completo, vale 30.
        "dias_prorr": dm_prorr,
        "mes_completo": bool(mes_completo),
        "dias_semestre": dias_sem,
        "base_sac_proporcional": {
            "origen": "liquidaciones_guardadas" if sac_historico else "estimacion_base_actual",
            "remunerativa_devengada": round2(max(0.0, float(sac_devengado_rem or 0.0))) if sac_historico else 0.0,
            "no_remunerativa_devengada": round2(max(0.0, float(sac_devengado_nr or 0.0))) if sac_historico else 0.0,
            "divisor": 12 if sac_historico else 0,
        },
        "vac_anuales": vac_an,
        "vac_dias_computables": dias_vac_computables,
        "vac_no_gozadas_dias": vac_no_goz,
        "vac_sugeridas": vac_sugeridas,
        "tope_indemnizatorio": {
            **tope_indemnizatorio,
            "base_original": float(round2(base_total)),
            "base_aplicada": float(round2(base_art245)),
            "aplicado": bool(tope_aplicado),
        },
        "items": items,
        "totales": {
            "rem": rem_total,
            "nr": nr_total,
            "ind": ind_total,
            "ded": ded_total,
            "neto": neto,
            "contribuciones_empleador": float(contribuciones_empleador.get("total") or 0.0),
            "costo_laboral_total": float(contribuciones_empleador.get("costo_laboral_total") or 0.0),
        },
        "contribuciones_empleador": contribuciones_empleador,
    }


def _nr_labels(rama: str, mes: Any = "") -> dict:
    """Override final de etiquetas NR para usar nombres actualizados por rama/mes."""
    r = _norm(rama).upper()
    mes_k = _mes_to_key(mes)
    if "2026-04" <= mes_k <= "2026-06" and norm_rama(r) == "CALL CENTER":
        return {
            "no_rem": "Aum. NR Suma Fija Acu. Abr 26",
            "suma_fija": "Recomp. NR Acu. Abr 26",
        }
    if mes_k >= "2026-07" and r in (
        "CALL CENTER",
        "CALLCENTER",
        "CALL",
        "CENTRO DE LLAMADAS",
        "CENTRO DE LLAMADA",
    ):
        return {
            "no_rem": "Aum. NR Suma Fija Acu. Jul 26",
            "suma_fija": "Recomp. NR Acu. Jul 26",
        }
    if mes_k >= "2026-05" and r == "TURISMO":
        return {
            "no_rem": "Incr. NR. Acu. May 26",
            "suma_fija": "Recomp. Acu. May 26",
        }
    if mes_k >= "2026-04" and r in (
        "GENERAL",
        "FUNEBRES",
        "FÚNEBRES",
        "AGUA POTABLE",
        "CEREALES",
        "CALL CENTER",
        "CALLCENTER",
        "CALL",
        "CENTRO DE LLAMADAS",
        "CENTRO DE LLAMADA",
    ):
        return {
            "no_rem": "Incr. NR. Acu. Abr 26",
            "suma_fija": "Recomp. Acu. Abr 26",
        }
    if r in ("TURISMO", "CEREALES"):
        return {
            "no_rem": "Recomp. NR. Acu. 26",
            "suma_fija": "Incr. NR. Acu. Ene 26",
        }
    return {
        "no_rem": "Incr. NR. Acu. Dic 25",
        "suma_fija": "Recomp. NR. Acu. 25",
    }

