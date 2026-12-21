"""Capability declarations — ``@requires``, and the registry it populates.

Named `capabilities` rather than `requires` so the module is not shadowed by the
function of the same name once the package re-exports it: `agent.authz.requires`
would then mean two different things depending on how it was imported.

DERIVED FROM docs/reference/AUTHORIZATION.md §4 (registry), §5 (risk classes)
and §6 (enforcement in code).

Every invocable capability carries one of these. A capability is usually a
service function, but not always: a PDF generator, an image interpreter or OS
access is equally a capability — it touches no business entity, lives in
``toolkits/`` rather than ``services/``, and still needs granting, auditing and
a risk class. One registry, one grant path, rather than a parallel mechanism for
the half of the surface that is not business logic.

``@requires`` is AOP around-advice: authorize before the call, emit after it
returns or throws. Emission happens on success and on failure alike — a denial
included, since "who tried and was refused" is exactly what an audit trail is
for — carrying the return value as the body, and only after the call has
returned, so a capability that commits its own work has committed before anyone
hears about it. The whole call runs inside one correlation scope, so nested
capabilities share an id. See ``agent/events/emission.py``.
"""

from __future__ import annotations

import functools
import inspect
import re
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar

from agent.authz import entities

RiskClass = Literal["read", "write", "irreversible", "external"]

F = TypeVar("F", bound=Callable[..., Any])


def _authorize(principal: Any, key: str) -> None:
    """Imported lazily to keep `capabilities` importable without the database
    layer — the AST scanner and the tests both use it that way."""
    from agent.authz.decisions import authorize as _real

    _real(principal, key)

# `<resource>:<action>`, both lowercase snake_case. Enforced at decoration time
# because this string is the capability's *identity* — it is what a group grants
# and what the registry keys on, so a typo is a silently unreachable permission
# rather than a cosmetic problem.
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*:[a-z][a-z0-9_]*$")

_PRINCIPAL_PARAM = "principal"


@dataclass(frozen=True)
class CapabilitySpec:
    """What a ``@requires`` declaration says about one capability.

    ``risk`` is ``None`` when undeclared, which means *most restrictive* rather
    than "no restriction": an unclassified capability is closed to agent
    principals until someone classifies it deliberately. Forgetting therefore
    surfaces as an agent that cannot do something, which shows up in testing,
    rather than as an agent that can do everything, which shows up in production.
    """

    key: str
    module: str
    function: str
    risk: RiskClass | None = None
    audit_fields: tuple[str, ...] = ()
    #: Ledger metric -> the argument whose value an agent's call adds to it, or a
    #: constant it adds every call (1, to count calls).
    ledger: Mapping[str, str | float] = field(default_factory=dict)
    #: The function's parameters after the principal — what a condition may read.
    params: tuple[str, ...] = ()
    #: Other cases an action touches: resource -> the parameter holding their id(s).
    related: Mapping[str, str] = field(default_factory=dict)
    #: The parameter holding the id of the record acted on, if declared by ``entity=``.
    entity: str | None = None
    #: False: no manager may pre-authorize it for an agent — an agent's call always
    #: asks a person (``external`` capabilities only; CRADLE-DECISIONS.md #54).
    preauthorizable: bool = True
    #: It calls a model or an outside service, so it runs with no unit of work
    #: around it and is journalled after it returns (CRADLE-DECISIONS.md #63).
    #: Every ``external`` capability is; ``outside=True`` says so for the rest.
    outside: bool = False
    #: False: a person's corrections to its proposals are one-offs — kept, never
    #: taught to the agent (a quantity, an amount; CRADLE-DECISIONS.md #96).
    learns: bool = True

    @property
    def qualified_name(self) -> str:
        return f"{self.module}.{self.function}"


# Declarations collected at import time. `register_functions.py` (Major Task 3)
# generates functions.json by AST scan rather than by importing — it must work
# without a database or a configured environment — but this registry is what the
# runtime and the tests check against.
_DECLARATIONS: dict[str, CapabilitySpec] = {}


def declarations() -> dict[str, CapabilitySpec]:
    """Every capability declared in the modules imported so far.

    A copy, so a caller cannot edit the registry by mutating what it reads.
    There is deliberately no public way to *clear* it: emptying the capability
    registry at runtime would silently un-declare every permission in the
    system. Tests that need isolation snapshot and restore ``_DECLARATIONS``
    directly — see ``tests/authz/test_capabilities.py``.
    """
    return dict(_DECLARATIONS)


def _validate_key(key: str) -> None:
    if not _KEY_RE.match(key):
        raise ValueError(
            f"capability key {key!r} must be '<resource>:<action>' in lowercase "
            "snake_case, e.g. 'employee:read' — it is the identity a group grants "
            "and the registry keys on, so it outlives renames of the function"
        )


def _validate_signature(func: Callable[..., Any]) -> None:
    """The first parameter must be the principal, by name.

    Checked at decoration time so a service function that forgot its principal
    fails at import rather than at the first request. Name rather than
    annotation: ``from __future__ import annotations`` makes annotations strings,
    and resolving them here would import-cycle through half the package.
    """
    params = list(inspect.signature(func).parameters.values())
    if not params:
        raise TypeError(
            f"{func.__qualname__} takes no arguments — every capability takes "
            f"'{_PRINCIPAL_PARAM}' first, so that omitting authorization is a "
            "TypeError at the call site rather than a silent hole"
        )
    first = params[0]
    if first.name != _PRINCIPAL_PARAM:
        raise TypeError(
            f"{func.__qualname__}'s first parameter is {first.name!r}, expected "
            f"{_PRINCIPAL_PARAM!r} — see docs/reference/AUTHORIZATION.md §6"
        )
    if first.kind not in (first.POSITIONAL_ONLY, first.POSITIONAL_OR_KEYWORD):
        raise TypeError(
            f"{func.__qualname__}'s {_PRINCIPAL_PARAM} must be positional, not "
            f"{first.kind.description}"
        )


def _register(spec: CapabilitySpec) -> None:
    existing = _DECLARATIONS.get(spec.key)
    if existing is not None and existing.qualified_name != spec.qualified_name:
        raise ValueError(
            f"capability key {spec.key!r} is declared twice: "
            f"{existing.qualified_name} and {spec.qualified_name}. The key is an "
            "identity, so two capabilities sharing one would make a grant "
            "ambiguous about what it permits"
        )
    _DECLARATIONS[spec.key] = spec


def _emit(spec: CapabilitySpec, principal: Any, entity_id: str | None,
          result: Any, error: BaseException | None) -> None:
    """Imported lazily for the same reason as ``_authorize``, and because
    ``agent.events`` imports this package's permission types — a top-level import
    here would make the two packages' initialisation order matter."""
    from agent.events.emission import Call, emit

    emit(Call(capability=spec.key, source=spec.qualified_name, principal=principal,
              entity_id=entity_id, result=result, error=error))


def _within_limits(spec: CapabilitySpec, func: Callable[..., Any], principal: Any,
                   args: tuple[Any, ...], kwargs: dict[str, Any]) -> AbstractContextManager[None]:
    """Imported lazily, like ``_authorize``: limits reach the database."""
    from agent.authz.limits import within_limits

    return within_limits(spec, func, principal, args, kwargs)


_METRIC_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _validate_ledger(func: Callable[..., Any], ledger: Mapping[str, str | float]) -> None:
    """Each metric is a plain name and each amount a real parameter or a positive
    number, so a typo fails at import rather than as a limit that never counts."""
    from agent.authz.ledger import BUILT_IN

    params = set(inspect.signature(func).parameters)
    for metric, source in ledger.items():
        if metric in BUILT_IN:
            raise ValueError(f"{func.__qualname__}: ledger metric {metric!r} is counted by "
                             "Cradle already — drop it (CRADLE-DECISIONS.md #65, #90)")
        if not _METRIC_RE.match(metric):
            raise ValueError(f"{func.__qualname__}: ledger metric {metric!r} must be "
                             "lowercase snake_case")
        if isinstance(source, bool) or (not isinstance(source, str) and not (
                isinstance(source, int | float) and source > 0)):
            raise ValueError(f"{func.__qualname__}: ledger {metric!r} adds {source!r} — "
                             "name an argument, or give a positive number")
        if isinstance(source, str) and source not in params:
            raise TypeError(f"{func.__qualname__}: ledger {metric!r} counts {source!r}, "
                            "which is not one of its parameters")


def _journalled_call(spec: CapabilitySpec, func: Callable[..., Any], journalled: bool,
                     entity_of: Any, principal: Any, args: tuple[Any, ...],
                     kwargs: dict[str, Any]) -> Any:
    """Call ``func``; if the call is journalled, in a unit of work with its journal
    entry written before the commit (EVENT-DRIVEN-WORK.md §4) — or, for an
    ``outside`` capability, with no unit around it and the entry written after."""
    if not journalled:
        return func(principal, *args, **kwargs)
    from agent.authz import journal
    from agent.authz.limits import call_arguments
    from agent.transactions import unit_of_work

    if spec.outside:
        result = func(principal, *args, **kwargs)
        with unit_of_work():
            journal.write(spec, principal, entity_of((principal, *args), kwargs, result),
                          call_arguments(func, principal, args, kwargs))
        return result
    with unit_of_work():
        result = func(principal, *args, **kwargs)
        journal.write(spec, principal, entity_of((principal, *args), kwargs, result),
                      call_arguments(func, principal, args, kwargs))
        return result


async def _journalled_await(spec: CapabilitySpec, func: Callable[..., Any], journalled: bool,
                            entity_of: Any, principal: Any, args: tuple[Any, ...],
                            kwargs: dict[str, Any]) -> Any:
    if not journalled:
        return await func(principal, *args, **kwargs)
    from agent.authz import journal
    from agent.authz.limits import call_arguments
    from agent.transactions import unit_of_work

    if spec.outside:
        result = await func(principal, *args, **kwargs)
        with unit_of_work():
            journal.write(spec, principal, entity_of((principal, *args), kwargs, result),
                          call_arguments(func, principal, args, kwargs))
        return result
    with unit_of_work():
        result = await func(principal, *args, **kwargs)
        journal.write(spec, principal, entity_of((principal, *args), kwargs, result),
                      call_arguments(func, principal, args, kwargs))
        return result


def _is_journalled(spec: CapabilitySpec, declares_entity: bool) -> bool:
    from agent.authz import journal

    return journal.journalled(spec, declares_entity)


def _validate_related(func: Callable[..., Any], related: Mapping[str, str]) -> None:
    params = set(inspect.signature(func).parameters)
    for resource, param in related.items():
        if not _METRIC_RE.match(resource):
            raise ValueError(f"{func.__qualname__}: related resource {resource!r} must be "
                             "lowercase snake_case")
        if param not in params:
            raise TypeError(f"{func.__qualname__}: related {resource!r} reads {param!r}, "
                            "which is not one of its parameters")


def _validate_preauthorizable(func: Callable[..., Any], risk: RiskClass | None,
                              preauthorizable: bool) -> None:
    if not preauthorizable and risk != "external":
        raise ValueError(f"{func.__qualname__}: preauthorizable=False applies only to "
                         "risk='external' — nothing else can be pre-authorized")


def _correlated() -> AbstractContextManager[str]:
    from agent.events.correlation import scope

    return scope()


def requires(
    key: str,
    *,
    risk: RiskClass | None = None,
    entity: str | None = None,
    entity_from_result: str | None = None,
    audit_fields: tuple[str, ...] = (),
    ledger: Mapping[str, str | float] | None = None,
    related: Mapping[str, str] | None = None,
    preauthorizable: bool = True,
    outside: bool = False,
    learns: bool = True,
) -> Callable[[F], F]:
    """Declare the capability a function provides.

    Everything past the key is declarative metadata about the capability, which
    is why it is keyword-only rather than bundled into an object:

    * ``entity`` names the parameter holding the id of the record acted on;
      ``entity_from_result`` names the field of the return value holding it, for
      calls that create a record. Omit both for lists, reports and tools. See
      ``entities.py``.
    * ``audit_fields`` are the return-value fields the audit trail may keep. The
      audit transformer keeps by allow-list, so the default keeps none.
    * ``ledger`` maps a running-total metric to the argument an agent's call adds
      to it — ``{"prepared_total": "total"}`` — or a constant it adds every call —
      ``{"messages_sent": 1}`` — which an agent's limits and budgets can read as
      ``week.prepared_total``. See ``ledger.py``.
    * ``related`` names other cases an action touches — resource to the parameter
      holding their id or ids, ``{"invoice": "invoice_ids"}`` — so the case
      journal entry appears in their histories too. See ``journal.py``.
    * ``preauthorizable=False`` (``risk="external"`` only) means no manager may
      pre-authorize it for an agent: an agent's call always waits for a person.
    * ``outside=True`` says it calls a model or an outside service — implied by
      ``risk="external"``. It then runs with no unit of work around it, is
      journalled after it returns, and must not be ``@transactional`` itself: its
      reads and writes go in short transactions around the outside call
      (CRADLE-DECISIONS.md #47, #63; ``make audit`` Task 9g).
    * ``learns=False`` says a person's corrections to an agent's proposals of it
      are one-offs — an amount, a quantity — so they are kept but never taught to
      the agent (CRADLE-DECISIONS.md #96).

    >>> @requires("employee:get", risk="read", entity="employee_id")
    ... def get_employee(principal: Principal, employee_id: str): ...
    """
    _validate_key(key)

    def decorator(func: F) -> F:
        _validate_signature(func)
        _validate_ledger(func, ledger or {})
        _validate_related(func, related or {})
        _validate_preauthorizable(func, risk, preauthorizable)
        entity_of = entities.reader(func, entity=entity, entity_from_result=entity_from_result,
                                    principal_param=_PRINCIPAL_PARAM)
        spec = CapabilitySpec(key=key, module=func.__module__, function=func.__qualname__,
                              risk=risk, audit_fields=tuple(audit_fields),
                              ledger=dict(ledger or {}),
                              params=tuple(inspect.signature(func).parameters)[1:],
                              related=dict(related or {}), entity=entity,
                              preauthorizable=preauthorizable,
                              outside=outside or risk == "external", learns=learns)
        _register(spec)
        declares_entity = entity is not None or entity_from_result is not None

        def finished(principal: Any, args: tuple[Any, ...], kwargs: dict[str, Any],
                     result: Any, error: BaseException | None) -> None:
            # A failed call has no result, so entity_from_result reads None.
            entity_id = entity_of((principal, *args), kwargs, result)
            _emit(spec, principal, entity_id, result, error)

        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(principal: Any, *args: Any, **kwargs: Any) -> Any:
                with _correlated():
                    try:
                        _authorize(principal, spec.key)
                        with _within_limits(spec, func, principal, args, kwargs):
                            result = await _journalled_await(
                                spec, func, _is_journalled(spec, declares_entity), entity_of,
                                principal, args, kwargs)
                    except Exception as exc:
                        finished(principal, args, kwargs, None, exc)
                        raise
                    finished(principal, args, kwargs, result, None)
                    return result

            wrapper: Any = async_wrapper
        else:

            @functools.wraps(func)
            def sync_wrapper(principal: Any, *args: Any, **kwargs: Any) -> Any:
                with _correlated():
                    try:
                        _authorize(principal, spec.key)
                        with _within_limits(spec, func, principal, args, kwargs):
                            result = _journalled_call(
                                spec, func, _is_journalled(spec, declares_entity), entity_of,
                                principal, args, kwargs)
                    except Exception as exc:
                        finished(principal, args, kwargs, None, exc)
                        raise
                    finished(principal, args, kwargs, result, None)
                    return result

            wrapper = sync_wrapper

        wrapper.__cradle_capability__ = spec
        return wrapper  # type: ignore[no-any-return]

    return decorator


def capability_of(func: Callable[..., Any]) -> CapabilitySpec | None:
    """The declaration on ``func``, or None if it carries none."""
    return getattr(func, "__cradle_capability__", None)
