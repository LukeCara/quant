from __future__ import annotations

from typing import Type

from .base import Strategy

_REGISTRY: dict[str, Type[Strategy]] = {}


def register(name: str):
    def deco(cls: Type[Strategy]) -> Type[Strategy]:
        cls.name = name
        _REGISTRY[name] = cls
        return cls

    return deco


def get_strategy(name: str) -> Type[Strategy]:
    if name not in _REGISTRY:
        raise KeyError(
            f"unknown strategy: {name}. Available: {sorted(_REGISTRY.keys())}"
        )
    return _REGISTRY[name]
