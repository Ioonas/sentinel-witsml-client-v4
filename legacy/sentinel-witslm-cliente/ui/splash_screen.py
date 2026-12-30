"""
ui/splash_screen.py
Pantalla de inicio animada (Splash Screen) basada en QWebEngineView y alineada con Industrial Slate.
"""
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWebEngineWidgets import QWebEngineView

from ui.styles.tokens import DARK_INDUSTRIAL_SLATE


class SplashScreen(QWidget):
    animation_finished = Signal()

    def __init__(self, duration_ms: int = 3000, parent=None):
        super().__init__(parent)
        self.duration_ms = duration_ms
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.SplashScreen)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(540, 320)

        self.web_view = QWebEngineView(self)
        self.web_view.setFixedSize(540, 320)
        self.web_view.setStyleSheet("background: transparent;")
        self.web_view.page().setBackgroundColor(Qt.transparent)

        self._load_html_content()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.duration_ms)
        self._timer.timeout.connect(self._on_finished)
        self._timer.start()

    def _on_finished(self):
        self.animation_finished.emit()
        self.close()

    def _load_html_content(self):
        tokens = DARK_INDUSTRIAL_SLATE
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                * {{ box-sizing: border-box; margin: 0; padding: 0; user-select: none; }}
                body {{
                    background: {tokens.bg_canvas};
                    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    height: 100vh;
                    overflow: hidden;
                    border: 1px solid {tokens.border_default};
                    border-radius: 8px;
                }}
                .container {{
                    text-align: center;
                    color: {tokens.text_primary};
                    padding: 24px;
                }}
                .logo-ring {{
                    width: 72px;
                    height: 72px;
                    border: 3px solid {tokens.border_default};
                    border-top: 3px solid {tokens.border_focus};
                    border-radius: 50%;
                    margin: 0 auto 16px auto;
                    animation: spin 1.2s linear infinite;
                }}
                @keyframes spin {{
                    0% {{ transform: rotate(0deg); }}
                    100% {{ transform: rotate(360deg); }}
                }}
                h1 {{
                    font-size: 20px;
                    font-weight: 700;
                    letter-spacing: 1.5px;
                    color: {tokens.text_primary};
                    margin-bottom: 4px;
                }}
                .subtitle {{
                    font-size: 11px;
                    color: {tokens.accent_primary};
                    text-transform: uppercase;
                    letter-spacing: 2px;
                    margin-bottom: 18px;
                }}
                .progress-bar {{
                    width: 220px;
                    height: 4px;
                    background: {tokens.bg_elevated};
                    border-radius: 2px;
                    margin: 0 auto;
                    overflow: hidden;
                }}
                .progress-chunk {{
                    width: 45%;
                    height: 100%;
                    background: {tokens.border_focus};
                    border-radius: 2px;
                    animation: progress 1.6s ease-in-out infinite;
                }}
                @keyframes progress {{
                    0% {{ transform: translateX(-100%); }}
                    100% {{ transform: translateX(250%); }}
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="logo-ring"></div>
                <h1>SENTINEL</h1>
                <div class="subtitle">WITS0 / WITSML Industrial Client</div>
                <div class="progress-bar">
                    <div class="progress-chunk"></div>
                </div>
            </div>
        </body>
        </html>
        """
        self.web_view.setHtml(html)