"""Explicit errors for remote data services (unreachable, HTTP error, rate limit)."""

from __future__ import annotations

from typing import Any, Optional

import requests

CACHE_HINT = (
    "Les réponses réussies sont mises en cache sur le disque (requests-cache, dossier de cache "
    "utilisateur 'cartograpy') : une requête déjà réussie reste disponible hors ligne tant que le "
    "cache n'est pas expiré. Gardez le cache actif (pas de disable_cache()) et allongez-le au besoin "
    "avec set_cache_expire_time(secondes)."
)


class ServiceError(RuntimeError):
    """A remote data service is unreachable or answered with an HTTP error."""

    def __init__(self, message: str, service: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.service = service
        self.status_code = status_code


def _advice(status: int) -> str:
    if status == 429:
        return "Limite de requêtes atteinte : patientez quelques minutes avant de relancer."
    if status >= 500:
        return "Le service est indisponible ou en erreur côté serveur : réessayez plus tard."
    return "Vérifiez les paramètres de la requête."


def check_response(resp: Any, service: str, cached: bool = False) -> Any:
    """Returns ``resp`` if successful, otherwise raises a ServiceError saying what to do."""
    status = resp.status_code
    if status < 400:
        return resp
    msg = (f"{service} a répondu HTTP {status} ({getattr(resp, 'reason', '')}) pour "
           f"{getattr(resp, 'url', '?')}. {_advice(status)}")
    if cached:
        msg += " " + CACHE_HINT
    raise ServiceError(msg, service, status)


def get(session: Any, url: str, service: str, cached: bool = False, **kwargs: Any) -> Any:
    """``session.get`` turning network failures into a ServiceError (HTTP status NOT checked)."""
    try:
        return session.get(url, **kwargs)
    except requests.RequestException as e:
        msg = f"{service} est injoignable ({type(e).__name__}) pour {url} : vérifiez la connexion internet."
        if cached:
            msg += " " + CACHE_HINT
        raise ServiceError(msg, service) from e
