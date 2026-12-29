"""سه آدرسِ پایهٔ سیستم: `/api/health` (سلامت و نسخه)، `/api/system/hardware` (وضعیتِ سخت‌افزار) و `/api/system/mode` (حالتِ سبکِ سرور). آدرس‌های بقیهٔ API در فایل‌های `api*.py` هستند."""
from django.urls import path

from . import views

urlpatterns = [
    path("health", views.health),
    path("system/hardware", views.hardware_view),
    path("system/mode", views.mode_view),
    path("system/processing-pc", views.processing_pc_view),
]
