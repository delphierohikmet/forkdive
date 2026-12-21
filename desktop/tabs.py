"""Pencere sekmeleri."""
import re, sys

EXTRA = re.compile(r" - (Bellek kullanımı|Memory usage) - .*$")      # Chrome'un ada eklediği ölçüm


class Tab:
    def __init__(self, hwnd, name, selected, el):
        self.hwnd, self.name, self.selected, self.el = hwnd, EXTRA.sub("", name).strip(), selected, el


if sys.platform == "win32":
    from osal.wintabs import read, select
elif sys.platform == "darwin":
    from osal.mac import read, select
else:
    def read(hwnds, timeout=0.4):
        return []

    def select(tab, timeout=1.5):
        raise ValueError("Select the tab by clicking it")
