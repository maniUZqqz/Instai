#!/usr/bin/env python
"""فرمان‌های مدیریتیِ Django (مثلاً `python manage.py migrate` یا `runserver`). فقط تنظیمات `instai.settings` را برمی‌دارد و کار را به Django
می‌سپارد.
"""
import os
import sys


def main():
    """متغیر DJANGO_SETTINGS_MODULE را روی `instai.settings` می‌گذارد و فرمانِ خط فرمان را اجرا می‌کند."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "instai.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
