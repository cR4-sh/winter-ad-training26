from flask import Flask

from app.pki import PKI
from app.routes import pages

app = Flask(__name__)
app.config.update(SECRET_KEY=(PKI / "session.key").read_bytes(), SESSION_COOKIE_SAMESITE="Lax",
                  MAX_CONTENT_LENGTH=16 * 1024)
app.register_blueprint(pages)
