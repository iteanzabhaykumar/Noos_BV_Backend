def get_needstate_filter(needstates: list[str]) -> list[str] | None:
    if not any(value.strip().upper() not in {"ALL", ""} for value in needstates):
        return None

    return [
        value.strip().upper()
        for needstate in needstates
        for value in needstate.split(",")
        if value.strip().upper() not in {"ALL", ""}
    ]
