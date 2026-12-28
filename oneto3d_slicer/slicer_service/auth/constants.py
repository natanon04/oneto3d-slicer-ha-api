CLIENT_TYPES = ("website", "admin", "public", "internal")

DEFAULT_PRIORITY = {
    "website": 100,
    "admin": 50,
    "internal": 50,
    "public": 10,
}

SLICER_PERMISSIONS = frozenset(
    {
        "jobs:create",
        "jobs:read",
        "jobs:cancel",
        "convert:create",
        "profiles:read",
        "admin:read",
        "admin:write",
        "api_keys:read",
        "api_keys:create",
        "api_keys:revoke",
        "api_keys:rotate",
    }
)
