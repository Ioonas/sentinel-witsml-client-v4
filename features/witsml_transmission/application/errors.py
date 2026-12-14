class WmlsError(RuntimeError):
    """Operación WMLS rechazada por el DataStore (código negativo)."""

    def __init__(self, operation: str, code: int, supp_msg: str = "") -> None:
        super().__init__(f"{operation} falló con código {code}: {supp_msg}")
        self.operation = operation
        self.code = code
        self.supp_msg = supp_msg


class ParentMissingError(ValueError):
    """Se intentó crear un objeto cuyo padre no existe en el DataStore."""


class HasDependentsError(ValueError):
    """Se intentó borrar un objeto que aún tiene dependientes (borrado de abajo hacia arriba)."""
