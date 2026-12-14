import os

# Las pruebas de interfaz corren sin pantalla.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
