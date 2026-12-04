"""Aplica una cuota al recibo mensual ya calculado, sin recalcular haberes."""
from decimal import Decimal


ORIGENES = {"empresa": "Empresa", "banco": "Banco"}
MAX_CUOTA_CENTAVOS = 99_999_999_999


def aplicar_cuota_prestamo(recibo, centavos=0, origen="", corresponde=False):
    if centavos == 0:
        return recibo
    if type(centavos) is not int or not 0 < centavos <= MAX_CUOTA_CENTAVOS:
        raise ValueError("Ingresá una cuota mayor a cero, con hasta dos decimales.")
    if origen not in ORIGENES:
        raise ValueError("Elegí si el préstamo es de la empresa o de un banco.")
    if corresponde is not True:
        raise ValueError("Confirmá que la cuota corresponde como descuento en el recibo.")
    if not recibo.get("ok"):
        return recibo
    cuota = Decimal(centavos) / 100
    totales = recibo["totales"]
    neto = Decimal(str(totales["neto"]))
    if cuota > neto:
        raise ValueError("La cuota del préstamo supera el neto disponible del mes.")
    descuentos = Decimal(str(totales["ded"]))
    return {
        **recibo,
        "items": [
            *recibo["items"],
            {
                "concepto": f"Cuota de préstamo ({ORIGENES[origen]})",
                "r": 0.0, "n": 0.0, "d": float(cuota),
                "metadata": {"tipo": "cuota_prestamo"},
            },
        ],
        "totales": {**totales, "ded": float(descuentos + cuota), "neto": float(neto - cuota)},
    }
