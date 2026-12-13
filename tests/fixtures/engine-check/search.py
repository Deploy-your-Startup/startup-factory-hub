def search(query):
    return [entry for entry in ("Apfel", "Birne") if query.lower() in entry.lower()], ""
