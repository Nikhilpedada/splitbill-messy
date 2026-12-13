from functools import wraps

from fastapi.responses import JSONResponse


class InvalidInputError(ValueError):
    pass


class MissingResourceError(LookupError):
    pass


def swallow(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except MissingResourceError:
            return JSONResponse(status_code=404, content={"detail": "missing"})
        except InvalidInputError:
            return JSONResponse(status_code=422, content={"detail": "invalid"})

    return inner
