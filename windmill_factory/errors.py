class ActionError(ValueError):
    def __init__(self, status_code, detail=None):
        self.status_code = status_code
        self.detail = detail or {404: "Not found.", 409: "The state has changed."}.get(
            status_code, "Request failed."
        )
        super().__init__(self.detail)
