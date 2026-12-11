"""Basit, bellek içi kayan pencere hız sınırlayıcı ve istemci IP çözümü.

Sınırlama tek süreç içindir. Birden çok sunucu süreci çalışırsa her biri kendi
sayacını tutar; o durumda paylaşılan bir depo (Redis vb.) gerekir (docs/08).
"""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable


class SlidingWindowLimiter:
    """Anahtar başına ``limit`` istek / ``window`` saniye.

    ``limit <= 0`` sınırlamayı kapatır.
    """

    def __init__(
        self,
        limit: int,
        window: float = 60.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.limit > 0

    def hit(self, key: str) -> bool:
        """İsteği sayar. Sınır içindeyse ``True``, aşıldıysa ``False`` (sayılmaz)."""
        if not self.enabled:
            return True
        now = self._clock()
        cutoff = now - self.window
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                if len(self._hits) >= self._max_keys:
                    self._prune(cutoff)
                    if len(self._hits) >= self._max_keys:
                        self._hits.pop(next(iter(self._hits)))
                q = self._hits[key] = deque()
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def blocked(self, key: str) -> bool:
        """Saymadan bakar: sınır dolu mu? (Yalnızca başarısız denemeleri saymak için.)"""
        if not self.enabled:
            return False
        cutoff = self._clock() - self.window
        with self._lock:
            q = self._hits.get(key)
            if not q:
                return False
            while q and q[0] <= cutoff:
                q.popleft()
            return len(q) >= self.limit

    def record(self, key: str) -> None:
        """Sınıra bakmadan bir deneme kaydeder."""
        if not self.enabled:
            return
        with self._lock:
            if key not in self._hits and len(self._hits) >= self._max_keys:
                self._prune(self._clock() - self.window)
                if len(self._hits) >= self._max_keys:
                    self._hits.pop(next(iter(self._hits)))
            self._hits.setdefault(key, deque()).append(self._clock())

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def retry_after(self, key: str) -> int:
        """Bir sonraki isteğin kabul edileceği ana kalan saniye (en az 1)."""
        with self._lock:
            q = self._hits.get(key)
            if not q or len(q) < self.limit:
                return 0
            return max(1, int(q[0] + self.window - self._clock() + 0.999))

    def _prune(self, cutoff: float) -> None:
        for key in [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]:
            del self._hits[key]


def parse_networks(values: Iterable[str]) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """``"127.0.0.1"``, ``"10.0.0.0/8"`` gibi değerleri ağlara çevirir; hatalıları atlamaz, hata verir."""
    return tuple(ipaddress.ip_network(v.strip(), strict=False) for v in values if v.strip())


def client_ip(
    peer: str | None,
    forwarded_for: str | None,
    trusted: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...],
) -> str:
    """İsteğin gerçek istemci IP'sini bulur.

    ``X-Forwarded-For`` yalnızca isteği doğrudan gönderen taraf (``peer``) güvenilir
    bir vekil sunucuysa (ör. Next.js sunucusu) dikkate alınır. Zincir sağdan sola
    okunur; güvenilir olmayan ilk adres istemcidir. Böylece istemcinin kendi
    yazdığı sahte başlıkla sınır atlatılamaz.
    """
    def is_trusted(addr: str) -> bool:
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return False
        return any(ip in net for net in trusted)

    peer = peer or "bilinmiyor"
    if not forwarded_for or not is_trusted(peer):
        return peer
    chain = [p.strip() for p in forwarded_for.split(",") if p.strip()]
    for addr in reversed(chain):
        if not is_trusted(addr):
            try:
                return str(ipaddress.ip_address(addr))
            except ValueError:
                return peer
    return chain[0] if chain else peer
