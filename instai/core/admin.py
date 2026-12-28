"""مدیریتِ کاملِ InstAI در `/admin/`: کاربرها و رمزها، و همهٔ مدل‌های برنامه با نامِ فارسی، جست‌وجو و صافی (۱۴۰۵/۱۰/۰۷، خواستِ مالک: مثلِ NM).

جنگو این فایل را خودش پیدا می‌کند (autodiscover) و فقط وقتی `django.contrib.admin` نصب است، یعنی روی سرور (`INSTAI_INSIGHT=1`). مدل‌ها یکی‌یکی نوشته نشده‌اند: `register_all()`
از روی فیلدهای هر مدل فهرست، صافی و جست‌وجو می‌سازد؛ نام‌ها در `admin_names.py` است. مدلِ تازه خودبه‌خود می‌آید. رازها (اثرِ توکن و کد) نشان داده نمی‌شوند.
⚠ ادمین دادهٔ خام را عوض می‌کند و از قاعده‌های خودِ برنامه رد نمی‌شود؛ برای کارِ روزمره خودِ سایت بهتر است.

The whole of InstAI in Django's admin: every model registered generically, Persian names, no secrets. Server mode only."""
from __future__ import annotations

import json

from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm, ReadOnlyPasswordHashWidget, UserChangeForm, UserCreationForm
from django.db import models
from django.forms import JSONField as JsonFormField, Textarea

from . import admin_names as names

#: فیلدهایی که هیچ‌جا نشان داده نمی‌شوند
SECRET = {"token_hash", "code_hash"}
#: جدول‌هایی که فقط خودِ برنامه پر می‌کند: دیدن و پاک کردن، بی افزودن و تغییر
LOGS = {"story.EpisodeEvent", "jobs.JobLog", "jobs.PairingCode", "jobs.Worker", "ops.NodeSession", "ops.NodeSample", "ops.NodeEvent", "core.BenchmarkRun", "core.BenchmarkResult"}
#: ستون‌های فهرست به ترتیبِ ارزش؛ هر مدل هر کدام را که دارد می‌گیرد
COLUMNS = ("title", "name", "label", "subject", "key", "kind", "handle", "platform", "page", "series", "episode", "character", "shot", "job", "node", "number", "index", "level",
           "message", "status", "state", "progress", "approved", "enabled", "is_current", "score", "path", "updated_at", "created_at", "at", "last_seen", "started_at")
TITLES = ("title", "name", "label", "person_name", "subject", "key", "message", "path", "platform", "description", "text")
FILTERS = ("status", "state", "kind", "level", "platform", "language", "technique", "resource", "node", "role", "origin")
TEXT = (models.CharField, models.TextField)


class JsonArea(Textarea):
    """خانهٔ JSON: خوانا (هر کلید در یک خط) و چپ‌به‌راست."""

    def __init__(self, attrs=None):
        """ویژگی‌های ثابتِ خانه."""
        super().__init__({"rows": 14, "cols": 90, "dir": "ltr", "spellcheck": "false", "style": "font-family:Consolas,monospace;width:100%", **(attrs or {})})

    def format_value(self, value):
        """متنِ فشرده را با تورفتگی نشان می‌دهد؛ متنِ غلطِ کاربر همان می‌ماند تا درستش کند."""
        try:
            return json.dumps(json.loads(value), ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            return super().format_value(value)


class JsonField(JsonFormField):
    """خانهٔ JSON که خالی کردنش یعنی «برگرد به مقدارِ اولیه» (`start`)، نه مقدارِ تهی که پایگاه‌داده نمی‌پذیرد."""

    start = None

    def clean(self, value):
        """متن را می‌خواند؛ خالی ⇒ مقدارِ اولیهٔ همان فیلد."""
        out = super().clean(value)
        return self.start if out is None else out


def _fa(value) -> str:
    """واژهٔ ذخیره‌شده (مثل `draft`) به فارسی؛ ناشناخته ⇒ خودش."""
    return names.VALUES.get(value, value)


class ChoiceFilter(admin.ChoicesFieldListFilter):
    """صافیِ گزینه‌ها با نامِ فارسی."""

    def choices(self, changelist):
        """همان گزینه‌های جنگو؛ فقط نوشته عوض می‌شود."""
        for row in super().choices(changelist):
            yield {**row, "display": _fa(row["display"])}


def choice_column(field):
    """ستونِ فهرست برای فیلدِ گزینه‌ای؛ مقدار را فارسی نشان می‌دهد و مرتب‌سازی مثلِ قبل است."""
    @admin.display(description=field.verbose_name, ordering=field.name)
    def column(obj):
        """مقدارِ همان ردیف به فارسی."""
        return _fa(getattr(obj, field.name)) or "-"
    column.__name__ = field.name
    return column


class InstAIAdmin(admin.ModelAdmin):
    """پایهٔ همهٔ صفحه‌های مدیریتِ InstAI."""

    formfield_overrides = {models.JSONField: {"widget": JsonArea, "form_class": JsonField}}
    list_per_page = 50
    show_full_result_count = False
    save_on_top = True
    log_only = False

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        """فیلدی که مقدارِ اولیه‌اش خالی است (`[]`، `{}`، متنِ خالی) در فرم هم می‌تواند خالی بماند؛ وگرنه ردیفِ سالم ذخیره نمی‌شد."""
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.choices and hasattr(field, "choices"):
            field.choices = [(value, _fa(label)) for value, label in field.choices]
        if field is not None and db_field.has_default():
            start = db_field.get_default()
            if start in ("", [], {}, None):
                field.required = False
            if isinstance(field, JsonField):
                field.start = start
        return field

    def has_add_permission(self, request):
        """جدولِ گزارش دستی پر نمی‌شود."""
        return not self.log_only and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        """جدولِ گزارش تغییر نمی‌کند."""
        return not self.log_only and super().has_change_permission(request, obj)


def _title(self) -> str:
    """نامِ خوانای یک ردیف برای مدل‌هایی که `__str__` ندارند: اولین متنِ پُر، وگرنه «نامِ مدل + شماره»."""
    for field in TITLES:
        text = str(getattr(self, field, "") or "").strip() if field in self.__dict__ else ""
        if text:
            return text if len(text) <= 60 else text[:59] + "…"
    return f"{self._meta.verbose_name} {self.pk or ''}".strip()


def options_for(model) -> dict:
    """ویژگی‌های `ModelAdmin` برای یک مدل، از روی فیلدهای خودش. خروجی: دیکشنریِ آمادهٔ ساختِ کلاس."""
    fields = {f.name: f for f in model._meta.concrete_fields}
    columns = [c for c in COLUMNS if c in fields][:8] or [model._meta.pk.name]
    links = [f.name for f in fields.values() if f.is_relation and f.related_model._meta.app_config.name.startswith("instai.")]
    small = [f for f in FILTERS if f in fields and not fields[f].is_relation]
    return {
        "list_display": (["__str__"] if fields[columns[0]].is_relation or columns[0] not in TITLES else []) + [choice_column(fields[c]) if fields[c].choices else c for c in columns],
        "list_filter": ([(f, ChoiceFilter) if fields[f].choices else f for f in small] + [f.name for f in fields.values() if isinstance(f, models.BooleanField)])[:6],
        "list_select_related": [c for c in columns if fields[c].is_relation],
        "search_fields": [f.name for f in fields.values() if isinstance(f, TEXT) and f.name not in SECRET][:8] or [model._meta.pk.name],
        "autocomplete_fields": links,
        "readonly_fields": [f.name for f in fields.values() if not f.editable and not f.primary_key and f.name not in SECRET],
        "exclude": [f for f in fields if f in SECRET],
        "ordering": model._meta.ordering or ["-" + model._meta.pk.name],
        "log_only": model._meta.label in LOGS,
    }


# ------------------------------------------------------------------ users
class PasswordBox(ReadOnlyPasswordHashWidget):
    """به‌جای نمایشِ درهم: یک جمله و دکمهٔ «عوض کردنِ رمز»."""

    template_name = "instai/password_box.html"


class UserForm(UserChangeForm):
    """فرمِ کاربر با دکمهٔ رمزِ فارسی."""

    def __init__(self, *args, **kwargs):
        """دکمه و بی توضیحِ انگلیسی."""
        super().__init__(*args, **kwargs)
        if "password" in self.fields:
            self.fields["password"].widget = PasswordBox()
            self.fields["password"].help_text = ""


class PasswordForm(AdminPasswordChangeForm):
    """رمزِ تازه، دو بار؛ همین."""

    def __init__(self, *args, **kwargs):
        """گزینهٔ «ورود بدونِ رمز» را برمی‌دارد و هر دو خانه را لازم می‌کند."""
        super().__init__(*args, **kwargs)
        self.fields.pop("usable_password", None)
        for box in self.fields.values():
            box.required = True


class InstAIUserAdmin(UserAdmin):
    """کاربرها و رمزها: همان ادمینِ جنگو، بی گزینهٔ «ورود بدونِ رمز» که این‌جا معنی ندارد؛ شرطی برای سادگیِ رمز نیست."""

    form, add_form, change_password_form = UserForm, UserCreationForm, PasswordForm
    change_user_password_template = "instai/password_change.html"
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("username", "password1", "password2", "is_staff", "is_superuser")}),)
    fieldsets = ((None, {"fields": ("username", "password")}), ("دسترسی", {"fields": ("is_active", "is_staff", "is_superuser")}),
                 ("مشخصات", {"classes": ("collapse",), "fields": ("first_name", "last_name", "email", "last_login", "date_joined")}),
                 ("دسترسیِ ریز", {"classes": ("collapse",), "fields": ("groups", "user_permissions")}))
    list_display = ("username", "first_name", "last_name", "is_active", "is_staff", "is_superuser", "last_login")


def register_all(site=admin.site) -> int:
    """همهٔ مدل‌های InstAI را (جز آن‌ها که خودشان ثبت شده‌اند) با نامِ فارسی ثبت می‌کند. خروجی: تعدادِ ثبت‌شده‌ها.

    نام‌ها فقط در حافظه عوض می‌شوند؛ جنگو مهاجرت را از `_verbose_name` و `original_attrs` می‌سازد، پس هیچ مهاجرتی لازم نمی‌شود."""
    done = 0
    for config in apps.get_app_configs():
        config.verbose_name = names.APPS.get(config.label, config.verbose_name)
        if not config.name.startswith("instai."):
            continue
        for model in config.get_models():
            one, many = names.MODELS.get(model._meta.label, (model.__name__, model.__name__))
            model._meta.verbose_name, model._meta.verbose_name_plural = one, many
            for field in model._meta.concrete_fields:
                field.verbose_name = names.FIELDS.get(field.name, field.verbose_name)
            if model.__str__ is models.Model.__str__:
                model.__str__ = _title
            if not site.is_registered(model):
                site.register(model, type(f"{model.__name__}Admin", (InstAIAdmin,), options_for(model)))
                done += 1
    return done


def order_sections(site=admin.site) -> None:
    """بخش‌های صفحهٔ اول را به ترتیبِ `admin_names.APPS` می‌چیند («کاربرها و رمزها» اول)."""
    original, order = site.get_app_list, list(names.APPS)

    def get_app_list(request, app_label=None):
        """همان فهرستِ جنگو، با ترتیبِ ما."""
        return sorted(original(request, app_label), key=lambda a: order.index(a["app_label"]) if a["app_label"] in order else len(order))

    site.get_app_list = get_app_list


register_all()
order_sections()
admin.site.unregister(get_user_model())
admin.site.register(get_user_model(), InstAIUserAdmin)
