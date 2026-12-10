from . import academics, analytics, auth, communication, finance, grades, operations, people, system

MODULES = (auth, system, people, academics, operations, grades, finance, communication, analytics)


def register_blueprints(app):
    for module in MODULES:
        app.register_blueprint(module.bp, url_prefix="/api")
