from django.urls import reverse


def delete_url(user):
    return reverse("users:settings_users_delete", kwargs={"pk": user.pk})


SIGNUP = {
    "username": "john",
    "email": "john@dot.com",
    "password1": "Zq7!mxPl93k",
    "password2": "Zq7!mxPl93k",
}
