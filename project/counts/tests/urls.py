from django.urls import reverse


def counter_url(url_name, counter, **kwargs):
    """`url_name`'s address for `counter`: a Counter is addressed by its pk."""
    return reverse(url_name, kwargs={"pk": counter.pk, **kwargs})
