"""Deprecation helpers shared across cartograpy.

Policy (see CONTRIBUTING.md): a renamed or removed public name keeps working
with a DeprecationWarning for at least one minor release before removal.
"""

import functools
import warnings
from typing import Any, Callable, TypeVar

F = TypeVar("F", bound=Callable[..., Any])


def renamed_kwargs(**renames: str) -> Callable[[F], F]:
    """Decorator accepting old keyword names as deprecated aliases.

    ``@renamed_kwargs(edge_color="edgecolor")`` lets callers keep passing
    ``edge_color=...``: the value is forwarded as ``edgecolor`` and a
    DeprecationWarning is emitted. Passing both names raises TypeError.
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            for old, new in renames.items():
                if old not in kwargs:
                    continue
                if new in kwargs:
                    raise TypeError(
                        f"{func.__qualname__}() a reçu à la fois '{old}' (déprécié) et '{new}' : "
                        f"n'utiliser que '{new}'."
                    )
                warnings.warn(
                    f"{func.__qualname__}() : l'argument '{old}' est déprécié, utiliser '{new}' "
                    f"(convention Matplotlib).",
                    DeprecationWarning,
                    stacklevel=2,
                )
                kwargs[new] = kwargs.pop(old)
            return func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
