"""Finding the entity id a capability call was about.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery").

The id is named explicitly in ``@requires`` rather than guessed, because it is
what an event's header says the call concerned — and a header reaches every
subscriber entitled to the capability, so a wrong guess puts the wrong thing in
front of them. Two sources:

* ``entity="employee_id"`` — an argument, for calls on an existing record.
* ``entity_from_result="id"`` — a field of the return value, for calls that
  *create* one: a transfer's meaningful reference is the transfer it made, which
  exists only once the call returns.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any

EntityReader = Callable[[tuple[Any, ...], dict[str, Any], Any], "str | None"]


def _none(args: tuple[Any, ...], kwargs: dict[str, Any], result: Any) -> str | None:
    return None


def reader(
    func: Callable[..., Any], *, entity: str | None, entity_from_result: str | None,
    principal_param: str,
) -> EntityReader:
    """How to read the entity id for calls of ``func``. Checked at decoration."""
    if entity is not None and entity_from_result is not None:
        raise TypeError(
            f"{func.__qualname__}: declare entity= or entity_from_result=, not both — "
            "an event references one entity"
        )
    if entity is not None:
        return _from_argument(func, entity, principal_param)
    if entity_from_result is not None:
        return _from_result(entity_from_result)
    return _none


def _from_argument(func: Callable[..., Any], entity: str, principal_param: str) -> EntityReader:
    signature = inspect.signature(func)
    if entity == principal_param or entity not in signature.parameters:
        raise TypeError(
            f"{func.__qualname__}: entity={entity!r} must name one of its "
            "parameters other than the principal"
        )

    def read(args: tuple[Any, ...], kwargs: dict[str, Any], result: Any) -> str | None:
        try:
            value = signature.bind_partial(*args, **kwargs).arguments.get(entity)
        except TypeError:
            return None  # the call itself will fail, and say why
        return None if value is None else str(value)

    return read


def _from_result(field: str) -> EntityReader:
    def read(args: tuple[Any, ...], kwargs: dict[str, Any], result: Any) -> str | None:
        value = result.get(field) if isinstance(result, Mapping) else getattr(result, field, None)
        return None if value is None else str(value)

    return read
