from fastapi import HTTPException, status


def session_context_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="session context is required"
    )


def hotel_context_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="hotel context is required"
    )
