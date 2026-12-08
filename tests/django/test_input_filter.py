import pytest
from django.contrib.admin import AdminSite, ModelAdmin
from django.contrib.auth.models import User
from django.db import connection, models
from django.db.models import Q
from django.http import HttpRequest
from django.test import RequestFactory

from biased.django.filters.entity_filter import ValueType, _parse_value
from biased.django.filters.input_filter import InputFilter, IntFieldInputFilter


class UserIdFilter(IntFieldInputFilter):
    title = "user"
    parameter_name = "user_id"
    field_name = "id"


class Member(models.Model):
    name = models.CharField(max_length=32)
    is_staff = models.BooleanField(default=False)

    class Meta:
        app_label = "biased_django"


class MemberIdFilter(IntFieldInputFilter):
    title = "member"
    parameter_name = "member_id"
    field_name = "id"


class MemberAdmin(ModelAdmin):
    list_display = ("name", "is_staff")
    list_filter = (MemberIdFilter, "is_staff")
    search_fields = ("name",)


@pytest.fixture
def member_table():
    with connection.schema_editor() as editor:
        editor.create_model(Member)
    yield
    with connection.schema_editor() as editor:
        editor.delete_model(Member)


@pytest.mark.usefixtures("member_table")
def test_apply_form_carries_every_parameter_but_its_own_the_page_and_the_error():
    query = (
        "q=ann&o=1&_facets=True&_popup=1&_to_field=id&p=2&e=1"
        "&is_staff__exact=1&name=a&name=b&member_id=5"
    )
    request = RequestFactory().get(f"/admin/biased_django/member/?{query}")
    # An unsaved active superuser holds every permission without a table.
    request.user = User(is_active=True, is_superuser=True)
    changelist = MemberAdmin(Member, AdminSite()).get_changelist_instance(request)
    (input_filter,) = (f for f in changelist.filter_specs if isinstance(f, InputFilter))

    query_parts = next(iter(input_filter.choices(changelist)))["query_parts"]

    assert sorted(query_parts) == sorted(
        [
            ("q", "ann"),
            ("o", "1"),
            ("_facets", "True"),
            ("_popup", "1"),
            ("_to_field", "id"),
            ("is_staff__exact", "1"),
            ("name", "a"),
            ("name", "b"),
        ]
    )


@pytest.fixture
def user_id_filter():
    return UserIdFilter(
        request=HttpRequest(),
        params={},
        model=User,
        model_admin=ModelAdmin(User, AdminSite()),
    )


@pytest.mark.parametrize(("token", "number"), [("5", 5), ("-5", -5), ("+5", 5)])
def test_numeric_token_matches_the_id(user_id_filter, token, number):
    assert user_id_filter.value_to_filter(token) == Q(id=number)


@pytest.mark.parametrize(
    "token", ["abc", "--5", "5-", "²", "1.5", "1_000", "٣", " 5", "5\n"]
)
def test_non_integer_token_matches_nothing(user_id_filter, token):
    assert user_id_filter.value_to_filter(token) == Q(id__in=[])


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("42", (ValueType.int, 42)),
        ("1_000", (ValueType.str, "1_000")),
        ("٣", (ValueType.str, "٣")),
        ("01jxzea2cwn5mf175czatygywq", (ValueType.ulid, "01JXZEA2CWN5MF175CZATYGYWQ")),
        ('"quoted"', (ValueType.str, "quoted")),
    ],
)
def test_entity_token_is_parsed_by_kind(token, expected):
    assert _parse_value(token) == expected
