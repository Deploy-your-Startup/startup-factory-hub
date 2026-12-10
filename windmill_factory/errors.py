class ActionError(ValueError):
    def __init__(self, status_code, detail=None):
        self.status_code = status_code
        self.detail = detail or {404: "Nicht gefunden.", 409: "Der Stand hat sich geändert."}.get(
            status_code, "Anfrage fehlgeschlagen."
        )
        super().__init__(self.detail)
