def search(query):
    return [entry for entry in ("Apple", "Pear") if query.lower() in entry.lower()], ""
