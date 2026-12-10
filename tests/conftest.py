"""pytest ayarı: depo kökünü import yoluna ekler (`from app.core.gamification import ...` çalışsın)."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
