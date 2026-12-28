"""فرمانِ `manage.py instai_site_user --from-htpasswd`: کاربرهای فایلِ رمزِ قبلیِ nginx را (از ورودیِ استاندارد) به کاربرِ جنگو تبدیل می‌کند.

رمزها همان می‌مانند و چیزی چاپ نمی‌شود؛ کاربری که از قبل هست دست نمی‌خورد. فراخوان: `deploy/server/instai-server.sh` (`site_users`).

Move the users of the old nginx password file (stdin) to Django users; passwords stay the same, existing users are left alone."""
import re
import sys

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

LINE = re.compile(r"^([^:\s]+):\$apr1\$([^$]{1,8})\$([./0-9A-Za-z]{22})$")


class Command(BaseCommand):
    """کوچِ کاربرهای سایت از nginx به جنگو."""

    help = "Create Django users from an nginx htpasswd file given on stdin (existing users are kept)."

    def add_arguments(self, parser):
        """گزینهٔ `--from-htpasswd` را تعریف می‌کند."""
        parser.add_argument("--from-htpasswd", action="store_true", required=True)

    def handle(self, *args, **opts):
        """هر خطِ درست ⇒ یک کاربرِ عادی (بی دسترسی به مدیریت)؛ خلاصه را چاپ می‌کند."""
        users, made = get_user_model().objects, 0
        for line in sys.stdin.read().splitlines():
            hit = LINE.match(line.strip())
            if hit and not users.filter(username=hit[1]).exists():
                user = users.model(username=hit[1])
                user.password = f"apr1${hit[2]}${hit[3]}"
                user.save()
                made += 1
        self.stdout.write(f"site users: {made} created, {users.count()} in all")
