"""Minimal JSON Schema validator for the v1 contract subset.

No third-party dependency: the contract must be verifiable inside the packaged
Python runtime, which ships only the standard library.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

SCHEMA_PATH = Path(__file__).with_name("agent.schema.json")


def load_schema(path: Optional[Path] = None) -> Dict[str, Any]:
    with open(path or SCHEMA_PATH, "r", encoding="utf-8") as handle:
        return json.load(handle)


class ValidationError(ValueError):
    pass


def _resolve(ref: str, root: Dict[str, Any]) -> Dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValidationError(f"unsupported $ref {ref}")
    node: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[part]
    return node


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise ValidationError(f"unknown type {expected}")


def _check(value: Any, schema: Dict[str, Any], root: Dict[str, Any], path: str, errors: List[str]) -> None:
    if schema is True:
        return
    if schema is False:
        errors.append(f"{path}: schema forbids any value")
        return
    if "$ref" in schema:
        _check(value, _resolve(schema["$ref"], root), root, path, errors)
        return
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in enum")
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, t) for t in types):
            errors.append(f"{path}: expected type {types}, got {type(value).__name__}")
            return
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: does not match {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum {schema['maximum']}")
    if isinstance(value, list):
        if schema.get("uniqueItems"):
            seen = [json.dumps(item, sort_keys=True, ensure_ascii=False) for item in value]
            if len(seen) != len(set(seen)):
                errors.append(f"{path}: items are not unique")
        item_schema = schema.get("items")
        if item_schema:
            for index, item in enumerate(value):
                _check(item, item_schema, root, f"{path}[{index}]", errors)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required {key!r}")
        props = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                _check(item, props[key], root, f"{path}.{key}", errors)
            elif additional is False:
                errors.append(f"{path}: unexpected property {key!r}")
            elif isinstance(additional, dict):
                _check(item, additional, root, f"{path}.{key}", errors)
        names = schema.get("propertyNames")
        if names:
            for key in value:
                _check(key, names, root, f"{path}.<key {key}>", errors)
    if "not" in schema and not _errors(value, schema["not"], root, path):
        errors.append(f"{path}: matches forbidden schema")
    if "allOf" in schema:
        for sub in schema["allOf"]:
            _check(value, sub, root, path, errors)
    if "anyOf" in schema:
        if not any(not _errors(value, sub, root, path) for sub in schema["anyOf"]):
            errors.append(f"{path}: does not match anyOf")
    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if not _errors(value, sub, root, path))
        if matches != 1:
            errors.append(f"{path}: matched {matches} of oneOf branches")
    if "if" in schema:
        branch = schema.get("then") if not _errors(value, schema["if"], root, path) else schema.get("else")
        if branch:
            _check(value, branch, root, path, errors)


def _errors(value: Any, schema: Dict[str, Any], root: Dict[str, Any], path: str) -> List[str]:
    out: List[str] = []
    _check(value, schema, root, path, out)
    return out


def validate(instance: Any, schema: Optional[Dict[str, Any]] = None, *, path: str = "$") -> List[str]:
    root = schema or load_schema()
    return _errors(instance, root, root, path)


def validate_named(name: str, instance: Any) -> List[str]:
    root = load_schema()
    return _errors(instance, root["$defs"][name], root, "$")


def require_named(name: str, instance: Any) -> None:
    problems = validate_named(name, instance)
    if problems:
        raise ValidationError(f"{name} invalid: " + "; ".join(problems[:5]))
