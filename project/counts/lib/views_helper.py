from django.urls import reverse_lazy


class CountUrlMixin:
    def get_success_url(self):
        pk = self.object.count_type_id
        return reverse_lazy("counts:tab_data", kwargs={"pk": pk})
