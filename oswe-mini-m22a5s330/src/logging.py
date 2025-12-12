import json
import time

SENSITIVE_KEYS = {"ssn", "token", "card_number", "password"}

def mask_sensitive(data: dict) -> dict:
    out = {}
    for k, v in data.items():
        if k in SENSITIVE_KEYS:
            out[k] = "***REDACTED***"
        else:
            out[k] = v
    return out


def structured_log(level: str, msg: str, **kwargs):
    log = {
        "ts": time.time(),
        "level": level,
        "msg": msg,
        "payload": mask_sensitive(kwargs)
    }
    print(json.dumps(log))
    return log
