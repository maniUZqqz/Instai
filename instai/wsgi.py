"""نقطهٔ ورودِ WSGI: شیء `application` که waitress (instai/serve.py) و دروازهٔ LAN (instai/lan.py) به آن وصل می‌شوند."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "instai.settings")
application = get_wsgi_application()

from instai.core import memory  # noqa: E402 - بعد از بالا آمدنِ جنگو

memory.web()                       # پروسهٔ سایت هم حافظهٔ آزاد را پس می‌دهد
