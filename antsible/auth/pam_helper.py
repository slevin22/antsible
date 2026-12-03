"""Check one password with PAM. Run as a separate process by ``pam.py``.

PAM modules are third-party native code that may hang or crash, so they are kept out of the
server's own process. Reads a JSON object from stdin, prints the account name on success,
and exits with a non-zero status otherwise.
"""

# =============================================================================
# Imports
# =============================================================================

import ctypes
import ctypes.util
import json
import sys


# =============================================================================
# Constants
# =============================================================================

PAM_SUCCESS               = 0
PAM_CONV_ERR              = 19
PAM_USER                  = 2
PAM_PROMPT_ECHO_OFF       = 1
PAM_PROMPT_ECHO_ON        = 2
PAM_SILENT                = 0x8000
PAM_DISALLOW_NULL_AUTHTOK = 0x0001
CHECK_FLAGS               = PAM_SILENT | PAM_DISALLOW_NULL_AUTHTOK


# =============================================================================
# Types
# =============================================================================

class Message(ctypes.Structure):
    """struct pam_message"""

    _fields_ = [("style", ctypes.c_int), ("text", ctypes.c_char_p)]


class Response(ctypes.Structure):
    """struct pam_response"""

    _fields_ = [("text", ctypes.c_void_p), ("code", ctypes.c_int)]


CONVERSE = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(Message)),
    ctypes.POINTER(ctypes.POINTER(Response)), ctypes.c_void_p,
)


class Conversation(ctypes.Structure):
    """struct pam_conv"""

    _fields_ = [("function", CONVERSE), ("data", ctypes.c_void_p)]


# =============================================================================
# Helpers
# =============================================================================

def load_libraries() -> tuple[ctypes.CDLL, ctypes.CDLL]:
    """Return libpam and libc with the signatures used here."""
    pam  = ctypes.CDLL(ctypes.util.find_library("pam") or "libpam.so.0")
    libc = ctypes.CDLL(None)

    libc.calloc.restype  = ctypes.c_void_p
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.strdup.restype  = ctypes.c_void_p
    libc.strdup.argtypes = [ctypes.c_char_p]
    libc.free.argtypes   = [ctypes.c_void_p]

    pam.pam_start.argtypes        = [ctypes.c_char_p, ctypes.c_char_p,
                                     ctypes.POINTER(Conversation), ctypes.POINTER(ctypes.c_void_p)]
    pam.pam_authenticate.argtypes = [ctypes.c_void_p, ctypes.c_int]
    pam.pam_acct_mgmt.argtypes    = [ctypes.c_void_p, ctypes.c_int]
    pam.pam_get_item.argtypes     = [ctypes.c_void_p, ctypes.c_int,
                                     ctypes.POINTER(ctypes.c_void_p)]
    pam.pam_end.argtypes          = [ctypes.c_void_p, ctypes.c_int]
    return pam, libc


def make_conversation(libc: ctypes.CDLL, user: bytes, password: bytes) -> Conversation:
    """Return a conversation that answers one password prompt and refuses any other.

    A second hidden prompt means a one-time code or a forced password change, neither of
    which the sign-in page can answer.
    """
    asked: list[bool] = []

    def converse(count: int, messages: object, responses: object, _data: object) -> int:
        answers: list[bytes | None] = []
        for index in range(count):
            style = messages[index].contents.style  # type: ignore[index]
            if style == PAM_PROMPT_ECHO_OFF:
                if asked:
                    return PAM_CONV_ERR
                asked.append(True)
                answers.append(password)
            else:
                answers.append(user if style == PAM_PROMPT_ECHO_ON else None)

        memory = libc.calloc(count, ctypes.sizeof(Response))
        block  = ctypes.cast(memory, ctypes.POINTER(Response))
        for index, answer in enumerate(answers):
            block[index].text = libc.strdup(answer) if answer is not None else None
        responses[0] = block  # type: ignore[index]
        return PAM_SUCCESS

    return Conversation(CONVERSE(converse), None)


# =============================================================================
# Core Logic
# =============================================================================

def check(service: str, user: str, password: str) -> str | None:
    """Return the account name when PAM accepts the password and the account is usable."""
    pam, libc    = load_libraries()
    conversation = make_conversation(libc, user.encode(), password.encode())
    handle       = ctypes.c_void_p()

    status = pam.pam_start(service.encode(), user.encode(), ctypes.byref(conversation),
                           ctypes.byref(handle))
    if status != PAM_SUCCESS:
        return None
    try:
        status = pam.pam_authenticate(handle, CHECK_FLAGS)
        if status == PAM_SUCCESS:
            status = pam.pam_acct_mgmt(handle, CHECK_FLAGS)
        if status != PAM_SUCCESS:
            return None
        item   = ctypes.c_void_p()
        status = pam.pam_get_item(handle, PAM_USER, ctypes.byref(item))
        if status != PAM_SUCCESS or not item.value:
            return None
        return ctypes.string_at(item.value).decode()
    finally:
        pam.pam_end(handle, status)


# =============================================================================
# Entry Point
# =============================================================================

def main() -> int:
    """Check the password described on stdin."""
    request = json.load(sys.stdin)
    account = check(request["service"], request["user"], request["password"])
    if account is None:
        return 1
    print(account)
    return 0


if __name__ == "__main__":
    sys.exit(main())
