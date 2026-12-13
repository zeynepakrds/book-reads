"""
Hafta 5 — Servis senaryoları gerçek SQL veritabanında (SQLite üzerinde, `SqlGamificationRepository`)

Aynı senaryolar bellek içi depoda test_service.py'de çalışır; burada gerçek SQL ile (işlem,
kilit, kısıtlar, rollback) doğrulanır. Üretimde aynı SQL PostgreSQL'e gider.
"""
from service_scenarios import ServiceScenarios
from support_sql import SqlEnv


class TestServiceOnSql(ServiceScenarios):
    env_factory = SqlEnv
