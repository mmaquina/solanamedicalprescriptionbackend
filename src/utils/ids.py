import uuid


# PUBLIC_INTERFACE
def new_id() -> str:
    """Generate a new unique identifier as a string."""
    return uuid.uuid4().hex
