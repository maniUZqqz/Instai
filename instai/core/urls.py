"""دو آدرسِ پایهٔ سیستم: `/api/health` (سلامت و نسخه) و `/api/system/hardware` (وضعیتِ سخت‌افزار). آدرس‌های بقیهٔ API در فایل‌های `api*.py` هستند."""
from django.urls import path

from . import views

urlpatterns = [
    path("health", views.health),
    path("system/hardware", views.hardware_view),
]
