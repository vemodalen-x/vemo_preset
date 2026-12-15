"""Conservative client limits. Revalidate in the account's platform console."""

import json
import os
from pathlib import Path


def limits():
    result = {"instagram_images": 10, "instagram_caption": 2200, "relay_max_bytes": 8388608}
    path = os.environ.get("VEMO_PLATFORM_CONFIG")
    if path:
        overrides = json.loads(Path(path).read_text(encoding="utf8"))
        for k, v in overrides.items():
            if k not in result or type(v) is not int or v < 1:
                raise ValueError("发布限制配置无效")
            result[k] = v
    return result
