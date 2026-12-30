"""
Diagnóstico de errores del servidor y correcciones preparadas. Dominio puro.

diagnose() explica en español qué pasó, señala en el XML la causa y propone
correcciones; apply_fix() devuelve el XML corregido para que el operador lo revise
y decida reenviarlo. diagnose_rows()/fix_rows() hacen lo mismo sobre filas de la
cola en disco. Nada aquí envía nada.
"""
import difflib
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

from lxml import etree

from features.channel_mapping.domain.conversion import can_convert, relation
from features.channel_mapping.domain.unit_check import unit_mismatches
from features.error_fixes.domain.codes import TEXTS
from features.witsml_transmission.domain import units

Rows = List[List[str]]


@dataclass(frozen=True)
class ErrorContext:
    operation: str          # AddToStore | UpdateInStore | DeleteFromStore
    object_type: str        # well, wellbore, log, trajectory, mudLog…
    code: int
    message: str = ""
    xml_in: str = ""
    options_in: str = ""
    http_status: int = 0
    error: str = ""         # error de red u otro, si no hubo respuesta


@dataclass(frozen=True)
class Fix:
    id: str
    label: str
    description: str


@dataclass
class Diagnosis:
    code: int
    title: str
    explanation: str
    findings: List[str] = field(default_factory=list)
    fixes: List[Fix] = field(default_factory=list)
    context: Optional[ErrorContext] = None


@dataclass
class FixResult:
    xml_in: str
    options_in: str
    operation: str
    summary: str
    batches: List[str] = field(default_factory=list)


# ---- utilidades de XML ---------------------------------------------------------------

def _parse(xml: str):
    try:
        return etree.fromstring(xml.encode("utf-8"), etree.XMLParser(resolve_entities=False, no_network=True))
    except (etree.XMLSyntaxError, ValueError):
        return None


def _local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _all(root, name: str):
    return [e for e in root.iter() if _local(e) == name]


def _text(root, name: str) -> str:
    found = _all(root, name)
    return (found[0].text or "").strip() if found else ""


def _serialize(root) -> str:
    return etree.tostring(root, encoding="unicode")


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# ---- filas ----------------------------------------------------------------------------

def _key(index: str):
    try:
        return (0, float(index))
    except ValueError:
        try:
            return (1, datetime.fromisoformat(index.strip().replace("Z", "+00:00")).timestamp())
        except ValueError:
            return (2, index)


def _out_of_order(rows: Rows, decreasing: bool = False) -> List[Tuple[str, str]]:
    bad = []
    for prev, cur in zip(rows, rows[1:]):
        a, b = _key(prev[0]), _key(cur[0])
        if (b >= a) if decreasing else (b <= a):
            bad.append((prev[0], cur[0]))
    return bad


def _sort_rows(rows: Rows, decreasing: bool = False) -> Tuple[Rows, str]:
    last: Dict[object, List[str]] = {}
    for r in rows:
        last[_key(r[0])] = r  # sin duplicados: gana la última fila de cada índice
    out = sorted(last.values(), key=lambda r: _key(r[0]), reverse=decreasing)
    dupes = len(rows) - len(out)
    moved = sum(1 for a, b in zip(rows, out) if a is not b)
    parts = [f"{_plural(moved, 'fila reordenada', 'filas reordenadas')}"]
    if dupes:
        parts.append(f"{_plural(dupes, 'fila duplicada quitada', 'filas duplicadas quitadas')}")
    return out, " · ".join(parts)


def _bad_rows(rows: Rows, width: int) -> List[int]:
    return [i for i, r in enumerate(rows) if len(r) != width]


# ---- unidades -------------------------------------------------------------------------

def suggest_unit(uom: str) -> Optional[str]:
    from features.channel_mapping.domain.profile_io import legacy_unit
    fixed, changed = legacy_unit(uom)
    if changed and units.is_valid(fixed):
        return fixed
    match = difflib.get_close_matches(uom, units.all_units(), n=1, cutoff=0.6)
    return match[0] if match else None


def _bad_units(root) -> Dict[str, Optional[str]]:
    found: Dict[str, Optional[str]] = {}
    seen = [u.strip() for ul in _all(root, "unitList") for u in (ul.text or "").split(",")]
    seen += [e.get("uom") for e in root.iter() if isinstance(e.tag, str) and e.get("uom")]
    seen += [(e.text or "").strip() for e in _all(root, "unit")]
    for u in seen:
        if u and not units.is_valid(u) and u not in found:
            found[u] = suggest_unit(u)
    return found


# ---- diagnóstico sobre XML ------------------------------------------------------------

def _header(ctx: ErrorContext) -> Tuple[str, str]:
    title, explanation = TEXTS.get(ctx.code, (f"Error {ctx.code}", ctx.message or "El servidor rechazó la operación."))
    return title, explanation


def _early(ctx: ErrorContext) -> Optional[Diagnosis]:
    """Respuestas que no dependen del XML: contraseña, servidor ocupado, sin respuesta."""
    if ctx.http_status in (401, 403):
        return Diagnosis(ctx.code, "Contraseña rechazada",
                         "El servidor no aceptó la cuenta o la contraseña. Escribe la contraseña correcta; después de "
                         "5 intentos fallidos seguidos la cuenta se bloquea 15 minutos.",
                         fixes=[Fix("password", "Escribir la contraseña…", "Abre el diálogo de contraseña de ese servidor.")],
                         context=ctx)
    if ctx.http_status in (429, 503):
        return Diagnosis(ctx.code, "Servidor ocupado",
                         "El servidor pidió esperar. Los envíos de las fuentes se reintentan solos; un reenvío manual "
                         "conviene hacerlo en unos minutos.", context=ctx)
    if ctx.code == 0 and ctx.error:
        return Diagnosis(0, "Sin respuesta del servidor",
                         f"No hubo respuesta ({ctx.error}). Revisa la red o el estado del servidor en Transmisión; "
                         "el XML enviado está guardado para reenviarlo cuando vuelva la conexión.", context=ctx)
    return None


def _check_order(d: Diagnosis, ctx: ErrorContext, rows: Rows, decreasing: bool) -> None:
    disorder = _out_of_order(rows, decreasing) if rows else []
    if (ctx.code == -1056 and rows) or disorder:  # también con otro código: evita un segundo rechazo
        if disorder:
            a, b = disorder[0]
            extra = "" if ctx.code == -1056 else "Además: "
            d.findings.append(f"{extra}{_plural(len(disorder), 'salto', 'saltos')} de orden; el primero: {b} viene "
                              f"después de {a}.")
        d.fixes.append(Fix("sort_rows", "Ordenar las filas", "Ordena por índice y quita los índices repetidos."))


def _check_row_width(d: Diagnosis, ctx: ErrorContext, rows: Rows, mnemonics: List[str]) -> None:
    if ctx.code == -1051 and rows and mnemonics:
        bad = _bad_rows(rows, len(mnemonics))
        if bad:
            d.findings.append(f"{_plural(len(bad), 'fila tiene', 'filas tienen')} un número de valores distinto "
                              f"de las {len(mnemonics)} curvas (índices {', '.join(rows[i][0] for i in bad[:5])}).")
            d.fixes.append(Fix("drop_bad_rows", "Quitar esas filas", "Envía solo las filas completas."))


def _check_units(d: Diagnosis, ctx: ErrorContext, root) -> None:
    bad_units = _bad_units(root)
    if bad_units:  # aunque el código sea otro: así no hay un segundo rechazo después de corregir
        extra = "" if ctx.code in (-443, -453, -452, -409, -412) else "Además: "
        for u, s in bad_units.items():
            d.findings.append(f"{extra}la unidad «{u}» no está en el diccionario WITSML"
                              + (f"; la más parecida es «{s}»." if s else "; no hay una parecida."))
        if any(bad_units.values()):
            d.fixes.append(Fix("replace_units", "Usar las unidades sugeridas",
                               "Reemplaza cada unidad desconocida por la sugerida en todo el XML."))


def _check_unitlist(d: Diagnosis, ctx: ErrorContext, root, mnemonics: List[str]) -> None:
    if ctx.code != -452:
        return
    curves = {(_text(c, "mnemonic")): _text(c, "unit") for c in _all(root, "logCurveInfo")}
    curves.update(server_units(ctx.message))  # el DataStore dice en su mensaje qué unidad espera
    listed = [u.strip() for u in _text(root, "unitList").split(",")]
    if curves and mnemonics:
        expected = [curves.get(m, u) for m, u in zip(mnemonics, listed + [""] * len(mnemonics))]
        diff = [f"{m}: {u or '—'} → {e}" for m, u, e in zip(mnemonics, listed, expected) if u != e]
        if diff:
            d.findings.append("unitList no coincide con las curvas: " + "; ".join(diff) + ".")
        d.fixes.append(Fix("rebuild_unitlist", "Rearmar unitList desde las curvas",
                           "Toma la unidad de cada curva de logCurveInfo."))
    else:
        d.findings.append("El XML no trae logCurveInfo: revisa en el perfil de mapeo que la unidad de cada canal "
                          "sea la misma que la de la curva en el log del servidor.")


def _check_intervals(d: Diagnosis, ctx: ErrorContext, root) -> None:
    if ctx.code == -1058:
        for iv in _bad_intervals(root):
            d.findings.append(f"Intervalo {iv.get('uid') or '(sin uid)'}: tope {_text(iv, 'mdTop')} mayor que la "
                              f"base {_text(iv, 'mdBottom')}.")
        if _bad_intervals(root):
            d.fixes.append(Fix("swap_top_bottom", "Invertir tope y base", "En los intervalos señalados."))


def _check_existence(d: Diagnosis, ctx: ErrorContext, root) -> None:
    if ctx.code == -405 and ctx.operation == "AddToStore":
        d.fixes.append(Fix("send_as_update", "Enviar como actualización",
                           "El objeto ya existe: se actualiza con los mismos datos."))
    if ctx.code == -433 and ctx.operation == "UpdateInStore":
        obj = next(iter(root), None)
        if obj is not None and any(_local(c) == "name" for c in obj):
            d.fixes.append(Fix("send_as_add", "Enviar como alta", "El objeto no existe: se crea con estos datos."))
        else:
            d.findings.append("El XML es un lote de datos sin cabecera: hay que crear el objeto primero (por ejemplo, "
                              "eligiendo «Log nuevo» en el destino).")


def _check_parents(d: Diagnosis, ctx: ErrorContext, root) -> None:
    if ctx.code == -481:
        obj = next(iter(root), None)
        if obj is not None:
            parents = [f"pozo {obj.get('uidWell')}"] if obj.get("uidWell") else []
            if obj.get("uidWellbore"):
                parents.append(f"wellbore {obj.get('uidWellbore')}")
            d.findings.append("El servidor no encontró " + " o ".join(parents) + ".")
            d.fixes.append(Fix("create_parents", "Crear el pozo o wellbore que falta…",
                               "Crea en el servidor el padre que falta y vuelve a enviar."))


def _check_size_and_options(d: Diagnosis, ctx: ErrorContext, rows: Rows, mnemonics: List[str]) -> None:
    if ctx.code in (-456, -1006) and rows:
        d.findings.append(f"El lote trae {_plural(len(rows), 'fila', 'filas')} de {len(mnemonics)} curvas.")
        d.fixes.append(Fix("split", "Partir en lotes más chicos", "Envía el mismo contenido en varios lotes."))
    if ctx.code in (-440, -441, -411) and ctx.options_in:
        d.findings.append(f"OptionsIn enviado: «{ctx.options_in}».")
        d.fixes.append(Fix("drop_options", "Reenviar sin OptionsIn", "Quita las opciones que el servidor no acepta."))


def _check_dependents(d: Diagnosis, ctx: ErrorContext) -> None:
    if ctx.code == -432:
        d.findings.append("Borra primero los objetos que dependen de este (por ejemplo, los logs del wellbore) desde "
                          "el panel Servidor WMLS; el servidor no borra en cascada.")


def diagnose(ctx: ErrorContext) -> Diagnosis:
    early = _early(ctx)
    if early is not None:
        return early
    title, explanation = _header(ctx)
    d = Diagnosis(ctx.code, title, explanation, context=ctx)
    root = _parse(ctx.xml_in) if ctx.xml_in else None
    if root is None:
        if ctx.xml_in:
            d.findings.append("El XML guardado no se puede leer; solo se muestra la explicación.")
        _check_dependents(d, ctx)  # un borrado no trae XML: el consejo no depende de él
        return d
    mnemonics = [m.strip() for m in _text(root, "mnemonicList").split(",") if m.strip()]
    rows = [(e.text or "").split(",") for e in _all(root, "data")]
    decreasing = _text(root, "direction") == "decreasing"

    _check_order(d, ctx, rows, decreasing)
    _check_row_width(d, ctx, rows, mnemonics)
    _check_units(d, ctx, root)
    _check_unitlist(d, ctx, root, mnemonics)
    _check_intervals(d, ctx, root)
    _check_existence(d, ctx, root)
    _check_parents(d, ctx, root)
    _check_size_and_options(d, ctx, rows, mnemonics)
    chainable = [f for f in d.fixes if f.id in _CHAINABLE]
    if len(chainable) > 1:
        d.fixes.insert(0, Fix("all", "Corregir todo", "Aplica, en orden: " + ", ".join(
            f.label.lower() for f in chainable) + "."))
    _check_dependents(d, ctx)
    return d


def _bad_intervals(root):
    out = []
    for iv in root.iter():
        if _local(iv) not in ("geologyInterval", "parameter"):
            continue
        top, bottom = _all(iv, "mdTop"), _all(iv, "mdBottom")
        if top and bottom and top[0].get("uom") == bottom[0].get("uom"):
            try:
                if float(top[0].text) > float(bottom[0].text):
                    out.append(iv)
            except (TypeError, ValueError):
                continue
    return out


_CHAINABLE = ("sort_rows", "drop_bad_rows", "replace_units", "rebuild_unitlist", "swap_top_bottom")


def _apply_direct(fix_id: str, ctx: ErrorContext, result: FixResult) -> Optional[FixResult]:
    """Correcciones que solo cambian operación u opciones, sin tocar el XML."""
    if fix_id == "send_as_update":
        return replace(result, operation="UpdateInStore", summary="Se envía como actualización.",
                       batches=[ctx.xml_in])
    if fix_id == "send_as_add":
        return replace(result, operation="AddToStore", summary="Se envía como alta.", batches=[ctx.xml_in])
    if fix_id == "drop_options":
        return replace(result, options_in="", summary=f"Se quita OptionsIn «{ctx.options_in}».", batches=[ctx.xml_in])
    return None


def _apply_split(root, data, mnemonics: List[str], result: FixResult, max_nodes: int, max_points: int) -> FixResult:
    rows = [(e.text or "").split(",") for e in data]
    parent = data[0].getparent() if data else None
    width = max(1, len(mnemonics))
    size = max(1, min(max_nodes or len(rows), (max_points or 10 ** 12) // width))
    batches = []
    for start in range(0, len(rows), size):
        for e in data:
            parent.remove(e)
        for r in rows[start:start + size]:
            e = etree.SubElement(parent, data[0].tag)
            e.text = ",".join(r)
        batches.append(_serialize(root))
        data = _all(root, "data")
    return replace(result, xml_in=batches[0], batches=batches,
                   summary=f"{_plural(len(batches), 'lote', 'lotes')} de hasta {size} filas.")


def _apply_rows(fix_id: str, root, data, mnemonics: List[str], result: FixResult) -> FixResult:
    rows = [(e.text or "").split(",") for e in data]
    parent = data[0].getparent() if data else None
    new, summary = fix_rows(fix_id, rows, mnemonics, _text(root, "direction") == "decreasing")
    for e in data:
        parent.remove(e)
    for r in new:
        e = etree.SubElement(parent, data[0].tag)
        e.text = ",".join(r)
    xml = _serialize(root)
    return replace(result, xml_in=xml, summary=summary, batches=[xml])


def _apply_replace_units(root, result: FixResult) -> FixResult:
    mapping = {u: s for u, s in _bad_units(root).items() if s}
    for ul in _all(root, "unitList"):
        ul.text = ",".join(mapping.get(u.strip(), u.strip()) for u in (ul.text or "").split(","))
    for e in root.iter():
        if isinstance(e.tag, str) and e.get("uom") in mapping:
            e.set("uom", mapping[e.get("uom")])
    for e in _all(root, "unit"):
        if (e.text or "").strip() in mapping:
            e.text = mapping[e.text.strip()]
    xml = _serialize(root)
    return replace(result, xml_in=xml, batches=[xml],
                   summary="Unidades: " + ", ".join(f"{a} → {b}" for a, b in mapping.items()) + ".")


def _apply_rebuild_unitlist(ctx: ErrorContext, root, mnemonics: List[str], result: FixResult) -> FixResult:
    curves = {_text(c, "mnemonic"): _text(c, "unit") for c in _all(root, "logCurveInfo")}
    curves.update(server_units(ctx.message))
    for ul in _all(root, "unitList"):
        old = [u.strip() for u in (ul.text or "").split(",")]
        ul.text = ",".join(curves.get(m, u) for m, u in zip(mnemonics, old + [""] * len(mnemonics)))
    xml = _serialize(root)
    return replace(result, xml_in=xml, batches=[xml], summary="unitList rearmada con las unidades de las curvas.")


def _apply_swap(root, result: FixResult) -> FixResult:
    swapped = []
    for iv in _bad_intervals(root):
        top, bottom = _all(iv, "mdTop")[0], _all(iv, "mdBottom")[0]
        top.text, bottom.text = bottom.text, top.text
        swapped.append(iv.get("uid") or "?")
    xml = _serialize(root)
    return replace(result, xml_in=xml, batches=[xml], summary=f"Tope y base invertidos en {', '.join(swapped)}.")


def apply_fix(fix_id: str, ctx: ErrorContext, *, max_nodes: int = 10000, max_points: int = 920000) -> FixResult:
    """XML corregido para que el operador lo revise; no envía nada."""
    if fix_id == "all":
        steps = [f.id for f in diagnose(ctx).fixes if f.id in _CHAINABLE]
        current, summaries = ctx, []
        for step in steps:
            r = apply_fix(step, current, max_nodes=max_nodes, max_points=max_points)
            summaries.append(r.summary)
            current = replace(current, xml_in=r.xml_in)
        return FixResult(current.xml_in, ctx.options_in, ctx.operation, " · ".join(summaries), [current.xml_in])
    root = _parse(ctx.xml_in)
    result = FixResult(ctx.xml_in, ctx.options_in, ctx.operation, "")
    direct = _apply_direct(fix_id, ctx, result)
    if direct is not None:
        return direct
    if root is None:
        raise ValueError("El XML no se puede leer.")
    data = _all(root, "data")
    mnemonics = [m.strip() for m in _text(root, "mnemonicList").split(",") if m.strip()]
    if fix_id == "split":
        return _apply_split(root, data, mnemonics, result, max_nodes, max_points)
    if fix_id in ("sort_rows", "drop_bad_rows"):
        return _apply_rows(fix_id, root, data, mnemonics, result)
    if fix_id == "replace_units":
        return _apply_replace_units(root, result)
    if fix_id == "rebuild_unitlist":
        return _apply_rebuild_unitlist(ctx, root, mnemonics, result)
    if fix_id == "swap_top_bottom":
        return _apply_swap(root, result)
    raise ValueError(f"Corrección desconocida: {fix_id}")


# ---- filas de la cola -------------------------------------------------------------------

def diagnose_rows(code: int, message: str, mnemonics: Sequence[str], rows: Rows) -> Diagnosis:
    """Diagnóstico de un lote de la cola en disco (filas, sin XML)."""
    title, explanation = TEXTS.get(code, (f"Error {code}", message or "El servidor rechazó el lote."))
    d = Diagnosis(code, title, explanation)
    if code == -1056:
        bad = _out_of_order(rows)
        if bad:
            a, b = bad[0]
            d.findings.append(f"{_plural(len(bad), 'salto', 'saltos')} de orden; el primero: {b} después de {a}.")
        d.fixes.append(Fix("sort_rows", "Ordenar las filas", "Ordena por índice y quita los índices repetidos."))
    if code == -1051 or _bad_rows(rows, len(mnemonics)):
        bad = _bad_rows(rows, len(mnemonics))
        if bad:
            d.findings.append(f"{_plural(len(bad), 'fila tiene', 'filas tienen')} un número de valores distinto de "
                              f"las {len(mnemonics)} curvas.")
            d.fixes.append(Fix("drop_bad_rows", "Quitar esas filas", "Envía solo las filas completas."))
    mismatches = unit_mismatches(message)
    if mismatches:
        d.title = "Curvas en otra unidad"
        d.explanation = ("El log del destino registra estas curvas en otra unidad que la que se envía. Si son la "
                         "misma magnitud, este destino puede enviarlas en la unidad del log: se convierten solo "
                         "para él, igual que lo que ya espera en la cola.")
        bad = []
        for mnem, sent, logu in mismatches:
            if can_convert(sent, logu):
                d.findings.append(f"{mnem} se envía en {sent} y el log la tiene en {logu} ({relation(sent, logu)}).")
            else:
                bad.append(mnem)
                d.findings.append(f"{mnem} se envía en {sent} y el log la tiene en {logu}: no son la misma magnitud; "
                                  "revisa el mnemónico o usa otro log.")
        if not bad:
            names = ", ".join(f"{m} en {logu}" for m, _, logu in mismatches)
            d.fixes.append(Fix("use_log_units", f"Enviar {names} a este destino",
                               "Guarda la unidad propia del destino y convierte la cola."))
    if "no tiene las curvas" in message:
        d.title = "Faltan curvas en el log"
        d.explanation = ("El log del servidor no tiene algunas curvas del perfil. Se pueden agregar al log y seguir "
                         "enviando.")
        d.fixes.append(Fix("add_curves", "Agregar las curvas al log", "UpdateInStore con su logCurveInfo."))
    return d


def fix_rows(fix_id: str, rows: Rows, mnemonics: Sequence[str], decreasing: bool = False) -> Tuple[Rows, str]:
    if fix_id == "sort_rows":
        return _sort_rows(rows, decreasing)
    if fix_id == "drop_bad_rows":
        bad = set(_bad_rows(rows, len(mnemonics)))
        return [r for i, r in enumerate(rows) if i not in bad], f"{_plural(len(bad), 'fila quitada', 'filas quitadas')}"
    raise ValueError(f"Corrección desconocida para filas: {fix_id}")


_UNIT_MISMATCH = re.compile(r"unidad de '([^']+)' en unitList \('([^']*)'\) no coincide con logCurveInfo "
                            r"\('([^']*)'\)")


def server_units(message: str) -> Dict[str, str]:
    """{mnemónico: unidad del log} leídos del mensaje -452 del DataStore."""
    return {m: log_unit for m, _, log_unit in _UNIT_MISMATCH.findall(message or "")}


_MISSING = re.compile(r"no tiene las curvas (.+?) del perfil")


def missing_curves(message: str) -> List[str]:
    m = _MISSING.search(message)
    return [x.strip() for x in m.group(1).split(",")] if m else []
