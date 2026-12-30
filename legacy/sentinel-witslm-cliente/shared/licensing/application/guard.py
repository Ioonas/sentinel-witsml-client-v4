"""
shared/licensing/application/guard.py
Interceptor de ejecución en la capa de aplicación para módulos protegidos.
"""
from functools import wraps
from typing import Any, Callable, Union

from shared.licensing.domain.models import LicenseAccessDeniedError, SystemModule


def require_module(module_name: Union[str, SystemModule]):
    """
    Decorador que verifica que el servicio de licencias tenga activo el módulo solicitado.
    El módulo 'core' siempre es accesible sin bloqueos.

    Si el caso de uso no tiene un license_service inyectado, el decorador mantiene
    compatibilidad con pruebas y usos standalone (fail-open). El composition root
    de producción siempre inyecta LicenseService.
    """
    module_value = (
        module_name.value
        if isinstance(module_name, SystemModule)
        else str(module_name).strip().lower()
    )

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def wrapper(self, *args, **kwargs) -> Any:
            if module_value == SystemModule.CORE.value:
                return func(self, *args, **kwargs)

            lic_svc = getattr(self, "license_service", None)
            if lic_svc is not None:
                if hasattr(lic_svc, "require_module"):
                    lic_svc.require_module(
                        module_value,
                        message=(
                            f"La operación requiere el módulo '{module_value}' "
                            "activo en su licencia."
                        ),
                    )
                elif not lic_svc.is_module_active(module_value):
                    raise LicenseAccessDeniedError(
                        module_name=module_value,
                        message=(
                            f"La operación requiere el módulo '{module_value}' "
                            "activo en su licencia."
                        ),
                    )
            return func(self, *args, **kwargs)

        return wrapper

    return decorator
