from django.urls import reverse


def delete_url(user):
    return reverse("users:settings_users_delete", kwargs={"pk": user.pk})
