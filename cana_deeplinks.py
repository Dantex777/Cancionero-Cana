"""Enlaces compartibles para recuperar la canción o popurrí al recargar.

Los parámetros solo contienen identificadores públicos de Notion.
Nunca se colocan tokens, contraseñas o contenido del repertorio en la URL.
"""
from uuid import UUID


ROUTE_KEYS = ("canto", "popurri")


def notion_id(value):
    """Admite ID UUID de Notion con o sin guiones y devuelve formato canónico."""
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        return None


def read_route(params):
    """Devuelve (tipo, id) para exactamente un destino válido."""
    present = [key for key in ROUTE_KEYS if key in params]
    if len(present) != 1:
        return None, None
    key = present[0]
    identifier = notion_id(params.get(key))
    return (key, identifier) if identifier else (None, None)


def set_route(params, kind=None, identifier=None):
    """Sincroniza solamente nuestros parámetros; respeta el resto de la URL."""
    valid = notion_id(identifier) if kind in ROUTE_KEYS else None
    # Borramos sólo las claves propias; no tocamos ninguna otra configuración.
    for key in ROUTE_KEYS:
        if key in params and (key != kind or params.get(key) != valid):
            del params[key]
    if valid and params.get(kind) != valid:
        params[kind] = valid
