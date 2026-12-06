#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Data Modules - API 客户端 (v5.0 OpenAI 兼容接口)

支持三种 Rerank 模式：
1. openai: OpenAI 兼容的 /v1/rerank 接口 (Jina/Cohere)
2. modal: Modal 自定义接口格式
3. embedding: 使用 Embedding API 计算余弦相似度作为 rerank（无需额外 rerank 服务）

配置示例 (config.py):
    embed_api_type = "openai"
    embed_base_url = "https://api-inference.modelscope.cn/v1"
    embed_model = "Qwen/Qwen3-Embedding-8B"
    embed_api_key = "sk-xxx"

    rerank_api_type = "embedding"  # 使用 embedding 相似度替代专用 rerank API
"""

import asyncio
import aiohttp
import ipaddress
import math
import os
import socket
import time
import hashlib
import weakref
from urllib.parse import urlsplit
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

from .config import get_config

# 按凭据指纹隔离的 401/403 熔断表（带 TTL，避免多配置互相污染）
_EMBED_AUTH_BLOCKED: Dict[tuple, float] = {}
_AUTH_BLOCK_TTL = 300.0
_METADATA_HOSTS = frozenset({"metadata.google.internal", "metadata.goog", "metadata"})
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
# Clash/mihomo 等本地 fake-ip 代理把域名解析到 RFC 2544 基准网段 198.18.0.0/15，
# 真实解析由代理完成；该网段不可路由，放行不构成 SSRF。
_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _check_ip_allowed(ip_obj, *, allow_loopback: bool, allow_private: bool) -> None:
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _FAKE_IP_NET:
        return
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
        raise ValueError(f"拒绝访问受限/云元数据地址: {ip_obj}")
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NET:
        raise ValueError(f"拒绝访问受限内网/元数据网段地址: {ip_obj}")
    if ip_obj.is_loopback:
        if not allow_loopback:
            raise ValueError(f"拒绝访问回环地址: {ip_obj}")
        return
    if ip_obj.is_private or ip_obj.is_reserved:
        if not allow_private:
            raise ValueError(f"拒绝访问私网地址: {ip_obj}")


def validate_upstream_url(url: str, *, allow_loopback: bool = True, allow_private: Optional[bool] = None) -> str:
    """校验 Embedding/Rerank 上游 URL，阻断 SSRF（非 http/https、云元数据及未授权私网）。"""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("上游 URL 不能为空")
    parts = urlsplit(cleaned)
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError(f"不支持的 URL 协议: {parts.scheme!r}")
    host = (parts.hostname or "").strip().lower()
    if not host:
        raise ValueError("上游 URL 缺少主机名")
    if host in _METADATA_HOSTS:
        raise ValueError(f"拒绝访问云元数据主机: {host}")
    if allow_private is None:
        allow_private = os.getenv("WEBNOVEL_ALLOW_PRIVATE_UPSTREAM", "").strip().lower() in ("1", "true", "yes", "on")
    if host == "localhost":
        if not allow_loopback:
            raise ValueError("拒绝访问本地回环地址: localhost")
        return cleaned
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        _check_ip_allowed(ip_obj, allow_loopback=allow_loopback, allow_private=allow_private)
        return cleaned
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        for _fam, _type, _proto, _canon, sockaddr in infos:
            resolved_ip = ipaddress.ip_address(sockaddr[0])
            _check_ip_allowed(resolved_ip, allow_loopback=allow_loopback, allow_private=allow_private)
    except socket.gaierror:
        pass
    return cleaned
from pathlib import Path
import sys
_combined_root = Path(__file__).resolve().parents[4]
if (_combined_root / "integration" / "costs.py").is_file():
    if str(_combined_root) not in sys.path: sys.path.insert(0,str(_combined_root))
    from integration import costs as _costs
    from integration import retrieval_health as _retrieval_health
else:
    _costs = None
    _retrieval_health = None


def _purge_expired_auth_blocks() -> None:
    now = time.time()
    expired = [k for k, ts in _EMBED_AUTH_BLOCKED.items() if now - ts > _AUTH_BLOCK_TTL]
    for k in expired:
        _EMBED_AUTH_BLOCKED.pop(k, None)


def _is_auth_blocked(auth_identity: tuple) -> bool:
    _purge_expired_auth_blocks()
    return auth_identity in _EMBED_AUTH_BLOCKED


def _mark_embed_auth_blocked(config, auth_identity) -> None:
    """按凭据指纹记录 401/403 封锁（带 TTL）。"""
    _EMBED_AUTH_BLOCKED[auth_identity] = time.time()


@dataclass
class APIStats:
    """API 调用统计"""
    total_calls: int = 0
    total_time: float = 0.0
    errors: int = 0


class EmbeddingAPIClient:
    """
    通用 Embedding API 客户端

    支持 OpenAI 兼容接口 (/v1/embeddings) 和 Modal 自定义接口
    """

    def __init__(self, config=None):
        self.config = config or get_config()
        self._sem: Optional[asyncio.Semaphore] = None
        self._sem_loop: Optional[asyncio.AbstractEventLoop] = None
        self.stats = APIStats()
        self._warmed_up = False
        self._session: Optional[aiohttp.ClientSession] = None
        self._session_loop: Optional[asyncio.AbstractEventLoop] = None

    @property
    def sem(self) -> asyncio.Semaphore:
        return self._get_sem()

    def _get_sem(self) -> asyncio.Semaphore:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.config.embed_concurrency)
            self._sem_loop = loop
        return self._sem

    async def _get_session(self) -> aiohttp.ClientSession:
        loop = asyncio.get_running_loop()
        if self._session is None or self._session.closed or self._session_loop is not loop:
            if self._session is not None and not self._session.closed and self._session_loop is loop:
                await self._session.close()
            connector = aiohttp.TCPConnector(limit=200, limit_per_host=100)
            self._session = aiohttp.ClientSession(connector=connector, trust_env=False)
            self._session_loop = loop
        return self._session

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None
        self._session_loop = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    def _build_headers(self) -> Dict[str, str]:
        """构建请求头"""
        headers = {"Content-Type": "application/json"}
        if self.config.embed_api_key:
            headers["Authorization"] = f"Bearer {self.config.embed_api_key}"
        return headers

    def _build_url(self) -> str:
        """构建请求 URL（含 SSRF 协议与目标地址校验）"""
        base_url = validate_upstream_url(self.config.embed_base_url).rstrip("/")
        if self.config.embed_api_type == "openai":
            if base_url.endswith("/embeddings"):
                return base_url
            for suffix in ("/chat/completions", "/models", "/rerank"):
                if base_url.endswith(suffix):
                    base_url = base_url[:-len(suffix)]
                    break
            if base_url.endswith(("/v1", "/openai")):
                return f"{base_url}/embeddings"
            return f"{base_url}/v1/embeddings"
        else:
            return base_url

    def _build_payload(self, texts: List[str]) -> Dict[str, Any]:
        """构建请求体"""
        if self.config.embed_api_type == "openai":
            return {
                "input": texts,
                "model": self.config.embed_model,
                "encoding_format": "float"
            }
        else:
            # Modal 格式
            return {
                "input": texts,
                "model": self.config.embed_model
            }

    def _parse_response(self, data: Dict[str, Any]) -> Optional[List[List[float]]]:
        """解析响应"""
        if self.config.embed_api_type == "openai":
            # OpenAI 格式: {"data": [{"embedding": [...], "index": 0}, ...]}
            if "data" in data:
                # 按 index 排序，确保顺序正确
                sorted_data = sorted(data["data"], key=lambda x: x.get("index", 0))
                return [item["embedding"] for item in sorted_data]
            return None
        else:
            # Modal 格式: {"data": [{"embedding": [...]}, ...]}
            if "data" in data:
                return [item["embedding"] for item in data["data"]]
            return None

    async def embed(self, texts: List[str]) -> Optional[List[List[float]]]:
        """调用 Embedding 服务（带重试机制）"""
        if not texts:
            return []
        if _retrieval_health and _retrieval_health.blocked(self.config):
            return None
        auth_identity=(self.config.embed_base_url,self.config.embed_model,
                       hashlib.sha256(str(self.config.embed_api_key or '').encode()).hexdigest())
        if _is_auth_blocked(auth_identity):
            return None

        timeout = self.config.cold_start_timeout if not self._warmed_up else self.config.normal_timeout
        max_retries = getattr(self.config, 'api_max_retries', 3)
        base_delay = getattr(self.config, 'api_retry_delay', 1.0)

        async with self._get_sem():
            if _is_auth_blocked(auth_identity):
                return None
            start = time.time()
            session = await self._get_session()

            for attempt in range(max_retries):
                meter = _costs.Attempt(self.config.embed_base_url,self.config.embed_model,texts,attempt+1,embedding=True,secret=self.config.embed_api_key,stage="rag") if _costs else None
                try:
                    url = self._build_url()
                    headers = self._build_headers()
                    payload = self._build_payload(texts)

                    async with session.post(
                        url,
                        json=payload,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=timeout),
                        allow_redirects=False,
                    ) as resp:
                        if resp.status == 200:
                            text = await resp.text()
                            import json as json_module
                            data = json_module.loads(text)
                            if meter: meter.observe(data)
                            embeddings = self._parse_response(data)

                            if embeddings:
                                if meter: meter.completed=True
                                if _retrieval_health:
                                    try:_retrieval_health.available(self.config)
                                    except (OSError,ValueError):pass
                                self.stats.total_calls += 1
                                self.stats.total_time += time.time() - start
                                self._warmed_up = True
                                return embeddings

                        # 可重试的状态码: 429 (限流), 500, 502, 503, 504
                        if resp.status in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                            delay = base_delay * (2 ** attempt)  # 指数退避
                            print(f"[WARN] Embed {resp.status}, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})")
                            await asyncio.sleep(delay)
                            continue

                        self.stats.errors += 1
                        err_text = await resp.text()
                        if resp.status in (401,403):
                            _mark_embed_auth_blocked(self.config,auth_identity)
                            if _retrieval_health:
                                try:_retrieval_health.denied(self.config,resp.status)
                                except (OSError,ValueError):pass
                        print(f"[ERR] Embed HTTP {resp.status}")
                        return None

                except asyncio.TimeoutError:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)
                        print(f"[WARN] Embed timeout, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})")
                        await asyncio.sleep(delay)
                        continue
                    self.stats.errors += 1
                    print(f"[ERR] Embed: Timeout after {max_retries} attempts")
                    return None

                except Exception as e:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)
                        print(f"[WARN] Embed error: {type(e).__name__}, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})")
                        await asyncio.sleep(delay)
                        continue
                    self.stats.errors += 1
                    print(f"[ERR] Embed: {type(e).__name__}")
                    return None
                finally:
                    if meter: meter.finish()

            return None

    async def embed_batch(
        self, texts: List[str], *, skip_failures: bool = True
    ) -> List[Optional[List[float]]]:
        """
        分批 Embedding

        Args:
            texts: 要嵌入的文本列表
            skip_failures: True 时失败的文本返回 None；False 时任一失败则整体返回空列表

        Returns:
            与 texts 等长的列表，成功的位置是向量，失败的位置是 None
        """
        if not texts:
            return []

        all_embeddings: List[Optional[List[float]]] = []
        batch_size = self.config.embed_batch_size

        batches = [texts[i:i + batch_size] for i in range(0, len(texts), batch_size)]
        tasks = [self.embed(batch) for batch in batches]
        results = await asyncio.gather(*tasks)

        for batch_idx, result in enumerate(results):
            actual_batch_size = len(batches[batch_idx])
            if result and len(result) == actual_batch_size:
                all_embeddings.extend(result)
            else:
                if not skip_failures:
                    print(f"[WARN] Embed batch {batch_idx} failed, aborting all")
                    return []
                print(f"[WARN] Embed batch {batch_idx} failed, marking {actual_batch_size} items as None")
                all_embeddings.extend([None] * actual_batch_size)

        return all_embeddings[:len(texts)]

    async def warmup(self):
        """预热服务"""
        await self.embed(["test"])
        self._warmed_up = True


class RerankAPIClient:
    """
    通用 Rerank API 客户端

    支持三种模式：
    1. openai: OpenAI 兼容接口 (Jina/Cohere 格式)
    2. modal: Modal 自定义接口
    3. embedding: 使用 Embedding API 计算余弦相似度（无需专用 rerank 服务）
    """

    def __init__(self, config=None):
        self.config = config or get_config()
        self._sem: Optional[asyncio.Semaphore] = None
        self._sem_loop: Optional[asyncio.AbstractEventLoop] = None
        self.stats = APIStats()
        self._warmed_up = False
        self._session: Optional[aiohttp.ClientSession] = None
        self._session_loop: Optional[asyncio.AbstractEventLoop] = None
        if self.config.rerank_api_type == "embedding":
            self._embed_client = EmbeddingAPIClient(self.config)
        else:
            self._embed_client = None

    @property
    def sem(self) -> asyncio.Semaphore:
        return self._get_sem()

    def _get_sem(self) -> asyncio.Semaphore:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.config.rerank_concurrency)
            self._sem_loop = loop
        return self._sem

    async def _get_session(self) -> aiohttp.ClientSession:
        loop = asyncio.get_running_loop()
        if self._session is None or self._session.closed or self._session_loop is not loop:
            if self._session is not None and not self._session.closed and self._session_loop is loop:
                await self._session.close()
            connector = aiohttp.TCPConnector(limit=200, limit_per_host=100)
            self._session = aiohttp.ClientSession(connector=connector, trust_env=False)
            self._session_loop = loop
        return self._session

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None
        self._session_loop = None
        if self._embed_client:
            await self._embed_client.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    def _build_headers(self) -> Dict[str, str]:
        """构建请求头"""
        headers = {"Content-Type": "application/json"}
        if self.config.rerank_api_key:
            headers["Authorization"] = f"Bearer {self.config.rerank_api_key}"
        return headers

    def _build_url(self) -> str:
        """构建请求 URL（含 SSRF 协议与目标地址校验及后缀规范化）"""
        base_url = validate_upstream_url(self.config.rerank_base_url).rstrip("/")
        if self.config.rerank_api_type == "openai":
            if base_url.endswith("/rerank"):
                return base_url
            for suffix in ("/chat/completions", "/models", "/embeddings"):
                if base_url.endswith(suffix):
                    base_url = base_url[:-len(suffix)]
                    break
            if base_url.endswith(("/v1", "/openai")):
                return f"{base_url}/rerank"
            return f"{base_url}/v1/rerank"
        else:
            return base_url

    def _build_payload(self, query: str, documents: List[str], top_n: Optional[int]) -> Dict[str, Any]:
        """构建请求体"""
        if self.config.rerank_api_type == "openai":
            # Jina/Cohere 格式
            payload: Dict[str, Any] = {
                "query": query,
                "documents": documents,
                "model": self.config.rerank_model
            }
            if top_n:
                payload["top_n"] = top_n
            return payload
        else:
            # Modal 格式
            payload = {"query": query, "documents": documents}
            if top_n:
                payload["top_n"] = top_n
            return payload

    def _parse_response(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """解析响应"""
        if self.config.rerank_api_type == "openai":
            # Jina/Cohere 格式: {"results": [{"index": 0, "relevance_score": 0.9}, ...]}
            return data.get("results", [])
        else:
            # Modal 格式: {"results": [...]}
            return data.get("results", [])

    @staticmethod
    def _cosine_similarity(a: List[float], b: List[float]) -> float:
        """计算两个向量的余弦相似度"""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    async def _rerank_via_embedding(
        self,
        query: str,
        documents: List[str],
        top_n: Optional[int] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """使用 Embedding 余弦相似度进行 rerank"""
        if not self._embed_client:
            print("[ERR] Rerank(embedding): embed_client not initialized")
            return None

        start = time.time()
        try:
            # 将 query 和所有 documents 一次性 embed
            all_texts = [query] + documents
            embeddings = await self._embed_client.embed(all_texts)

            if not embeddings or len(embeddings) < 2:
                print("[ERR] Rerank(embedding): embedding failed or returned too few results")
                self.stats.errors += 1
                return None

            query_emb = embeddings[0]
            doc_embs = embeddings[1:]

            # 计算余弦相似度
            scores = []
            for i, doc_emb in enumerate(doc_embs):
                if doc_emb is None:
                    scores.append({"index": i, "relevance_score": 0.0})
                else:
                    sim = self._cosine_similarity(query_emb, doc_emb)
                    scores.append({"index": i, "relevance_score": sim})

            # 按分数降序排序
            scores.sort(key=lambda x: x["relevance_score"], reverse=True)

            if top_n:
                scores = scores[:top_n]

            self.stats.total_calls += 1
            self.stats.total_time += time.time() - start
            self._warmed_up = True
            return scores

        except Exception as e:
            self.stats.errors += 1
            print(f"[ERR] Rerank(embedding): {type(e).__name__}")
            return None

    async def rerank(
        self,
        query: str,
        documents: List[str],
        top_n: Optional[int] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """调用 Rerank 服务（带重试机制）"""
        if not documents:
            return []

        # embedding 模式：使用余弦相似度
        if self.config.rerank_api_type == "embedding":
            return await self._rerank_via_embedding(query, documents, top_n)

        timeout = self.config.cold_start_timeout if not self._warmed_up else self.config.normal_timeout
        max_retries = getattr(self.config, 'api_max_retries', 3)
        base_delay = getattr(self.config, 'api_retry_delay', 1.0)

        async with self._get_sem():
            start = time.time()
            session = await self._get_session()

            for attempt in range(max_retries):
                meter = _costs.Attempt(self.config.rerank_base_url,self.config.rerank_model,[query,*documents],attempt+1,embedding=True,secret=self.config.rerank_api_key,stage="rag") if _costs else None
                try:
                    url = self._build_url()
                    headers = self._build_headers()
                    payload = self._build_payload(query, documents, top_n)

                    async with session.post(
                        url,
                        json=payload,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=timeout),
                        allow_redirects=False,
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            if meter:
                                meter.observe(data);meter.completed=True

                            self.stats.total_calls += 1
                            self.stats.total_time += time.time() - start
                            self._warmed_up = True

                            return self._parse_response(data)

                        # 可重试的状态码
                        if resp.status in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                            delay = base_delay * (2 ** attempt)
                            print(f"[WARN] Rerank {resp.status}, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})")
                            await asyncio.sleep(delay)
                            continue

                        self.stats.errors += 1
                        err_text = await resp.text()
                        print(f"[ERR] Rerank HTTP {resp.status}")
                        return None

                except asyncio.TimeoutError:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)
                        print(f"[WARN] Rerank timeout, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})")
                        await asyncio.sleep(delay)
                        continue
                    self.stats.errors += 1
                    print(f"[ERR] Rerank: Timeout after {max_retries} attempts")
                    return None

                except Exception as e:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)
                        print(f"[WARN] Rerank error: {type(e).__name__}, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})")
                        await asyncio.sleep(delay)
                        continue
                    self.stats.errors += 1
                    print(f"[ERR] Rerank: {type(e).__name__}")
                    return None
                finally:
                    if meter: meter.finish()

            return None

    async def warmup(self):
        """预热服务"""
        if self.config.rerank_api_type == "embedding":
            if self._embed_client:
                await self._embed_client.warmup()
                self._warmed_up = True
        else:
            await self.rerank("test", ["doc1", "doc2"])
            self._warmed_up = True


class ModalAPIClient:
    """
    统一 API 客户端 (兼容旧接口)

    整合 Embedding + Rerank 客户端，保持向后兼容
    """

    def __init__(self, config=None):
        self.config = config or get_config()
        self._embed_client = EmbeddingAPIClient(self.config)
        self._rerank_client = RerankAPIClient(self.config)

        # 兼容旧代码的信号量
        self.sem_embed = self._embed_client.sem
        self.sem_rerank = self._rerank_client.sem

        self._warmed_up = {"embed": False, "rerank": False}
        self._session: Optional[aiohttp.ClientSession] = None

    @property
    def stats(self) -> Dict[str, APIStats]:
        return {
            "embed": self._embed_client.stats,
            "rerank": self._rerank_client.stats
        }

    async def _get_session(self) -> aiohttp.ClientSession:
        # 复用 embed client 的 session
        return await self._embed_client._get_session()

    async def close(self):
        await self._embed_client.close()
        await self._rerank_client.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    # ==================== 预热 ====================

    async def warmup(self):
        """预热 Embedding 和 Rerank 服务"""
        print("[WARMUP] Warming up Embed + Rerank...")
        start = time.time()

        tasks = [self._warmup_embed(), self._warmup_rerank()]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for name, result in zip(["Embed", "Rerank"], results):
            if isinstance(result, Exception):
                print(f"  [FAIL] {name}: {result}")
            else:
                print(f"  [OK] {name} ready")

        print(f"[WARMUP] Done in {time.time() - start:.1f}s")

    async def _warmup_embed(self):
        await self._embed_client.warmup()
        self._warmed_up["embed"] = True

    async def _warmup_rerank(self):
        await self._rerank_client.warmup()
        self._warmed_up["rerank"] = True

    # ==================== Embedding API ====================

    async def embed(self, texts: List[str]) -> Optional[List[List[float]]]:
        """调用 Embedding 服务"""
        return await self._embed_client.embed(texts)

    async def embed_batch(
        self, texts: List[str], *, skip_failures: bool = True
    ) -> List[Optional[List[float]]]:
        """分批 Embedding"""
        return await self._embed_client.embed_batch(texts, skip_failures=skip_failures)

    # ==================== Rerank API ====================

    async def rerank(
        self,
        query: str,
        documents: List[str],
        top_n: Optional[int] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """调用 Rerank 服务"""
        return await self._rerank_client.rerank(query, documents, top_n)

    # ==================== 统计 ====================

    def print_stats(self):
        print("\n[API STATS]")
        for name, stats in self.stats.items():
            if stats.total_calls > 0:
                avg_time = stats.total_time / stats.total_calls
                print(f"  {name.upper()}: {stats.total_calls} calls, "
                      f"{stats.total_time:.1f}s total, "
                      f"{avg_time:.2f}s avg, "
                      f"{stats.errors} errors")


# 按事件循环隔离的客户端缓存，防止跨 asyncio.run() 复用导致不同循环 Session 报错
_clients_by_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, ModalAPIClient]" = weakref.WeakKeyDictionary()


def get_client(config=None) -> ModalAPIClient:
    if config is not None:
        return ModalAPIClient(config)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return ModalAPIClient()
    client = _clients_by_loop.get(loop)
    if client is None:
        client = ModalAPIClient()
        _clients_by_loop[loop] = client
    return client
