import re

from ...core.tests.utils import hook

# the Image button's target, in Expenses' Tab and in Month's: a closed modal
IMAGE_MODAL = re.compile(
    rf'<dialog id="(imgModalContainer)" {hook("modal")}>\s*'
    rf'<div id="(imgModal)" {hook("modal-dialog")}></div>\s*</dialog>'
)
