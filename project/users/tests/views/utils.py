import re

from django.urls import reverse

from ....core.tests.utils import element, hooks_of


def delete_url(user):
    return reverse("users:settings_users_delete", kwargs={"pk": user.pk})


ANN_LOGIN = {"username": "ann", "password": "ann-pass"}


def as_ann(user):
    user.username = ANN_LOGIN["username"]
    user.email = "ann@ann.lt"
    user.set_password(ANN_LOGIN["password"])
    user.save()
    user.journal.title = "ann's books"
    user.journal.save()
    return user


SIGNUP = {
    "username": "john",
    "email": "john@dot.com",
    "password1": "Zq7!mxPl93k",
    "password2": "Zq7!mxPl93k",
}


def year_cover(content):
    """A Login page's cover: its years, each day's state and its captions' texts."""
    days = re.findall(
        element("div", "year-cover__days")
        + r'[^>]*\saria-hidden="true"[^>]*>(.*?)</div>',
        content,
        re.S,
    )
    captions = re.findall(
        element("p", "year-cover__caption") + r"[^>]*>(.*?)</p>", content, re.S
    )
    return (
        re.findall(element("p", "year-cover__year") + r"[^>]*>([^<]*)</p>", content),
        [
            hooks_of(classes, "gone", "today")
            for classes in re.findall(
                r'<i\b(?:[^>]*\sclass="([^"]*)")?[^>]*></i>', "".join(days)
            )
        ],
        re.findall(r"<span>([^<]*)</span>", "".join(captions)),
    )
