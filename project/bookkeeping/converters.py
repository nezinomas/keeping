from .lib import span


class SpanConverter:
    regex = "|".join(each.path for each in span.SPANS)

    def to_python(self, value):
        return span.resolve(value)

    def to_url(self, value):
        return value.path
