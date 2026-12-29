import json
import os

def load_config_into_env(config_file_path: str) -> None:
    with open(config_file_path) as config_file:
        config: dict = json.load(config_file)
    for key, value in config.items():
        if value is None:
            continue
        os.environ[key] = str(value)

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}

def get_bool(var: str, default: bool) -> bool:
    """
    Reads a boolean config value from the environment, falling back to default when unset.
    JSON booleans arrive here as the strings "True"/"False" via load_config_into_env,
    so values are compared case-insensitively. An unrecognized value raises rather than
    quietly resolving to False.
    """
    value = os.getenv(var)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ValueError(f"Expected a boolean for {var}, got: {value}")

def verify_config(vars: list[str]) -> None:
    for var in vars:
        if var in os.environ:
            continue
        else:
            raise ValueError(f"Missing environment variable: {var}")
        