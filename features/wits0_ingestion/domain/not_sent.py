"""Resumen de lo que llegó y no se envió a un destino (para el operador y la auditoría)."""


def not_sent(snapshot: dict) -> int:
    """Filas no enviadas: repaso (índice que no avanza) y tramas sin índice. Los valores fuera de rango
    sí se envían (como nulo), así que no cuentan aquí. Con log de repaso, esas filas van ahí: solo
    cuenta lo que el log de repaso tampoco aceptó."""
    if snapshot.get("review_log"):
        return int(snapshot.get("review_out_of_order") or 0)
    return int(snapshot.get("out_of_order") or 0) + int(snapshot.get("without_index") or 0)


def review_count(snapshot: dict) -> int:
    """Filas que el log de profundidad no aceptó y se mandaron (o se mandarán) al log de repaso."""
    if not snapshot.get("review_log"):
        return 0
    return int(snapshot.get("out_of_order") or 0) + int(snapshot.get("without_index") or 0)


def not_sent_text(snapshot: dict) -> str:
    parts = []
    if snapshot.get("review_log"):
        n = review_count(snapshot)
        if n:
            parts.append(f"{n} al log de repaso {snapshot['review_log']} (repaso o sin profundidad)")
        if snapshot.get("review_out_of_order"):
            parts.append(f"{snapshot['review_out_of_order']} sin enviar (hora repetida en el log de repaso)")
    elif snapshot.get("out_of_order"):
        parts.append(f"{snapshot['out_of_order']} por repaso (índice menor o igual al ya enviado)")
    if snapshot.get("without_index") and not snapshot.get("review_log"):
        parts.append(f"{snapshot['without_index']} sin índice (trama sin profundidad u hora válida)")
    if snapshot.get("out_of_range"):
        n = snapshot["out_of_range"]
        parts.append(f"{n} {'valor fuera de rango enviado' if n == 1 else 'valores fuera de rango enviados'} como nulo")
    return "; ".join(parts)
