"""The .conf test_settings' entry-point subprocesses read, naming their own module."""

import tomllib


def conf_names(module: str) -> None:
    """From here on, the .conf read names `module` as DJANGO_SETTINGS_MODULE."""
    load = tomllib.load

    def load_naming_the_module(file):
        conf = load(file)
        return {**conf, "django": {**conf["django"], "DJANGO_SETTINGS_MODULE": module}}

    tomllib.load = load_naming_the_module
