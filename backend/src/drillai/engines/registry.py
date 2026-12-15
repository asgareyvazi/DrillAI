"""Engine registry and discovery.

Engines self-register through a decorator, so adding a new calculation is an additive
change in its own domain-pack module — no core file has to change. The registry is the
single lookup used by the API (``/engines``), workflow nodes, agent tools and optimizers.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from typing import Any

from pydantic import BaseModel, ValidationError

from drillai.core.errors import EngineConvergenceError, EngineInputInvalid, EngineNotFound
from drillai.engines.contract import Engine, EngineResult, EngineSpec, FunctionEngine


def _has_nonfinite_float(value: Any) -> bool:
    """Inspect nested typed models and JSON-like containers without echoing input values."""
    pending = [value]
    seen: set[int] = set()
    while pending:
        item = pending.pop()
        if isinstance(item, float):
            if not math.isfinite(item):
                return True
        elif isinstance(item, (BaseModel, dict, list, tuple, set, frozenset)):
            identity = id(item)
            if identity in seen:
                continue
            seen.add(identity)
            if isinstance(item, BaseModel):
                pending.extend(item.__dict__.values())
                if item.__pydantic_extra__:
                    pending.extend(item.__pydantic_extra__.values())
            elif isinstance(item, dict):
                pending.extend(item.values())
            else:
                pending.extend(item)
    return False


class EngineRegistry:
    def __init__(self) -> None:
        self._engines: dict[str, Engine] = {}
        self._aliases: dict[str, str] = {}

    # ------------------------------------------------------------------ registration
    def register(self, engine: Engine, *, aliases: Iterable[str] = ()) -> Engine:
        key = engine.spec.key
        # Validate the entire namespace before mutating it: an alias must never silently
        # redirect another engine's canonical key or an existing alias to a different calculation.
        if key in self._engines or key in self._aliases:
            raise ValueError(f"engine already registered: {key}")
        pending_aliases = tuple(aliases)
        seen = {key}
        for alias in pending_aliases:
            if alias in seen or alias in self._engines or alias in self._aliases:
                raise ValueError(f"engine alias already registered: {alias}")
            seen.add(alias)
        self._engines[key] = engine
        for alias in pending_aliases:
            self._aliases[alias] = key
        return engine

    def register_function(
        self,
        spec: EngineSpec,
        fn,
        *,
        aliases: Iterable[str] = (),
    ) -> Engine:
        return self.register(FunctionEngine(spec, fn), aliases=aliases)

    # ------------------------------------------------------------------ lookup
    def get(self, key: str) -> Engine:
        resolved = self._aliases.get(key, key)
        try:
            return self._engines[resolved]
        except KeyError as exc:
            raise EngineNotFound(
                f"engine {key!r} is not registered", details={"available": sorted(self._engines)[:20]}
            ) from exc

    def has(self, key: str) -> bool:
        return self._aliases.get(key, key) in self._engines

    def keys(self) -> list[str]:
        return sorted(self._engines)

    def all(self) -> list[Engine]:
        return [self._engines[key] for key in self.keys()]

    def by_category(self, category: str) -> list[Engine]:
        return [engine for engine in self.all() if engine.spec.category == category]

    def by_domain_pack(self, domain_pack: str) -> list[Engine]:
        return [engine for engine in self.all() if engine.spec.domain_pack == domain_pack]

    def by_produced_port(self, port: str) -> list[Engine]:
        return [engine for engine in self.all() if port in engine.spec.produces]

    def describe_all(self) -> list[dict[str, Any]]:
        return [engine.spec.describe() for engine in self.all()]

    def summary(self) -> list[dict[str, Any]]:
        return [
            {
                "key": engine.spec.key,
                "name": engine.spec.name,
                "version": engine.spec.version,
                "category": engine.spec.category,
                "domain_pack": engine.spec.domain_pack,
                "summary": engine.spec.summary,
                "consumes": list(engine.spec.consumes),
                "produces": list(engine.spec.produces),
                "action_level": engine.spec.action_level,
                "validation_status": engine.spec.validation_status,
                "tags": list(engine.spec.tags),
            }
            for engine in self.all()
        ]

    def __iter__(self) -> Iterator[Engine]:
        return iter(self.all())

    def __len__(self) -> int:
        return len(self._engines)

    # ------------------------------------------------------------------ execution
    def execute(self, key: str, inputs: BaseModel | dict[str, Any]) -> tuple[EngineSpec, EngineResult]:
        engine = self.get(key)
        # Check before validation as well as after coercion. Pydantic error details may otherwise
        # contain a non-finite raw input, which is itself not safe to serialize in a JSON response.
        if _has_nonfinite_float(inputs):
            raise EngineInputInvalid(f"non-finite numeric inputs for engine {key!r}", details={"engine": key})
        if isinstance(inputs, BaseModel):
            payload = inputs
        else:
            try:
                payload = engine.spec.inputs_model.model_validate(inputs)
            except ValidationError as exc:
                raise EngineInputInvalid(
                    f"invalid inputs for engine {key!r}",
                    # Pydantic custom-validator ctx can contain an exception object, and input can
                    # contain non-JSON data. Preserve actionable type/location/message, not raw input.
                    details={"engine": key, "errors": exc.errors(include_url=False, include_context=False, include_input=False)},
                ) from exc
        if _has_nonfinite_float(payload):
            raise EngineInputInvalid(f"non-finite numeric inputs for engine {key!r}", details={"engine": key})
        result = engine.run(payload)
        # Finite inputs can still overflow inside a model. Refuse to publish or persist an invalid
        # result envelope rather than sanitizing it into a misleading numeric answer.
        if _has_nonfinite_float(result):
            raise EngineConvergenceError(f"engine {key!r} produced a non-finite result", details={"engine": key})
        return engine.spec, result


#: Process-wide registry. Domain-pack modules register into it at import time.
ENGINE_REGISTRY = EngineRegistry()


def register_engine(engine: Engine, *, aliases: Iterable[str] = ()) -> Engine:
    return ENGINE_REGISTRY.register(engine, aliases=aliases)


#: Domain-pack modules that register the shipped engines. Adding an engine is a new module
#: plus one line here (or a plugin entry point) — no core file changes.
ENGINE_MODULES = (
    "trajectory",
    "proximity",
    "fluids",
    "multi_annulus",
    "circulation_path",
    "power_law",
    "mechanics",
    "wellcontrol",
    "tubulars",
    "integrity",
    "schematic",
    "offsets",
    "readiness",
    "twin",
    "optimization",
)


def load_default_engines() -> EngineRegistry:
    """Import the shipped domain-pack modules so their engines register (idempotent).

    Import failures are *not* swallowed: a broken engine module must fail loudly at startup
    rather than silently disappear from the registry.
    """
    import importlib

    for module_name in ENGINE_MODULES:
        importlib.import_module(f"drillai.engines.{module_name}")
    return ENGINE_REGISTRY
