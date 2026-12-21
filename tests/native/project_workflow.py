"""Write a complete project fixture before committing any historical test input."""


def materialize(path):
    from windmill_factory import blueprint, contracts, core, factory_config, process_files

    raw = path.read_text()
    graph = contracts.overlay(raw, core.FLOW)
    other = factory_config.parse(raw)["workflows"]
    keep = {key: value for key, value in other.items() if key in {"experiment", "discovery"}}
    text = process_files.dump(blueprint.write(graph, keep))
    contracts.overlay(text, {})
    path.write_text(text)
