# -*- coding: utf-8 -*-
"""
Pasta temporaria que tolera arquivo aberto na hora de apagar.

E o `TemporaryDirectory(ignore_cleanup_errors=True)`, que so existe do Python
3.10 em diante; o QGIS 3.28 vem com o 3.9.
"""

import shutil
import tempfile


class PastaTemporaria:

    def __init__(self):
        self.name = tempfile.mkdtemp()

    def cleanup(self):
        shutil.rmtree(self.name, ignore_errors=True)

    def __enter__(self):
        return self.name

    def __exit__(self, *_):
        self.cleanup()
