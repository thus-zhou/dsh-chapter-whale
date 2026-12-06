"""凭据存储适配层：优先 Windows DPAPI，失败时明确降级为受 ACL 保护的明文。

职责边界：
- 只处理配置文件里的 ``api_key``；其余字段原样保留。
- 迁移顺序固定为“写受保护存储 → 读回校验 → 再移除明文”，任何一步失败都保留旧明文。
- 受保护备份只保存加密块，不复制明文密钥。
- DPAPI 不可用时返回 ``mode='plaintext-acl'``，绝不伪称迁移完成。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

STORE_NAME = "secrets.dpapi"
BACKUP_NAME = "secrets.dpapi.bak"
SCHEMA = 1
GENERATION = "secret_store_generation"
_UNAVAILABLE = "_protected_endpoints_unavailable"

Protect = Callable[[bytes], bytes]
Unprotect = Callable[[bytes], bytes]

_UNSET = object()  # 区分“未传参，按平台探测”与“显式要求无保护”


class SecretUnavailable(RuntimeError):
    """当前环境没有可用的系统凭据保护。"""


class SecretCorrupt(RuntimeError):
    """受保护存储无法解密或结构损坏。"""


class SecretGenerationMismatch(SecretCorrupt):
    """The config does not refer to either preserved credential generation."""


def _windows_codec() -> Tuple[Protect, Unprotect]:
    if os.name != "nt":
        raise SecretUnavailable("only Windows DPAPI is available")
    from .credential_codec import transform

    return (lambda raw: transform(raw, True), lambda raw: transform(raw, False))


def codec() -> Optional[Tuple[Protect, Unprotect]]:
    """返回 (protect, unprotect)；不可用时返回 None 而不是抛错。"""
    try:
        return _windows_codec()
    except Exception:
        return None


def store_path(root: Path) -> Path:
    return Path(root) / STORE_NAME


def status(root: Path, codec_pair: Optional[Tuple[Protect, Unprotect]] = _UNSET, *, config=None) -> Dict[str, Any]:
    pair = codec() if codec_pair is _UNSET else codec_pair
    exists = store_path(root).is_file()
    if (config is not None and config.get("secret_store") == "plaintext-acl") or (pair is None and not exists):
        return {"mode": "plaintext-acl", "available": False, "store": False,
                "detail": "当前系统没有可用的凭据保护；密钥保存在仅当前用户可读的配置文件中"}
    if not exists:
        return {"mode": "dpapi", "available": True, "store": False,
                "detail": "系统凭据保护可用；尚未迁移旧密钥"}
    try:
        if pair is None or (config is not None and _UNAVAILABLE in config):
            raise SecretUnavailable("原有密钥暂不可读")
        generation = config.get(GENERATION, "") if config is not None else _UNSET
        _decrypt(root, pair, generation)
    except (SecretCorrupt, SecretUnavailable):
        return {"mode": "dpapi", "available": False, "store": True, "detail": "受保护密钥暂不可读，原密文仍保留"}
    return {"mode": "dpapi", "available": True, "store": True, "detail": "密钥保存在系统凭据保护下"}


def _read_document(path: Path) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SecretCorrupt("受保护凭据文件无法解析") from error
    if not isinstance(doc, dict) or doc.get("schema_version") != SCHEMA:
        raise SecretCorrupt("受保护凭据文件版本不受支持")
    if not isinstance(doc.get("secrets"), dict):
        raise SecretCorrupt("受保护凭据文件结构损坏")
    return doc


def _decode(values: Dict[str, str], pair: Tuple[Protect, Unprotect]) -> Dict[str, str]:
    result = {}
    for key, blob in values.items():
        try:
            result[key] = pair[1](base64.b64decode(blob, validate=True)).decode("utf-8")
        except Exception as error:
            raise SecretCorrupt(f"凭据无法解密：{key}") from error
    return result


def _record(doc, generation):
    if generation is _UNSET or doc.get("generation", "") == generation:
        return doc
    prior = doc.get("previous")
    if isinstance(prior, dict) and prior.get("generation", "") == generation:
        if not isinstance(prior.get("secrets"), dict):
            raise SecretCorrupt("上一版受保护凭据文件结构损坏")
        return prior
    return None


def _decrypt(root: Path, pair: Tuple[Protect, Unprotect], generation=_UNSET, config=None) -> Dict[str, str]:
    path = store_path(root)
    if not path.is_file():
        return {}
    record = _record(_read_document(path), generation)
    if record is None:
        raise SecretGenerationMismatch("原有密钥版本与配置不一致")
    secrets = _decode(record["secrets"], pair)
    bindings = record.get("endpoints")
    if config is not None and bindings is not None:
        endpoints = _endpoints(config)
        return {name: value for name, value in secrets.items() if _same_endpoint(name, endpoints, bindings)}
    return secrets


def _write_atomic(path: Path, payload: Dict[str, Any]) -> None:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(raw)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _persist(root: Path, pair: Tuple[Protect, Unprotect], values: Dict[str, str], previous, config) -> str:
    encrypted = {key: base64.b64encode(pair[0](value.encode("utf-8"))).decode("ascii") for key, value in values.items()}
    if _decode(encrypted, pair) != values:
        raise SecretCorrupt("新凭据无法完整解密，已保留原文件")
    generation = uuid.uuid4().hex
    endpoints = _endpoints(config)
    bindings = {name: endpoints[name] for name in encrypted}
    document = {"schema_version": SCHEMA, "cipher": "dpapi", "generation": generation,
                "secrets": encrypted, "endpoints": bindings}
    if previous is not None:
        document["previous"] = {key: previous[key] for key in ("generation", "secrets", "endpoints")
                                if key in previous}
    _write_atomic(store_path(root), document)
    if _decrypt(root, pair, generation) != values:
        raise SecretCorrupt("凭据写入后无法读回")
    return generation


def _previous_record(root, config, pair):
    path = store_path(root)
    if not path.is_file() or (config.get("secret_store") == "plaintext-acl" and not config.get(GENERATION)):
        return None
    previous = _record(_read_document(path), config.get(GENERATION, ""))
    if previous is None:
        raise SecretGenerationMismatch("原有密钥版本与配置不一致")
    _decode(previous["secrets"], pair)
    return previous


def backup(root: Path, pair: Tuple[Protect, Unprotect], generation=_UNSET) -> Optional[Path]:
    """受保护备份：仅在当前存储可正常解密校验时复制加密块，避免损坏文件覆盖良备。"""
    source = store_path(root)
    if not source.is_file():
        return None
    record = _record(_read_document(source), generation)
    if record is None:
        return None
    _decode(record["secrets"], pair)
    payload = {"schema_version": SCHEMA, "cipher": "dpapi", "secrets": record["secrets"]}
    if record.get("generation"):
        payload["generation"] = record["generation"]
    if "endpoints" in record:
        payload["endpoints"] = record["endpoints"]
    target = Path(root) / BACKUP_NAME
    _write_atomic(target, payload)
    return target


def _paths(config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """可写密钥的位置：根、每个角色、每个渠道。"""
    slots = {"root": config}
    for name in ("roles", "providers"):
        section = config.get(name)
        if isinstance(section, dict):
            for key, value in section.items():
                if isinstance(value, dict):
                    slots[f"{name}:{key}"] = value
    return slots


def _endpoints(config):
    default_url = config.get("base_url") or "https://api.openai.com/v1"
    endpoints = {}
    for name, slot in _paths(config).items():
        address = str(slot.get("base_url") or default_url).strip().rstrip("/")
        protocol = str(slot.get("protocol") or "openai_compatible")
        endpoints[name] = hashlib.sha256(f"{protocol}\0{address}".encode("utf-8")).hexdigest()
    return endpoints


def _same_endpoint(name, endpoints, bindings):
    return isinstance(bindings, dict) and name in endpoints and bindings.get(name) == endpoints[name]


def rebind_endpoints(root, original, updated, changed_slots, write_config):
    """Commit changed bindings for a verified runtime move without exposing the keys."""
    path = store_path(root)
    if original.get("secret_store") == "plaintext-acl" or not path.is_file():
        write_config(updated)
        return
    record = _record(_read_document(path), original.get(GENERATION, ""))
    if record is None:
        raise SecretCorrupt("原有密钥版本与配置不一致")
    previous_bindings = record.get("endpoints")
    if previous_bindings is None:
        write_config(updated)
        return
    if not isinstance(previous_bindings, dict):
        raise SecretCorrupt("受保护密钥地址绑定无效")
    original_endpoints, updated_endpoints = _endpoints(original), _endpoints(updated)
    bindings = dict(previous_bindings)
    for name in changed_slots:
        if name in record["secrets"] and _same_endpoint(name, original_endpoints, previous_bindings):
            bindings[name] = updated_endpoints[name]
    if bindings == previous_bindings:
        write_config(updated)
        return
    generation = uuid.uuid4().hex
    _write_atomic(path, {"schema_version": SCHEMA, "cipher": "dpapi", "generation": generation,
                         "secrets": record["secrets"], "endpoints": bindings,
                         "previous": {"generation": record.get("generation", ""),
                                      "secrets": record["secrets"], "endpoints": previous_bindings}})
    write_config({**updated, GENERATION: generation})


def collect(config: Dict[str, Any]) -> Dict[str, str]:
    values = {}
    for name, slot in _paths(config).items():
        value = slot.get("api_key")
        if isinstance(value, str) and value.strip():
            values[name] = value.strip()
    return values


def attach(config: Dict[str, Any], secrets: Dict[str, str]) -> Dict[str, Any]:
    """把受保护存储里的密钥合并回内存配置（调用方只见明文内存副本）。"""
    for name, slot in _paths(config).items():
        if name in secrets and not slot.get("api_key"):
            slot["api_key"] = secrets[name]
    return config


def strip(config: Dict[str, Any]) -> Dict[str, Any]:
    for slot in _paths(config).values():
        if slot.get("api_key"):
            slot["api_key"] = ""
    config["secret_store"] = "dpapi"
    return config


def load(root: Path, config: Dict[str, Any], codec_pair: Optional[Tuple[Protect, Unprotect]] = _UNSET) -> Dict[str, Any]:
    if config.get("secret_store") == "plaintext-acl":
        return config
    pair = codec() if codec_pair is _UNSET else codec_pair
    if pair is None:
        if store_path(root).is_file():
            config[_UNAVAILABLE] = _endpoints(config)
        return config
    try:
        secrets = _decrypt(root, pair, config.get(GENERATION, ""), config)
    except SecretCorrupt:
        config[_UNAVAILABLE] = _endpoints(config)
        return config
    return attach(config, secrets)


def save(root: Path, config: Dict[str, Any], write_config: Callable[[Dict[str, Any]], None],
         codec_pair: Optional[Tuple[Protect, Unprotect]] = _UNSET) -> Dict[str, Any]:
    """保存配置：可用时先写受保护存储并校验，再写不含明文的配置。

    ``write_config`` 由调用方提供（负责原子写与 ACL 收紧）。迁移失败时回退为写明文，
    返回 ``migrated=False``，绝不清空已有密钥。
    """
    pair = codec() if codec_pair is _UNSET else codec_pair
    unavailable = config.get(_UNAVAILABLE)
    if isinstance(unavailable, dict):
        config = {key: value for key, value in config.items() if key != _UNAVAILABLE}
        supplied = collect(config)
        for name, endpoint in _endpoints(config).items():
            if name in unavailable and name not in supplied and unavailable[name] != endpoint:
                raise SecretUnavailable("受保护密钥暂不可读。更换接口地址时请填写该接口的新密钥")
        if pair is not None:
            try:
                secrets = _decrypt(root, pair, config.get(GENERATION, ""), config)
            except SecretCorrupt:
                pair = None
            else:
                config = attach(json.loads(json.dumps(config)), secrets)
        if pair is None:
            if supplied:
                raise SecretUnavailable("原有受保护密钥暂不可读，请在系统凭据保护恢复后再保存新密钥")
            write_config(config)
            return {"mode": "dpapi", "migrated": False, "stored": 0,
                    "detail": "系统凭据保护暂不可用，已保留原有密钥绑定"}
    secrets = collect(config)
    if pair is None:
        fallback = {**config, "secret_store": "plaintext-acl"}
        write_config(fallback)
        return {"mode": "plaintext-acl", "migrated": False,
                "stored": len(secrets), "detail": status(root, pair, config=fallback)["detail"]}
    if not secrets and not store_path(root).is_file():
        write_config(config)
        return {"mode": "dpapi", "migrated": False, "stored": 0, "detail": status(root, pair)["detail"]}
    corrupt_existing = False
    try:
        previous = _previous_record(root, config, pair)
    except SecretGenerationMismatch:
        raise
    except SecretCorrupt:
        corrupt_existing = True
        previous = None
    try:
        if previous is not None:
            backup(root, pair, previous.get("generation", ""))
        if corrupt_existing and not secrets:
            raise SecretCorrupt("受保护凭据文件无法确认，已保留原记录")
        generation = _persist(root, pair, secrets, previous, config)
    except Exception:
        write_config({**config, "secret_store": "plaintext-acl"})
        return {"mode": "plaintext-acl", "migrated": False, "stored": 0,
                "detail": "凭据保护暂不可用，已保留明文配置"}
    # The atomic config write commits this generation. During the gap between
    # files, readers of the old config can only select its old encrypted data.
    write_config(strip(json.loads(json.dumps({**config, GENERATION: generation}))))
    return {"mode": "dpapi", "migrated": bool(secrets), "stored": len(secrets),
            "detail": "密钥已迁移到系统凭据保护" if secrets else "当前没有已配置的密钥"}


def restore_backup(root: Path, write_config: Callable[[Dict[str, Any]], None],
                   codec_pair: Optional[Tuple[Protect, Unprotect]] = _UNSET,
                   existing_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """用受保护备份恢复存储；保留非密钥配置，返回恢复后的密钥键名，不返回明文。"""
    pair = codec() if codec_pair is _UNSET else codec_pair
    if pair is None:
        raise SecretUnavailable("当前系统没有可用的凭据保护")
    source = Path(root) / BACKUP_NAME
    if not source.is_file():
        raise SecretCorrupt("没有可用的凭据备份")
    payload = _read_document(source)
    values = _decode(payload["secrets"], pair)
    if isinstance(existing_config, dict):
        config_doc = json.loads(json.dumps(existing_config))
    else:
        config_file = Path(root) / "ai_config.json"
        config_doc = {}
        if config_file.is_file():
            try:
                loaded = json.loads(config_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    config_doc = loaded
            except (OSError, ValueError):
                config_doc = {}
    endpoints = _endpoints(config_doc)
    if any(not _same_endpoint(name, endpoints, payload.get("endpoints")) for name in values):
        raise SecretUnavailable("备份密钥的原接口与当前设置不匹配或无法验证，现有凭据未更改")
    try:
        previous = _previous_record(root, config_doc, pair)
        active = _decrypt(root, pair, config_doc.get(GENERATION, ""), config_doc)
    except SecretGenerationMismatch:
        # An explicit verified backup restore may repair a config that lost its
        # generation. Preserve the actual active ciphertext as the prior record
        # and carry across only keys bound to the current configured endpoints.
        previous = _read_document(store_path(root))
        active = _decrypt(root, pair, previous.get("generation", ""), config_doc)
    except SecretCorrupt:
        previous = None
        active = {}
    config_doc[GENERATION] = _persist(root, pair, {**active, **values}, previous, config_doc)
    config_doc["secret_store"] = "dpapi"
    for name, slot in _paths(config_doc).items():
        if name in values:
            slot["api_key"] = ""
    write_config(config_doc)
    return {"restored": sorted(values), "count": len(values)}
