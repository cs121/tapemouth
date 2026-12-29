class RenderCancelled(Exception):
    """Rendering reached a safe boundary after cancellation."""


def check_cancelled(cancelled):
    if cancelled is not None and cancelled():
        raise RenderCancelled
