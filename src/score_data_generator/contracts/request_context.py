"""Pure diagnostic context supplied by the guard that rejects a request.

The original exception object, type and message remain the public rejection.
This context does not validate, repair or normalize any request value.
"""
from copy import deepcopy


def attach_request_context(error, *, request_path, owner, dependencies=()):
    error.request_context = {
        "request_path": request_path,
        "path_precision": "EXACT_OWNER_FIELD",
        "owner": owner,
        "dependencies": deepcopy(list(dependencies)),
    }
    return error


def prefix_request_context(error, *, request_path, owner):
    """Bind a component owner's relative location to its actual family row."""
    context = getattr(error, "request_context", None)
    if context is None:
        error.request_context = {
            "request_path": request_path,
            "path_precision": "OWNER_SCOPE",
            "owner": owner,
            "dependencies": [],
        }
    else:
        context = deepcopy(context)
        context["request_path"] = request_path + "." + context["request_path"]
        for dependency in context["dependencies"]:
            for key in ("request_path", "required_by_path"):
                if key in dependency:
                    dependency[key] = request_path + "." + dependency[key]
        error.request_context = context
    return error
